"""SYS-388 (#790, ADR-058 Phase 0): entity caches are typed and staged per article, organisations are looked up by
ticker and then by name, and the listed-company anchors are indexed once per run."""
import importlib.util
import json
import os
import re
from collections.abc import Mapping
from datetime import date, datetime, timezone
from itertools import count
from unittest.mock import MagicMock

from newscrawler.core import entity_resolution, knowledge_extractor
from newscrawler.core.entity_normalizer import EntityNormalizer
from newscrawler.core.extraction_provider import Completion
from newscrawler.core.knowledge_extractor import KnowledgeExtractor
from newscrawler.core.ksei_ownership import Holding

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Store:
    """A datasource mock. Every upsert of a new (name, type) mints a new id, from 100."""

    def __init__(self, aliases=None, anchors=None, tickers=None, orgs=()):
        self.ids, mint = {}, count(100)
        self.ds = ds = MagicMock()
        ds.load_alias_map.return_value = dict(aliases or {})
        ds.load_listed_anchors.return_value = dict(anchors or {})
        ds.load_ticker_entities.return_value = dict(tickers or {})
        ds.load_organization_names.return_value = list(orgs)
        ds.get_today_api_call_count.return_value = 0
        ds.get_l1_chunk_id_for_article.return_value = None
        ds.attach_ticker.return_value = True
        ds.upsert_entity.side_effect = lambda model, session=None: self.ids.setdefault(
            (model.normalized_name, model.entity_type), next(mint))

    def upserts(self):
        return [c.args[0] for c in self.ds.upsert_entity.call_args_list]

    def mentions(self, article_id=None):
        return [c.args[0].entity_id for c in self.ds.insert_entity_mention.call_args_list
                if article_id in (None, c.args[0].article_id)]

    def attached(self):
        return [c.args[:2] for c in self.ds.attach_ticker.call_args_list]


def _extractor(store, extractions=()):
    """An extractor that answers the n-th article with the n-th extraction."""
    kx = KnowledgeExtractor.__new__(KnowledgeExtractor)
    kx.ds = store.ds
    kx._provider = MagicMock()
    kx._provider.name = "test"
    kx._provider.priced = False
    kx.model_name = "test"
    kx.daily_limit = 100
    kx.batch_size = 50
    kx.allow_peak = True
    kx.workers = 1
    kx._now = lambda: datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
    kx.normalizer = EntityNormalizer()
    kx.alias_map = {}
    replies = iter(extractions)
    kx._complete = lambda _text: Completion(json.dumps(next(replies)))
    return kx


def _extraction(orgs=(), locations=()):
    return {"persons": [], "organizations": [{"name": n} for n in orgs],
            "locations": [{"name": n} for n in locations], "event_type": "other"}


def _run(store, *extractions):
    store.ds.get_articles_pending_extraction.side_effect = [
        [{"article_id": i, "sitemap_id": i, "posted_at": 20261229, "source": "T", "extracted_text": "Teks."}
         for i in range(1, len(extractions) + 1)], []]
    return _extractor(store, extractions).extract_all()


# ── AC1 ──────────────────────────────────────────────────────────────────────

def test_ac1_an_organisation_alias_does_not_capture_a_location():
    store = Store(aliases={("ORGANIZATION", "toba"): 1})
    _run(store, _extraction(orgs=["TOBA"], locations=["Toba"]))
    organisation, location = store.mentions()
    assert organisation == 1
    assert location != 1
    assert [(m.name, m.entity_type) for m in store.upserts()] == [("Toba", "LOCATION")]


def test_ac1_an_organisation_and_a_location_of_one_name_are_two_entities():
    store = Store()
    _run(store, _extraction(orgs=["Mina"]), _extraction(locations=["Mina"]))
    assert [(m.name, m.entity_type) for m in store.upserts()] == [("Mina", "ORGANIZATION"), ("Mina", "LOCATION")]
    assert len(set(store.mentions())) == 2


# ── AC2 ──────────────────────────────────────────────────────────────────────

_ANCHORS = {"sanur mitra": "SANR"}
_BOTH = _extraction(orgs=["PT Sanur Mitra Tbk", "Yayasan Daya"], locations=["Toba"])


def _rolled_back_store():
    """Every upsert mints a new id: an id of a rolled-back transaction is never handed out again."""
    store, mint = Store(anchors=_ANCHORS), count(100)
    store.ds.upsert_entity.side_effect = lambda model, session=None: next(mint)
    return store


def test_ac2_an_article_that_fails_leaves_nothing_in_the_cache():
    store = _rolled_back_store()
    store.ds.mark_article_extracted.side_effect = [RuntimeError("boom"), None]
    _run(store, _BOTH, _BOTH)
    assert [m.name for m in store.upserts()] == ["PT Sanur Mitra Tbk", "Yayasan Daya", "Toba"] * 2
    assert store.mentions(article_id=1) == [100, 101, 102]
    assert store.mentions(article_id=2) == [103, 104, 105]


