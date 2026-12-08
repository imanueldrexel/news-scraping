"""SYS-254 (#541): acceptance tests for the strict merge prompt (event_pair_guide.md parity), the worst-pair edge
check, and the round-3 dev search's safety (read-only DB, eval-only usage, SYS-241/249/252 artifacts untouched,
<= $3.00, unjudged arms incomplete)."""
import importlib.util
import json
import math
import os
import sys
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np

from newscrawler.core import event_card as ec, event_moments as em, judge_panel as jp

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXP_DIR = os.path.join(ROOT, "scripts", "experiments")
SEARCH_SCRIPT = os.path.join(EXP_DIR, "timeline_r7_search.py")
GUIDE = os.path.join(ROOT, "data", "timeline_eval", "event_pair_guide.md")
T0 = datetime(2026, 11, 16, 8, 0, tzinfo=timezone(timedelta(hours=7)))
TARGET = 1

FROZEN_FILES = (
    # SYS-241
    "r4_judge.json",
    "r4_judge_cache.jsonl",
    "r5_gates_dev.json",
    "r5_gates_judge_cache.jsonl",
    "r5_labels_cache.jsonl",
    # SYS-249
    "r5_search_dev.json",
    "r5_search_judge_cache.jsonl",
    "r5_search_labels_cache.jsonl",
    # SYS-252
    "r6_search_dev.json",
    "r6_search_judge_cache.jsonl",
    "r6_search_labels_cache.jsonl",
)


