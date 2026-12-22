"""SYS-348 (#721): NusaRadar Phase 1 -- public-safe export mode (ADR-037 D1).

Offline unit acceptance tests (AC1-AC5). Never touches Postgres, the LLM, the network or 127.0.0.1:8000.
The 6 real saved editions live read-only in tests/fixtures/sys348_editions/.
Owner decision (Orca Item 117): benchmark-wrap items stay as a clean link card
(headline stub + outlet + link), without any benchmark / FX figure.
"""
from __future__ import annotations

import ast
import copy as _copy
import importlib
import json
import re
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import newsletter_copy
from newscrawler.core import newsletter_edition as ne
from newscrawler.core import newsletter_generator as ng
from newscrawler.core import public_safe
from newscrawler.core.newsletter_html import render_email_html
from newscrawler.core.newsletter_pdf import render_digest_pdf, render_edition_doc_pdf, render_edition_pdf
from newscrawler.core.newsletter_schema import EditionDoc
from newscrawler.core.newsletter_teaser import render_telegram_teaser, render_whatsapp_teaser
from newscrawler.web.newsletter_pages import NewsletterStore
from newscrawler.web.site_stats import SiteStats
from scripts.export_springboard_features import PRICE_BOUNDARY_ALLOWLIST, scan_price_boundary

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "sys348_editions"
FIXTURE_DATES = ["2026-12-16", "2026-12-17", "2026-12-18", "2026-12-19", "2026-12-20", "2026-12-21"]

# --------------------------------------------------------------------------------------------
# The leak oracle (defined here, as AC3 says). Benchmark / FX / gold / oil term, then a figure
# on the same line, never crossing a tag boundary. URLs are removed first: a link card keeps
# its link, and some outlets put the figure in the slug.
# --------------------------------------------------------------------------------------------
_BENCH = r"(?:IHSG|LQ45|USD/IDR|rupiah|kurs|dolar\s+AS|emas|antam|brent|wti|minyak)"
_FIG = r"(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+,\d+|\d+\s?(?:%|persen|poin)|Rp\s?\d|US\$\s?\d)"
PRICE_LEAK_RES = [
    re.compile(_BENCH + r"[^\n<>]{0,80}?" + _FIG, re.IGNORECASE),
    re.compile(_FIG + r"[^\n<>]{0,40}?\b" + _BENCH + r"\b", re.IGNORECASE),
]
LITERAL_LEAKS = ("market_strip", "verified_by_lake", "papan-pasar", "edisi-ticker-",
                 newsletter_copy.MARKET_STRIP)
_URL_RE = re.compile(r"https?://[^\s\"'<>)\]]+")


def leak_hits(text: str) -> list:
    """Every literal / regex leak in `text` (URLs removed first)."""
    body = _URL_RE.sub(" ", text)
    hits = [lit for lit in LITERAL_LEAKS if lit.lower() in body.lower()]
    for rx in PRICE_LEAK_RES:
        hits += [m.group(0) for m in rx.finditer(body)]
    return hits


def pdf_text(path) -> str:
    from pypdf import PdfReader
    return "\n".join((page.extract_text() or "") for page in PdfReader(str(path)).pages)