def test_ac2_a_ticker_attached_by_a_failed_article_is_attached_again():
    store = Store(anchors=_ANCHORS, orgs=[(7, "PT Sanur Mitra")])
    store.ds.mark_article_extracted.side_effect = [RuntimeError("boom"), None]
    org = _extraction(orgs=["PT Sanur Mitra Tbk"])
    _run(store, org, org)
    assert store.attached() == [(7, "SANR"), (7, "SANR")]


def test_ac2_a_committed_article_is_reused_without_an_upsert():
    store = _rolled_back_store()
    _run(store, _BOTH, _BOTH)
    assert [m.name for m in store.upserts()] == ["PT Sanur Mitra Tbk", "Yayasan Daya", "Toba"]
    assert store.mentions(article_id=2) == store.mentions(article_id=1) == [100, 101, 102]


# ── AC3 ──────────────────────────────────────────────────────────────────────

def test_ac3_extraction_takes_the_name_match_and_attaches_the_ticker_once():
    store = Store(anchors=_ANCHORS, orgs=[(7, "PT Sanur Mitra")])
    _run(store, _extraction(orgs=["PT Sanur Mitra Tbk"]), _extraction(orgs=["Sanur Mitra"]))
    assert store.mentions() == [7, 7]
    assert store.attached() == [(7, "SANR")]
    assert store.upserts() == []


def test_ac3_the_ticker_holder_wins_over_the_name_match():
    store = Store(anchors=_ANCHORS, tickers={"SANR": 9}, orgs=[(7, "PT Sanur Mitra")])
    _run(store, _extraction(orgs=["PT Sanur Mitra Tbk"]))
    assert store.mentions() == [9]
    assert store.attached() == []


def test_ac3_a_name_match_holding_another_ticker_is_not_merged():
    store = Store(anchors=_ANCHORS, tickers={"OTHR": 7}, orgs=[(7, "PT Sanur Mitra")])
    _run(store, _extraction(orgs=["PT Sanur Mitra Tbk"]))
    assert store.mentions() != [7]
    assert store.attached() == []


def test_ac3_a_branch_name_never_gets_the_parent_ticker():
    store = Store(anchors=_ANCHORS, orgs=[(7, "Sanur Mitra Cabang Bogor")])
    _run(store, _extraction(orgs=["Sanur Mitra Cabang Bogor", "Sanur Mitra Cabang Depok"]))
    assert store.mentions()[0] == 7
    assert store.attached() == []
    assert [(m.name, m.ticker, m.subtype) for m in store.upserts()] == [("Sanur Mitra Cabang Depok", None, None)]


def test_ac3_a_name_of_legal_words_only_does_not_resolve_to_pt_tbk():
    store = Store(orgs=[(5, "PT Tbk")])
    _run(store, _extraction(orgs=["Persero"]), _extraction(orgs=["Perseroan"]))
    assert 5 not in store.mentions()
    assert [m.name for m in store.upserts()] == ["Persero", "Perseroan"]


