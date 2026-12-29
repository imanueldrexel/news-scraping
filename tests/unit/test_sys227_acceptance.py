"""SYS-227 (#499, ADR-034 §6, §7): extraction resolves persons and organisations through entity_aliases before it
creates an entity, and a single-word person name maps to a full name only when its article names exactly one
full-name entity that contains it ("Prabowo" is also Listyo Sigit Prabowo's)."""
from datetime import datetime, timezone
from itertools import count
from unittest.mock import MagicMock

from newscrawler.core.entity_normalizer import EntityNormalizer
from newscrawler.core.knowledge_extractor import KnowledgeExtractor


def _extractor(aliases=None):
    """An extractor over a fake store that mints one id per normalized name, like upsert_entity's conflict key."""
    ids, mint = {}, count(1)
    ds = MagicMock()
    ds.upsert_entity.side_effect = lambda model, session=None: ids.setdefault(model.normalized_name, next(mint))
    kx = KnowledgeExtractor.__new__(KnowledgeExtractor)
    kx.ds = ds
    kx.normalizer = EntityNormalizer()
    kx.alias_map = dict(aliases or {})
    kx.anchors, kx.ticker_entities, kx.org_names = {}, {}, {}
    kx._now = lambda: datetime(2026, 11, 22, tzinfo=timezone.utc)
    return kx, ds, ids


def _process(kx, persons=(), orgs=()):
    meta = {"article_id": 1, "sitemap_id": 1, "posted_at": 20261122, "source": "T", "extracted_text": "Teks."}
    kx._process_extraction({"persons": [{"name": n} for n in persons], "organizations": [{"name": n} for n in orgs],
                            "locations": [], "event_type": "politics_election"}, meta, MagicMock())


def _mentions(ds):
    return [c.args[0].entity_id for c in ds.insert_entity_mention.call_args_list]


def test_ac1_an_alias_row_gives_the_survivor_and_creates_no_entity():
    survivor_org, survivor_person = 2678, 1989
    kx, ds, _ = _extractor({("ORGANIZATION", "komisi pemberantasan korupsi kpk"): survivor_org,
                            ("PERSON", "purbaya yudi sadewa"): survivor_person})
    _process(kx, persons=["Purbaya Yudi Sadewa"], orgs=["Komisi Pemberantasan Korupsi (KPK)"])
    assert sorted(_mentions(ds)) == sorted([survivor_person, survivor_org])
    ds.upsert_entity.assert_not_called()


def test_ac2_a_single_word_name_takes_the_one_full_name_in_its_article():
    kx, ds, ids = _extractor()
    _process(kx, persons=["Prabowo", "Prabowo Subianto"])
    assert _mentions(ds) == [ids["prabowo subianto"]] * 2


def test_ac3_a_single_word_name_with_two_or_no_full_names_keeps_its_own_entity():
    kx, ds, ids = _extractor()
    _process(kx, persons=["Prabowo", "Prabowo Subianto", "Listyo Sigit Prabowo"])
    assert _mentions(ds)[0] == ids["prabowo"]

    kx, ds, ids = _extractor()
    _process(kx, persons=["Prabowo"])
    assert _mentions(ds) == [ids["prabowo"]]
