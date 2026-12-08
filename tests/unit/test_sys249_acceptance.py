"""SYS-249 (#534): acceptance tests for time-bounded atoms, evorg2 template exclusion,
read-only DB safety, frozen SYS-241 artifact preservation, and <= $3.00 spend cap."""
import importlib.util
import inspect
import json
import os
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from newscrawler.core import event_atoms, event_card as ec, judge_panel as jp

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SEARCH_SCRIPT = os.path.join(ROOT, "scripts", "experiments", "timeline_r5_search.py")
T0 = datetime(2026, 11, 16, 8, 0, tzinfo=timezone(timedelta(hours=7)))
TARGET = 1

FROZEN_SYS241_FILES = (
    "r4_judge_cache.jsonl",
    "r5_gates_dev.json",
    "r5_gates_judge_cache.jsonl",
    "r5_labels_cache.jsonl",
)


def _load_search():
    assert os.path.exists(SEARCH_SCRIPT), f"SYS-249: missing script {SEARCH_SCRIPT}"
    spec = importlib.util.spec_from_file_location("sys249_r5_search", SEARCH_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _article(sitemap_id: int, hours: float, headline: str = None, lead: str = None, entities=None):
    return ec.Article(
        sitemap_id=sitemap_id,
        published_at=T0 + timedelta(hours=hours),
        headline=headline or f"Bank Central Asia rilis kinerja kuartal {sitemap_id}",
        lead=lead or f"Bank Central Asia mencatat pertumbuhan kredit positif di Jakarta pada sesi {sitemap_id}.",
        entities=entities or {TARGET: "Bank Central Asia"},
    )


def _row(sitemap_id: int, hours: float, source: str = "KOMPAS", headline: str = None, lead: str = None, entities=None):
    title = headline or f"Bank Central Asia rilis kinerja {sitemap_id}"
    body_lead = lead or f"Bank Central Asia mencatat pertumbuhan kredit positif di Jakarta pada sesi {sitemap_id}."
    return SimpleNamespace(
        sitemap_id=sitemap_id,
        source=source,
        published_at=T0 + timedelta(hours=hours),
        title=title,
        body=body_lead + "\n\nParagraf tambahan tentang Bank Central Asia.",
        lead=body_lead,
        entities=entities or {TARGET: "Bank Central Asia"},
    )


# ── AC1: 72h span veto in build_atoms & pure evorg2 exclusion helper ─────────

def test_ac1_build_atoms_default_72h_span_veto():
    params = inspect.signature(event_atoms.build_atoms).parameters
    assert "max_span_hours" in params, "SYS-249 AC1: build_atoms must accept max_span_hours"
    assert params["max_span_hours"].default == 72.0

    # Identical vectors at 0h, 40h, 73h -> 0-40 <= 72h, 40-73 <= 72h, 0-73 > 72h (complete linkage keeps 0 & 73 apart)
    # Plus exact boundary pair at 0h and 72h on orthogonal vector [0, 1] -> joins in one atom
    articles = [
        _article(101, 0.0),
        _article(102, 40.0),
        _article(103, 73.0),
        _article(201, 0.0),
        _article(202, 72.0),
    ]
    vectors = [
        [1.0, 0.0],
        [1.0, 0.0],
        [1.0, 0.0],
        [0.0, 1.0],
        [0.0, 1.0],
    ]

    atoms = event_atoms.build_atoms(articles, vectors, cut=0.3, target_id=TARGET)
    assert sorted(a.sitemap_id for atom in atoms for a in atom.articles) == [101, 102, 103, 201, 202]
    for atom in atoms:
        times = [a.published_at for a in atom.articles]
        assert max(times) - min(times) <= timedelta(hours=72), f"atom {atom.atom_id} spans > 72h"

    home = {a.sitemap_id: atom.atom_id for atom in atoms for a in atom.articles}
    assert home[101] != home[103], "0h and 73h articles must never share an atom"
    assert home[201] == home[202], "0h and 72h boundary pair with identical vectors should share an atom"

    dist_fn = getattr(event_atoms, "pairwise_distances", None)
    assert dist_fn is not None, "SYS-249 AC1: event_atoms must expose pairwise_distances"
    dmat = dist_fn(articles, vectors, cut=0.3, target_id=TARGET)
    assert dmat[0, 2] == pytest.approx(event_atoms._VETOED)
    assert dmat[2, 0] == pytest.approx(event_atoms._VETOED)

    # cut=0.0 singleton baseline: even identical vectors at identical timestamp stay singletons
    singletons = event_atoms.build_atoms([_article(301, 0.0), _article(302, 0.0)], [[1.0, 0.0], [1.0, 0.0]],
                                         cut=0.0, target_id=TARGET)
    assert len(singletons) == 2
    assert all(len(atom.articles) == 1 for atom in singletons)


def test_ac1_evorg2_excludes_market_commodity_economic():
    excluded = getattr(event_atoms, "EXCLUDED_EVENT_TYPES", None)
    assert excluded == frozenset({"market_movement", "commodity_price", "economic_data"})

    helper = getattr(event_atoms, "filter_evorg2", None)
    assert helper is not None, "SYS-249 AC1: missing event_atoms.filter_evorg2"

    # Mapping mode (for event_card.Article / Row without event_type attribute)
    arts = [_article(i, float(i)) for i in range(1, 10)]
    et_map = {
        1: "market_movement",
        2: "commodity_price",
        3: "economic_data",
        4: "policy_announcement",
        5: "legal_case",
        6: "earnings_report",
        7: "corporate_action",
        8: "other",
        9: None,
    }
    kept = helper(arts, et_map)
    assert [a.sitemap_id for a in kept] == [4, 5, 6, 7, 8, 9]

    # Attribute mode (reading .event_type directly when no mapping is passed)
    attr_arts = [SimpleNamespace(sitemap_id=sid, event_type=et) for sid, et in et_map.items()]
    kept_attr = helper(attr_arts)
    assert [a.sitemap_id for a in kept_attr] == [4, 5, 6, 7, 8, 9]


# ── AC2: read-only DB, no prod writes, frozen caches untouched, <= $3.00 cap ─

def _build_fake_search_inputs(tmp_path):
    entities = [{"entity_id": TARGET, "name": "Bank Central Asia", "tier": "top", "mentions": 1500}]
    rows = [
        _row(1, 0.0, "KOMPAS", "Bank Central Asia umumkan dividen Rp 300 per saham",
             "Bank Central Asia menyetujui dividen Rp 300 per saham pada RUPS Jakarta."),
        _row(2, 6.0, "DETIK", "RUPS Bank Central Asia tetapkan dividen Rp 300",
             "Rapat umum pemegang saham Bank Central Asia menetapkan dividen Rp 300 per saham."),
        _row(3, 12.0, "BISNIS", "IHSG dan Bank Central Asia menguat tipis",
             "Saham Bank Central Asia menguat pada penutupan perdagangan bursa hari ini."),
        _row(4, 96.0, "TEMPO", "Bank Central Asia luncurkan layanan kredit digital baru",
             "Bank Central Asia meluncurkan layanan kredit digital di Jakarta untuk nasabah ritel."),
        _row(5, 100.0, "CNBC", "Layanan kredit digital Bank Central Asia resmi meluncur",
             "Bank Central Asia resmi meluncurkan layanan kredit digital untuk segmen ritel."),
    ]
    rows_by_entity = {TARGET: (entities[0], rows)}
    rows_by_id = {r.sitemap_id: r for r in rows}
    event_types = {1: "corporate_action", 2: "corporate_action", 3: "market_movement",
                   4: "corporate_action", 5: "corporate_action"}
    vecs = {
        1: [1.0, 0.0, 0.0],
        2: [0.995, 0.1, 0.0],
        3: [0.99, 0.14, 0.0],
        4: [0.0, 1.0, 0.0],
        5: [0.05, 0.998, 0.0],
    }

    # Create frozen SYS-241 sentinel files in tmp_path
    sentinels = {}
    for fname in FROZEN_SYS241_FILES:
        p = tmp_path / fname
        content = f"FROZEN_SENTINEL::{fname}\n"
        p.write_text(content, encoding="utf-8")
        sentinels[fname] = content

    anchor_items = {"pure|1": {"entity": "Bank Central Asia", "members": []},
                    "mix|1": {"entity": "Bank Central Asia", "members": []}}
    anchors = [
        jp.Anchor("pure|1", "pure", "constructed", "syndication"),
        jp.Anchor("mix|1", "mixed", "constructed", "splice"),
    ]
    return rows_by_entity, rows_by_id, event_types, vecs, sentinels, anchor_items, anchors


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def __iter__(self):
        return iter(self._rows)


class _FakeSession:
    def __init__(self, queries):
        self.queries = queries

    def execute(self, stmt, params=None):
        sql = str(stmt)
        self.queries.append(sql)
        if "FROM entity_mentions" in sql and "min(event_type)" in sql:
            return _FakeResult([(1, "corporate_action"), (2, "market_movement")])
        return _FakeResult([])


class _FakeDB:
    def __init__(self):
        self.queries = []

    @contextmanager
    def get_session(self):
        yield _FakeSession(self.queries)


class _FakePanel:
    def __init__(self, name, label, cost_per_call, usage_log, tracker):
        self.judges = [SimpleNamespace(name=name)]
        self.cache = {}
        self.spent = 0.0
        self._label = label
        self._cost = cost_per_call
        self._log = usage_log
        self._tracker = tracker

    def judge(self, item, key=""):
        if not self._tracker.try_reserve(self._cost):
            raise RuntimeError("budget_spent")
        self._tracker.settle(self._cost, self._cost)
        self.spent += self._cost
        self._log.append((f"eval:{self.judges[0].name}", 100, 20, self._cost))
        if key.startswith("mix|"):
            return jp.Verdict("mixed", "splice")
        return jp.Verdict(self._label, "fake ok")


def test_ac2_readonly_no_prod_writes_and_frozen_files_untouched(tmp_path):
    mod = _load_search()
    src = open(SEARCH_SCRIPT, encoding="utf-8").read()
    forbidden = re.compile(
        r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|CREATE\s+TABLE|ALTER\s+TABLE|DROP\s+TABLE|TRUNCATE)\s+"
        r"(events|event_members|event_pair_verdicts|entity_events|articles|entities|entity_mentions|sitemaps|chunks|newsletter_digests)\b",
        re.IGNORECASE,
    )
    assert not forbidden.search(src), "SYS-249 AC2: prod table write found in timeline_r5_search.py"
    assert "SET TRANSACTION READ ONLY" in src, "SYS-249 AC2: must set read-only transaction"

    # Dynamic DB read-only check
    fake_db = _FakeDB()
    mod.load_dev_dataset(fake_db, [{"entity_id": TARGET, "name": "BCA", "tier": "top", "mentions": 1500}], {1: [1.0]})
    assert fake_db.queries, "expected DB queries"
    assert "SET TRANSACTION READ ONLY" in fake_db.queries[0].upper()
    assert not any(forbidden.search(q) for q in fake_db.queries)

    rows_by_entity, rows_by_id, event_types, vecs, sentinels, anchor_items, anchors = _build_fake_search_inputs(tmp_path)
    usage_log = []

    def log_usage(api_name, inp, out, usd):
        usage_log.append((api_name, inp, out, usd))

    def make_pair_judge(tracker, log_fn):
        def _j(card_a, card_b):
            if not tracker.try_reserve(0.001):
                raise RuntimeError("budget_spent")
            tracker.settle(0.001, 0.001)
            log_fn("eval:deepseek-v4-flash", 200, 20, 0.001)
            return "same"
        return _j, (lambda: 0.0)

    def make_panels(tracker, log_fn):
        m_panel = _FakePanel("fake-moment", "pure", 0.001, usage_log, tracker)
        l_panel = _FakePanel("fake-label", "supported", 0.001, usage_log, tracker)
        return m_panel, l_panel

    def label_fn(tracker, key, entity_name, arts, log_fn):
        if not tracker.try_reserve(0.001):
            return arts[0].title, True, "budget_spent"
        tracker.settle(0.001, 0.001)
        log_fn("eval:glm-5.3-flash", 150, 20, 0.001)
        return f"{entity_name} umumkan dividen", False, None

    arms = [
        {"name": "tb72_evorg2_c005", "max_span_hours": 72.0, "evorg2": True, "cut": 0.05},
        {"name": "tb72_evorg2_c000", "max_span_hours": 72.0, "evorg2": True, "cut": 0.00},
    ]
    report = mod.run_search(
        rows_by_entity, rows_by_id, event_types, vecs,
        out_dir=str(tmp_path),
        make_pair_judge=make_pair_judge,
        make_panels=make_panels,
        label_fn=label_fn,
        anchors=anchors,
        anchor_items=anchor_items,
        log_usage=log_usage,
        arms=arms,
        max_usd=3.00,
    )

    for fname, content in sentinels.items():
        assert (tmp_path / fname).read_text(encoding="utf-8") == content, f"SYS-249 AC2: overwrote frozen {fname}"

    out_report = tmp_path / "r5_search_dev.json"
    assert out_report.exists(), "SYS-249 AC2: r5_search_dev.json not written"
    parsed = json.loads(out_report.read_text(encoding="utf-8"))
    assert parsed["winner"]["name"] in {"tb72_evorg2_c005", "tb72_evorg2_c000"}
    assert set(parsed["gates"]) >= {"moment_calibration", "purity", "label_support", "date_sanity", "plain_mixing_rate"}
    assert "projected_daily_judge_usd" in report["winner"]

    assert usage_log, "expected eval usage entries"
    assert all(api.startswith("eval:") for api, *_ in usage_log), f"non-eval usage logged: {usage_log}"