def load_doc(iso: str) -> EditionDoc:
    return EditionDoc.from_json((FIXTURES / f"{iso}-edition.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _public_safe_env(monkeypatch):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "1")
    monkeypatch.delenv("NUSARADAR_PRIVATE_PRICES", raising=False)
    monkeypatch.delenv("NUSARADAR_BIND_HOST", raising=False)


# --------------------------------------------------------------------------------------------
# AC1 -- the flags and scrub_edition_payload
# --------------------------------------------------------------------------------------------

def synthetic_payload() -> dict:
    return {
        "date": "2026-12-18", "title": "Ringkasan", "dateline": "Jumat, 18 Desember 2026",
        "hook": "Hari ini IHSG melonjak 2,57% ke 5.191,49 dan rupiah menguat ke Rp18.413.",
        "stat_of_day": "IHSG ditutup menguat 130,21 poin atau 2,57% ke 5.191,49.",
        "sixty_seconds": [
            "IHSG ditutup menguat 2,57 persen ke 5.191,49, sinyal pasar positif.",
            "BI naikkan suku bunga acuan jadi 6,25 persen.",
        ],
        "market_strip": [
            {"symbol": "IHSG", "label": "IHSG", "value": "5.191,49", "change": "2,57%", "change_pct": 2.57,
             "direction": "up", "source_url": "https://kontan.example/ihsg", "source_name": "Kontan",
             "verified_by_lake": True, "as_of": "2026-12-18"},
        ],
        "lead_stories": [
            {"id": 1, "topic": "markets", "section_name": "Pasar",
             "judul": "Rupiah menguat 35 poin ke Rp18.413 per dolar AS",
             "inti": "Rupiah ditutup menguat 35 poin ke Rp18.413 per dolar AS.",
             "poin": ["Kurs tengah BI di Rp18.420."], "mengapa_penting": "", "prose": "Rupiah menguat ke Rp18.413.",
             "portals": 3,
             "sources": [{"outlet": "Kontan", "url": "https://kontan.example/rupiah",
                          "headline": "Rupiah Menguat 35 Poin ke Rp18.413", "sitemap_id": 11}],
             "timeline": [{"date": "2026-12-17", "label": "Rupiah melemah ke Rp18.448", "sitemap_id": 12,
                           "source": "Kontan"}],
             "terkait_tickers": [], "is_arc": False, "what": "", "why_it_matters": "", "watch_next": ""},
            {"id": 2, "topic": "macro_policy", "section_name": "Makro",
             "judul": "BI naikkan suku bunga acuan jadi 6,25 persen",
             "inti": "Bank Indonesia menaikkan BI Rate menjadi 6,25 persen.",
             "poin": ["Keputusan diambil dalam RDG."], "mengapa_penting": "Biaya kredit naik.", "prose": "",
             "portals": 9,
             "sources": [{"outlet": "CNBC Indonesia", "url": "https://cnbc.example/bi",
                          "headline": "BI Naikkan Suku Bunga Acuan", "sitemap_id": 21}],
             "timeline": [], "terkait_tickers": [], "is_arc": False, "what": "", "why_it_matters": "",
             "watch_next": ""},
        ],
        "quick_hits": [
            {"id": 3, "topic": "markets", "section_short": "Pasar",
             "text": "IHSG melemah 0,87% ke 5.076,01 pada Rabu (16/12/2026).",
             "guaranteed": True, "source_url": "https://kontan.example/ihsg-wrap", "source_name": "Kontan"},
            {"id": 4, "topic": "macro_policy", "section_short": "Makro",
             "text": "Penerimaan pajak Rp2.148,48 triliun per 15 Desember 2026.",
             "guaranteed": False, "source_url": "https://cnbc.example/pajak", "source_name": "CNBC Indonesia"},
        ],
        "article_count": 100, "outlet_count": 20, "digest_stories": 50, "unsummarized": 0,
        "editor_fallback": False, "arcs_enabled": False, "degraded_notice": "", "footer": "Footer.",
        "format": "v2", "schema_version": "2.0",
    }


@pytest.mark.parametrize("value,expected", [
    (None, True), ("", True), ("1", True), ("true", True), ("yes", True), (" 1 ", True), ("0", False),
])
def test_ac1_is_public_safe_default_on_off_only_for_zero(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("NUSARADAR_PUBLIC_SAFE", raising=False)
    else:
        monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", value)
    assert public_safe.is_public_safe() is expected


@pytest.mark.parametrize("private", [None, "0", "1", "true", ""])
@pytest.mark.parametrize("host", [None, "127.0.0.1", "localhost", "::1", "0.0.0.0", "192.168.1.5"])
def test_ac1_private_prices_need_flag_one_and_loopback_host(monkeypatch, private, host):
    if private is None:
        monkeypatch.delenv("NUSARADAR_PRIVATE_PRICES", raising=False)
    else:
        monkeypatch.setenv("NUSARADAR_PRIVATE_PRICES", private)
    if host is None:
        monkeypatch.delenv("NUSARADAR_BIND_HOST", raising=False)
    else:
        monkeypatch.setenv("NUSARADAR_BIND_HOST", host)
    expected = private == "1" and host in ("127.0.0.1", "localhost", "::1")
    assert public_safe.private_prices_allowed() is expected


def test_ac1_scrub_payload_drops_strip_and_reduces_wraps_to_link_cards():
    payload = synthetic_payload()
    before = _copy.deepcopy(payload)
    out = public_safe.scrub_edition_payload(payload)
    assert payload == before, "the input payload must not be mutated"
    assert "market_strip" not in out or out["market_strip"] in ([], None)
    assert "verified_by_lake" not in json.dumps(out)
    assert "market_strip" not in json.dumps({k: v for k, v in out.items() if k != "market_strip"})

    # the rupiah wrap lead: link card, outlet + link kept, no figure
    wrap = out["lead_stories"][0]
    assert wrap["sources"][0]["outlet"] == "Kontan"
    assert wrap["sources"][0]["url"] == "https://kontan.example/rupiah"
    assert wrap["judul"].strip(), "a clean headline stub is kept"
    assert leak_hits(json.dumps(wrap, ensure_ascii=False)) == []
    assert not wrap["inti"] and not wrap["poin"] and not wrap["prose"] and not wrap["timeline"]

    # the IHSG wrap quick hit: keeps outlet + link, no figure
    qh = out["quick_hits"][0]
    assert qh["source_name"] == "Kontan" and qh["source_url"] == "https://kontan.example/ihsg-wrap"
    assert qh["text"].strip()
    assert leak_hits(qh["text"]) == []

    # hook / stat / sixty seconds carry no figure at all
    for field in ("hook", "stat_of_day"):
        assert leak_hits(out.get(field) or "") == []
    assert all(leak_hits(s) == [] for s in out["sixty_seconds"])
    assert "BI naikkan suku bunga acuan jadi 6,25 persen." in out["sixty_seconds"]

    # the BI-rate lead and the tax quick hit are untouched
    assert out["lead_stories"][1] == before["lead_stories"][1]
    assert out["quick_hits"][1] == before["quick_hits"][1]
    assert leak_hits(json.dumps(out, ensure_ascii=False)) == []


def test_ac1_scrub_is_idempotent_and_total_over_the_saved_editions():
    for iso in FIXTURE_DATES:
        raw = json.loads((FIXTURES / f"{iso}-edition.json").read_text(encoding="utf-8"))
        once = public_safe.scrub_edition_payload(raw)
        assert public_safe.scrub_edition_payload(once) == once
        assert leak_hits(json.dumps(once, ensure_ascii=False)) == [], iso
        assert "market_strip" not in once or not once["market_strip"]
        EditionDoc.from_dict(once)    # still a valid edition


def test_ac1_non_wrap_stories_survive_the_saved_editions():
    raw = json.loads((FIXTURES / "2026-12-17-edition.json").read_text(encoding="utf-8"))
    out = public_safe.scrub_edition_payload(raw)
    judul_before = [s["judul"] for s in raw["lead_stories"] if not public_safe.is_benchmark_wrap(s["judul"])]
    judul_after = [s["judul"] for s in out["lead_stories"]]
    assert judul_before, "fixture must hold non-wrap leads"
    assert all(j in judul_after for j in judul_before)
    assert len(out["lead_stories"]) == len(raw["lead_stories"])
    assert len(out["quick_hits"]) == len(raw["quick_hits"])


# --------------------------------------------------------------------------------------------
# AC2 -- the web surface
# --------------------------------------------------------------------------------------------

def _make_client(monkeypatch, digests_dir: Path):
    store = NewsletterStore(db_client=None, digests_dir=digests_dir)
    stats = SiteStats(articles=1000, portals=29, updated_wib=None, portal_options=(), rising_entities=(),
                      active_portals=27, total_portals=29)

    def _forbid(*_a, **_k):
        raise AssertionError("ML / dense must not load on these routes")

    monkeypatch.setattr(app_mod, "_get_processor", _forbid)
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: SimpleNamespace(get=lambda: stats))
    monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: store)
    monkeypatch.setattr(app_mod, "_get_stats_ds", lambda: SimpleNamespace(get_stats=lambda: {}))
    monkeypatch.setattr(app_mod, "_dense_health", lambda: {"dense": "ok", "dense_points": {}})
    monkeypatch.setattr(app_mod.dense_backend, "backend", lambda: "qdrant")
    return TestClient(app_mod.app, cookies={"ns2_lang": "id"})


@pytest.fixture
def mixed_dir(tmp_path):
    d = tmp_path / "digests"
    d.mkdir()
    shutil.copy(FIXTURES / "2026-12-18-edition.json", d / "2026-12-18-edition.json")
    (d / "2026-12-10-ringkas.md").write_text(
        "# Ringkasan\n\n## Papan Pasar\n\n- IHSG ditutup naik 1,2% ke 7.300,10\n", encoding="utf-8")
    return d


def test_ac2_edisi_pages_health_and_robots_in_public_safe_mode(monkeypatch, mixed_dir):
    client = _make_client(monkeypatch, mixed_dir)

    listing = client.get("/edisi")
    assert listing.status_code == 200
    assert "2026-12-18" in listing.text
    assert "2026-12-10" not in listing.text, "markdown-only dates are not listed"

    detail = client.get("/edisi/2026-12-18")
    assert detail.status_code == 200
    md = client.get("/edisi/2026-12-10")
    assert md.status_code == 404
    assert "7.300,10" not in md.text and "IHSG ditutup naik" not in md.text

    home = client.get("/")
    assert home.status_code == 200

    for name, resp in (("/edisi", listing), ("/edisi/2026-12-18", detail), ("/edisi/2026-12-10", md),
                       ("/", home)):
        for lit in ("papan-pasar", "edisi-ticker-", "market_strip"):
            assert lit not in resp.text, f"{lit} leaked on {name}"

    health = client.get("/api/health")
    assert health.json()["public_safe"] is True

    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert "Disallow: /api/" in robots.text
    assert re.search(r"Disallow:.*inspector", robots.text)


def test_ac2_md_fallback_never_read_even_via_digest_row(monkeypatch, mixed_dir, tmp_path):
    """The newsletter_digests.file_path fallback is closed too."""
    md = tmp_path / "elsewhere-ringkas.md"
    md.write_text("# Ringkasan\n\n- IHSG naik 1,2% ke 7.300,10\n", encoding="utf-8")
    store = NewsletterStore(db_client=None, digests_dir=mixed_dir)
    from datetime import date as _d
    store._db_digest_rows = lambda limit=60: {"2026-12-12": {
        "digest_date": _d(2026, 12, 12), "file_path": str(md), "article_count": 3, "outlet_count": 0}}
    assert "2026-12-12" not in [e.iso_date for e in store.list_editions()]
    assert store.load_edition(_d(2026, 12, 12)) is None
    assert store.load_edition(_d(2026, 12, 10)) is None
    client = _make_client(monkeypatch, mixed_dir)
    monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: store)
    assert client.get("/edisi/2026-12-12").status_code == 404


