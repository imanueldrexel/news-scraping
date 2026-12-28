"""SYS-369 (#768): the English Desk.

AC1  English answers for `lang=en`; the Indonesian prompt is byte-identical to before.
AC2  A scale-aware number check for English text.
AC3  A $0 English-to-Indonesian glossary and stop list for retrieval.
AC4  One English edition a day, `YYYY-MM-DD-en.json`, written from the finished Indonesian one.
AC5  `/edisi/{date}` in English reads it; public-safe mode drops English benchmark figures.
No real model, database, Qdrant or network is touched.
Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
import copy as _copy
import hashlib
import html as htmllib
import importlib.util
import json
import logging
import os
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import public_safe, source_check, web_copy, web_copy_en
from newscrawler.core.summarizer import Reply, SummarizerError
from newscrawler.web import answer as answer_text
from newscrawler.web import keywords
from newscrawler.web.newsletter_pages import NewsletterStore
from newscrawler.web.query_processor import QueryProcessor
from newscrawler.web.session_manager import SessionManager
from newscrawler.web.site_stats import SiteStats
from newscrawler.web.turn_store import TurnStore

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "run_scheduled_newsletter.py"
DAY = date(2026, 12, 27)
ISO = DAY.isoformat()


@pytest.fixture(autouse=True)
def _public_safe(monkeypatch):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "1")
    monkeypatch.delenv("NUSARADAR_PRIVATE_PRICES", raising=False)


# ── AC1 ─────────────────────────────────────────────────────────────────────

HITS = [
    {"n": 1, "source": "KONTAN", "posted_date": date(2026, 12, 27), "title": "Subsidi BBM",
     "text_content": "Pemerintah menganggarkan Rp10,075 miliar untuk subsidi BBM."},
    {"n": 2, "source": "CNBC", "posted_date": date(2026, 12, 26), "title": "Anggaran",
     "text_content": "DPR menyetujui anggaran subsidi energi tahun depan."},
]
QUESTION = "What is the fuel subsidy plan?"
# sha256 of build_prompt(QUESTION, HITS, [], 2026-12-28), computed on the code before SYS-369.
GOLDEN_ID_PROMPT = "708d8060cf8f929151d8f9d75d62eb216e3e1944df911e10ae5e244dbe867ec0"


class _Model:
    name = "fake-model"
    priced = False

    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def complete(self, prompt):
        self.prompts.append(prompt)
        return Reply(self.reply, 10, 10)


def _answer_page(monkeypatch, lang, reply):
    model = _Model(reply)
    usage = MagicMock()
    usage.get_today_api_usage.return_value = SimpleNamespace(cost_usd=0.0)
    processor = QueryProcessor(MagicMock(), MagicMock(), summarizer=model, usage=usage)
    turns = TurnStore()
    monkeypatch.setattr(app_mod, "_get_processor", lambda: processor)
    monkeypatch.setattr(app_mod, "_turns", turns)
    monkeypatch.setattr(app_mod, "_sessions", SessionManager())
    turn = turns.put(QUESTION, "s1", [dict(h) for h in HITS])
    client = TestClient(app_mod.app, cookies={"ns2_lang": lang})
    r = client.post(f"/api/answer/{turn.turn_id}", headers={"HX-Request": "true"})
    assert r.status_code == 200
    return r.text, model, turn.turn_id


def test_ac1_english_prompt_asks_for_a_short_cited_english_answer(monkeypatch):
    _, model, _ = _answer_page(monkeypatch, "en", "The plan is Rp10.075 billion [1][2].")
    prompt = model.prompts[0]
    assert "in English" in prompt and "150 words" in prompt and "[1][3]" in prompt
    assert answer_text.NOT_ENOUGH_EN in prompt and web_copy.NOT_ENOUGH not in prompt
    assert answer_text.NOT_ENOUGH_EN.isascii() and "not enough" in answer_text.NOT_ENOUGH_EN
    assert "Kamu redaktur" not in prompt and QUESTION in prompt


def test_ac1_english_answer_cites_the_cards_and_is_not_marked_indonesian(monkeypatch):
    page, _, tid = _answer_page(monkeypatch, "en", "The plan is Rp10.075 billion [1][2].")
    assert f'href="#src-{tid}-1"' in page and f'href="#src-{tid}-2"' in page
    assert 'lang="id"' not in page
    assert "Answers are in Indonesian" not in htmllib.unescape(page)
    assert htmllib.unescape(page).count("English") >= 1          # the disclosure says what it is
    assert web_copy_en.UNVERIFIED not in htmllib.unescape(page)  # AC2: Rp10,075 miliar = Rp10.075 billion


def test_ac1_indonesian_prompt_is_byte_identical(monkeypatch):
    page, model, tid = _answer_page(monkeypatch, "id", "Rencananya Rp10,075 miliar [1].")
    today = date.today()
    assert model.prompts[0] == answer_text.build_prompt(QUESTION, HITS, [], today)
    pinned = answer_text.build_prompt(QUESTION, HITS, [], date(2026, 12, 28))
    assert hashlib.sha256(pinned.encode()).hexdigest() == GOLDEN_ID_PROMPT
    assert web_copy.DISCLOSURE in htmllib.unescape(page)


def test_ac1_the_json_api_stays_indonesian():
    model = _Model("Jawaban [1].")
    usage = MagicMock()
    usage.get_today_api_usage.return_value = SimpleNamespace(cost_usd=0.0)
    processor = QueryProcessor(MagicMock(), MagicMock(), summarizer=model, usage=usage)
    processor.retrieve = lambda *a, **k: [dict(h) for h in HITS]
    from newscrawler.web import i18n
    with i18n.pinned("en"):
        processor.query(QUESTION, [])
    assert model.prompts[0].startswith("Kamu redaktur")


# ── AC2 ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,source", [
    ("Rp10.075 billion", "Rp10,075 miliar"),
    ("Rp10 trillion", "Rp10 triliun"),
    ("Rp1.5 million", "Rp1,5 juta"),
    ("IDR 2.5 trillion", "Rp2,5 T"),
    ("5,000 workers", "5 ribu pekerja"),
    ("Rp5 trillion to Rp7 trillion", "Rp5-7 triliun"),
    ("Rp1,500 trillion", "Rp1.500 triliun"),
    ("6.25 percent", "6,25 persen"),
    ("Rp2,574,000 per gram", "Rp2.574.000 per gram"),
    ("on 27 December", "Minggu (27/12)"),
    ("on December 27, 2026", "27 Desember 2026"),
])
def test_ac2_a_figure_the_source_states_passes(text, source):
    assert source_check.unsupported_english_number(text, source) is None


@pytest.mark.parametrize("text,source", [
    ("Rp10 trillion", "Rp10 miliar"),
    ("Rp10 billion", "Rp10 triliun"),
    ("Rp10.075 trillion", "Rp10,075 miliar"),
    ("Rp10,075 billion", "Rp10,075 miliar"),       # English reads it as ten thousand billion
    ("Rp12 billion", "Rp10 miliar"),
    ("7.5 percent", "6,25 persen"),
    ("on 3 December", "Minggu (27/12) naik 3 persen"),
    ("10 workers", "Rp10 miliar"),
])
def test_ac2_a_figure_the_source_does_not_state_is_flagged(text, source):
    assert source_check.unsupported_english_number(text, source)


def test_ac2_an_english_answer_with_the_wrong_scale_is_marked_unverified(monkeypatch):
    page, _, _ = _answer_page(monkeypatch, "en", "The plan is Rp10.075 trillion [1].")
    assert web_copy_en.UNVERIFIED in htmllib.unescape(page)


# ── AC3 ─────────────────────────────────────────────────────────────────────

EN_QUESTION = "What is the government's plan for fuel subsidies?"
ENGLISH_FUNCTION_WORDS = {"what", "is", "the", "s", "for", "a", "an", "of", "to", "in", "on", "and", "how"}


def _retriever():
    reader = MagicMock()
    reader.pushes_filters = False
    reader.search_l2.return_value = []
    model, rewriter = MagicMock(), MagicMock()
    qp = QueryProcessor(reader, MagicMock(), summarizer=model, usage=MagicMock(), rewriter=rewriter)
    qp.keyword_df.get = lambda words: {w: 0.001 for w in words}
    qp._fts_search = MagicMock(return_value=[])
    qp._attach_metadata = lambda hits: hits
    qp._attach_entities = lambda hits: None
    return qp, reader, model, rewriter


def test_ac3_english_question_searches_the_indonesian_words():
    qp, reader, model, rewriter = _retriever()
    qp.retrieve(EN_QUESTION, today=DAY)
    words = [w.lower() for w in qp._fts_search.call_args.args[0].words]
    assert "subsidi" in words and "bbm" in words
    assert not ENGLISH_FUNCTION_WORDS & set(words), words
    dense = [c.args[0] for c in reader.search_l2.call_args_list]
    assert any("subsidi" in q and "BBM" in q for q in dense), dense
    assert not model.method_calls and not rewriter.method_calls


@pytest.mark.parametrize("question", [
    "Apa rencana pemerintah untuk subsidi BBM?",
    "Bagaimana soal tax amnesty?",
    "Apa itu Bank of China?",
    "Subsidi BBM 2027",
])
def test_ac3_indonesian_question_is_searched_as_before(question):
    qp, reader, _, _ = _retriever()
    qp.retrieve(question, today=DAY)
    built = qp._fts_search.call_args.args[0]
    before = keywords.KeywordQuery.build(keywords.terms(question), {t.word: 0.001 for t in keywords.terms(question)})
    assert built == before
    assert [c.args[0] for c in reader.search_l2.call_args_list] == [question]


def test_ac3_a_name_in_an_english_question_stays_a_name():
    qp, _, _, _ = _retriever()
    qp.retrieve("What did Prabowo say about the fuel subsidy?", today=DAY)
    built = qp._fts_search.call_args.args[0]
    assert "prabowo" in built.names and "subsidi" in built.words
    assert not {"what", "did", "say", "about", "the"} & set(built.words)


# ── AC4 ─────────────────────────────────────────────────────────────────────

def _lead(i, judul, inti):
    return {"id": i, "topic": "macro_policy", "section_name": "Makro", "judul": judul, "inti": inti,
            "poin": ["Anggaran Rp10 miliar disiapkan."], "mengapa_penting": "Biaya hidup.", "prose": "",
            "portals": 3, "sources": [{"outlet": "Kontan", "url": f"https://kontan.example/{i}",
                                       "headline": "Judul Asli", "sitemap_id": i}],
            "timeline": [{"date": ISO, "label": "Rapat digelar", "sitemap_id": i, "source": "Kontan"}],
            "terkait_tickers": [], "is_arc": False, "what": "", "why_it_matters": "", "watch_next": ""}


def _edition():
    return {
        "date": ISO, "title": "Rangkuman Berita", "dateline": "Minggu, 27 Desember 2026",
        "sixty_seconds": ["Pemerintah menambah subsidi Rp10 miliar."],
        "lead_stories": [_lead(7, "Subsidi BBM ditambah", "Pemerintah menambah subsidi Rp10 miliar."),
                         _lead(3, "DPR setujui anggaran", "DPR menyetujui anggaran.")],
        "quick_hits": [{"id": 9, "topic": "legal_crime", "section_short": "Hukum", "text": "Sidang digelar.",
                        "guaranteed": False, "source_url": "https://cnbc.example/9", "source_name": "CNBC"}],
        "article_count": 100, "outlet_count": 20, "digest_stories": 50, "unsummarized": 0,
        "editor_fallback": False, "arcs_enabled": False, "degraded_notice": "", "footer": "Penutup.",
        "format": "v2", "schema_version": "2.0", "hook": "", "stat_of_day": "",
    }


class _Translator:
    """Reads the JSON object on the prompt's last line, {"t": [...]}, and answers in the same shape."""
    name = "fake-model"

    def __init__(self, mode="ok"):
        self.mode = mode
        self.calls = 0

    def summarize(self, prompt):
        self.calls += 1
        if self.mode == "down":
            raise SummarizerError("provider down")
        texts = json.loads(prompt.strip().splitlines()[-1])["t"]
        out = ["EN: " + t for t in texts]
        if self.mode == "bad_number":
            out[0] = "EN: Rp999 trillion"
        if self.mode == "bad_json":
            return "sorry"
        return json.dumps({"t": out})


