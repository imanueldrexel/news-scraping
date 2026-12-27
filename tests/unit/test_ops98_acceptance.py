"""OPS-98 (#766): acceptance tests -- pipeline and edition hygiene (frozen at the red commit).

Offline: no Postgres, no LLM, no network, no real Telegram or SMTP, no 127.0.0.1:8000.
"""
from __future__ import annotations

import importlib.util
import json
import logging
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from newscrawler.core import newsletter_edition as ne
from newscrawler.core import newsletter_generator as ng
from newscrawler.core.knowledge_extractor import ExtractionResult
from newscrawler.core.newsletter_html import render_email_html
from newscrawler.core.newsletter_schema import EditionDoc
from newscrawler.core.newsletter_teaser import render_telegram_teaser, render_whatsapp_teaser

ROOT = Path(__file__).resolve().parents[2]
EXTRACTION = ROOT / "scripts" / "run_scheduled_extraction.py"
NEWSLETTER = ROOT / "scripts" / "run_scheduled_newsletter.py"
DAY = date(2026, 12, 18)
SIX = (
    "build_conglomerate_graph.py",
    "build_structural_drift.py",
    "build_outlet_intelligence_stats.py",
    "build_journalist_graph.py",
    "build_entity_baselines.py",
    "build_affiliations_quotes.py",
)
ARCS = "build_story_arc_dags.py"
ARCS_NAME = "story_arc_dags"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "1")
    monkeypatch.delenv("NUSARADAR_PRIVATE_PRICES", raising=False)
    monkeypatch.delenv("NEWSLETTER_WEB_BASE_URL", raising=False)


# ── AC1 ─────────────────────────────────────────────────────────────────────────────────────

def _run_extraction(monkeypatch, arcs_outcome: str):
    """main() with everything faked. Returns (exit code, calls, summary messages, builder results)."""
    mod = _load(EXTRACTION, "run_scheduled_extraction_ops98")
    calls, sent, results = [], [], {}
    service = MagicMock()
    service.extract_knowledge.return_value = ExtractionResult(10, 10, 0, None, 1000, 500, 0.01, None)
    monkeypatch.setattr("newscrawler.application.api.lambda_function.lambda_handler.init_crawler",
                        lambda: SimpleNamespace(crawler_service=service))
    monkeypatch.setattr("newscrawler.infrastructure.network.clients.sqlalchemy_client.SQLAlchemyClient",
                        lambda: MagicMock())
    counts = iter([20, 10])
    monkeypatch.setattr(mod, "pending_count", lambda s: next(counts))
    monkeypatch.setattr("newscrawler.tools.run_lock.refused_by_run_lock", lambda log: False)
    monkeypatch.setattr(mod, "open_run_log", lambda d: (None, None))
    monkeypatch.setattr(mod, "_notify", sent.append)
    for fn in ("build_comentions", "build_timeline", "build_fts_lexeme_df"):
        monkeypatch.setattr(mod, fn, lambda: True)

    def _fake_run(cmd, **kwargs):
        script = Path(cmd[1]).name
        calls.append((list(cmd), kwargs))
        if script == ARCS and arcs_outcome == "fail":
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom")
        if script == ARCS and arcs_outcome == "timeout":
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=kwargs["timeout"])
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_run)
    real = mod.run_nightly_intelligence_builders

    def _spy():
        results.update(real())
        return dict(results)

    monkeypatch.setattr(mod, "run_nightly_intelligence_builders", _spy)
    return mod.main([]), calls, sent, results


def test_ac1_arc_builder_runs_seventh_once_in_its_own_subprocess_with_cap_and_wall_limit(monkeypatch):
    rc, calls, sent, results = _run_extraction(monkeypatch, "ok")
    assert rc == 0
    assert [Path(c[1]).name for c, _ in calls] == [*SIX, ARCS]
    cmd, kwargs = calls[-1]
    assert cmd[0] == sys.executable
    assert cmd.count("--daily-cap-usd") == 1 and cmd[cmd.index("--daily-cap-usd") + 1] == "0.15"
    wall = float(cmd[cmd.index("--max-wall-seconds") + 1])
    assert 0 < wall < kwargs["timeout"]
    assert results[ARCS_NAME] is True
    assert "intel 7/7 ok" in sent[0]