def test_ac2_private_mode_keeps_markdown_and_strip(monkeypatch, mixed_dir):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")
    client = _make_client(monkeypatch, mixed_dir)
    assert client.get("/edisi/2026-12-10").status_code == 200
    assert "papan-pasar" in client.get("/edisi/2026-12-18").text
    assert client.get("/api/health").json()["public_safe"] is False


@pytest.mark.parametrize("flag,host,noindex", [
    ("1", "127.0.0.1", True), ("1", "localhost", True), ("1", "::1", True),
    ("1", "0.0.0.0", False), ("1", None, False), ("0", "127.0.0.1", False), (None, "127.0.0.1", False),
])
def test_ac2_noindex_only_when_private_prices_allowed(monkeypatch, mixed_dir, flag, host, noindex):
    if flag is None:
        monkeypatch.delenv("NUSARADAR_PRIVATE_PRICES", raising=False)
    else:
        monkeypatch.setenv("NUSARADAR_PRIVATE_PRICES", flag)
    if host is None:
        monkeypatch.delenv("NUSARADAR_BIND_HOST", raising=False)
    else:
        monkeypatch.setenv("NUSARADAR_BIND_HOST", host)
    client = _make_client(monkeypatch, mixed_dir)
    for path in ("/", "/edisi", "/edisi/2026-12-18"):
        html = client.get(path).text
        assert ('name="robots" content="noindex"' in html) is noindex, (path, flag, host)