class _Path(str):
    note = None
    edition = None


def _run_newsletter(tmp_path, monkeypatch, model):
    spec = importlib.util.spec_from_file_location("run_scheduled_newsletter", SCRIPT)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    digest = tmp_path / f"{ISO}.md"

    class Service:
        def generate_newsletter(self, target_date):
            digest.write_text("# digest", encoding="utf-8")
            (tmp_path / f"{ISO}-ringkas.md").write_text("# ringkas", encoding="utf-8")
            (tmp_path / f"{ISO}-edition.json").write_text(
                json.dumps(_edition(), ensure_ascii=False, indent=2), encoding="utf-8")
            path = _Path(str(digest))
            path.edition = str(tmp_path / f"{ISO}-ringkas.md")
            return path

    deliveries, notes = [], []
    row = SimpleNamespace(article_count=100, cluster_count=5, categories={}, file_path=str(digest))
    monkeypatch.setattr("newscrawler.application.newsletter_app.build_newsletter_service", lambda: Service())
    monkeypatch.setattr("newscrawler.infrastructure.network.clients.sqlalchemy_client.SQLAlchemyClient", MagicMock())
    monkeypatch.setattr("newscrawler.core.summarizer.build_summarizer", lambda *a, **k: model)
    monkeypatch.setattr(script, "digest_row", lambda session, d: row)
    monkeypatch.setattr(script, "_notify", notes.append)
    monkeypatch.setattr(script, "_deliver", lambda *a: deliveries.append(tuple(str(x) for x in a[:3])))
    code = script._run(DAY, None)
    files = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    return code, files, deliveries, notes


