"""SYS-133 (#310, ADR-034): /entitas search and the cross-portal page of a person or organisation.

The routes read a store (newscrawler.web.entity_pages.EntityStore); here a fake store answers from a small
in-memory world of entities, aliases, articles and mentions. No DB, no FAISS: the processor raises if asked.
"""
import re
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple, Optional

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import web_copy as copy

try:
    from newscrawler.web import entity_pages
except ImportError:
    entity_pages = None

TODAY = date.today()
NATO = ["Alfa", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel", "India", "Juliet", "Kilo", "Lima"]


class ArticleRow(NamedTuple):
    sitemap_id: int
    headline: str
    link: str
    source: str
    posted_at: date
    l1_text: str


class EntityRow(NamedTuple):
    entity_id: int
    name: str
    entity_type: str
    mention_count: int
    ticker: Optional[str]


class PairRow(NamedTuple):
    entity_id: int
    name: str
    entity_type: str
    n_articles: int


class HolderRow(NamedTuple):
    name: str
    stake_pct: float
    as_of: date


class World:
    """Entities, aliases, articles and mentions; the fake store's answers are computed from these."""

    def __init__(self):
        self.entities = {}          # id -> (name, type, mention_count, ticker)
        self.aliases = {}           # id -> [alias]
        self.articles = {}          # sitemap_id -> ArticleRow
        self.mentions = []          # (entity_id, sitemap_id, posted_at)
        self.pairs = []             # (entity_a, entity_b, n_articles, n_outlets, npmi)
        self.listed = {}            # entity_id -> (ticker, sector)
        self.holders = []           # (holder_id, issuer_id, stake_pct, holder_kind, as_of)
        self.editions = []          # (digest_date, stories)

    def entity(self, eid, name, etype="ORGANIZATION", count=10, ticker=None, aliases=()):
        self.entities[eid] = (name, etype, count, ticker)
        self.aliases[eid] = list(aliases)
        return eid

    def article(self, sid, headline, posted_at, l1_text="", source="KOMPAS"):
        self.articles[sid] = ArticleRow(sid, headline, f"https://berita.test/a{sid}", source,
                                                     posted_at, l1_text)
        return sid

    def mention(self, eid, sid):
        self.mentions.append((eid, sid, self.articles[sid].posted_at))


class FakeStore:
    def __init__(self, world: World):
        self.w = world

    def search(self, q):
        q = q.casefold()
        return [EntityRow(eid, name, etype, count, ticker)
                for eid, (name, etype, count, ticker) in self.w.entities.items()
                if q in name.casefold() or any(q in a.casefold() for a in self.w.aliases[eid])]

    def entity(self, eid):
        if eid not in self.w.entities:
            return None
        name, etype, count, ticker = self.w.entities[eid]
        return EntityRow(eid, name, etype, count, ticker)

    def names(self, eid):
        return [self.w.entities[eid][0]] + self.w.aliases[eid]

    def weekly_mentions(self, eid, since):
        weeks = {}
        for e, sid, posted in self.w.mentions:
            if e == eid and posted >= since:
                start = posted - timedelta(days=posted.weekday())
                weeks[start] = weeks.get(start, 0) + 1
        return sorted(weeks.items())

    def recent_articles(self, eid, limit):
        sids = sorted({sid for e, sid, _ in self.w.mentions if e == eid},
                      key=lambda s: (self.w.articles[s].posted_at, s), reverse=True)
        return [self.w.articles[s] for s in sids[:limit]]

    def comention_pairs(self, eid, limit):
        rows = []
        for a, b, n, _o, p in sorted(self.w.pairs, key=lambda r: -r[4]):
            if eid in (a, b):
                other = b if a == eid else a
                name, etype, _c, _t = self.w.entities[other]
                rows.append(PairRow(other, name, etype, n))
        return rows[:limit]

    def shared_articles(self, eid, others, since):
        mine = {sid for e, sid, posted in self.w.mentions if e == eid and posted >= since}
        out = {}
        for other in others:
            theirs = {sid for e, sid, posted in self.w.mentions if e == other and posted >= since}
            out[other] = sorted((self.w.articles[s] for s in mine & theirs),
                                key=lambda a: (a.posted_at, a.sitemap_id), reverse=True)
        return out

    def listed(self, eid):
        return self.w.listed.get(eid)

    def ksei_holders(self, eid):
        rows = [h for h in self.w.holders if h[1] == eid]
        latest = max((h[4] for h in rows), default=None)
        return sorted((HolderRow(self.w.entities[h[0]][0], h[2], h[4])
                       for h in rows if h[4] == latest), key=lambda r: -r.stake_pct)

    def ksei_edges(self):
        latest = max((h[4] for h in self.w.holders), default=None)
        return [(h[0], h[1], h[2], h[3]) for h in self.w.holders if h[4] == latest]

    def listed_entities(self, ids):
        return {eid: (self.w.entities[eid][0], self.w.listed[eid][0]) for eid in ids if eid in self.w.listed}

    def entity_sitemap_ids(self, eid, since):
        return {sid for e, sid, posted in self.w.mentions if e == eid and posted >= since}

    def edition_stories(self, since):
        return [(d, stories) for d, stories in sorted(self.w.editions, reverse=True) if d >= since]

    def articles_by_id(self, ids):
        return {s: self.w.articles[s] for s in ids if s in self.w.articles}


@pytest.fixture
def world(monkeypatch):
    w = World()
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: FakeStore(w), raising=False)

    def no_faiss():
        raise AssertionError("an entity page loaded FAISS")
    monkeypatch.setattr(app_mod, "_get_processor", no_faiss)
    if entity_pages is not None:
        monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "comention")
    return w