def test_ac1_the_arc_builders_args_parse_in_the_real_script(monkeypatch):
    """The flags the schedule passes are ones the builder accepts, within its ADR-053 cap."""
    _rc, calls, _sent, _results = _run_extraction(monkeypatch, "ok")
    args = calls[-1][0][2:]
    monkeypatch.syspath_prepend(str(ROOT))
    builder = _load(ROOT / "scripts" / ARCS, "build_story_arc_dags_ops98")
    seen = {}
    monkeypatch.setattr(builder, "_connect_db", lambda: MagicMock())
    monkeypatch.setattr(builder, "make_live_borderline_judge", lambda: None)
    monkeypatch.setattr(builder, "build_and_persist", lambda conn, **kw: seen.update(kw) or {})
    assert builder.main(args) == 0
    assert seen["daily_cap_usd"] == 0.15 and seen["max_wall_seconds"] > 0 and seen["dry_run"] is False


@pytest.mark.parametrize("outcome", ["fail", "timeout"])
def test_ac1_failure_is_reported_without_changing_exit_code_or_other_results(monkeypatch, outcome):
    rc, calls, sent, results = _run_extraction(monkeypatch, outcome)
    assert rc == 0
    assert [Path(c[1]).name for c, _ in calls] == [*SIX, ARCS]
    assert "intel 6/7 ok (failed: %s)" % ARCS_NAME in sent[0]
    assert results.pop(ARCS_NAME) is False
    assert len(results) == 6 and all(results.values())


# ── Editions ────────────────────────────────────────────────────────────────────────────────

def _lead(i: int, kind: str) -> dict:
    """kind: "stub" (scrubbed), "inti", "prose" or "poin" (bodied by that field only)."""
    lead = {
        "id": i, "topic": "markets", "section_name": "Pasar", "judul": f"Judul nomor {i}", "inti": "",
        "poin": [], "mengapa_penting": "", "prose": "", "portals": 3,
        "sources": [{"outlet": "Kontan", "url": f"https://kontan.example/lead-{i}", "headline": f"H{i}"}],
        "timeline": [], "terkait_tickers": [], "is_arc": kind == "prose", "what": "", "why_it_matters": "",
        "watch_next": "",
    }
    if kind == "inti":
        lead["inti"] = f"Isi berita nomor {i}."
    elif kind == "prose":
        lead["prose"] = f"Narasi berita nomor {i}."
    elif kind == "poin":
        lead["poin"] = [f"Poin berita nomor {i}."]
    return lead


def _payload(kinds) -> dict:
    return {
        "date": DAY.isoformat(), "title": "Ringkasan", "dateline": "Jumat, 18 Desember 2026",
        "sixty_seconds": ["Ringkasan singkat."], "lead_stories": [_lead(i, k) for i, k in enumerate(kinds, 1)],
        "quick_hits": [], "format": "v2", "schema_version": "2.0",
    }


# (kinds in stored order, lead ids expected in output order)
MIXED = (["stub", "inti", "stub", "prose"], [2, 4, 1, 3])
POIN_ONLY = (["stub", "poin"], [2, 1])
ALL_STUBS = (["stub", "stub", "stub"], [1, 2, 3])
ALL_BODIED = (["inti", "prose", "poin"], [1, 2, 3])
CASES = [MIXED, POIN_ONLY, ALL_STUBS, ALL_BODIED]
CASE_IDS = ["ac2-mixed", "ac2-poin-only", "ac3-all-stubs", "ac3-all-bodied"]


def _title_order(text: str) -> list:
    return [int(n) for n in re.findall(r"Judul nomor (\d+)", text)]


def _first_seen(seq) -> list:
    return list(dict.fromkeys(seq))


