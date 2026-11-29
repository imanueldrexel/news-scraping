"""SYS-252 (#537): acceptance tests for the shared-anchor merge rule and the round-2 dev search's safety
(read-only DB, eval-only usage, SYS-241/SYS-249 artifacts untouched, <= $3.00, unjudged arms incomplete)."""
import importlib.util
import json
import os
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from newscrawler.core import event_card as ec, event_moments as em, judge_panel as jp

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SEARCH_SCRIPT = os.path.join(ROOT, "scripts", "experiments", "timeline_r6_search.py")
T0 = datetime(2026, 11, 16, 8, 0, tzinfo=timezone(timedelta(hours=7)))
TARGET = 1

FROZEN_FILES = (
    # SYS-241
    "r4_judge_cache.jsonl",
    "r5_gates_dev.json",
    "r5_gates_judge_cache.jsonl",
    "r5_labels_cache.jsonl",
    # SYS-249
    "r5_search_dev.json",
    "r5_search_judge_cache.jsonl",
    "r5_search_labels_cache.jsonl",
)


def _load_search():
    assert os.path.exists(SEARCH_SCRIPT), f"SYS-252: missing script {SEARCH_SCRIPT}"
    spec = importlib.util.spec_from_file_location("sys252_r6_search", SEARCH_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _card(sitemap_id: int, headline: str, entities: dict):
    art = ec.Article(sitemap_id, T0 + timedelta(hours=sitemap_id), headline, f"{headline}.", entities)
    return ec.build_card([ec.Atom(f"{TARGET}:{sitemap_id}", [art], [1.0, 0.0])])


class _CountingJudge:
    def __init__(self, verdict="same"):
        self.calls = 0
        self.verdict = verdict

    def __call__(self, card_a, card_b):
        self.calls += 1
        return self.verdict


# ── AC1: shared-anchor rule refuses before the judge ───────────────────────────────────────────────

def test_ac1_no_shared_anchor_refused_without_judge_call():
    mod = _load_search()
    bca = {TARGET: "Bank Central Asia"}
    pairs = [
        # nothing in common at all
        (_card(1, "Dividen tunai disetujui pemegang saham", bca),
         _card(2, "Layanan digital baru meluncur pekan depan", {TARGET: "Bank Central Asia", 7: "Jakarta"})),
        # only the target's own name in common: it anchors every central pair, so it is no anchor
        (_card(3, "Bank Central Asia umumkan dividen tunai", bca),
         _card(4, "Bank Central Asia luncurkan layanan digital", bca)),
    ]
    for card_a, card_b in pairs:
        judge = _CountingJudge()
        counts = Counter()
        verdict = mod.anchor_gate(judge, TARGET, counts)(card_a, card_b)
        assert judge.calls == 0, f"SYS-252 AC1: judge asked for {card_a.headline!r} / {card_b.headline!r}"
        assert verdict in em.VERDICTS and verdict != "same"
        assert counts["no_shared_anchor"] == 1


def test_ac1_shared_entity_or_headline_word_asks_judge():
    mod = _load_search()
    shared_entity = (_card(5, "Dividen tunai disetujui pemegang saham", {TARGET: "Bank Central Asia", 9: "OJK"}),
                     _card(6, "Layanan digital baru meluncur pekan depan", {TARGET: "Bank Central Asia", 9: "OJK"}))
    shared_word = (_card(7, "Bank Central Asia umumkan dividen tunai", {TARGET: "Bank Central Asia"}),
                   _card(8, "RUPS tetapkan dividen Bank Central Asia", {TARGET: "Bank Central Asia"}))
    for card_a, card_b in (shared_entity, shared_word):
        judge = _CountingJudge("same")
        counts = Counter()
        verdict = mod.anchor_gate(judge, TARGET, counts)(card_a, card_b)
        assert judge.calls == 1, f"SYS-252 AC1: judge not asked for {card_a.headline!r} / {card_b.headline!r}"
        assert verdict == "same"
        assert counts["no_shared_anchor"] == 0


# ── AC2: read-only, eval-only, frozen artifacts untouched, <= $3.00, unjudged arm incomplete ───────

def _row(sitemap_id: int, hours: float, source: str, headline: str, lead: str):
    return SimpleNamespace(sitemap_id=sitemap_id, source=source, published_at=T0 + timedelta(hours=hours),
                           title=headline, body=lead + "\n\nParagraf tambahan tentang Bank Central Asia.",
                           lead=lead, entities={TARGET: "Bank Central Asia"})


def _inputs(tmp_path):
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
    vecs = {1: [1.0, 0.0, 0.0], 2: [0.995, 0.1, 0.0], 3: [0.99, 0.14, 0.0], 4: [0.0, 1.0, 0.0],
            5: [0.05, 0.998, 0.0]}
    sentinels = {}
    for fname in FROZEN_FILES:
        content = f"FROZEN_SENTINEL::{fname}\n"
        (tmp_path / fname).write_text(content, encoding="utf-8")
        sentinels[fname] = content
    anchor_items = {"pure|1": {"entity": "Bank Central Asia", "members": []},
                    "mix|1": {"entity": "Bank Central Asia", "members": []}}
    anchors = [jp.Anchor("pure|1", "pure", "constructed", "syndication"),
               jp.Anchor("mix|1", "mixed", "constructed", "splice")]
    return rows_by_entity, rows_by_id, event_types, vecs, sentinels, anchor_items, anchors


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def __iter__(self):
        return iter(self._rows)


class _FakeDB:
    def __init__(self):
        self.sessions = []

    @contextmanager
    def get_session(self):
        queries = []
        self.sessions.append(queries)

        class _S:
            def execute(self, stmt, params=None):
                queries.append(str(stmt))
                return _FakeResult([])

        yield _S()


class _FakePanel:
    def __init__(self, name, label, cost, usage_log, tracker):
        self.judges = [SimpleNamespace(name=name)]
        self.cache = {}
        self.spent = 0.0
        self._label, self._cost, self._log, self._tracker = label, cost, usage_log, tracker

    def judge(self, item, key=""):
        if not self._tracker.try_reserve(self._cost):
            raise RuntimeError("budget_spent")
        self._tracker.settle(self._cost, self._cost)
        self.spent += self._cost
        self._log.append((f"eval:{self.judges[0].name}", 100, 20, self._cost))
        if key.startswith("mix|"):
            return jp.Verdict("mixed", "splice")
        return jp.Verdict(self._label, "fake ok")


ARMS = [
    {"name": "central_single_c000", "max_span_hours": 72.0, "evorg2": True, "cut": 0.00, "merge": "single"},
    {"name": "central_anchor_c000", "max_span_hours": 72.0, "evorg2": True, "cut": 0.00, "merge": "anchor"},
]


def _run(mod, tmp_path, inputs, usage_log, make_pair_judge, cost=0.001, arms=ARMS):
    rows_by_entity, rows_by_id, event_types, vecs, _, anchor_items, anchors = inputs

    def log_usage(api, inp, out, usd):
        usage_log.append((api, inp, out, usd))

    def make_panels(tracker, log_fn):
        return (_FakePanel("fake-moment", "pure", cost, usage_log, tracker),
                _FakePanel("fake-label", "supported", cost, usage_log, tracker))

    def label_fn(tracker, key, entity_name, arts, log_fn):
        if not tracker.try_reserve(cost):
            return arts[0].title, True, "budget_spent"
        tracker.settle(cost, cost)
        log_fn("eval:glm-5.3-flash", 150, 20, cost)
        return f"{entity_name} umumkan dividen", False, None

    return mod.run_search(rows_by_entity, rows_by_id, event_types, vecs, out_dir=str(tmp_path),
                          make_pair_judge=make_pair_judge, make_panels=make_panels, label_fn=label_fn,
                          anchors=anchors, anchor_items=anchor_items, log_usage=log_usage, arms=arms, max_usd=3.00)


def _judge_factory(model_key="eval:deepseek-v4-flash", cost=0.001, raise_on_call=None):
    calls = {"factories": 0}

    def make_pair_judge(tracker, log_fn):
        calls["factories"] += 1
        nth = calls["factories"]

        def _j(card_a, card_b):
            if raise_on_call == nth:
                raise em.BudgetSpent("fake cap")
            if not tracker.try_reserve(cost):
                raise em.BudgetSpent("cap reached")
            tracker.settle(cost, cost)
            log_fn(model_key, 200, 20, cost)
            return "same"
        return _j, (lambda: 0.0)
    return make_pair_judge


def test_ac2_readonly_eval_only_and_frozen_files_untouched(tmp_path):
    mod = _load_search()
    db = _FakeDB()
    mod.load_dev_dataset(db, [{"entity_id": TARGET, "name": "BCA", "tier": "top", "mentions": 1500}], {1: [1.0]})
    assert db.sessions, "SYS-252 AC2: expected a DB session"
    for queries in db.sessions:
        assert queries and "SET TRANSACTION READ ONLY" in queries[0].upper(), \
            f"SYS-252 AC2: a session read without SET TRANSACTION READ ONLY first: {queries[:1]}"

    inputs = _inputs(tmp_path)
    usage_log = []
    report = _run(mod, tmp_path, inputs, usage_log, _judge_factory())
    for fname, content in inputs[4].items():
        assert (tmp_path / fname).read_text(encoding="utf-8") == content, f"SYS-252 AC2: wrote frozen {fname}"
    out = tmp_path / "r6_search_dev.json"
    assert out.exists(), "SYS-252 AC2: r6_search_dev.json not written"
    parsed = json.loads(out.read_text(encoding="utf-8"))
    assert set(parsed["gates"]) >= {"moment_calibration", "purity", "label_support", "date_sanity",
                                    "plain_mixing_rate"}
    assert "projected_daily_judge_usd" in report["winner"]
    assert report["incomplete"] == [] and mod.exit_status(report) == 0
    assert usage_log and all(api.startswith("eval:") for api, *_ in usage_log), usage_log

    # a usage key that is not eval: never reaches the log
    usage_log = []
    _run(mod, tmp_path, _inputs(tmp_path), usage_log, _judge_factory(model_key="web:deepseek-v4-flash"))
    assert all(api.startswith("eval:") for api, *_ in usage_log), f"SYS-252 AC2: non-eval usage logged {usage_log}"


def test_ac2_spend_stops_at_3_dollars(tmp_path):
    mod = _load_search()
    assert mod.MAX_USD <= 3.00
    usage_log = []
    report = _run(mod, tmp_path, _inputs(tmp_path), usage_log, _judge_factory(cost=1.20), cost=0.60)
    assert sum(u[3] for u in usage_log) <= 3.00
    assert report["spend_usd"]["total"] <= 3.00


def test_ac2_unjudged_arm_is_incomplete_not_scored_and_exits_1(tmp_path):
    mod = _load_search()
    usage_log = []
    report = _run(mod, tmp_path, _inputs(tmp_path), usage_log, _judge_factory(raise_on_call=2))
    stopped = ARMS[1]["name"]
    assert any(stopped in stage for stage in report["incomplete"]), \
        f"SYS-252 AC2: {stopped} not listed in incomplete: {report['incomplete']}"
    summary = {s["name"]: s for s in report["arms"]}[stopped]
    assert summary["purity_n"] == 0, "SYS-252 AC2: an arm with unjudged merges was scored"
    assert report["winner"]["name"] == ARMS[0]["name"]
    assert mod.exit_status(report) == 1