def _load_search():
    assert os.path.exists(SEARCH_SCRIPT), f"SYS-254: missing script {SEARCH_SCRIPT}"
    spec = importlib.util.spec_from_file_location("sys254_r7_search", SEARCH_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_r4():
    if EXP_DIR not in sys.path:
        sys.path.insert(0, EXP_DIR)
    import timeline_r4_judge as r4
    return r4


def _atom(sitemap_id: int, hours: float, headline: str, vec, entities=None):
    art = ec.Article(sitemap_id, T0 + timedelta(hours=hours), headline, f"{headline} menurut keterangan resmi.",
                     entities or {TARGET: "Bank Central Asia"})
    return ec.Atom(f"{TARGET}:{sitemap_id}", [art], vec)


def _card(sitemap_id: int, headline: str, entities: dict):
    return ec.build_card([_atom(sitemap_id, sitemap_id, headline, [1.0, 0.0], entities)])


# ── AC1: the strict prompt carries the guide verbatim; card_pair_prompt is unchanged ───────────────

def test_ac1_strict_prompt_has_guide_verbatim_and_both_cards():
    mod = _load_search()
    card_a = _card(1, "Bank Central Asia umumkan dividen interim", {TARGET: "Bank Central Asia", 9: "OJK"})
    card_b = _card(2, "OJK tanggapi dividen Bank Central Asia", {TARGET: "Bank Central Asia", 9: "OJK"})
    guide = open(GUIDE, encoding="utf-8").read().strip()
    prompt = mod.strict_card_pair_prompt(card_a, card_b)
    assert guide in prompt, "SYS-254 AC1: event_pair_guide.md is not in the strict prompt verbatim"
    assert ec.render(card_a, "A") in prompt, "SYS-254 AC1: card A not rendered in the strict prompt"
    assert ec.render(card_b, "B") in prompt, "SYS-254 AC1: card B not rendered in the strict prompt"


def test_ac1_card_pair_prompt_unchanged():
    r4 = _load_r4()
    card_a = _card(3, "Bank Central Asia umumkan dividen interim", {TARGET: "Bank Central Asia"})
    card_b = _card(4, "RUPS tetapkan dividen Bank Central Asia", {TARGET: "Bank Central Asia"})
    expected = (
        "Do these two news branches report the SAME real-world occurrence (one event, ruling, visit, announcement, "
        "or incident, possibly from different angles on the same days)?\n"
        "Compare argument by argument: who, what, where, when, and key numbers. "
        "Two separate occurrences of the same entity or topic are different. "
        "Answer unsure if the cards do not settle it (unsure is treated as different).\n\n"
        f"{ec.render(card_a, 'A')}\n\n{ec.render(card_b, 'B')}\n\n"
        'Answer JSON only: {"label": "same" | "different" | "unsure", "why": "<= 15 words"}'
    )
    assert r4.card_pair_prompt(card_a, card_b) == expected, \
        "SYS-254 AC1: card_pair_prompt changed, so the SYS-241/249/252 caches no longer match it"


# ── AC2: worst-pair edge check ───────────────────────────────────────────────────────────────────

def _deg(d: float):
    return [math.cos(math.radians(d)), math.sin(math.radians(d)), 0.0]


HEADS = {11: "Bank Central Asia umumkan penangkapan tersangka",
         12: "Polisi rinci penangkapan tersangka Bank Central Asia",
         21: "Bank Central Asia koordinasi Interpol buru buronan",
         22: "Interpol terbitkan red notice buronan Bank Central Asia"}


def _four_atoms():
    # X = {11, 12} and Y = {21, 22}: tight inside, close across, so X-Y is proposed after X and Y form
    return [_atom(11, 0.0, HEADS[11], _deg(0.0)), _atom(12, 1.0, HEADS[12], _deg(3.0)),
            _atom(21, 2.0, HEADS[21], _deg(12.0)), _atom(22, 3.0, HEADS[22], _deg(15.0))]


def _worst_pair(atoms):
    xs, ys = atoms[:2], atoms[2:]
    best = max(((1.0 - float(np.dot(a.centroid, b.centroid)), a, b) for a in xs for b in ys), key=lambda t: t[0])
    return {best[1].articles[0].headline, best[2].articles[0].headline}


class _RecordingJudge:
    """'same' for every pair, except `edge_verdict` for the worst pair judged as two one-atom cards."""

    def __init__(self, worst, edge_verdict="same"):
        self.calls = []
        self.worst = worst
        self.edge_verdict = edge_verdict

    def __call__(self, card_a, card_b):
        self.calls.append((card_a.atom_count, card_b.atom_count, {card_a.headline, card_b.headline}))
        if card_a.atom_count == card_b.atom_count == 1 and {card_a.headline, card_b.headline} == self.worst:
            return self.edge_verdict
        return "same"


def test_ac2_edge_pair_judged_and_refusal_is_a_cannot_link():
    mod = _load_search()
    for edge_verdict in ("different", "unsure"):
        atoms = _four_atoms()
        worst = _worst_pair(atoms)
        judge = _RecordingJudge(worst, edge_verdict)
        counts = Counter()
        run = mod.form_moments(atoms, judge, TARGET, edge_check=True, counts=counts)
        medoid_calls = [c for c in judge.calls if c[0] >= 2 and c[1] >= 2]
        assert medoid_calls, f"SYS-254 AC2: the X-Y medoid cards were never judged: {judge.calls}"
        assert (1, 1, worst) in judge.calls, \
            f"SYS-254 AC2: the largest-cosine-distance pair {worst} was not judged: {judge.calls}"
        assert run.stopped is None
        sizes = sorted(len(m) for m in run.moments)
        assert sizes == [2, 2], f"SYS-254 AC2: an edge {edge_verdict!r} still merged X and Y: {sizes}"
        assert frozenset(("1:11", "1:22")) in run.cannot_links and frozenset(("1:12", "1:21")) in run.cannot_links, \
            "SYS-254 AC2: the refused merge was not recorded as a cannot-link"
        assert counts["edge_refused"] == 1, f"SYS-254 AC2: edge_refused={counts['edge_refused']}"


def test_ac2_edge_same_merges():
    mod = _load_search()
    atoms = _four_atoms()
    worst = _worst_pair(atoms)
    judge = _RecordingJudge(worst, "same")
    counts = Counter()
    run = mod.form_moments(atoms, judge, TARGET, edge_check=True, counts=counts)
    assert (1, 1, worst) in judge.calls, f"SYS-254 AC2: the worst pair was not judged: {judge.calls}"
    assert [len(m) for m in run.moments] == [4], f"SYS-254 AC2: an edge 'same' did not merge: {run.moments}"
    assert counts["edge_refused"] == 0


def test_ac2_one_atom_each_is_one_judge_call():
    mod = _load_search()
    atoms = _four_atoms()[:2]
    judge = _RecordingJudge(set(), "different")
    counts = Counter()
    run = mod.form_moments(atoms, judge, TARGET, edge_check=True, counts=counts)
    assert len(judge.calls) == 1, f"SYS-254 AC2: {len(judge.calls)} judge calls for two one-atom branches"
    assert [len(m) for m in run.moments] == [2]
    assert counts["edge_refused"] == 0


# ── AC3: read-only, eval-only, frozen artifacts untouched, <= $3.00, unjudged arm incomplete ───────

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
    # 23 degrees apart = cosine distance 0.0795: above the 0.07 atom cut, within the 0.095 proposal ceiling
    vecs = {1: _deg(0.0), 2: _deg(23.0), 3: _deg(46.0), 4: _deg(90.0), 5: _deg(113.0)}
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


def _run(mod, tmp_path, inputs, usage_log, make_pair_judge, cost=0.001):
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
                          anchors=anchors, anchor_items=anchor_items, log_usage=log_usage,
                          arms=mod.SWEEP_ARMS, max_usd=3.00)