@pytest.fixture
def client(world):
    return TestClient(app_mod.app, cookies={"ns2_lang": "id"})


def _weeks(html):
    return {date.fromisoformat(d): int(n) for d, n in re.findall(r'data-week="([\d-]+)"[^>]*data-count="(\d+)"', html)}


# ── AC1 ──────────────────────────────────────────────────────────────────────

def test_ac1_search_lists_persons_and_organisations_most_mentioned_first_and_no_location(world, client):
    world.entity(1, "Komisi Pemberantasan Korupsi", count=900, aliases=["KPK"])
    world.entity(2, "KPK", count=300)
    world.entity(3, "Nawawi Pomolango", "PERSON", count=50, aliases=["Ketua KPK Nawawi"])
    world.entity(4, "Gedung Merah Putih KPK", "LOCATION", count=400)
    world.entity(5, "Bank Mandiri", count=2000)

    html = client.get("/entitas", params={"q": "kpk"}).text

    links = re.findall(r'href="/entitas/(\d+)"', html)
    assert links == ["1", "2", "3"]
    assert "Gedung Merah Putih" not in html
    assert "Bank Mandiri" not in html


# ── AC2 ──────────────────────────────────────────────────────────────────────

def test_ac2_mention_counts_for_each_of_the_last_26_weeks(world, client):
    world.entity(1, "Sri Mulyani Indrawati", "PERSON")
    this_week = TODAY - timedelta(days=TODAY.weekday())
    for sid, days_ago in ((1, 0), (2, 7), (3, 7), (4, 7 * 30)):
        world.article(sid, "Berita", TODAY - timedelta(days=days_ago))
        world.mention(1, sid)

    weeks = _weeks(client.get("/entitas/1").text)

    assert sorted(weeks) == [this_week - timedelta(weeks=k) for k in range(25, -1, -1)]
    assert weeks[this_week] == 1
    assert weeks[this_week - timedelta(weeks=1)] == 2
    assert sum(weeks.values()) == 3


def test_ac2_latest_20_articles_naming_it_in_the_title_or_first_two_paragraphs_each_linked(world, client):
    world.entity(1, "Sri Mulyani Indrawati", "PERSON", aliases=["Sri Mulyani"])
    for k in range(25):
        posted = TODAY - timedelta(days=k)
        if k < 3:       # named only further down the article
            world.article(100 + k, f"Rapat Anggaran Ke-{k}", posted, "DPR membahas anggaran.")
        elif k % 2:
            world.article(100 + k, f"Sri Mulyani Bicara Pajak {k}", posted, "Menteri berbicara.")
        else:
            world.article(100 + k, f"Defisit APBN Ke-{k}", posted, f"Menkeu Sri Mulyani Indrawati menyebut {k}.")
        world.mention(1, 100 + k)

    html = client.get("/entitas/1").text

    shown = [int(s) for s in re.findall(r'href="https://berita\.test/a(\d+)"', html)]
    assert shown == [100 + k for k in range(3, 23)]