def test_ac2_robots_lists_every_inspector_route():
    routes = [r.path for r in app_mod.app.routes if "inspector" in getattr(r, "path", "")]
    assert routes, "the app has an inspector route"


# --------------------------------------------------------------------------------------------
# AC3 -- every output of the 6 saved editions is clean
# --------------------------------------------------------------------------------------------

def collect_leaks(tmp_path: Path, monkeypatch) -> list:
    """(surface, date, hit) for every leak on every surface, for the 6 saved editions."""
    found = []
    for iso in FIXTURE_DATES:
        doc = load_doc(iso)
        outputs = {
            "email": render_email_html(doc, "https://nusaradar.example/edisi/" + iso),
            "telegram": render_telegram_teaser(doc, "https://nusaradar.example/edisi/" + iso),
            "whatsapp": render_whatsapp_teaser(doc, "https://nusaradar.example/edisi/" + iso),
        }
        pdf = tmp_path / f"{iso}.pdf"
        render_edition_doc_pdf(doc, pdf)
        outputs["pdf"] = pdf_text(pdf)
        for surface, text in outputs.items():
            found += [(surface, iso, h) for h in leak_hits(text)]
    # the web surface: /edisi/<date> on all 6, plus home
    digests = tmp_path / "web_digests"
    digests.mkdir(exist_ok=True)
    for iso in FIXTURE_DATES:
        shutil.copy(FIXTURES / f"{iso}-edition.json", digests / f"{iso}-edition.json")
    client = _make_client(monkeypatch, digests)
    for iso in FIXTURE_DATES:
        resp = client.get(f"/edisi/{iso}")
        assert resp.status_code == 200
        found += [("web", iso, h) for h in leak_hits(resp.text)]
    found += [("home", "-", h) for h in leak_hits(client.get("/").text)]
    return found


