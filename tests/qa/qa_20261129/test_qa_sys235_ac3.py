"""QA 2026-11-29, SYS-235 (#508) AC3: run 8390 (2026-11-28, on this code) wrote 15 mentions to PERSON entities named
1-3 capitals (HU, MAY, UJU, AR, ...). The model returned title-case names ("Hu", "Ar" from "berinisial Ar"), which
is_initials_only lets through, and they resolve to the existing uppercase entities by normalized name."""
from unittest.mock import MagicMock

from tests.unit.test_sys235_acceptance import _make_extractor

HU, AR = 318024, 82225          # prod entity ids of "HU" and "AR"


def _run(persons):
    ds = MagicMock()
    ds.get_today_api_call_count.return_value = 0
    ds.load_alias_map.return_value = {("PERSON", "hu"): HU, ("PERSON", "ar"): AR}   # the existing initials-named entities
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


def test_title_case_initials_get_no_mention_on_an_initials_named_entity():
    ids = _run([{"name": "Ar", "role": "terduga"}, {"name": "Hu", "role": "pelaku"},
                {"name": "Ahmad Luthfi", "role": "gubernur"}])
    assert HU not in ids and AR not in ids, f"mentions written to initials-named entities: {ids}"


def test_control_full_name_still_gets_its_mention():
    assert _run([{"name": "Ahmad Luthfi", "role": "gubernur"}]) == [500]
