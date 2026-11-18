"""SYS-119 (#296, ADR-009): extraction resolves organisations through core.entity_resolution, so a night's run
does not re-create the duplicates SYS-117 merges."""
import ast
import os
from datetime import datetime, timezone
from itertools import count
from unittest.mock import MagicMock

from newscrawler.core.entity_normalizer import EntityNormalizer
from newscrawler.core.knowledge_extractor import KnowledgeExtractor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ANCHORS = {"bank rakyat indonesia": "BBRI", "bri": "BBRI", "bbri": "BBRI", "perusahaan gas negara": "PGAS"}


def _extractor():
    """An extractor over a fake store that mints one id per normalized name, like upsert_entity's conflict key."""
    ids, mint = {}, count(1)
    ds = MagicMock()
    ds.upsert_entity.side_effect = lambda model, session=None: ids.setdefault(model.normalized_name, next(mint))
    kx = KnowledgeExtractor.__new__(KnowledgeExtractor)
    kx.ds = ds
    kx.normalizer = EntityNormalizer()
    kx.alias_map = {}
    kx.anchors = dict(ANCHORS)
    kx.ticker_entities = {}
    kx.org_names = {}
    kx._now = lambda: datetime(2026, 11, 18, tzinfo=timezone.utc)
    return kx, ds


def _meta(sitemap_id):
    return {"article_id": sitemap_id, "sitemap_id": sitemap_id, "posted_at": 20261118, "source": "T",
            "extracted_text": "Teks."}


def _process(kx, orgs, sitemap_id=1):
    kx._process_extraction({"organizations": orgs, "persons": [], "locations": [], "event_type": "policy"},
                           _meta(sitemap_id), MagicMock())


def test_ac1_a_ticker_the_name_does_not_earn_is_dropped():
    kx, ds = _extractor()
    _process(kx, [{"name": "Pertamina MOR V", "ticker": "PGAS"}])
    model = ds.upsert_entity.call_args.args[0]
    assert (model.ticker, model.subtype) == (None, None)


def test_ac2_two_spellings_of_one_company_are_one_entity():
    kx, ds = _extractor()
    _process(kx, [{"name": "PT Bank Rakyat Indonesia (Persero) Tbk (BRI)", "ticker": "BBRI"}], sitemap_id=1)
    _process(kx, [{"name": "BRI"}], sitemap_id=2)
    mentioned = [c.args[0].entity_id for c in ds.insert_entity_mention.call_args_list]
    assert len(mentioned) == 2 and len(set(mentioned)) == 1
    assert {c.args[0].ticker for c in ds.upsert_entity.call_args_list} == {"BBRI"}


def test_ac3_no_module_defines_its_own_organisation_normaliser():
    paths = ["scripts/merge_entities.py", "newscrawler/core/knowledge_extractor.py",
             "scripts/ingest_ksei_ownership.py"]
    for rel in paths:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):      # the KSEI ingest is SYS-121's
            continue
        tree = ast.parse(open(path, encoding="utf-8").read())
        own = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
               and "normali" in n.name.lower() and "event_type" not in n.name]
        assert own == [], f"{rel} defines {own}"
    source = open(os.path.join(ROOT, "newscrawler/core/knowledge_extractor.py"), encoding="utf-8").read()
    assert "entity_resolution" in source, "knowledge_extractor must resolve organisations with entity_resolution"