def test_ac2_spend_stops_at_3_dollars(tmp_path):
    mod = _load_search()
    assert mod.MAX_USD <= 3.00

    rows_by_entity, rows_by_id, event_types, vecs, _, anchor_items, anchors = _build_fake_search_inputs(tmp_path)
    usage_log = []

    def log_usage(api_name, inp, out, usd):
        usage_log.append((api_name, inp, out, usd))

    def make_pair_judge(tracker, log_fn):
        def _j(card_a, card_b):
            if not tracker.try_reserve(1.20):
                from newscrawler.core import event_moments as em
                raise em.BudgetSpent("cap reached")
            tracker.settle(1.20, 1.20)
            log_fn("eval:deepseek-v4-flash", 200, 20, 1.20)
            return "same"
        return _j, (lambda: sum(u[3] for u in usage_log if u[0] == "eval:deepseek-v4-flash"))

    def make_panels(tracker, log_fn):
        m_panel = _FakePanel("fake-moment", "pure", 0.60, usage_log, tracker)
        l_panel = _FakePanel("fake-label", "supported", 0.60, usage_log, tracker)
        return m_panel, l_panel

    def label_fn(tracker, key, entity_name, arts, log_fn):
        if not tracker.try_reserve(0.60):
            return arts[0].title, True, "budget_spent"
        tracker.settle(0.60, 0.60)
        log_fn("eval:glm-5.3-flash", 150, 20, 0.60)
        return f"{entity_name} umumkan dividen", False, None

    arms = [
        {"name": "tb72_evorg2_c005", "max_span_hours": 72.0, "evorg2": True, "cut": 0.05},
        {"name": "tb72_evorg2_c000", "max_span_hours": 72.0, "evorg2": True, "cut": 0.00},
    ]
    report = mod.run_search(
        rows_by_entity, rows_by_id, event_types, vecs,
        out_dir=str(tmp_path),
        make_pair_judge=make_pair_judge,
        make_panels=make_panels,
        label_fn=label_fn,
        anchors=anchors,
        anchor_items=anchor_items,
        log_usage=log_usage,
        arms=arms,
        max_usd=3.00,
    )
    total_logged = sum(u[3] for u in usage_log)
    assert total_logged <= 3.00, f"spend {total_logged} exceeded $3.00"
    assert report["spend_usd"]["total"] <= 3.00