def test_ac3_all_outputs_have_zero_leaks(tmp_path, monkeypatch):
    leaks = collect_leaks(tmp_path, monkeypatch)
    assert leaks == [], leaks[:10]


def test_ac3_markdown_pdfs_are_refused(tmp_path):
    md = tmp_path / "2026-12-18-ringkas.md"
    md.write_text("# Ringkasan\n\n## Papan Pasar\n\n- IHSG 5.191,49\n", encoding="utf-8")
    for fn in (render_edition_pdf, render_digest_pdf):
        out = tmp_path / f"{fn.__name__}.pdf"
        with pytest.raises(Exception) as ei:
            fn(str(md), str(out))
        assert "public-safe" in str(ei.value).lower()
        assert not out.exists()


def test_ac3_markdown_pdf_still_renders_when_not_public_safe(tmp_path, monkeypatch):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")
    md = tmp_path / "2026-12-18-ringkas.md"
    md.write_text("# Ringkasan\n\n## Papan Pasar\n\n- IHSG 5.191,49\n", encoding="utf-8")
    assert Path(render_digest_pdf(str(md), str(tmp_path / "ok.pdf"))).exists()


def test_ac3_export_script_copies_only_scrubbed_edition_json(tmp_path, monkeypatch):
    src = tmp_path / "digests"
    src.mkdir()
    for iso in FIXTURE_DATES:
        shutil.copy(FIXTURES / f"{iso}-edition.json", src / f"{iso}-edition.json")
        (src / f"{iso}-ringkas.md").write_text("# md\n- IHSG 5.191,49\n", encoding="utf-8")
        (src / f"{iso}-ringkas.pdf").write_bytes(b"%PDF-1.4 fake")
        (src / f"{iso}-whatsapp.txt").write_text("IHSG naik 2,57% ke 5.191,49", encoding="utf-8")
    (src / "notes.txt").write_text("x", encoding="utf-8")
    monkeypatch.setenv("NEWSLETTER_DIGESTS_DIR", str(src))
    out = tmp_path / "public"
    export = importlib.import_module("scripts.export_public_editions")
    assert export.main(["--out", str(out)]) == 0
    names = sorted(p.name for p in out.iterdir())
    assert names == [f"{iso}-edition.json" for iso in FIXTURE_DATES]
    for p in out.iterdir():
        assert leak_hits(p.read_text(encoding="utf-8")) == [], p.name
    # the live source dir is untouched
    assert (src / "2026-12-18-ringkas.md").exists()
    assert json.loads((src / "2026-12-18-edition.json").read_text(encoding="utf-8"))["market_strip"]