def _judge_factory(model_key="eval:deepseek-v4-flash", cost=0.001, raise_on_call=None):
    calls = {"factories": 0}

    def make_pair_judge(tracker, log_fn):
        calls["factories"] += 1
        nth = calls["factories"]
        served = {"usd": 0.0}

        def _j(card_a, card_b):
            if raise_on_call == nth:
                raise em.BudgetSpent("fake cap")
            if not tracker.try_reserve(cost):
                raise em.BudgetSpent("cap reached")
            tracker.settle(cost, cost)
            log_fn(model_key, 200, 20, cost)
            served["usd"] += cost
            return "same"
        return _j, (lambda: 0.0), (lambda: served["usd"])
    return make_pair_judge


def test_ac3_sweep_is_strict_prompt_with_and_without_edge_check_at_cut_007():
    mod = _load_search()
    assert sorted(bool(a["edge_check"]) for a in mod.SWEEP_ARMS) == [False, True]
    assert all(a["cut"] == 0.07 and a["max_span_hours"] == 72.0 and a["evorg2"] for a in mod.SWEEP_ARMS)


def test_ac3_readonly_eval_only_and_frozen_files_untouched(tmp_path):
    mod = _load_search()
    db = _FakeDB()
    mod.load_dev_dataset(db, [{"entity_id": TARGET, "name": "BCA", "tier": "top", "mentions": 1500}], {1: [1.0]})
    mod.load_rows_by_ids(db, [1, 2])
    assert len(db.sessions) >= 2, "SYS-254 AC3: expected a DB session per read"
    for queries in db.sessions:
        assert queries and "SET TRANSACTION READ ONLY" in queries[0].upper(), \
            f"SYS-254 AC3: a session read without SET TRANSACTION READ ONLY first: {queries[:1]}"

    inputs = _inputs(tmp_path)
    usage_log = []
    report = _run(mod, tmp_path, inputs, usage_log, _judge_factory())
    for fname, content in inputs[4].items():
        assert (tmp_path / fname).read_text(encoding="utf-8") == content, f"SYS-254 AC3: wrote frozen {fname}"
    out = tmp_path / "r7_search_dev.json"
    assert out.exists(), "SYS-254 AC3: r7_search_dev.json not written"
    parsed = json.loads(out.read_text(encoding="utf-8"))
    assert set(parsed["gates"]) >= {"moment_calibration", "purity", "label_support", "date_sanity",
                                    "plain_mixing_rate"}
    assert "projected_daily_judge_usd" in report["winner"]
    assert "duplicate_moment_rate" in report["winner"]
    assert report["incomplete"] == [] and mod.exit_status(report) == 0
    assert usage_log and all(api.startswith("eval:") for api, *_ in usage_log), usage_log

    # a usage key that is not eval: never reaches the log
    usage_log = []
    _run(mod, tmp_path, _inputs(tmp_path), usage_log, _judge_factory(model_key="web:deepseek-v4-flash"))
    assert all(api.startswith("eval:") for api, *_ in usage_log), f"SYS-254 AC3: non-eval usage logged {usage_log}"


def test_ac3_spend_stops_at_3_dollars(tmp_path):
    mod = _load_search()
    assert mod.MAX_USD <= 3.00
    usage_log = []
    report = _run(mod, tmp_path, _inputs(tmp_path), usage_log, _judge_factory(cost=1.20), cost=0.60)
    assert sum(u[3] for u in usage_log) <= 3.00
    assert report["spend_usd"]["total"] <= 3.00


def test_ac3_unjudged_arm_is_incomplete_not_scored_and_exits_1(tmp_path):
    mod = _load_search()
    usage_log = []
    report = _run(mod, tmp_path, _inputs(tmp_path), usage_log, _judge_factory(raise_on_call=2))
    stopped = mod.SWEEP_ARMS[1]["name"]
    assert any(stopped in stage for stage in report["incomplete"]), \
        f"SYS-254 AC3: {stopped} not listed in incomplete: {report['incomplete']}"
    summary = {s["name"]: s for s in report["arms"]}[stopped]
    assert summary["purity_n"] == 0, "SYS-254 AC3: an arm with unjudged merges was scored"
    assert report["winner"]["name"] == mod.SWEEP_ARMS[0]["name"]
    assert mod.exit_status(report) == 1