def _keys(payload):
    return ([(s["id"], [(x["outlet"], x["url"]) for x in s["sources"]]) for s in payload["lead_stories"]],
            [(q["id"], q["source_url"]) for q in payload["quick_hits"]])


def test_ac4_english_file_holds_the_same_stories_in_english(tmp_path, monkeypatch):
    model = _Translator()
    code, files, deliveries, _ = _run_newsletter(tmp_path, monkeypatch, model)
    assert code == 0 and len(deliveries) == 1
    en = json.loads(files[f"{ISO}-en.json"])
    idn = json.loads(files[f"{ISO}-edition.json"])
    assert _keys(en) == _keys(idn)
    for a, b in zip(en["lead_stories"], idn["lead_stories"]):
        for key in ("judul", "inti", "mengapa_penting"):
            assert a[key] == "EN: " + b[key]
        assert a["poin"] == ["EN: " + p for p in b["poin"]]
        assert a["timeline"][0]["label"] == "EN: " + b["timeline"][0]["label"]
        assert [s["headline"] for s in a["sources"]] == [s["headline"] for s in b["sources"]]
    assert en["sixty_seconds"] == ["EN: " + s for s in idn["sixty_seconds"]]
    assert en["quick_hits"][0]["text"] == "EN: Sidang digelar."