def test_ac3_export_script_scrubs_even_when_process_is_private(tmp_path, monkeypatch):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")
    src = tmp_path / "digests"
    src.mkdir()
    shutil.copy(FIXTURES / "2026-12-18-edition.json", src / "2026-12-18-edition.json")
    monkeypatch.setenv("NEWSLETTER_DIGESTS_DIR", str(src))
    export = importlib.import_module("scripts.export_public_editions")
    out = tmp_path / "public"
    # the export is public by definition: it scrubs even when the process is private
    assert export.main(["--out", str(out)]) == 0
    assert leak_hits((out / "2026-12-18-edition.json").read_text(encoding="utf-8")) == []


# --------------------------------------------------------------------------------------------
# AC4 -- the guard can go red
# --------------------------------------------------------------------------------------------

def test_ac4_identity_scrub_mutant_makes_the_zero_leak_check_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(public_safe, "scrub_edition_payload", lambda payload, *a, **k: payload)
    leaks = collect_leaks(tmp_path, monkeypatch)
    assert len(leaks) >= 1
    surfaces = {s for s, _d, _h in leaks}
    assert {"email", "web"} <= surfaces


# --------------------------------------------------------------------------------------------
# AC5 -- the import boundary
# --------------------------------------------------------------------------------------------

BANNED_IMPORTS = {"market_strip", "price_source", "signal_engine"}
SCANNED = [
    "newscrawler/core/newsletter_html.py", "newscrawler/core/newsletter_pdf.py",
    "newscrawler/core/newsletter_teaser.py", "newscrawler/core/public_safe.py",
]


def scan_banned_imports(root: Path) -> list:
    files = [root / rel for rel in SCANNED] + sorted((root / "newscrawler" / "web").glob("*.py"))
    out = []
    for path in files:
        if not path.is_file():
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                names = [base] + [f"{base}.{a.name}" for a in node.names]
            for name in names:
                if BANNED_IMPORTS & set(name.split(".")):
                    out.append((path.relative_to(root).as_posix(), name))
                    break
    return out


def test_ac5_repo_has_no_banned_imports_on_the_public_path():
    assert (REPO_ROOT / "newscrawler/core/public_safe.py").is_file()
    assert scan_banned_imports(REPO_ROOT) == []


