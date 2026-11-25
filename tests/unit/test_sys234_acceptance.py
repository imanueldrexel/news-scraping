"""SYS-234 (#507, ADR-034 amendment 2026-11-23): co-mention rail v2.

Drops market_movement, commodity_price, economic_data and ORG-list (>= 6 ORGs and >= 60% of entities) articles from
pair counts; ranks an anchor's rail by NPMI * ln(1 + n_articles); deduplicates the top 10 (contained names, shared
acronyms/aliases, venues, credited sources) and fills to 10; gives credited-source anchors the named reason
`credited_source` (same-story links on the page) and keeps them off every other rail."""
import json
import math
from datetime import date, timedelta
from pathlib import Path

import pytest

from newscrawler.core import comentions
from newscrawler.web import entity_pages

CREDITED_PATH = Path(__file__).resolve().parents[2] / "data" / "rail_eval" / "credited_sources.json"


def _credited_ids():
    data = json.loads(CREDITED_PATH.read_text(encoding="utf-8"))
    return {s["entity_id"]: s["name"] for s in data["sources"]}


# ── AC1 ──────────────────────────────────────────────────────────────────────

def test_ac1_excluded_event_types_and_org_lists_add_nothing_to_pair_counts():
    assert "event_type" in comentions.Article._fields, "SYS-234: Article must carry event_type"
    # Entities 1..8: 1..6 are ORGANIZATION, 7..8 are PERSON (so 1..8 has 6 ORGs out of 8 = 75% >= 60%)
    types = {i: "ORGANIZATION" for i in range(1, 7)}
    types.update({7: "PERSON", 8: "PERSON", 9: "PERSON", 10: "PERSON", 11: "PERSON"})
    articles = [
        # Three clean articles for (1, 2) across two outlets -> must count as exactly 3
        comentions.Article(1, "KOMPAS", [1, 2], "policy"),
        comentions.Article(2, "DETIK", [1, 2], "corporate_action"),
        comentions.Article(3, "KOMPAS", [1, 2], None),
        # Four excluded articles: all contain (1, 2) and (1, 7); none may add to any pair count
        comentions.Article(4, "CNBC", [1, 2, 7], "market_movement"),
        comentions.Article(5, "BISNIS", [1, 2, 7], "commodity_price"),
        comentions.Article(6, "KONTAN", [1, 2, 7], "economic_data"),
        comentions.Article(7, "TEMPO", [1, 2, 3, 4, 5, 6, 7, 8], "corporate_action"),  # 6/8 ORGs
        # Boundary controls that MUST still count: 5/8 ORGs (< 6) and 6/11 ORGs (< 60%)
        comentions.Article(8, "KOMPAS", [1, 2, 3, 4, 5, 7, 8, 9], "policy"),
        comentions.Article(9, "DETIK", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "policy"),
        comentions.Article(10, "CNBC", [1, 9], "policy"),
    ]
    pairs = {(p.entity_a, p.entity_b): p for p in comentions.build_pairs(articles, types)}

    # (1, 2) appears in 3 clean + 2 boundary controls = 5; the 4 excluded articles must add 0
    assert (1, 2) in pairs
    assert pairs[(1, 2)].n_articles == 5
    # (1, 7) appears in 4 excluded + 2 boundary controls = 2 counted (< 3 floor) -> must be absent
    assert (1, 7) not in pairs
    # (3, 4) appears in 1 excluded org-list + 2 boundary controls = 2 counted -> must be absent
    assert (3, 4) not in pairs
    # (1, 9) appears in the 2 boundary controls + article 10 = 3 counted across 3 outlets -> present
    assert (1, 9) in pairs and pairs[(1, 9)].n_articles == 3


# ── AC2 ──────────────────────────────────────────────────────────────────────

def test_ac2_rail_orders_entries_by_npmi_times_ln_one_plus_shared_articles():
    assert hasattr(comentions, "select_rail"), "SYS-234: comentions.select_rail does not exist"
    assert hasattr(comentions, "RailCandidate"), "SYS-234: comentions.RailCandidate does not exist"
    candidates = [
        comentions.RailCandidate(10, "Otoritas Jasa Keuangan", "ORGANIZATION", n_articles=3, npmi=0.90),
        comentions.RailCandidate(11, "Bank Mandiri", "ORGANIZATION", n_articles=20, npmi=0.60),
        comentions.RailCandidate(12, "Kementerian Keuangan", "ORGANIZATION", n_articles=8, npmi=0.70),
        comentions.RailCandidate(13, "Bursa Efek Indonesia", "ORGANIZATION", n_articles=5, npmi=0.50),
    ]
    result = comentions.select_rail(anchor_id=1, anchor_name="Bank Indonesia", candidates=candidates)

    expected = sorted(
        [(c.entity_id, c.npmi * math.log1p(c.n_articles)) for c in candidates],
        key=lambda t: (-t[1], t[0]),
    )
    assert result.reason is None
    assert [e.entity_id for e in result.entries] == [eid for eid, _ in expected]
    # Specifically: 11 (0.60 * ln(21) = 1.8267) beats 12 (0.70 * ln(9) = 1.5381) beats 10 (0.90 * ln(4) = 1.2477)
    assert [e.entity_id for e in result.entries] == [11, 12, 10, 13]
    for entry, (_, exp_score) in zip(result.entries, expected):
        assert entry.score == pytest.approx(exp_score, abs=1e-6)


