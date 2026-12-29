"""SYS-235 (#508): initials-only PERSON names ("S", "MF", "A.B.") are refused on extraction (counted in the run's
note) and kept off every co-mention rail (their own rail returns the named reason `initials_only`).

Full names containing an initial ("Andi M. Saleh") and organisation acronyms ("KPK", "BEI") stay untouched."""
import json
from datetime import datetime, timezone
from unittest.mock import MagicMock

from newscrawler.core import comentions
from newscrawler.core.entity_normalizer import EntityNormalizer
from newscrawler.core.extraction_provider import Completion
from newscrawler.core.knowledge_extractor import KnowledgeExtractor


def _make_extractor(ds, extraction: dict) -> KnowledgeExtractor:
    kx = KnowledgeExtractor.__new__(KnowledgeExtractor)
    kx.ds = ds
    kx._provider = MagicMock(name="provider")
    kx._provider.name = "deepseek-test"
    kx._provider.priced = False
    kx.model_name = "deepseek-test"
    kx.daily_limit = 100
    kx.batch_size = 50
    kx.allow_peak = True
    kx.workers = 1
    kx._now = lambda: datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)
    kx.normalizer = EntityNormalizer()
    kx.alias_map = {}
    kx._complete = lambda _text: Completion(json.dumps(extraction))
    return kx


# ── AC1 ──────────────────────────────────────────────────────────────────────

def test_ac1_initials_only_persons_are_skipped_and_counted_in_the_run_note():
    ds = MagicMock()
    ds.get_today_api_call_count.return_value = 0
    ds.load_alias_map.return_value = {}
    ds.load_listed_anchors.return_value = []
    ds.load_ticker_entities.return_value = []
    ds.load_organization_names.return_value = []
    ds.get_l1_chunk_id_for_article.return_value = None
    article = {
        "article_id": 10,
        "sitemap_id": 20,
        "posted_at": 20261125,
        "source": "KOMPAS",
        "extracted_text": "Tersangka berinisial S, MF, dan A.B. diperiksa bersama Ahmad Luthfi dan Andi M. Saleh di KPK.",
    }
    ds.get_articles_pending_extraction.side_effect = [[article], []]
    next_id = iter(range(100, 200))
    ds.upsert_entity.side_effect = lambda model, session=None: next(next_id)

    extraction = {
        "persons": [
            {"name": "S", "role": "tersangka"},
            {"name": "MF", "role": "tersangka"},
            {"name": "A.B.", "role": "saksi"},
            {"name": "Ahmad Luthfi", "role": "gubernur"},
            {"name": "Andi M. Saleh", "role": "pengacara"},
        ],
        "organizations": [
            {"name": "KPK", "type": "lembaga", "ticker": None},
            {"name": "BEI", "type": "bursa", "ticker": None},
        ],
        "locations": [],
        "event_type": "crime",
    }
    kx = _make_extractor(ds, extraction)
    result = kx.extract_all()

    stored_persons = [
        c.args[0].name for c in ds.upsert_entity.call_args_list if c.args[0].entity_type == "PERSON"
    ]
    stored_orgs = [
        c.args[0].name for c in ds.upsert_entity.call_args_list if c.args[0].entity_type == "ORGANIZATION"
    ]
    assert stored_persons == ["Ahmad Luthfi", "Andi M. Saleh"]
    assert stored_orgs == ["KPK", "BEI"]
    assert ds.insert_entity_mention.call_count == 4

    note = result.note() or ""
    assert "3" in note and "initials" in note.lower(), f"expected 3 initials-only skipped in run note, got {note!r}"


# ── AC2 ──────────────────────────────────────────────────────────────────────

def test_ac2_initials_only_persons_are_excluded_from_every_rail_and_own_rail_has_initials_only_reason():
    candidates = [
        comentions.RailCandidate(10, "S", "PERSON", n_articles=30, npmi=0.90),
        comentions.RailCandidate(11, "HN", "PERSON", n_articles=25, npmi=0.85),
        comentions.RailCandidate(12, "KPK", "ORGANIZATION", n_articles=20, npmi=0.80),
        comentions.RailCandidate(13, "Ahmad Luthfi", "PERSON", n_articles=15, npmi=0.75),
        comentions.RailCandidate(14, "Andi M. Saleh", "PERSON", n_articles=12, npmi=0.70),
    ]

    # Neither "S" nor "HN" appears on another anchor's rail; org acronym "KPK" and full names remain
    other = comentions.select_rail(anchor_id=1, anchor_name="Mahkamah Agung", candidates=candidates)
    assert other.reason is None
    assert [e.entity_id for e in other.entries] == [12, 13, 14]

    # When "S" or "HN" is the anchor, their own rail returns the named reason `initials_only`
    for eid, name in ((10, "S"), (11, "HN")):
        own = comentions.select_rail(anchor_id=eid, anchor_name=name, candidates=[candidates[2], candidates[3]],
                                     anchor_type="PERSON")
        assert own.reason == "initials_only"
        assert own.entries == []

    # An ORGANIZATION named "BEI" or "KPK" is NOT initials_only
    org_own = comentions.select_rail(anchor_id=12, anchor_name="KPK", candidates=[candidates[3]],
                                     anchor_type="ORGANIZATION")
    assert org_own.reason is None
    assert [e.entity_id for e in org_own.entries] == [13]


# ── QA round 1, B1 #539 (AC3) ────────────────────────────────────────────────
# Run 8390 wrote 15 mentions to old initials-named entities (HU, AR, MAY, ...): the model returned them in title
# case ("berinisial Ar", "bermarga Hu"), which passed the uppercase guard and resolved by normalized name.

_HU, _AR = 318024, 82225          # prod entity ids of "HU" and "AR"


def _run_b1(persons):
    ds = MagicMock()
    ds.get_today_api_call_count.return_value = 0
    ds.load_alias_map.return_value = {("PERSON", "hu"): _HU, ("PERSON", "ar"): _AR}   # the existing initials-named entities
    ds.load_listed_anchors.return_value = []
    ds.load_ticker_entities.return_value = []
    ds.load_organization_names.return_value = []
    ds.get_l1_chunk_id_for_article.return_value = None
    article = {"article_id": 10, "sitemap_id": 20, "posted_at": 20261128, "source": "KOMPAS",
               "extracted_text": "Terduga pelaku berinisial Ar diperiksa. Seorang pria bermarga Hu ditahan. "
                                 "Ahmad Luthfi hadir."}
    ds.get_articles_pending_extraction.side_effect = [[article], []]
    ds.upsert_entity.side_effect = lambda model, session=None: 500
    kx = _make_extractor(ds, {"persons": persons, "organizations": [], "locations": [], "event_type": "crime"})
    kx.extract_all()
    return [c.args[0].entity_id for c in ds.insert_entity_mention.call_args_list]


def test_b1_title_case_initials_get_no_mention_on_an_initials_named_entity():
    ids = _run_b1([{"name": "Ar", "role": "terduga"}, {"name": "Hu", "role": "pelaku"},
                   {"name": "Ahmad Luthfi", "role": "gubernur"}])
    assert _HU not in ids and _AR not in ids, f"mentions written to initials-named entities: {ids}"


def test_b1_control_full_name_still_gets_its_mention():
    assert _run_b1([{"name": "Ahmad Luthfi", "role": "gubernur"}]) == [500]
