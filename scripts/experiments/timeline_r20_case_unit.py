"""SYS-273 (#578): Entity timeline research -- one case per row.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r20_case_unit.py --dev-b

1. AC1: calibrate and freeze `data/timeline_eval/moment_case_guide.md` on OPS-57's constructed anchors
   (100 syndicated copy groups = pure, 100 >7d splices = mixed) plus 100 dev B hard splices (two copy
   groups of one entity within 7 days, same `articles.topic`, title Jaccard < 0.2, no shared named
   co-entity). Exit non-zero unless splices >= 90/100 in each kind and pure false-mixed <= 10/100.
2. AC2: replay today's DeepSeek formation on dev B ($0 from r16/r12 caches) and grade 200 unseen
   non-singleton rows (seed 20261208, r17/r18/r19 excluded) with EVERY member shown (no 8-article cut).
3. AC3: draw 200 rows from dev B's central entity timelines (seed 20261208, singletons included), pair
   each with its 3 nearest same-entity rows within merge bounds (gap <= 72 h, union <= 7 d, card-vector
   cosine), grade unions with the frozen case panel, report split rate + Wilson CI and `MATERIAL`
   (> 0.10) or `LOW`.
4. AC4: if `MATERIAL`, re-form dev B with DeepSeek under `data/timeline_eval/event_case_pair_guide.md`
   (own cache namespace `card_case_v1`, `r20_ds_case_pair_cache.jsonl`), grade purity (AC2) and split
   rate (AC3), and report $/day scaled as in SYS-270 AC4. If `LOW`, print `SKIPPED`.

Exit 0 iff AC1 passes, all sampled items are judged, the recommended arm has purity LB >= 0.80, and
total spend over every run is <= $2.00 (`eval:` usage only; raised from $1.50 by owner 2026-12-03). Read-only on prod tables.
Writes reports/timeline_eval/r20_case_unit_dev_b.json.
"""
import argparse
import hashlib
import json
import os
import random
import shutil
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r5_gates as r5g  # noqa: E402
import timeline_r11_ship_bar as r11  # noqa: E402
import timeline_r16_glm_pair_judge as r16  # noqa: E402

SEED_OPS57 = 20261124
SEED = 20261208
ANCHOR_CAP = 100
SAMPLE = 200
TOP_NEIGHBORS = 3
SPLIT_MATERIAL = 0.10
PURITY_BAR = 0.80
MAX_USD = 2.00
FORM_RESERVE_FOR_GRADING_USD = 0.45
DAILY_ARTICLES = 2000
WORKERS = 8
CASE_PAIR_PROMPT_VERSION = "card_case_v1"
CASE_PAIR_CEILING_TOKENS = 1100
Z_TWO_SIDED_95 = 1.959963984540054

CASE_GUIDE_PATH = "data/timeline_eval/moment_case_guide.md"
CASE_PAIR_GUIDE_PATH = "data/timeline_eval/event_case_pair_guide.md"
ANCHORS_FILE = "r20_anchors.json"
SPEND_FILE = "r20_spend.jsonl"
PANEL_CACHE_FILE = "r20_case_panel_cache.jsonl"
CASE_PAIR_CACHE_FILE = "r20_ds_case_pair_cache.jsonl"
REPORT_FILE = "r20_case_unit_dev_b.json"


class BudgetExceeded(Exception):
    """Raised when an operation would cross the configured dollar cap."""


class BudgetGuard:
    """Thread-safe dollar ledger + in-flight ceiling reservation across every run."""

    def __init__(self, ledger: r16.Ledger, max_usd: float):
        self.ledger = ledger
        self.max_usd = max_usd
        self.reserved = 0.0
        self.lock = threading.Lock()

    def try_reserve(self, ceiling: float, cap: Optional[float] = None) -> bool:
        limit = self.max_usd if cap is None else min(self.max_usd, cap)
        with self.lock:
            if self.ledger.total() + self.reserved + ceiling > limit:
                return False
            self.reserved += ceiling
            return True

    def release(self, ceiling: float, kind: str, model: str, usd: Optional[float]) -> None:
        with self.lock:
            self.reserved = max(0.0, self.reserved - ceiling)
            if usd is not None:
                self.ledger.add(kind, model, usd)


class Patient:
    """Retries transient provider drops while immediately propagating daily quota exhaustion."""

    def __init__(self, inner, tries: int = 10, wait_s: float = 30.0):
        self.inner = inner
        self.name = inner.name
        self.priced = inner.priced
        self._max_tokens = getattr(inner, "_max_tokens", 3000)
        self.tries = tries
        self.wait_s = wait_s

    def complete(self, prompt: str):
        from newscrawler.core.extraction_provider import ProviderQuotaExhausted, ProviderTransientError
        for attempt in range(self.tries + 1):
            try:
                return self.inner.complete(prompt)
            except ProviderQuotaExhausted:
                raise
            except ProviderTransientError as e:
                if attempt == self.tries:
                    raise
                print(f"  {self.name}: {e}; waiting {self.wait_s:.0f}s ({attempt + 1}/{self.tries})", flush=True)
                time.sleep(self.wait_s)


