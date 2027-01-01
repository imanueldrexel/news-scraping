"""QA round 2 probe for SYS-235 B1 (#539): any case/spelling of a lone 1-3 letter person name must not write a
mention to an entity whose name is 1-3 capitals; a full name and a 4-letter name still do."""
import json
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from newscrawler.core.entity_normalizer import EntityNormalizer
from newscrawler.core.extraction_provider import Completion
from newscrawler.core.knowledge_extractor import KnowledgeExtractor

LEAKED = ["Tan", "Iim", "Ai", "Edy", "Awa", "Iga", "May", "Ar", "Hu", "Uju", "Raf", "Mat", "ar", "AR", "A.R.", "m f"]


def _kx(ds, extraction):
    kx = KnowledgeExtractor.__new__(KnowledgeExtractor)
    kx.ds = ds
    kx._provider = MagicMock(name="provider")
    kx._provider.name = "t"; kx._provider.priced = False
    kx.model_name = "t"; kx.daily_limit = 100; kx.batch_size = 50; kx.allow_peak = True; kx.workers = 1
    kx._now = lambda: datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    kx.normalizer = EntityNormalizer()
    kx.alias_map = {}
    kx._complete = lambda _t: Completion(json.dumps(extraction))
    return kx


def _run(persons, text="x"):
    norm = EntityNormalizer()
    ds = MagicMock()
    ds.get_today_api_call_count.return_value = 0
    ds.load_alias_map.return_value = {("PERSON", norm.normalize(n)): 900 + i for i, n in enumerate(LEAKED)}
    ds.load_listed_anchors.return_value = []
    ds.load_ticker_entities.return_value = []
    ds.load_organization_names.return_value = []
    ds.get_l1_chunk_id_for_article.return_value = None
    ds.get_articles_pending_extraction.side_effect = [[{"article_id": 1, "sitemap_id": 2, "posted_at": 20261130,
                                                        "source": "KOMPAS", "extracted_text": text}], []]
    ds.upsert_entity.side_effect = lambda model, session=None: 500
    kx = _kx(ds, {"persons": persons, "organizations": [], "locations": [], "event_type": "crime"})
    kx.extract_all()
    return [c.args[0].entity_id for c in ds.insert_entity_mention.call_args_list]


@pytest.mark.parametrize("name", LEAKED)
def test_lone_short_name_writes_no_mention_to_an_alias_entity(name):
    assert _run([{"name": name, "role": "terduga"}]) == []


def test_controls_full_name_and_four_letter_name_still_get_mentions():
    assert _run([{"name": "Ahmad Luthfi", "role": "x"}]) == [500]
    assert _run([{"name": "Budi", "role": "x"}]) == [500]


def test_short_name_held_by_exactly_one_full_name_takes_the_full_name_entity():
    ids = _run([{"name": "Tan", "role": "x"}, {"name": "Tan Sri Ali", "role": "x"}])
    assert ids == [500, 500] and not set(ids) & set(range(900, 920))