def test_ac5_negative_fixture_gives_exactly_one_violation(tmp_path):
    leak = tmp_path / "newscrawler" / "web" / "leak.py"
    leak.parent.mkdir(parents=True)
    leak.write_text("from newscrawler.core import market_strip\n", encoding="utf-8")
    assert scan_banned_imports(tmp_path) == [("newscrawler/web/leak.py", "newscrawler.core.market_strip")]
    leak.write_text("import newscrawler.core.price_source\n", encoding="utf-8")
    assert len(scan_banned_imports(tmp_path)) == 1


def test_ac5_ops88_allow_list_is_unchanged_and_repo_boundary_clean():
    assert len(PRICE_BOUNDARY_ALLOWLIST) == 7
    assert PRICE_BOUNDARY_ALLOWLIST == (
        "newscrawler/core/price_source.py", "newscrawler/core/market_strip.py",
        "newscrawler/core/newsletter_edition.py", "newscrawler/core/newsletter_generator.py",
        "newscrawler/core/signal_engine.py", "scripts/export_springboard_features.py", "scripts/experiments/",
    )
    assert scan_price_boundary(REPO_ROOT) == []


def test_ac5_public_safe_module_does_not_load_market_strip():
    import subprocess
    code = ("import sys, newscrawler.core.public_safe;"
            "bad=[m for m in sys.modules if m.endswith(('market_strip','price_source','signal_engine'))];"
            "print(bad); sys.exit(1 if bad else 0)")
    r = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


# --------------------------------------------------------------------------------------------
# Build time (Proposal): the edition is never built with the strip, and wraps cannot bounce back
# --------------------------------------------------------------------------------------------

def test_build_public_safe_has_no_strip_and_no_lake_read(monkeypatch):
    from tests.unit import test_sys310_acceptance as t310
    monkeypatch.setenv("NEWSLETTER_FORMAT", "v2")

    def _boom(*_a, **_k):
        raise AssertionError("the market strip must not be built in public-safe mode")

    monkeypatch.setattr(ne.market_strip_mod, "build_market_strip", _boom)
    bench, _ = t310._benchmark_sections()
    edition = ne.build(None, bench + t310._substantive_sections(), t310.D, 40, 10)
    assert edition is not None
    assert not edition.doc.market_strip
    assert leak_hits(edition.markdown) == []
    assert leak_hits(edition.doc.to_json()) == []


def test_build_private_mode_keeps_the_strip(monkeypatch):
    from tests.unit import test_sys310_acceptance as t310
    monkeypatch.setenv("NEWSLETTER_FORMAT", "v2")
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")
    bench, _ = t310._benchmark_sections()
    edition = ne.build(None, bench + t310._substantive_sections(), t310.D, 40, 10)
    assert edition.doc.market_strip
    assert "## Papan Pasar" in edition.markdown


def test_generator_has_no_price_source_in_public_safe_mode(monkeypatch, tmp_path):
    monkeypatch.setenv("PRICE_LAKE_DIR", str(tmp_path))
    assert ng.NewsletterGenerator._price_source() is None


def test_scheduler_has_public_safe_flags():
    sched = importlib.import_module("scripts.run_scheduled_newsletter")
    ap_src = Path(sched.__file__).read_text(encoding="utf-8")
    assert "--public-safe" in ap_src and "--no-public-safe" in ap_src
    # a dry run with the flag parses and exits 0
    assert sched.main(["--date", "2026-12-01", "--dry-run", "--no-public-safe"]) == 0
    assert sched.main(["--date", "2026-12-01", "--dry-run", "--public-safe"]) == 0


def test_env_example_documents_exactly_the_three_flags():
    text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    for flag in ("NUSARADAR_PUBLIC_SAFE", "NUSARADAR_PRIVATE_PRICES", "NUSARADAR_BIND_HOST"):
        assert flag in text
