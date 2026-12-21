"""SYS-267 (#559): the rising list replaces the 7-day raw-count "ramai dibahas" list (ADR-039).

Offline: fake stores, no DB, no FAISS. AC2 is in tests/integration/test_sys267_acceptance.py; AC3 and AC4 are live
scripts (probe_rising_entities.py --shipped, time_entity_pages.py --lists).
"""
import math
import pathlib
import re
from datetime import date, datetime
from typing import NamedTuple, Optional
from types import SimpleNamespace

import pytest

# No newscrawler import at module level: constants.py reads the DB name at import, and the Verify command collects
# the integration file (which forces newsaggregator_test) after this one.
TODAY = date(2026, 12, 2)
ROOT = pathlib.Path(__file__).resolve().parents[2]


class Cand(NamedTuple):
    """The shape of a row `EntityStore.rising_entities` returns (duck-typed here so the red run reaches the asserts)."""
    entity_id: int
    name: str
    entity_type: str
    ticker: Optional[str]
    r7: int
    base: int


def _ep():
    from newscrawler.web import entity_pages
    return entity_pages


def _rising(store, today):
    assert hasattr(_ep(), "rising"), "entity_pages.rising must exist (SYS-267)"
    return _ep().rising(store, today)


class RisingFakeStore:
    """What `rising` reads: scored candidates (best first) and each one's last-7-day article ids."""

    def __init__(self, rows, articles=None):
        self.rows = list(rows)
        self.articles = dict(articles or {})

    def rising_entities(self, as_of):
        return list(self.rows)

    def recent_article_ids(self, entity_ids, as_of):
        return {i: set(self.articles.get(i, ())) for i in entity_ids}

    def top_entities(self, limit):
        raise AssertionError("rising must not fall back to the all-time count")


def _row(eid, name, r7=40, base=10, etype="ORGANIZATION", ticker=None):
    return Cand(eid, name, etype, ticker, r7, base)


def _ids(rows):
    return [r.entity_id for r in rows]


@pytest.fixture
def credited(monkeypatch):
    from newscrawler.core import comentions
    monkeypatch.setattr(comentions, "load_credited_source_ids", lambda: frozenset({900}))


# ── AC1 ──────────────────────────────────────────────────────────────────────

def test_ac1_rising_score_formula():
    assert hasattr(_ep(), "rising_score"), "entity_pages.rising_score must exist (SYS-267)"
    for r7, base in ((20, 0), (25, 0), (200, 200), (40, 10), (31, 400)):
        want = math.log(((r7 + 1) / 7) / ((base + 1) / 28)) * math.log(1 + r7)
        assert _ep().rising_score(r7, base) == pytest.approx(want)


def test_ac1_drops_ineligible_rows(credited):
    rows = [_row(900, "Antara", 300, 0),
            _row(901, "Jakarta", 290, 0, etype="LOCATION"),
            _row(902, "MF", 280, 0, etype="PERSON"),
            _row(903, "Bank Indonesia", 60, 5),
            _row(904, "Sri Mulyani", 50, 5, etype="PERSON")]
    got = _rising(RisingFakeStore(rows), TODAY)
    assert _ids(got) == [903, 904]
    from newscrawler.web.entity_pages import EntityRow
    assert got[0] == EntityRow(903, "Bank Indonesia", "ORGANIZATION", 60, None)


def test_ac1_orders_by_score_and_keeps_at_most_ten(credited):
    # entity 1 has the lowest r7 but no history, entity 12 the highest r7 but a long one
    rows = [_row(i, f"Lembaga Nomor{chr(97 + i)}", r7=20 + i, base=0 if i == 1 else 50 * i) for i in range(1, 14)]
    rows.append(_row(14, "Kementerian Tanpa Kembaran", 400, 0))
    got = _rising(RisingFakeStore(rows), TODAY)
    assert len(got) == 10
    scores = [_ep().rising_score(r.mention_count, next(x.base for x in rows if x.entity_id == r.entity_id))
              for r in got]
    assert scores == sorted(scores, reverse=True)
    assert got[0].entity_id == 14


def test_ac1_merges_names_that_contain_one_another(credited):
    rows = [_row(1, "Prabowo Subianto", 90, 5, "PERSON"), _row(2, "Prabowo", 80, 5, "PERSON"),
            _row(3, "Bank Indonesia", 60, 5)]
    got = _rising(RisingFakeStore(rows), TODAY)
    assert _ids(got) == [1, 3]      # the best scored of the pair stays, whichever name it is