class GuardedPanel:
    """Two-family panel with isolated cache, strict eval: logging, and in-flight budget reservation."""

    def __init__(self, task, judges, usage_ds, guard: BudgetGuard, kind: str, guide_text: str,
                 cache: dict, on_answer):
        from newscrawler.core import judge_panel as jp
        self.task = task
        self.judges = list(judges)
        self._usage_ds = usage_ds
        self._guard = guard
        self.kind = kind
        self.guide_text = guide_text
        self.cache = cache
        self.on_answer = on_answer
        self._usage_lock = threading.Lock()
        self.spent = 0.0
        self.unpriced_calls = 0
        self._jp = jp

    def _log_usage(self, model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-273: refusing non-eval usage key {model_key!r}")
        with self._usage_lock:
            self._usage_ds.increment_api_call_count(model_key, inp, out, usd)

    def _ask(self, judge, key: str, prompt: str) -> Optional[str]:
        from newscrawler.core.extraction_provider import ProviderContentRejected, ProviderQuotaExhausted, ProviderTransientError
        from newscrawler.core.peak_hours import cost_usd, is_peak
        with self._guard.lock:
            if (judge.name, key) in self.cache:
                return self.cache[(judge.name, key)]
        max_out = getattr(judge, "_max_tokens", 3000)
        est_in = int(len(prompt) / 3.0) + 100
        ceiling = cost_usd(est_in, max_out, peak=True, model=judge.name) if judge.priced else 0.0
        if not self._guard.try_reserve(ceiling):
            raise BudgetExceeded(
                f"budget (${self._guard.ledger.total():.4f} + reserved ${self._guard.reserved:.4f} "
                f"+ ${ceiling:.4f} > ${self._guard.max_usd:.2f})"
            )
        usd: Optional[float] = None
        try:
            try:
                reply = judge.complete(prompt)
            except ProviderQuotaExhausted:
                raise
            except ProviderContentRejected as e:
                print(f"  WARNING {judge.name} content rejected on {key}: {str(e)[:120]}", file=sys.stderr, flush=True)
                return None
            except ProviderTransientError as e:
                raise self._jp.NoAnswer(f"{judge.name}: no answer for {key}: {str(e)[:160]}") from e
            usd = (cost_usd(reply.input_tokens, reply.output_tokens, is_peak(datetime.now(timezone.utc)),
                            model=judge.name) if judge.priced else 0.0)
            with self._usage_lock:
                self.spent += usd
                self.unpriced_calls += not judge.priced
            self._log_usage(f"eval:{judge.name}", reply.input_tokens, reply.output_tokens, usd)
        finally:
            self._guard.release(ceiling, self.kind, f"eval:{judge.name}", usd)
        if reply.cut_at is not None:
            raise self._jp.NoAnswer(f"{judge.name}: reply cut at max_tokens={reply.cut_at} for {key}")
        with self._guard.lock:
            self.cache[(judge.name, key)] = reply.text
        if self.on_answer:
            self.on_answer(judge.name, key, reply.text)
        return reply.text

    def judge(self, item: dict, key: str = ""):
        prompt = self.task.prompt(self.guide_text, item)
        answers = {j.name: self._jp.parse_answer(self.task, self._ask(j, key or prompt, prompt)) for j in self.judges}
        return self._jp.combine(self.task, answers)


class CaseFileStore:
    """Persistent verdict + cost store for AC4 case-level pair judgments."""

    def __init__(self, path: str):
        self.path = path
        self.lock = threading.Lock()
        self.rows: Dict[tuple, dict] = {}
        if os.path.exists(path):
            rows, torn = te.read_jsonl(path)
            te.warn_torn(path, torn)
            for r in rows:
                self.rows[tuple(r["key"])] = r

    def get(self, key: tuple) -> Optional[str]:
        with self.lock:
            r = self.rows.get(tuple(key))
            return r["verdict"] if r is not None else None

    def usd(self, key: tuple) -> float:
        with self.lock:
            r = self.rows.get(tuple(key))
            return float(r.get("usd", 0.0)) if r is not None else 0.0

    def put(self, key: tuple, verdict: str, model: str, usd: float, inp: int, out: int) -> None:
        row = {"key": list(key), "verdict": verdict, "model": model, "usd": float(usd), "in": int(inp), "out": int(out)}
        with self.lock:
            self.rows[tuple(key)] = row
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")


class CasePairJudge:
    """DeepSeek pair judge for AC4 using event_case_pair_guide.md and an isolated cache namespace."""

    def __init__(self, provider, store: CaseFileStore, usage_ds, guard: BudgetGuard, guide_text: str,
                 form_cap: float):
        from newscrawler.core import event_judge, judge_panel as jp
        from newscrawler.core.peak_hours import cost_usd
        self.provider = provider
        self.store = store
        self._usage_ds = usage_ds
        self._guard = guard
        self.guide_text = guide_text.strip()
        self.form_cap = form_cap
        self._ej = event_judge
        self._jp = jp
        self.ceiling = (cost_usd(CASE_PAIR_CEILING_TOKENS, event_judge.MAX_OUTPUT_TOKENS, peak=True,
                                 model=provider.name) if provider.priced else 0.0)
        self._locks: Dict[tuple, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self._usage_lock = threading.Lock()
        self.calls = 0
        self.spent = 0.0
        self.asked_keys: Set[tuple] = set()

    def _lock(self, key: tuple) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(key, threading.Lock())

    def pair_key(self, x, y) -> Tuple[tuple, str]:
        from newscrawler.core import event_card
        (lo, lo_branch), (hi, hi_branch) = sorted(
            ((self._ej._anchor_id(x), x), (self._ej._anchor_id(y), y)), key=lambda p: p[0]
        )
        card_a, card_b = event_card.build_card(lo_branch), event_card.build_card(hi_branch)
        prompt = (
            f"{self.guide_text}\n\n"
            f"{event_card.render(card_a, 'A')}\n\n{event_card.render(card_b, 'B')}\n\n"
            'Answer JSON only: {"label": "same" | "different" | "unsure", "why": "<= 15 words"}'
        )
        key = (lo, hi, f"{CASE_PAIR_PROMPT_VERSION}:{hashlib.sha1(prompt.encode('utf-8')).hexdigest()[:12]}")
        return key, prompt

    def __call__(self, x, y) -> str:
        from newscrawler.core.event_moments import BudgetSpent
        from newscrawler.core.peak_hours import cost_usd, is_peak
        key, prompt = self.pair_key(x, y)
        with self._locks_guard:
            self.asked_keys.add(key)
        with self._lock(key):
            cached = self.store.get(key)
            if cached is not None:
                return cached
            if not self._guard.try_reserve(self.ceiling, cap=self.form_cap):
                raise BudgetSpent(
                    f"total ${self._guard.ledger.total():.4f} + reserved ${self._guard.reserved:.4f} "
                    f"reached cap ${min(self._guard.max_usd, self.form_cap):.2f}"
                )
            usd: Optional[float] = None
            calls_now = 0
            try:
                reply = self.provider.complete(prompt)
                usd = (cost_usd(reply.input_tokens, reply.output_tokens, is_peak(datetime.now(timezone.utc)),
                                model=self.provider.name) if self.provider.priced else 0.0)
                verdict = self._jp.parse_answer(self._jp.EVENT_PAIR, reply.text) or "unsure"
                with self._usage_lock:
                    self.spent += usd
                    self.calls += 1
                    calls_now = self.calls
                    self._usage_ds.increment_api_call_count(
                        f"eval:{self.provider.name}", reply.input_tokens, reply.output_tokens, usd
                    )
                self.store.put(key, verdict, self.provider.name, usd, reply.input_tokens, reply.output_tokens)
            finally:
                self._guard.release(self.ceiling, "ac4_form", f"eval:{self.provider.name}", usd)
            if calls_now and calls_now % 100 == 0:
                print(f"  ac4_form: {calls_now} new calls, ledger ${self._guard.ledger.total():.4f}", flush=True)
            return verdict


def _case_moment_prompt(guide: str, item: dict) -> str:
    from newscrawler.core import judge_panel as jp
    return (
        f"{guide}\n\n## Judge this moment\nEntity: {item['entity']}\nArticles:\n{jp._members(item)}\n\n"
        'Answer JSON only: {"label": "pure" (every article is about one case), "mixed" (at least one article is '
        'about another case) or "unsure", "why": "<= 15 words"}'
    )


def _judge_all_parallel(panel: GuardedPanel, items: dict, workers: int = WORKERS):
    from newscrawler.core import judge_panel as jp
    from newscrawler.core.extraction_provider import ProviderQuotaExhausted

    verdicts, unjudged, stopped = {}, [], None
    stop_flag = threading.Event()
    lock = threading.Lock()
    total = len(items)
    done = 0

    def _one(item_id, item):
        nonlocal stopped
        if stop_flag.is_set():
            return item_id, None, None
        for attempt in range(2):
            if stop_flag.is_set():
                return item_id, None, None
            try:
                return item_id, panel.judge(item, key=item_id), None
            except jp.NoAnswer as e:
                if attempt == 1:
                    return item_id, None, str(e)
            except (BudgetExceeded, ProviderQuotaExhausted) as e:
                with lock:
                    if not stopped:
                        stopped = str(e)
                stop_flag.set()
                return item_id, None, None
        return item_id, None, "no answer"

    jnames = [j.name for j in panel.judges]
    uncached = []
    for k, item in items.items():
        if all((jn, k) in panel.cache for jn in jnames):
            verdicts[k] = panel.judge(item, key=k)
            done += 1
        else:
            uncached.append((k, item))
    if uncached:
        print(f"  judging {len(uncached)} uncached of {total} items ({workers} workers)...", flush=True)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(_one, k, item) for k, item in uncached]
            for fut in as_completed(futs):
                item_id, verdict, err = fut.result()
                done += 1
                if verdict is not None:
                    verdicts[item_id] = verdict
                elif not stop_flag.is_set():
                    if err:
                        print(f"  WARNING {err}", file=sys.stderr, flush=True)
                    unjudged.append(item_id)
                if done % 100 == 0 or done == total:
                    print(f"  progress: {done}/{total} ({len(verdicts)} judged, {len(unjudged)} unjudged, "
                          f"ledger ${panel._guard.ledger.total():.4f})", flush=True)
    return verdicts, unjudged, stopped


def _build_or_load_anchors(db, snap: dict) -> dict:
    path = os.path.join(te.OUT_DIR, ANCHORS_FILE)
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    from sqlalchemy import text
    jps = te.panel_script()
    jps.construct_moment_anchors.__defaults__ = (ANCHOR_CAP,)
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        ops_items, ops_anchors = jps.moment_anchors(session, SEED_OPS57)
        canon = [r16._row(d) for d in snap["canon"]]
        rows_by_id = {r.sitemap_id: r for r in canon}
        topics = dict(session.execute(
            text("SELECT sitemap_id, topic FROM articles WHERE sitemap_id = ANY(:ids)"),
            {"ids": list(rows_by_id)},
        ).fetchall())

    entity_of = {int(k): v for k, v in snap["entity_of"].items()}
    names = {int(k): v for k, v in snap["names"].items()}
    by_ent: Dict[int, list] = {}
    for sid, eids in entity_of.items():
        for eid in eids:
            by_ent.setdefault(eid, []).append(rows_by_id[sid])

    cands = []
    for eid, erows in sorted(by_ent.items()):
        erows.sort(key=lambda r: (r.published_at, r.sitemap_id))
        for i, a in enumerate(erows):
            ta = topics.get(a.sitemap_id)
            if not ta:
                continue
            wa = te.title_words(a.title)
            if not wa:
                continue
            ea = set(a.entities) - {eid}
            ena = {v.casefold() for k, v in a.entities.items() if k != eid}
            for b in erows[i + 1:]:
                if b.published_at - a.published_at > timedelta(days=7):
                    break
                if topics.get(b.sitemap_id) != ta:
                    continue
                wb = te.title_words(b.title)
                if not wb or te.jaccard(wa, wb) >= 0.2:
                    continue
                eb = set(b.entities) - {eid}
                if ea & eb:
                    continue
                enb = {v.casefold() for k, v in b.entities.items() if k != eid}
                if ena & enb:
                    continue
                cands.append((eid, a.sitemap_id, b.sitemap_id, ta))

    if len(cands) < ANCHOR_CAP:
        raise SystemExit(f"SYS-273: only {len(cands)} hard splice candidates (need {ANCHOR_CAP})")
    drawn = random.Random(SEED).sample(cands, ANCHOR_CAP)
    hard_list = []
    for eid, sa, sb, topic in drawn:
        ra, rb = rows_by_id[sa], rows_by_id[sb]
        hard_list.append({
            "item_id": f"hard_splice|{eid}|{sa}+{sb}",
            "label": "mixed",
            "rule": "hard_splice",
            "topic": topic,
            "item": {"entity": names[eid], "members": [te.panel_article(ra), te.panel_article(rb)]},
        })
    ops_list = [{
        "item_id": a.item_id,
        "label": a.label,
        "rule": a.rule,
        "item": ops_items[a.item_id],
    } for a in ops_anchors]
    data = {
        "seed_ops57": SEED_OPS57,
        "seed_hard": SEED,
        "hard_candidates": len(cands),
        "hard_entities": len({c[0] for c in cands}),
        "ops57": ops_list,
        "hard_splices": hard_list,
    }
    os.makedirs(te.OUT_DIR, exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(path + ".tmp", path)
    return data


def _replay_today_dev_b(atoms):
    from newscrawler.core import event_judge, timeline_build

    class NoCalls:
        name, priced = "stub", False

        def __getattr__(self, item):
            raise RuntimeError(f"cache miss on today replay: {item}")

    tmp = tempfile.mkdtemp(prefix="r20_replay_")
    try:
        for fname in (r16.DS_CACHE, r16.R12_PAIR_CACHE):
            shutil.copy(os.path.join(te.OUT_DIR, fname), os.path.join(tmp, fname))
        store = r16.FileStore(
            os.path.join(tmp, r16.DS_CACHE),
            seeds=(os.path.join(tmp, r16.R12_PAIR_CACHE),),
        )
        judge = event_judge.PairJudge(NoCalls(), store, lambda *a: None, cap=0.0, spent=0.0, usage_prefix="eval:")
        return timeline_build._judged_moments(atoms, judge)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _excluded_keys() -> Set[str]:
    r17 = json.load(open(os.path.join(te.OUT_DIR, "r17_case_regrade_dev_b.json"), encoding="utf-8"))
    r18 = json.load(open(os.path.join(te.OUT_DIR, "r18_case_check.json"), encoding="utf-8"))
    r16_rep = json.load(open(os.path.join(te.OUT_DIR, "r16_glm_pair_judge_dev_b.json"), encoding="utf-8"))
    used17 = {r11._sid_key(m["sids"]) for m in r17["moments"]}
    used18 = {m["key"] for m in r18["moments"]}
    used19 = {
        r11._sid_key(p[side])
        for p in r16_rep["ac3"]["pairs"]
        for side in ("glm", "deepseek")
        if len(p[side]) >= 2
    }
    return used17 | used18 | used19


def _grade_purity(arm_name: str, moments, rows_by_id, entity_of, names, panel: GuardedPanel,
                  guide_prefix: str, excluded: Set[str]) -> dict:
    from newscrawler.core import judge_panel as jp

    non_single = []
    for m in moments:
        sids = tuple(sorted({a.sitemap_id for at in m for a in at.articles}))
        if len(sids) >= 2:
            key = r11._sid_key(sids)
            if key not in excluded:
                non_single.append((key, sids))
    non_single.sort(key=lambda x: x[0])
    sample = random.Random(SEED).sample(non_single, min(SAMPLE, len(non_single)))
    items = {}
    for key, sids in sample:
        arts = sorted((rows_by_id[s] for s in sids), key=lambda r: (r.published_at, r.sitemap_id))
        items[f"{guide_prefix}full|{key}"] = {
            "entity": r11._moment_entity(sids, entity_of, names),
            "members": [te.panel_article(r) for r in arts],  # EVERY member shown (no 8-article cut)
        }
    panel.kind = f"{arm_name}_purity"
    verdicts, unjudged, stopped = _judge_all_parallel(panel, items, WORKERS)
    rows_out = []
    for key, sids in sample:
        pkey = f"{guide_prefix}full|{key}"
        v = verdicts.get(pkey)
        if v is None:
            continue
        per_j = {
            j.name: (jp.parse_answer(panel.task, panel.cache.get((j.name, pkey))) or "unparseable")
            for j in panel.judges
        }
        rows_out.append({
            "key": key,
            "n": len(sids),
            "sids": list(sids),
            "entity": items[pkey]["entity"],
            "verdict": v.label,
            "judges": per_j,
            "headlines": [m["date"] + " " + m["headline"] for m in items[pkey]["members"][:8]],
        })
    n = len(rows_out)
    pure = sum(r["verdict"] == "pure" for r in rows_out)
    lb = round(r5g.wilson_lower(pure, n), 4) if n else 0.0
    judge_rates = {
        j.name: {"pure": sum(r["judges"].get(j.name) == "pure" for r in rows_out),
                 "rate": round(sum(r["judges"].get(j.name) == "pure" for r in rows_out) / n, 4) if n else 0.0}
        for j in panel.judges
    }
    by_size = {}
    for lo, hi, lbl in ((2, 2, "2"), (3, 4, "3-4"), (5, 9, "5-9"), (10, 10 ** 6, "10+"),
                        (10, 29, "10-29"), (30, 10 ** 6, "30+")):
        sub = [r for r in rows_out if lo <= r["n"] <= hi]
        by_size[lbl] = [sum(r["verdict"] == "pure" for r in sub), len(sub)]
    print(f"{arm_name} purity (every member shown): {pure}/{n} ({pure / max(1, n):.3f}), "
          f"one-sided 95% Wilson LB {lb:.4f} (bar {PURITY_BAR:.2f}); pool {len(non_single)} unseen", flush=True)
    for jname, jr in judge_rates.items():
        print(f"  {jname}: {jr['pure']}/{n} ({jr['rate']:.3f})", flush=True)
    print(f"  by size [pure, n]: {by_size}", flush=True)
    return {
        "pool": len(non_single),
        "sampled": len(sample),
        "graded": n,
        "pure": pure,
        "rate": round(pure / n, 4) if n else 0.0,
        "wilson_lb": lb,
        "judge_rates": judge_rates,
        "by_size": by_size,
        "unjudged": len(unjudged),
        "stopped": stopped,
        "complete": n == len(sample) and len(sample) == SAMPLE and not unjudged and not stopped,
        "rows": rows_out,
    }


def _grade_splits(arm_name: str, moments, rows_by_id, entity_of, names, panel: GuardedPanel,
                  guide_prefix: str) -> dict:
    from newscrawler.core import event_card, event_moments as em

    row_info = []
    for m in moments:
        sids = tuple(sorted({a.sitemap_id for at in m for a in at.articles}))
        key = r11._sid_key(sids)
        times = [rows_by_id[s].published_at for s in sids]
        v = np.asarray(event_card.medoid(m).centroid, dtype=np.float64)
        norm = float(np.linalg.norm(v))
        v = v / norm if norm > 0 else v
        eids = sorted({e for s in sids for e in entity_of.get(s, ())})
        row_info.append((key, sids, min(times), max(times), v, eids))

    by_ent: Dict[int, List[int]] = {}
    timeline_rows: List[Tuple[int, str, int]] = []
    for idx, info in enumerate(row_info):
        for eid in info[5]:
            by_ent.setdefault(eid, []).append(idx)
            timeline_rows.append((eid, info[0], idx))
    timeline_rows.sort()

    sample = random.Random(SEED).sample(timeline_rows, min(SAMPLE, len(timeline_rows)))
    neighbors_of: List[List[Tuple[int, float]]] = []
    for eid, _, idx in sample:
        _, _, sa, ea, va, _ = row_info[idx]
        cands = []
        for j in by_ent[eid]:
            if j == idx:
                continue
            _, _, sb, eb, vb, _ = row_info[j]
            if max(sb - ea, sa - eb) <= timedelta(hours=em.GAP_HOURS) and max(ea, eb) - min(sa, sb) <= timedelta(days=em.SPAN_DAYS):
                cands.append((float(va @ vb), row_info[j][0], j))
        cands.sort(key=lambda t: (-t[0], t[1]))
        neighbors_of.append([(j, sim) for sim, _, j in cands[:TOP_NEIGHBORS]])

    # Judge up to 3 neighbors per row in 3 rounds so a row already confirmed split skips remaining neighbors
    panel.kind = f"{arm_name}_splits"
    union_verdicts: Dict[str, str] = {}
    all_unjudged: List[str] = []
    stopped_any: Optional[str] = None
    row_split = [False] * len(sample)

    for rank in range(TOP_NEIGHBORS):
        batch = {}
        row_ukeys: Dict[int, str] = {}
        for r_i, ((eid, _, idx), nbs) in enumerate(zip(sample, neighbors_of)):
            if row_split[r_i] or rank >= len(nbs):
                continue
            j, _ = nbs[rank]
            u_sids = tuple(sorted(set(row_info[idx][1]) | set(row_info[j][1])))
            ukey = f"{guide_prefix}split|{eid}|{r11._sid_key(u_sids)}"
            row_ukeys[r_i] = ukey
            if ukey not in union_verdicts and ukey not in batch:
                arts = sorted((rows_by_id[s] for s in u_sids), key=lambda r: (r.published_at, r.sitemap_id))
                batch[ukey] = {"entity": names[eid], "members": [te.panel_article(r) for r in arts]}
        if batch:
            v, u, s = _judge_all_parallel(panel, batch, WORKERS)
            for k, val in v.items():
                union_verdicts[k] = val.label
            all_unjudged.extend(u)
            if s and not stopped_any:
                stopped_any = s
        for r_i, ukey in row_ukeys.items():
            if union_verdicts.get(ukey) == "pure":
                row_split[r_i] = True
        if stopped_any:
            break

    rows_out = []
    incomplete_rows = 0
    for r_i, ((eid, key, idx), nbs) in enumerate(zip(sample, neighbors_of)):
        u_records = []
        row_missing = False
        for j, sim in nbs:
            u_sids = tuple(sorted(set(row_info[idx][1]) | set(row_info[j][1])))
            ukey = f"{guide_prefix}split|{eid}|{r11._sid_key(u_sids)}"
            lbl = union_verdicts.get(ukey)
            if lbl is None and not row_split[r_i]:
                row_missing = True
            u_records.append({
                "neighbor_key": row_info[j][0],
                "neighbor_n": len(row_info[j][1]),
                "cosine": round(sim, 4),
                "union_n": len(u_sids),
                "verdict": lbl,
            })
            if lbl == "pure":
                break
        if row_missing:
            incomplete_rows += 1
        rows_out.append({
            "entity": names[eid],
            "entity_id": eid,
            "key": key,
            "n": len(row_info[idx][1]),
            "neighbors_found": len(nbs),
            "split": row_split[r_i],
            "unions": u_records,
            "headline": rows_by_id[row_info[idx][1][0]].title,
        })

    n = len(sample)
    splits = sum(row_split)
    rate = splits / n if n else 0.0
    ci_lo, ci_hi = r16.wilson(splits, n, Z_TWO_SIDED_95)
    lb95, ub95 = r16.wilson(splits, n)
    has_nb = sum(bool(nbs) for nbs in neighbors_of)
    material = "MATERIAL" if rate > SPLIT_MATERIAL else "LOW"
    print(f"{arm_name} split rate: {splits}/{n} ({rate:.3f}), 95% Wilson CI [{ci_lo:.4f}, {ci_hi:.4f}] "
          f"(one-sided LB {lb95:.4f}, UB {ub95:.4f}); {has_nb}/{n} had >=1 neighbor, "
          f"{len(union_verdicts)} unique unions judged", flush=True)
    print(material, flush=True)
    return {
        "timeline_rows": len(timeline_rows),
        "sampled": n,
        "has_neighbor": has_nb,
        "unique_unions_judged": len(union_verdicts),
        "splits": splits,
        "split_rate": round(rate, 4),
        "wilson_95_ci": [round(ci_lo, 4), round(ci_hi, 4)],
        "wilson_95_one_sided": [round(lb95, 4), round(ub95, 4)],
        "status": material,
        "incomplete_rows": incomplete_rows,
        "unjudged": len(all_unjudged),
        "stopped": stopped_any,
        "complete": n == SAMPLE and not incomplete_rows and not all_unjudged and not stopped_any,
        "rows": rows_out,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-273: entity timeline case-unit research on dev B.")
    parser.add_argument("--dev-b", action="store_true", help="run on dev B")
    if not parser.parse_args().dev_b:
        raise SystemExit("pass --dev-b")

    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from newscrawler.core import event_judge, judge_panel as jp, timeline_build
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL, TIMELINE_DAILY_COST_LIMIT_USD
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )

    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    if not api_key:
        raise SystemExit("SYS-273 needs OPENAI_API_KEY (SumoPod)")
    base_url = os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL
    ds_model = os.environ.get("OPENAI_MODEL") or OPENAI_MODEL
    glm_model = te.panel_script().GLM_JUDGE

    guide_abs = os.path.join(te.ROOT, CASE_GUIDE_PATH)
    guide_bytes = open(guide_abs, "rb").read()
    guide_sha256 = hashlib.sha256(guide_bytes).hexdigest()
    guide_text = guide_bytes.decode("utf-8")
    guide_prefix = f"case:{guide_sha256[:12]}|"

    db = te.client()
    os.makedirs(te.OUT_DIR, exist_ok=True)
    with te.exclusive_run("timeline_r20", te.OUT_DIR):
        usage_ds = SQLAlchemyKnowledgeDataSource(db)
        ledger = r16.Ledger(os.path.join(te.OUT_DIR, SPEND_FILE))
        start_spend = ledger.total()
        guard = BudgetGuard(ledger, MAX_USD)

        cache_path = os.path.join(te.OUT_DIR, PANEL_CACHE_FILE)
        panel_cache: dict = {}
        if os.path.exists(cache_path):
            rows, torn = te.read_jsonl(cache_path)
            te.warn_torn(cache_path, torn)
            for row in rows:
                panel_cache[(row["judge"], row["key"])] = row["reply"]
        cache_write_lock = threading.Lock()

        def remember(judge: str, key: str, reply: str) -> None:
            with cache_write_lock:
                with open(cache_path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps({"judge": judge, "key": key, "reply": reply}, ensure_ascii=False) + "\n")

        judges = [
            Patient(OpenAICompatProvider(ds_model, api_key, base_url, timeout_s=120, max_tokens=1000,
                                         reasoning_effort="none")),
            Patient(OpenAICompatProvider(glm_model, api_key, base_url, timeout_s=120, max_tokens=1000,
                                         reasoning_effort="low")),
        ]
        case_task = jp.Task("moment_case", ("pure", "mixed"), "mixed", CASE_GUIDE_PATH, _case_moment_prompt)
        panel = GuardedPanel(case_task, judges, usage_ds, guard, "ac1", guide_text, panel_cache, remember)

        snap = r16.dev_b_snapshot(db)
        canon = [r16._row(d) for d in snap["canon"]]
        rows_by_id = {r.sitemap_id: r for r in canon}
        entity_of = {int(k): v for k, v in snap["entity_of"].items()}
        names = {int(k): v for k, v in snap["names"].items()}
        _, vecs = r16._encoder_and_vecs()
        atoms = r16.atoms_of(canon, vecs)
        r16.apply_fast_medoid()

        # ---- AC1: calibration & freeze of moment_case_guide.md
        anchors_data = _build_or_load_anchors(db, snap)
        all_anchors = anchors_data["ops57"] + anchors_data["hard_splices"]
        anchor_items = {guide_prefix + a["item_id"]: a["item"] for a in all_anchors}
        print(f"AC1: guide {CASE_GUIDE_PATH} sha256 {guide_sha256}", flush=True)
        print(f"AC1: grading {len(all_anchors)} anchors (100 pure syndicated, 100 >7d splices, "
              f"100 <=7d hard splices from {anchors_data['hard_candidates']} dev B pairs)...", flush=True)
        v_ac1, u_ac1, s_ac1 = _judge_all_parallel(panel, anchor_items, WORKERS)

        def _summary_kind(rows_k):
            judged = [a for a in rows_k if (guide_prefix + a["item_id"]) in v_ac1]
            mixed = sum(v_ac1[guide_prefix + a["item_id"]].label == "mixed" for a in judged)
            per_j = {
                j.name: sum(jp.parse_answer(case_task, panel.cache.get((j.name, guide_prefix + a["item_id"]))) == "mixed"
                            for a in judged)
                for j in judges
            }
            called_pure = [
                {
                    "id": a["item_id"],
                    "entity": a["item"]["entity"],
                    "judges": {
                        j.name: jp.parse_answer(case_task, panel.cache.get((j.name, guide_prefix + a["item_id"])))
                        for j in judges
                    },
                    "headlines": [m["date"] + " " + m["headline"] for m in a["item"]["members"]],
                }
                for a in judged if v_ac1[guide_prefix + a["item_id"]].label == "pure"
            ]
            return {"n": len(judged), "mixed": mixed, "per_judge_mixed": per_j, "called_pure": called_pure}

        pure_rows = [a for a in anchors_data["ops57"] if a["label"] == "pure"]
        easy_rows = [a for a in anchors_data["ops57"] if a["label"] == "mixed"]
        hard_rows = anchors_data["hard_splices"]
        ac1_pure = _summary_kind(pure_rows)
        ac1_easy = _summary_kind(easy_rows)
        ac1_hard = _summary_kind(hard_rows)

        print(f"AC1: pure copy groups called mixed {ac1_pure['mixed']}/{ac1_pure['n']} (bar <= 10/100); "
              f"judges {ac1_pure['per_judge_mixed']}", flush=True)
        print(f"AC1: easy splices (>7d) called mixed {ac1_easy['mixed']}/{ac1_easy['n']} (bar >= 90/100); "
              f"judges {ac1_easy['per_judge_mixed']}", flush=True)
        print(f"AC1: hard splices (<=7d) called mixed {ac1_hard['mixed']}/{ac1_hard['n']} (bar >= 90/100); "
              f"judges {ac1_hard['per_judge_mixed']}", flush=True)
        for kind_name, res in (("easy_splice", ac1_easy), ("hard_splice", ac1_hard)):
            if res["called_pure"]:
                print(f"AC1 {kind_name} called pure ({len(res['called_pure'])}):", flush=True)
                for item in res["called_pure"]:
                    print(f"  {item['id']} [{item['entity']}]: " + " | ".join(item["headlines"]), flush=True)

        ac1_pass = (
            not u_ac1 and not s_ac1
            and ac1_pure["n"] == ANCHOR_CAP and ac1_pure["mixed"] <= 10
            and ac1_easy["n"] == ANCHOR_CAP and ac1_easy["mixed"] >= 90
            and ac1_hard["n"] == ANCHOR_CAP and ac1_hard["mixed"] >= 90
        )
        print(f"AC1 {'PASS' if ac1_pass else 'FAIL'}", flush=True)
        if not ac1_pass:
            te.write_report(REPORT_FILE, {
                "guide_path": CASE_GUIDE_PATH, "guide_sha256": guide_sha256,
                "ac1": {"passed": False, "pure": ac1_pure, "easy_splices": ac1_easy, "hard_splices": ac1_hard,
                        "unjudged": len(u_ac1), "stopped": s_ac1},
                "spend_usd": round(ledger.total(), 6),
            })
            return 1

        # ---- AC2 & AC3: replay today's dev B formation ($0)
        print("Replaying today's DeepSeek dev B formation from r16/r12 caches ($0)...", flush=True)
        today_run = _replay_today_dev_b(atoms)
        if today_run.stopped:
            raise SystemExit(f"today dev B replay stopped unexpectedly: {today_run.stopped}")
        print(f"Today's arm: {len(today_run.moments)} moments ({len(today_run.judgments)} judgments)", flush=True)

        excluded = _excluded_keys()
        ac2 = _grade_purity("AC2_occurrence", today_run.moments, rows_by_id, entity_of, names,
                            panel, guide_prefix, excluded)
        ac3 = _grade_splits("AC3_occurrence", today_run.moments, rows_by_id, entity_of, names, panel, guide_prefix)

        # ---- AC4: conditional case-level pair guide arm
        ac4: dict = {"status": "SKIPPED"}
        recommended = "occurrence" if (ac2["complete"] and ac2["wilson_lb"] >= PURITY_BAR) else "none"
        if ac3["status"] == "MATERIAL":
            pair_guide_bytes = open(os.path.join(te.ROOT, CASE_PAIR_GUIDE_PATH), "rb").read()
            pair_guide_sha256 = hashlib.sha256(pair_guide_bytes).hexdigest()
            pair_guide_text = pair_guide_bytes.decode("utf-8")
            case_store = CaseFileStore(os.path.join(te.OUT_DIR, CASE_PAIR_CACHE_FILE))
            ds_pair_provider = Patient(OpenAICompatProvider(
                ds_model, api_key, base_url, timeout_s=30,
                max_tokens=event_judge.MAX_OUTPUT_TOKENS, reasoning_effort="none",
            ))
            form_cap = MAX_USD - FORM_RESERVE_FOR_GRADING_USD
            case_judge = CasePairJudge(ds_pair_provider, case_store, usage_ds, guard, pair_guide_text, form_cap)
            print(f"AC4: forming dev B with {CASE_PAIR_GUIDE_PATH} (sha256 {pair_guide_sha256}, "
                  f"cap ${form_cap:.2f})...", flush=True)
            case_run = timeline_build._judged_moments(atoms, case_judge)
            total_pairs_asked = len(case_judge.asked_keys)
            total_pair_usd = sum(case_store.usd(k) for k in case_judge.asked_keys)
            usd_per_article_canon = total_pair_usd / len(canon)
            usd_day_canon = usd_per_article_canon * DAILY_ARTICLES
            usd_per_article_central = total_pair_usd / snap["central_rows"]
            usd_day_central = usd_per_article_central * DAILY_ARTICLES
            cost_line = "WITHIN" if usd_day_canon <= TIMELINE_DAILY_COST_LIMIT_USD else "OVER"
            print(f"AC4 formation: {len(case_run.moments)} moments, {total_pairs_asked} pairs asked "
                  f"({case_judge.calls} new calls this run), ${total_pair_usd:.4f} pair spend"
                  + (f"; STOPPED: {case_run.stopped}" if case_run.stopped else ""), flush=True)
            print(f"AC4 cost/day (SYS-270 scaling over {len(canon)} copy groups): "
                  f"${usd_per_article_canon:.6f}/art x {DAILY_ARTICLES} = ${usd_day_canon:.4f}/day "
                  f"({total_pairs_asked / len(canon):.3f} calls/art; over {snap['central_rows']} central rows: "
                  f"${usd_day_central:.4f}/day) vs ${TIMELINE_DAILY_COST_LIMIT_USD:.2f}: {cost_line}", flush=True)

            ac4_purity = _grade_purity("AC4_case", case_run.moments, rows_by_id, entity_of, names,
                                       panel, guide_prefix, excluded)
            ac4_splits = _grade_splits("AC4_case", case_run.moments, rows_by_id, entity_of, names,
                                       panel, guide_prefix)
            ac4 = {
                "status": "RAN",
                "pair_guide_path": CASE_PAIR_GUIDE_PATH,
                "pair_guide_sha256": pair_guide_sha256,
                "moments": len(case_run.moments),
                "stopped": case_run.stopped,
                "pairs_asked": total_pairs_asked,
                "new_calls_this_run": case_judge.calls,
                "formation_pair_usd": round(total_pair_usd, 6),
                "calls_per_canon": round(total_pairs_asked / len(canon), 4),
                "usd_per_canon": round(usd_per_article_canon, 6),
                "usd_per_day_canon": round(usd_day_canon, 4),
                "usd_per_day_central": round(usd_day_central, 4),
                "cost_line": cost_line,
                "purity": ac4_purity,
                "splits": ac4_splits,
            }
            if not case_run.stopped and ac4_purity["complete"] and ac4_purity["wilson_lb"] >= PURITY_BAR:
                if ac4_splits["split_rate"] < ac3["split_rate"]:
                    recommended = "case"
        else:
            print("AC4: SKIPPED", flush=True)

        total_spend = ledger.total()
        session_spend = total_spend - start_spend
        spend_by_kind = {
            k: round(ledger.total(k), 6)
            for k in ("ac1", "AC2_occurrence_purity", "AC3_occurrence_splits", "ac4_form",
                      "AC4_case_purity", "AC4_case_splits")
        }
        rec_lb = ac4["purity"]["wilson_lb"] if recommended == "case" else (
            ac2["wilson_lb"] if recommended == "occurrence" else 0.0
        )
        complete = ac1_pass and ac2["complete"] and ac3["complete"] and (
            ac3["status"] == "LOW" or (
                not ac4.get("stopped") and ac4["purity"]["complete"] and ac4["splits"]["complete"]
            )
        )
        ok = complete and recommended != "none" and rec_lb >= PURITY_BAR and total_spend <= MAX_USD
        report = {
            "seed_ops57": SEED_OPS57,
            "seed": SEED,
            "guide_path": CASE_GUIDE_PATH,
            "guide_sha256": guide_sha256,
            "snapshot": snap["taken"],
            "canon_rows": len(canon),
            "central_rows": snap["central_rows"],
            "ac1": {"passed": ac1_pass, "pure": ac1_pure, "easy_splices": ac1_easy,
                    "hard_splices": ac1_hard, "unjudged": len(u_ac1), "stopped": s_ac1},
            "ac2": ac2,
            "ac3": ac3,
            "ac4": ac4,
            "recommended_arm": recommended,
            "recommended_purity_lb": rec_lb,
            "complete": complete,
            "spend_usd": round(total_spend, 6),
            "session_spend_usd": round(session_spend, 6),
            "spend_by_kind": spend_by_kind,
            "exit_ok": ok,
        }
        path = te.write_report(REPORT_FILE, report)
        print(f"recommended: {recommended} (purity LB {rec_lb:.4f} vs {PURITY_BAR:.2f}); "
              f"spend ${total_spend:.4f} (this run ${session_spend:.4f}) of <= ${MAX_USD:.2f} "
              f"({spend_by_kind}); usage eval: only; wrote {path}", flush=True)
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