@pytest.mark.parametrize("mode", ["down", "bad_number", "bad_json", "no_model"])
def test_ac4_a_failed_translation_leaves_no_file_and_changes_nothing_else(tmp_path, monkeypatch, caplog, mode):
    good_dir, bad_dir = tmp_path / "good", tmp_path / "bad"
    good_dir.mkdir(), bad_dir.mkdir()
    ok_code, ok_files, ok_deliveries, ok_notes = _run_newsletter(good_dir, monkeypatch, _Translator())
    (bad_dir / f"{ISO}-en.json").write_text("{\"stale\": true}", encoding="utf-8")
    model = None if mode == "no_model" else _Translator(mode)
    caplog.clear()
    with caplog.at_level(logging.INFO):
        code, files, deliveries, notes = _run_newsletter(bad_dir, monkeypatch, model)
    assert f"{ISO}-en.json" not in files and not [n for n in files if n.endswith(".tmp")]
    assert len([r for r in caplog.records if r.levelno >= logging.WARNING]) == 1
    assert code == ok_code == 0
    ok_files.pop(f"{ISO}-en.json")
    assert files == ok_files
    assert [d[0] for d in deliveries] == [d[0] for d in ok_deliveries]
    assert len(notes) == len(ok_notes)


# ── AC5 ─────────────────────────────────────────────────────────────────────

def _english():
    out = _copy.deepcopy(_edition())
    out["title"] = "News Summary"
    out["sixty_seconds"] = ["The government adds Rp10 billion in subsidies.", "The JCI fell 0.04 percent."]
    out["lead_stories"][0].update(judul="Fuel subsidy raised", inti="The government adds Rp10 billion.",
                                  poin=["The rupiah weakened 0.2 percent to 18,413 per US dollar."],
                                  mengapa_penting="Gold rose 1.5 percent.")
    out["lead_stories"][1].update(judul="Oil climbs to US$72.5 a barrel", inti="Oil rose 2 percent.")
    out["quick_hits"][0]["text"] = "A hearing was held."
    out["footer"] = "The end."
    return out