def test_ac1_merges_names_sharing_most_of_the_smaller_ones_articles(credited):
    smaller, larger = set(range(100, 110)), set(range(100, 120))
    rows = [_row(1, "Jaksa Agung Burhanuddin", 70, 5, "PERSON"), _row(2, "Kejaksaan Tinggi", 60, 5),
            _row(3, "Menteri Keuangan", 50, 5, "PERSON"), _row(4, "Direktorat Pajak", 45, 5)]
    arts = {1: larger, 2: smaller,                              # 10 of 10 shared: one story
            3: set(range(200, 210)), 4: set(range(205, 215))}   # 5 of 10 shared: two stories
    got = _rising(RisingFakeStore(rows, arts), TODAY)
    assert _ids(got) == [1, 3, 4]


def test_ac1_share_threshold_is_seventy_percent(credited):
    rows = [_row(1, "Satgas Alfa", 70, 5), _row(2, "Panitia Beta", 60, 5)]
    base_set = set(range(10))
    below = _rising(RisingFakeStore(rows, {1: base_set, 2: set(range(3, 13))}), TODAY)    # 7 of 10
    assert _ids(below) == [1]
    over = _rising(RisingFakeStore(rows, {1: base_set, 2: set(range(4, 14))}), TODAY)     # 6 of 10
    assert _ids(over) == [1, 2]


def test_ac1_nothing_clears_the_floor_returns_empty_without_all_time_fallback(credited):
    assert _rising(RisingFakeStore([]), TODAY) == []
    assert _rising(RisingFakeStore([_row(1, "Bank Indonesia", r7=19, base=0)]), TODAY) == []


# ── AC5 ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def env(monkeypatch, credited):
    import os

    from fastapi.testclient import TestClient

    # importing the app runs load_dotenv(override), which would point a later integration file of the same
    # session at the live DB; monkeypatch puts the values back at teardown
    for key in [k for k in os.environ if k.startswith("POSTGRES_")]:
        monkeypatch.setenv(key, os.environ[key])
    import newscrawler.web.app as app_mod
    from newscrawler.web.session_manager import SessionManager
    from newscrawler.web.turn_store import TurnStore
    rows = [_row(10, "Kejaksaan Agung", 80, 4), _row(11, "Sri Mulyani Indrawati", 60, 4, "PERSON")]
    store = RisingFakeStore(rows)
    from newscrawler.web.entity_pages import EntityRow
    shown = (EntityRow(10, "Kejaksaan Agung", "ORGANIZATION", 80, None),
             EntityRow(11, "Sri Mulyani Indrawati", "PERSON", 60, None))
    stats = SimpleNamespace(articles=95736, portals=29, updated_wib=datetime(2026, 12, 2, 7, 0),
                            portal_options=(("KONTAN", "Kontan"),), rising_entities=shown)
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: SimpleNamespace(get=lambda: stats))
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: store, raising=False)
    monkeypatch.setattr(app_mod, "_turns", TurnStore())
    monkeypatch.setattr(app_mod, "_sessions", SessionManager())
    return TestClient(app_mod.app, cookies={"ns2_lang": "id"})


def test_ac5_home_deck_and_entitas_list_render_rising_rows_under_one_heading(env):
    from newscrawler.core import web_copy as copy
    from tests.unit import test_rag_page
    assert hasattr(copy, "RISING_HEADING"), "web_copy.RISING_HEADING must exist (SYS-267)"
    assert copy.RISING_HEADING == "Naik daun pekan ini"
    for path in ("/", "/entitas"):
        html = env.get(path).text
        assert copy.RISING_HEADING in html, path
        assert 'href="/entitas/10"' in html and "Kejaksaan Agung" in html, path
        assert 'href="/entitas/11"' in html, path
        assert test_rag_page._reader_leaks(html) == [], path
    fragment = env.get("/entitas", headers={"HX-Request": "true"}).text
    assert copy.RISING_HEADING in fragment and "<html" not in fragment


def test_ac5_old_ramai_dibahas_strings_are_gone():
    from newscrawler.core import web_copy as copy
    sources = [ROOT / "newscrawler" / "core" / "web_copy.py", *sorted((ROOT / "newscrawler" / "web").rglob("*.html"))]
    for path in sources:
        assert not re.search(r"ramai\s+dibahas", path.read_text(encoding="utf-8"), re.I), path
    assert not hasattr(copy, "TRENDING_HEADING") and not hasattr(copy, "ENTITY_POPULAR_HEADING")


def test_ac5_no_template_uses_safe():
    for path in sorted((ROOT / "newscrawler" / "web" / "templates").rglob("*.html")):
        source = re.sub(r"\{#.*?#\}", "", path.read_text(encoding="utf-8"), flags=re.S)   # a comment may name the rule
        assert not re.search(r"\|\s*safe\b", source), path