# ── AC3 ──────────────────────────────────────────────────────────────────────

def test_ac3_top_10_drops_contained_name_shared_acronym_venue_and_credited_source_and_fills_10():
    assert hasattr(comentions, "select_rail"), "SYS-234: comentions.select_rail does not exist"
    credited = _credited_ids()
    credited_id = next(iter(credited))
    credited_name = credited[credited_id]

    clean_names = [
        (20, "Pertamina"),
        (21, "Perusahaan Listrik Negara"),
        (22, "SKK Migas"),
        (23, "Otoritas Jasa Keuangan"),
        (24, "Bank Mandiri"),
        (25, "Telkom Indonesia"),
        (26, "Garuda Indonesia"),
        (27, "Pupuk Indonesia"),
        (28, "Krakatau Steel"),
        (29, "Semen Indonesia"),
    ]
    # Build 16 candidates with strictly descending scores: #1 kept, #2-#6 dropped, #7-#15 fill top 10, #16 is 11th
    candidates = [
        comentions.RailCandidate(10, "Kementerian Energi dan Sumber Daya Mineral (ESDM)", "ORGANIZATION", 50, 0.85),
        comentions.RailCandidate(11, "Kementerian ESDM", "ORGANIZATION", 45, 0.84),
        comentions.RailCandidate(12, "ESDM", "ORGANIZATION", 40, 0.83),
        comentions.RailCandidate(13, "Gedung Merah Putih", "LOCATION", 35, 0.82),
        comentions.RailCandidate(14, "Kompleks Parlemen", "LOCATION", 34, 0.81),
        comentions.RailCandidate(credited_id, credited_name, "ORGANIZATION", 33, 0.80),
    ] + [
        comentions.RailCandidate(eid, name, "ORGANIZATION", 30 - i, 0.70 - i * 0.01)
        for i, (eid, name) in enumerate(clean_names)
    ]

    result = comentions.select_rail(anchor_id=1, anchor_name="Bahlil Lahadalia", candidates=candidates, limit=10)
    ids = [e.entity_id for e in result.entries]

    assert result.reason is None
    assert len(ids) == 10
    for dropped in (11, 12, 13, 14, credited_id):
        assert dropped not in ids
    assert ids == [10, 20, 21, 22, 23, 24, 25, 26, 27, 28]
    assert 29 not in ids


# ── AC4 ──────────────────────────────────────────────────────────────────────

def test_ac4_credited_source_anchor_returns_credited_source_reason_and_is_on_no_other_rail(monkeypatch):
    assert hasattr(comentions, "select_rail"), "SYS-234: comentions.select_rail does not exist"
    credited = _credited_ids()
    assert credited, "credited_sources.json is empty"
    credited_id = next(iter(credited))
    credited_name = credited[credited_id]

    candidates = [
        comentions.RailCandidate(10, "Bank Indonesia", "ORGANIZATION", 40, 0.80),
        comentions.RailCandidate(credited_id, credited_name, "ORGANIZATION", 45, 0.85),
    ]
    # Anchor is a credited source -> named reason `credited_source`, empty entries
    anchor_res = comentions.select_rail(anchor_id=credited_id, anchor_name=credited_name, candidates=[candidates[0]])
    assert anchor_res.reason == "credited_source"
    assert anchor_res.entries == []

    # Another anchor has the credited source as candidate -> excluded from its rail
    other_res = comentions.select_rail(anchor_id=1, anchor_name="Otoritas Jasa Keuangan", candidates=candidates)
    assert other_res.reason is None
    assert [e.entity_id for e in other_res.entries] == [10]

    # On the page, a credited-source anchor shows same-story links instead of pairs
    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "comention")
    today = date(2026, 11, 25)
    yesterday = today - timedelta(days=1)

    class _CreditedStore:
        def entity(self, eid):
            return entity_pages.EntityRow(credited_id, credited_name, "ORGANIZATION", 500, None) if eid == credited_id else None

        def names(self, eid):
            return [credited_name]

        def weekly_mentions(self, eid, since):
            return []

        def recent_articles(self, eid, limit):
            return []

        def comention_rail(self, entity, limit):
            return comentions.select_rail(entity.entity_id, entity.name, [candidates[0]], limit=limit)

        def comention_pairs(self, eid, limit):
            raise AssertionError("credited source must not render comention pairs")

        def entity_sitemap_ids(self, eid, since):
            return {101}

        def edition_stories(self, since):
            return [(yesterday, [{"judul": "Cerita Global", "cluster_ids": [101], "terkait_ids": [101, 102]}])]

        def articles_by_id(self, ids):
            return {
                101: entity_pages.ArticleRow(101, "Berita Satu", "https://berita.test/101", "KOMPAS", yesterday, ""),
                102: entity_pages.ArticleRow(102, "Berita Dua", "https://berita.test/102", "DETIK", yesterday, ""),
            }

        def listed(self, eid):
            return None

    view = entity_pages.page(_CreditedStore(), credited_id, today)
    assert view is not None
    assert view.rail_mode == "same_story"
    assert view.pairs == []
    assert [s["judul"] for s in view.stories] == ["Cerita Global"]