def _url_order(text: str) -> list:
    return _first_seen(int(n) for n in re.findall(r"kontan\.example/lead-(\d+)", text))


# ── AC2 / AC3: written ──────────────────────────────────────────────────────────────────────

def _write_through_generator(tmp_path, monkeypatch, doc: EditionDoc) -> dict:
    gen = ng.NewsletterGenerator(newsletter_datasource=None, summarizer=None)
    edition = SimpleNamespace(markdown="# x\n", doc=doc, words=1, utama=len(doc.lead_stories), sekilas=0,
                              editor_fallback=False, stats=lambda: {"built": True})
    monkeypatch.setattr(gen, "build_edition", lambda plan, previous=None: edition)
    monkeypatch.setattr(gen, "_nli_shadow", lambda *a: None)
    digest = tmp_path / f"{DAY.isoformat()}.md"
    stats, path, _ = gen._write_edition(SimpleNamespace(date=DAY), str(digest))
    assert path is not None, stats
    return json.loads(Path(ne.edition_json_path(str(digest))).read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_written_edition_json_order(tmp_path, monkeypatch, case):
    kinds, expected = case
    written = _write_through_generator(tmp_path, monkeypatch, EditionDoc.from_dict(_payload(kinds)))
    assert [s["id"] for s in written["lead_stories"]] == expected
    for story in written["lead_stories"]:
        assert [s["url"] for s in story["sources"]] == [f"https://kontan.example/lead-{story['id']}"]


def test_ac2_a_wrap_scrubbed_at_write_time_moves_below_the_bodied_lead(tmp_path, monkeypatch):
    payload = _payload(["inti", "inti"])
    payload["lead_stories"][0]["judul"] = "Rupiah menguat 35 poin ke Rp18.413 per dolar AS"
    written = _write_through_generator(tmp_path, monkeypatch, EditionDoc.from_dict(payload))
    assert [s["id"] for s in written["lead_stories"]] == [2, 1]
    assert written["lead_stories"][1]["inti"] == ""


def test_ac2_built_edition_markdown_and_doc_put_stubs_last(monkeypatch):
    from tests.unit import test_sys310_acceptance as t310
    monkeypatch.setenv("NEWSLETTER_FORMAT", "v2")
    bench, _ = t310._benchmark_sections()
    edition = ne.build(None, bench + t310._substantive_sections(), t310.D, 40, 10)
    leads = edition.doc.lead_stories
    bodied = [bool(s.inti or s.what or s.prose or s.poin) for s in leads]
    assert True in bodied and False in bodied, "the fixture must give both kinds of lead"
    assert bodied == sorted(bodied, reverse=True)
    top = edition.markdown.split("\n### ")[1:]
    assert len(top) == len(leads)
    for block, story in zip(top, leads):
        assert block.startswith(f"[{ne._md(story.judul)}]")


# ── AC2 / AC3: /edisi/{date} ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("public", ["1", "0"])
@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_edisi_page_order(tmp_path, monkeypatch, case, public):
    from tests.unit.test_sys348_acceptance import _make_client
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", public)
    kinds, expected = case
    digests = tmp_path / "digests"
    digests.mkdir()
    (digests / f"{DAY.isoformat()}-edition.json").write_text(json.dumps(_payload(kinds)), encoding="utf-8")
    page = _make_client(monkeypatch, digests).get(f"/edisi/{DAY.isoformat()}")
    assert page.status_code == 200
    assert [int(n) for n in re.findall(r'id="story-(\d+)"', page.text)] == expected
    assert sorted(_url_order(page.text)) == sorted(expected)


# ── AC2 / AC3: Telegram, WhatsApp, email ────────────────────────────────────────────────────

@pytest.mark.parametrize("public", ["1", "0"])
@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_teaser_and_email_order(monkeypatch, case, public):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", public)
    kinds, expected = case
    doc = EditionDoc.from_dict(_payload(kinds))
    for render in (render_telegram_teaser, render_whatsapp_teaser):
        assert _title_order(render(doc)) == expected, render.__name__
    html = render_email_html(doc)
    assert _first_seen(_title_order(html)) == expected
    assert _url_order(html) == expected
    assert [s.id for s in doc.lead_stories] == list(range(1, len(kinds) + 1)), "renderers must not mutate"


# ── AC4 ─────────────────────────────────────────────────────────────────────────────────────

def _deliver(tmp_path, monkeypatch, caplog):
    """script._run with a stored stub-first edition. Returns (rc, {channel: text})."""
    script = _load(NEWSLETTER, "run_scheduled_newsletter_ops98")
    digest = tmp_path / f"{DAY.isoformat()}.md"
    digest.write_text("# x\n", encoding="utf-8")
    edition = tmp_path / f"{DAY.isoformat()}-ringkas.md"
    edition.write_text("# x\n", encoding="utf-8")
    (tmp_path / f"{DAY.isoformat()}-edition.json").write_text(json.dumps(_payload(MIXED[0])), encoding="utf-8")

    monkeypatch.setenv("NEWSLETTER_SEND_PDF", "0")
    monkeypatch.setenv("NEWSLETTER_EMAIL_ENABLED", "1")
    monkeypatch.syspath_prepend(os.path.dirname(str(NEWSLETTER)))
    import notify_email
    import notify_telegram
    out = {}
    monkeypatch.setattr(notify_telegram, "send_html", lambda text: out.update(telegram=text) or True)
    monkeypatch.setattr(notify_email, "send_email",
                        lambda subject, html_body, text_body="", to_addrs=None:
                        out.update(email_html=html_body, email_text=text_body) or True)
    monkeypatch.setattr(script, "_notify", lambda message: None)
    path = ng.DigestPath(str(digest), edition=str(edition))
    monkeypatch.setattr("newscrawler.application.newsletter_app.build_newsletter_service",
                        lambda: SimpleNamespace(generate_newsletter=lambda d: path))
    monkeypatch.setattr("newscrawler.infrastructure.network.clients.sqlalchemy_client.SQLAlchemyClient",
                        lambda: MagicMock())
    monkeypatch.setattr(script, "digest_row",
                        lambda session, d: SimpleNamespace(article_count=10, cluster_count=4, categories={}))
    caplog.set_level(logging.INFO)
    rc = script._run(DAY, None)
    out["whatsapp"] = (tmp_path / f"{DAY.isoformat()}-whatsapp.txt").read_text(encoding="utf-8")
    assert set(out) == {"telegram", "whatsapp", "email_html", "email_text"}
    return rc, out


def _base_url_warnings(caplog):
    return [r for r in caplog.records
            if r.levelno == logging.WARNING and "NEWSLETTER_WEB_BASE_URL" in r.getMessage()]


@pytest.mark.parametrize("value", [None, "", "   "], ids=["unset", "empty", "blank"])
def test_ac4_no_base_url_means_no_link_one_warning_same_exit_code(tmp_path, monkeypatch, caplog, value):
    if value is not None:
        monkeypatch.setenv("NEWSLETTER_WEB_BASE_URL", value)
    rc, out = _deliver(tmp_path, monkeypatch, caplog)
    assert rc == 0
    for channel, text in out.items():
        assert "/edisi/" not in text, channel
        assert "baca edisi lengkap" not in text.lower(), channel
        assert "baca edisi web lengkap" not in text.lower(), channel
    assert len(_base_url_warnings(caplog)) == 1
    for channel in ("telegram", "whatsapp", "email_text"):
        assert _title_order(out[channel]) == MIXED[1], channel
    assert _first_seen(_title_order(out["email_html"])) == MIXED[1]


def test_ac4_with_a_base_url_every_text_carries_the_edition_link(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("NEWSLETTER_WEB_BASE_URL", "https://news.example/")
    rc, out = _deliver(tmp_path, monkeypatch, caplog)
    assert rc == 0
    for channel, text in out.items():
        assert f"https://news.example/edisi/{DAY.isoformat()}" in text, channel
    assert _base_url_warnings(caplog) == []