def _client(monkeypatch, digests):
    store = NewsletterStore(db_client=None, digests_dir=digests)
    stats = SiteStats(articles=1000, portals=29, updated_wib=None, portal_options=(), rising_entities=(),
                      active_portals=27, total_portals=29)
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: SimpleNamespace(get=lambda: stats))
    monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: store)
    return TestClient(app_mod.app)


def _write(directory, name, payload):
    (directory / name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _title_tags(page):
    return re.findall(r'<h3 class="edisi-story-title"([^>]*)>([^<]*)</h3>', page)


def test_ac5_english_page_shows_the_english_edition_without_benchmark_figures(tmp_path, monkeypatch):
    _write(tmp_path, f"{ISO}-edition.json", _edition())
    _write(tmp_path, f"{ISO}-en.json", _english())
    page = htmllib.unescape(_client(monkeypatch, tmp_path).get(f"/edisi/{ISO}?lang=en").text)
    titles = _title_tags(page)
    assert titles[0][1] == "Fuel subsidy raised" and 'lang="id"' not in titles[0][0]
    assert "News Summary" in page and "The government adds Rp10 billion in subsidies." in page
    assert "A hearing was held." in page
    for leak in ("JCI fell", "0.04", "18,413", "Gold rose", "US$72.5", "Oil rose", "Oil climbs"):
        assert leak not in page, leak
    for cls in ("edisi-story-title", "edisi-story-inti", "edisi-quick-text"):
        assert not re.search(rf'class="{cls}"[^>]*lang="id"', page), cls
    assert "https://kontan.example/7" in page and "https://kontan.example/3" in page
    assert page.index("story-7") < page.index("story-3")


def test_ac5_private_mode_keeps_the_english_figures(tmp_path, monkeypatch):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")
    _write(tmp_path, f"{ISO}-edition.json", _edition())
    _write(tmp_path, f"{ISO}-en.json", _english())
    page = _client(monkeypatch, tmp_path).get(f"/edisi/{ISO}?lang=en").text
    assert "The JCI fell 0.04 percent." in page


@pytest.mark.parametrize("sentence", [
    "The JCI fell 0.04 percent.", "The rupiah closed at Rp18,413.", "Gold rose 1.5%.",
    "Oil traded at US$72.5 a barrel.", "The Jakarta Composite Index gained 120 points.",
])
def test_ac5_the_detector_knows_english_benchmark_terms(sentence):
    assert public_safe.is_benchmark_wrap(sentence)


@pytest.mark.parametrize("sentence", [
    "Palm oil output rose 5 percent.", "The boil water advisory covers 3 percent of homes.",
    "Goldman expects 5 percent growth.", "The oil and gas bill passed in 2026.",
])
def test_ac5_the_detector_leaves_other_sentences(sentence):
    assert not public_safe.is_benchmark_wrap(sentence)


def test_ac5_without_an_english_file_the_indonesian_edition_is_marked(tmp_path, monkeypatch):
    _write(tmp_path, f"{ISO}-edition.json", _edition())
    page = _client(monkeypatch, tmp_path).get(f"/edisi/{ISO}?lang=en").text
    titles = _title_tags(page)
    assert titles[0][1] == "Subsidi BBM ditambah" and 'lang="id"' in titles[0][0]


def test_ac5_an_english_file_of_other_stories_is_ignored(tmp_path, monkeypatch):
    _write(tmp_path, f"{ISO}-edition.json", _edition())
    stale = _english()
    stale["lead_stories"][0]["sources"][0]["url"] = "https://kontan.example/other"
    _write(tmp_path, f"{ISO}-en.json", stale)
    page = _client(monkeypatch, tmp_path).get(f"/edisi/{ISO}?lang=en").text
    assert "Fuel subsidy raised" not in page and "Subsidi BBM ditambah" in page


def test_ac5_indonesian_pages_and_the_archive_are_unchanged(tmp_path, monkeypatch):
    _write(tmp_path, f"{ISO}-edition.json", _edition())
    client = _client(monkeypatch, tmp_path)
    paths = [f"/edisi/{ISO}?lang=id", "/edisi?lang=id", "/edisi?lang=en"]
    before = [client.get(p).text for p in paths]
    _write(tmp_path, f"{ISO}-en.json", _english())
    assert [client.get(p).text for p in paths] == before