def _ksei_resolver(store):
    spec = importlib.util.spec_from_file_location("ingest_ksei_ownership",
                                                  os.path.join(ROOT, "scripts", "ingest_ksei_ownership.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._Resolver(store.ds, MagicMock(), {"SANR": "PT Sanur Mitra Tbk"})


def _holding(name, classification="Corporate"):
    return Holding(date(2026, 11, 30), "XXXX", name, classification, None, 5.0)


def test_ac3_the_ksei_holder_takes_the_name_match_and_attaches_the_ticker_once():
    store = Store(anchors=_ANCHORS, orgs=[(7, "PT Sanur Mitra")])
    resolver = _ksei_resolver(store)
    assert resolver.holder(_holding("PT SANUR MITRA TBK"), True) == 7
    assert resolver.holder(_holding("SANUR MITRA"), True) == 7
    assert resolver.issuer("SANR", True) == 7
    assert store.attached() == [(7, "SANR")]
    assert store.upserts() == []


def test_ac3_the_ksei_issuer_takes_the_name_match_and_attaches_the_ticker():
    store = Store(anchors=_ANCHORS, orgs=[(7, "PT Sanur Mitra")])
    assert _ksei_resolver(store).issuer("SANR", True) == 7
    assert store.attached() == [(7, "SANR")]
    assert store.upserts() == []


def test_ac3_the_ksei_spaced_name_counts_as_the_company_itself():
    store = Store(anchors={"sanurmitra": "SANR"}, orgs=[(7, "Sanur Mitra")])
    assert _ksei_resolver(store).holder(_holding("SANUR MITRA"), True) == 7
    assert store.attached() == [(7, "SANR")]


def test_ac3_a_ksei_branch_holder_never_gets_the_parent_ticker():
    store = Store(anchors=_ANCHORS)
    _ksei_resolver(store).holder(_holding("SANUR MITRA CABANG BOGOR"), True)
    assert store.attached() == []
    assert [(m.name, m.ticker) for m in store.upserts()] == [("SANUR MITRA CABANG BOGOR", None)]


def test_ac3_the_ksei_holder_uses_typed_aliases_and_no_empty_key():
    store = Store(aliases={("ORGANIZATION", "toba"): 1, ("PERSON", "tifa"): 2}, orgs=[(5, "PT Tbk")])
    resolver = _ksei_resolver(store)
    assert resolver.holder(_holding("TOBA"), True) == 1
    assert resolver.holder(_holding("TIFA", "Individual"), True) == 2
    assert resolver.holder(_holding("TOBA", "Individual"), True) != 1
    assert resolver.holder(_holding("Persero"), True) != 5


# ── AC4 ──────────────────────────────────────────────────────────────────────

_PUNCT = re.compile(r"[^\w\s]")


def _resolve_before(name, anchors):
    """`resolve` as it was before this change (tier, ticker): sorts the anchors on every unmatched name."""
    er = entity_resolution
    kept = er._PARENTHESISED.sub(lambda m: " " if er._match_anchor(m.group(1), anchors) else m.group(0), name)
    ticker = er._match_anchor(kept, anchors)
    if ticker:
        return (1, ticker)
    tokens = er.normalise_org(kept).split()
    raw = er._LEGAL_FORMS.sub(" ", _PUNCT.sub(" ", kept)).split()
    leading = 0
    while leading < len(tokens) and tokens[leading] in er.BRANCH_WORDS:
        leading += 1
    for alias, ticker in sorted(anchors.items(), key=lambda kv: -len(kv[0])):
        words = alias.split()
        if er._starts_with(tokens, words) and len(tokens) > len(words) and tokens[len(words)] in er.BRANCH_WORDS:
            if not er._is_ticker_alias(alias, ticker) or raw[0] == ticker:
                return (2, ticker)
        if leading and er._starts_with(tokens[leading:], words):
            if not er._is_ticker_alias(alias, ticker) or raw[leading] == ticker:
                return (2, ticker)
    return (3, None)


class _CountedAnchors(Mapping):
    def __init__(self, data):
        self.data, self.scans = data, 0

    def __getitem__(self, key):
        return self.data[key]

    def __len__(self):
        return len(self.data)

    def __iter__(self):
        self.scans += 1
        return iter(self.data)


def _anchors_3000():
    anchors = {"maju jaya %d" % i: "M%03d" % (i % 900) for i in range(2980)}
    anchors.update({"sanur": "SANR", "sanur mitra": "SAMI", "sanur mitre": "SAMT", "unit sanur": "UNSA",
                    "bbri": "BBRI", "bbri jk": "BBRI", "bri": "BBRI", "toba bara": "TOBA"})
    anchors.update({"mitra %d" % i: "T%03d" % i for i in range(12)})
    return anchors


_SHAPES = ("PT Maju Jaya {i} Tbk", "Maju Jaya {i} Cabang Bogor", "Kantor Cabang Maju Jaya {i}",
           "Yayasan Tak Dikenal {i}", "Maju Jaya {i} Sentosa", "Sanur Mitra Unit {i}", "Sanur Mitre Cabang {i}",
           "Unit Sanur Mitra {i}", "Sanur Kantor {i}", "BBRI Cabang {i}", "Bbri Cabang {i}", "Kantor BBRI JK {i}",
           "Toba Bara (BBRI) Wilayah {i}", "Toba Bara (Persero {i})", "Cabang {i}", "Mitra {i} Region Timur")


def test_ac4_1000_names_scan_the_anchors_once_and_resolve_as_before(monkeypatch):
    data = _anchors_3000()
    anchors = _CountedAnchors(data)
    sorts, results = [], []

    def counted_sorted(iterable, **kwargs):
        items = list(iterable)
        if len(items) >= len(data):
            sorts.append(1)
        return sorted(items, **kwargs)

    real_resolve = knowledge_extractor.resolve
    monkeypatch.setattr(entity_resolution, "sorted", counted_sorted, raising=False)
    monkeypatch.setattr(knowledge_extractor, "resolve",
                        lambda name, model_ticker, a: results.append((name, real_resolve(name, model_ticker, a)))
                        or results[-1][1])
    store = Store()
    kx = _extractor(store)
    kx.anchors, kx.ticker_entities, kx.org_names = anchors, {}, {}
    names = [_SHAPES[i % len(_SHAPES)].format(i=i % 37) + (" Nomor %d" % i if i % 5 == 0 else "")
             for i in range(1000)]
    for start in range(0, 1000, 10):
        kx._process_extraction(_extraction(orgs=names[start:start + 10]),
                               {"article_id": start, "sitemap_id": start, "posted_at": 20261229, "source": "T",
                                "extracted_text": "Teks."}, MagicMock())

    assert anchors.scans <= 1, f"the anchors were scanned {anchors.scans} times"
    assert len(sorts) <= 1, f"the anchors were sorted {len(sorts)} times"
    assert len(results) >= 500
    assert {r.tier for _, r in results} == {1, 2, 3}
    for name, got in results:
        assert (got.tier, got.ticker) == _resolve_before(name, data), name
    monkeypatch.undo()
    for name in sorted(set(names)):
        assert tuple(entity_resolution.resolve(name, None, data)) == _resolve_before(name, data), name