def test_ac2_up_to_10_co_mention_pairs_with_count_and_links_to_the_shared_articles(world, client):
    world.entity(1, "Bank Indonesia")
    sid = 1000
    for i, word in enumerate(NATO):
        other = world.entity(10 + i, f"Lembaga {word}")
        world.pairs.append((1, other, 3 + i, 2, 0.9 - i * 0.05))
        for _ in range(3 + i):
            world.article(sid, f"Artikel {sid}", TODAY - timedelta(days=1))
            world.mention(1, sid)
            world.mention(other, sid)
            sid += 1

    html = client.get("/entitas/1").text

    positions = [html.find(f"Lembaga {word}") for word in NATO[:10]]
    assert all(p > 0 for p in positions) and positions == sorted(positions)
    assert "Lembaga Kilo" not in html and "Lembaga Lima" not in html
    for i in range(10):
        assert copy.ENTITY_COMENTION.format(n=3 + i) in html
    assert copy.ENTITY_COMENTION.format(n=3) == "muncul bersama di 3 artikel"
    alfa_articles = {1000, 1001, 1002}
    assert alfa_articles <= {int(s) for s in re.findall(r'href="https://berita\.test/a(\d+)"', html)}


# ── AC3 ──────────────────────────────────────────────────────────────────────

def _ksei_world(world):
    as_of = date(2026, 10, 31)
    bank = world.entity(1, "PT Bank Contoh Tbk", ticker="BCON")
    parent = world.entity(2, "PT Induk Contoh")
    person = world.entity(3, "Budi Santoso", "PERSON")
    insurer = world.entity(4, "PT Asuransi Contoh Tbk", ticker="ASCO")
    world.listed[bank] = ("BCON", "Keuangan")
    world.listed[insurer] = ("ASCO", "Keuangan")
    world.holders += [(parent, bank, 55.25, "holder", as_of), (person, bank, 6.1, "holder", as_of),
                      (parent, insurer, 30.0, "holder", as_of)]
    return as_of


def test_ac3_a_listed_company_shows_holders_group_and_sector(world, client):
    as_of = _ksei_world(world)

    html = client.get("/entitas/1").text

    assert copy.ENTITY_HOLDERS in html and copy.ENTITY_GROUP in html and copy.ENTITY_SECTOR in html
    assert "PT Induk Contoh" in html and "55,25%" in html and "Budi Santoso" in html
    assert copy.tanggal_singkat(as_of) in html
    assert "PT Asuransi Contoh Tbk" in html
    assert "Keuangan" in html


def test_ac3_a_person_shows_none_of_those_sections_even_when_a_ksei_holder(world, client):
    _ksei_world(world)

    html = client.get("/entitas/3").text

    assert "Budi Santoso" in html
    for heading in (copy.ENTITY_HOLDERS, copy.ENTITY_GROUP, copy.ENTITY_SECTOR):
        assert heading not in html
    assert "55,25%" not in html and "Keuangan" not in html


# ── AC4 ──────────────────────────────────────────────────────────────────────

def test_ac4_same_story_mode_lists_articles_from_the_same_newsletter_stories_instead_of_pairs(world, client,
                                                                                            monkeypatch):
    assert entity_pages is not None, "newscrawler.web.entity_pages does not exist"
    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "same_story")
    world.entity(1, "Bank Indonesia")
    world.entity(2, "Lembaga Alfa")
    yesterday = TODAY - timedelta(days=1)
    for sid in (1, 2, 3, 4, 5, 6):
        world.article(sid, f"Judul Artikel {sid}", yesterday)
    for sid in (1, 4, 5, 6):
        world.mention(1, sid)
        world.mention(2, sid)
    world.pairs.append((1, 2, 4, 2, 0.8))
    world.editions.append((yesterday, [
        {"judul": "Cerita Suku Bunga", "cluster_ids": [1, 2], "terkait_ids": [1, 2, 3]},
        {"judul": "Cerita Lain", "cluster_ids": [99], "terkait_ids": [99]},
    ]))

    html = client.get("/entitas/1").text

    assert "Cerita Suku Bunga" in html
    assert 'href="https://berita.test/a2"' in html and 'href="https://berita.test/a3"' in html
    assert "Cerita Lain" not in html
    assert copy.ENTITY_COMENTION.format(n=4) not in html
    assert "Lembaga Alfa" not in html


def test_ac4_new_templates_are_covered_by_the_copy_and_no_safe_tests():
    from tests.unit import test_rag_page

    templates = Path(app_mod.__file__).parent / "templates"
    entity_templates = sorted(p.name for p in templates.glob("entitas*.html"))
    assert len(entity_templates) >= 2, entity_templates
    assert test_rag_page.TEMPLATES == templates
    checks = test_rag_page.TestTemplates()
    checks.test_no_template_turns_off_escaping()
    checks.test_no_literal_reader_text_in_templates()
    new = [v for k, v in vars(copy).items() if k.startswith("ENTITY_") and isinstance(v, str)]
    assert new, "no ENTITY_ strings in web_copy"
    test_rag_page.TestCopyFormatters().test_every_copy_string_is_indonesian()
