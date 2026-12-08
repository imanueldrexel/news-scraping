"""SYS-271 (#565): glm-5.3-flash as the timeline's pair judge -- agreement and hard-negative mixing against DeepSeek,
moment purity on dev B, dollars a day.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r16_glm_pair_judge.py --dev-a    # tuning (max_tokens)
    venv\\Scripts\\python.exe scripts/experiments/timeline_r16_glm_pair_judge.py --dev-b    # the bar, once

The production pair judge (`event_judge.PairJudge`, `card_pair_prompt`, its cache key) is used unchanged; only its
provider differs: `glm-5.3-flash` at `reasoning_effort="low"` (OPS-56: under "none" it sometimes reasons without
end) and GLM_MAX_TOKENS, frozen on dev A, against the production `deepseek-v4-flash` (effort "none", 200 tokens).

Dev B: SYS-260's formation (`syndication.collapse`, `event_atoms.build_atoms` at MOMENT_ATOM_CUT,
`timeline_build._judged_moments` = `form_moments_topk` per component, no size cap) runs twice over the same atoms,
once per judge. The draw is a 60-day window that moves every day, so the first run snapshots the canonical rows
(r16_dev_b_snapshot.json) and every rerun forms from that snapshot: the caches then answer every pair again.
- DeepSeek arm: verdicts cached by SYS-266 (r12_pair_cache.jsonl, read only) are reused; new ones go to
  r16_ds_pair_cache.jsonl. Every pair it asked is kept with its two branches.
- AC1/AC2: SEED draws 150 `same` + 150 `different` of those pairs (DeepSeek's verdict); GLM answers each once
  (replies, tokens, cut and dollars kept in r16_ac1_replies.jsonl).
- GLM arm: the same formation with GLM as the judge (r16_glm_pair_cache.jsonl).
- AC3: SEED draws 200 of the GLM arm's non-singleton moments. Each is paired with the DeepSeek moment holding most of
  its articles (the lowest key on a tie); a singleton counterpart is pure (one article cannot mix). The frozen
  `moment` panel grades both sides (strict AND; its cache is shared with SYS-260/266, keyed by the article set).
- AC4: AC1's mean dollars per GLM call x SYS-270's pair calls per article x 2,000 + SYS-269's extractor $0.185.

Exit 0 only when >= 99% of AC1's replies parse, none is cut at the cap, the run is complete (both strata full,
neither formation stopped, every sampled moment graded) and the spend over every run is <= MAX_USD. AC2/AC3 print
PASS/FAIL and AC4 WITHIN/OVER without gating the exit. Read-only on prod tables; usage `eval:` only. Writes
reports/timeline_eval/r16_glm_pair_judge_dev_b.json (or _dev_a.json).
"""
import argparse
import json
import math
import os
import random
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r3_atom_cut as r3  # noqa: E402
import timeline_r4_judge as r4  # noqa: E402
import timeline_r5_gates as r5g  # noqa: E402
import timeline_r5_search as r5s  # noqa: E402
import timeline_r10_frames_v2 as r10  # noqa: E402
import timeline_r11_ship_bar as r11  # noqa: E402

SEED = 20261207
PER_STRATUM = 150
MOMENTS = 200
DEV_A_PAIRS = 60
GLM_MODEL = "glm-5.3-flash"
GLM_EFFORT = "low"
GLM_MAX_TOKENS = 1000           # frozen on dev A: 60/60 parse, 0 cut, output max 57 (EXPERIMENTS 2026-12-02)
PARSE_BAR = 0.99
MIXING_UB = 0.05
PAIRED_MARGIN = 0.05
PURITY_LB = 0.80
DAILY_ARTICLES = 2000
TIE_EPS = 1e-9                  # numpy and the original sum floats in another order: closer than this is a tie
EXTRACTOR_USD_DAY = 0.185      # SYS-269 round 2 (EXPERIMENTS 2026-12-01)
MAX_USD = 0.75                  # GLM, the DeepSeek arm and the panel, over every run
DS_FORM_CAP_USD = 0.45          # new DeepSeek calls of the no-cap formation (r12's verdicts are reused)
GLM_FORM_CAP_USD = 0.20
AC1_CAP_USD = 0.03
WORKERS = 8
Z = 1.6448536269514722          # one-sided 95%
R12_PAIR_CACHE = "r12_pair_cache.jsonl"
R15 = "r15_mention_moments_dev_b.json"
SNAPSHOT = "r16_dev_b_snapshot.json"
SPEND = "r16_spend.jsonl"
DS_CACHE = "r16_ds_pair_cache.jsonl"
GLM_CACHE = "r16_glm_pair_cache.jsonl"
AC1_REPLIES = "r16_ac1_replies.jsonl"


# ---------------------------------------------------------------------------------------------- pure parts

def wilson(k: int, n: int, z: float = Z) -> Tuple[float, float]:
    """The Wilson interval of k/n at z (each side one-sided 95% at the default z)."""
    if n <= 0:
        return 0.0, 1.0
    p = k / n
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - spread) / (1 + z * z / n)), min(1.0, (centre + spread) / (1 + z * z / n))


def paired_diff_upper(a: int, b: int, c: int, d: int, z: float = Z) -> float:
    """Upper bound of p1 - p2 for paired binaries (Newcombe 1998, method 10): a = both pure, b = only arm 1 pure,
    c = only arm 2 pure, d = neither; p1 = (a + b) / n, p2 = (a + c) / n."""
    n = a + b + c + d
    if n == 0:
        return 1.0
    p1, p2 = (a + b) / n, (a + c) / n
    l1, u1 = wilson(a + b, n, z)
    l2, u2 = wilson(a + c, n, z)
    den = (a + b) * (c + d) * (a + c) * (b + d)
    phi = (a * d - b * c) / math.sqrt(den) if den > 0 else 0.0
    eps = math.sqrt(max(0.0, (u1 - p1) ** 2 - 2 * phi * (u1 - p1) * (p2 - l2) + (p2 - l2) ** 2))
    return min(1.0, p1 - p2 + eps)


def fast_medoid(atoms, original):
    """`event_card.medoid` with the n x n cosine distances in numpy: the same atom, ties to the first. The pure-Python
    original is O(n^2 d) per call and ran 600M generator steps in 240 s on dev B's 1,197-atom component (EXPERIMENTS
    2026-12-02); any atom whose numpy sum is within TIE_EPS of the least is re-scored with the original's own
    arithmetic, so a float-order difference cannot move the pick."""
    if not atoms:
        raise ValueError("a branch card needs at least one atom")
    if len(atoms) < 3:
        return original(atoms)
    m = np.asarray([a.centroid for a in atoms], dtype=np.float64)
    norms = np.linalg.norm(m, axis=1)
    unit = m / np.where(norms == 0, 1.0, norms)[:, None]
    dist = 1.0 - unit @ unit.T
    dist[norms == 0, :] = 1.0
    dist[:, norms == 0] = 1.0
    np.fill_diagonal(dist, 0.0)
    sums = dist.sum(axis=1)
    from newscrawler.core import event_card
    close = np.flatnonzero(sums <= sums.min() + TIE_EPS)
    if len(close) == 1:
        return atoms[int(close[0])]
    # near-ties: the original's key (its sum over the WHOLE branch, own arithmetic), first atom wins
    return min((atoms[i] for i in close),
               key=lambda a: sum(event_card._cosine_distance(a.centroid, o.centroid) for o in atoms if o is not a))


def apply_fast_medoid() -> None:
    """Swap `event_card.medoid` (also what `build_card` and `pair_key` call) for `fast_medoid`, after proving on real
    branches that it returns the original's atom; raises on the first difference."""
    from newscrawler.core import event_card
    original = event_card.medoid
    event_card.medoid = lambda atoms: fast_medoid(atoms, original)
    event_card._r16_original_medoid = original


def check_fast_medoid(atoms, trials: int = 400) -> int:
    """Random branches of 3-40 atoms: the fast pick is the original's. Returns the trials run."""
    from newscrawler.core import event_card
    original = event_card._r16_original_medoid
    rng = random.Random(SEED)
    for t in range(trials):
        branch = rng.sample(atoms, rng.randint(3, min(40, len(atoms))))
        if t % 20 == 0:                        # exact ties: a duplicated atom must resolve to the first, as before
            branch = branch + [branch[0]]
        if event_card.medoid(branch) is not original(branch):
            raise SystemExit(f"SYS-271: fast medoid differs from event_card.medoid on trial {t} "
                             f"({len(branch)} atoms); not running")
    return trials


def counterpart(sids: Sequence[int], moment_of: Dict[int, Tuple[int, ...]]) -> Tuple[int, ...]:
    """The other arm's moment holding most of `sids` (the lowest SYS-260 key on a tie)."""
    counts = Counter(moment_of[s] for s in sids)
    return min(counts, key=lambda m: (-counts[m], r11._sid_key(m)))


def stratified(asked: Dict[tuple, str], per: int, seed: int) -> Tuple[List[tuple], List[tuple]]:
    """`per` keys DeepSeek called `same` and `per` it called `different`, drawn with `seed` from the sorted keys."""
    same = sorted(k for k, v in asked.items() if v == "same")
    diff = sorted(k for k, v in asked.items() if v == "different")
    return (random.Random(seed).sample(same, min(per, len(same))),
            random.Random(seed).sample(diff, min(per, len(diff))))


# ---------------------------------------------------------------------------------------------- stores

class Ledger:
    """Every call's dollars by kind, one jsonl line each, so MAX_USD holds across reruns."""

    def __init__(self, path: str):
        self.path, self.lock = path, threading.Lock()
        self.rows: List[dict] = []
        if os.path.exists(path):
            self.rows, torn = te.read_jsonl(path)
            te.warn_torn(path, torn)

    def add(self, kind: str, model: str, usd: float) -> None:
        with self.lock:
            self.rows.append({"kind": kind, "model": model, "usd": float(usd)})
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(self.rows[-1]) + "\n")

    def total(self, kind: Optional[str] = None) -> float:
        with self.lock:
            return sum(r["usd"] for r in self.rows if kind is None or r["kind"] == kind)


class FileStore:
    """`event_judge.MemoryStore` that survives the process; `seeds` are earlier runs' caches, read only."""

    def __init__(self, path: str, seeds: Sequence[str] = ()):
        self.path, self.lock = path, threading.Lock()
        self.rows: Dict[tuple, str] = {}
        for p in (*seeds, path):
            if os.path.exists(p):
                rows, torn = te.read_jsonl(p)
                te.warn_torn(p, torn)
                self.rows.update({tuple(r["key"]): r["verdict"] for r in rows})

    def get(self, key) -> Optional[str]:
        with self.lock:
            return self.rows.get(tuple(key))

    def put(self, key, verdict: str, model: str) -> None:
        with self.lock:
            self.rows[tuple(key)] = verdict
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"key": list(key), "verdict": verdict, "model": model}) + "\n")


class CountCuts:
    """A provider that counts its replies cut at max_tokens."""

    def __init__(self, inner):
        self.inner, self.name, self.priced = inner, inner.name, inner.priced
        self.cut, self.lock = 0, threading.Lock()

    def complete(self, prompt: str):
        reply = self.inner.complete(prompt)
        if reply.cut_at is not None:
            with self.lock:
                self.cut += 1
        return reply


class Patient:
    """A provider that outlasts SumoPod's dropped connections: PairJudge's own 4 retries (~30 s) did not, and a
    stopped formation leaves the run incomplete (EXPERIMENTS 2026-12-02)."""

    def __init__(self, inner, tries: int = 10, wait_s: float = 30.0):
        self.inner, self.name, self.priced = inner, inner.name, inner.priced
        self.tries, self.wait_s = tries, wait_s

    def complete(self, prompt: str):
        from newscrawler.core.extraction_provider import ProviderTransientError
        for attempt in range(self.tries + 1):
            try:
                return self.inner.complete(prompt)
            except ProviderTransientError as e:
                if attempt == self.tries:
                    raise
                print(f"  {self.name}: {e}; waiting {self.wait_s:.0f}s ({attempt + 1}/{self.tries})", flush=True)
                time.sleep(self.wait_s)


def recording(judge, asked: Dict[tuple, tuple], lock: threading.Lock):
    """`judge` that keeps every pair it answered: key -> (branch x, branch y, verdict)."""
    from newscrawler.core import event_judge

    def call(x, y):
        verdict = judge(x, y)
        key, _ = event_judge.pair_key(x, y)
        with lock:
            asked[key] = (x, y, verdict)
        return verdict
    return call


# ---------------------------------------------------------------------------------------------- data

def _encoder_and_vecs():
    encoder = json.load(open(r5g.R3_REPORT, encoding="utf-8"))["encoder"]
    vecs: Dict[int, Sequence[float]] = {}
    for cache in (r3.load_vec_cache(encoder), r10._load_vec_file(r10.DEV_B_VEC_CACHE)):
        vecs.update(cache)
    return encoder, vecs


def _encode_dev_b(encoder: str):
    def encode(rows):
        model, prefix = r3._load_encoder(encoder)
        out = {}
        for start in range(0, len(rows), 512):
            part = rows[start:start + 512]
            enc = model.encode([f"{prefix}{r.title}. {r.lead}" for r in part], batch_size=32,
                               normalize_embeddings=True, show_progress_bar=False)
            out.update({r.sitemap_id: np.asarray(v, dtype=np.float32) for r, v in zip(part, enc)})
            print(f"  encoded {encoder}: {start + len(part)}/{len(rows)}", flush=True)
        saved = {**r10._load_vec_file(r10.DEV_B_VEC_CACHE), **out}
        ids = np.asarray(sorted(saved), dtype=np.int64)
        np.savez(r10.DEV_B_VEC_CACHE + ".tmp.npz", ids=ids,
                 vecs=np.asarray([saved[int(i)] for i in ids], dtype=np.float32))
        os.replace(r10.DEV_B_VEC_CACHE + ".tmp.npz", r10.DEV_B_VEC_CACHE)
        return out
    return encode


def _row_json(r) -> dict:
    return {"sid": r.sitemap_id, "source": r.source, "published_at": r.published_at.isoformat(), "title": r.title,
            "lead": r.lead, "entities": {str(k): v for k, v in r.entities.items()}}


def _row(d: dict):
    return te.Row(d["sid"], d["source"], datetime.fromisoformat(d["published_at"]), d["title"], "", d["lead"],
                  {int(k): v for k, v in d["entities"].items()})


def dev_b_snapshot(db) -> dict:
    """Dev B's canonical rows after evorg2 and syndication (SYS-260's formation input), read once and kept."""
    path = os.path.join(te.OUT_DIR, SNAPSHOT)
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    from newscrawler.core import event_atoms, syndication, timeline_build
    if not os.path.exists(r10.DEV_B_ENTITIES):
        raise SystemExit(f"no dev B draw at {r10.DEV_B_ENTITIES} (SYS-257)")
    entities = json.load(open(r10.DEV_B_ENTITIES, encoding="utf-8"))["entities"]
    encoder, vecs = _encoder_and_vecs()
    print("loading dev B (central rows with an L1 vector, as SYS-258)...", flush=True)
    rows_by_entity, rows_by_id, event_types = r10.load_dev_b_dataset(db, entities, set(te.l1_vectors()), vecs,
                                                                     _encode_dev_b(encoder))
    rows = event_atoms.filter_evorg2(sorted(rows_by_id.values(), key=lambda r: (r.published_at, r.sitemap_id)),
                                     event_types)
    groups = syndication.collapse([te.syndication_article(r) for r in rows], rule=timeline_build.SYNDICATION_RULE)
    canon = [rows_by_id[g.canonical.sitemap_id] for g in groups]
    keep = {r.sitemap_id for r in canon}
    entity_of: Dict[str, List[int]] = {}
    for eid, (_, erows) in rows_by_entity.items():
        for r in erows:
            if r.sitemap_id in keep:
                entity_of.setdefault(str(r.sitemap_id), []).append(eid)
    snap = {"taken": datetime.now(timezone.utc).isoformat(), "central_rows": len(rows_by_id),
            "after_evorg2": len(rows), "names": {str(e["entity_id"]): e["name"] for e in entities},
            "entity_of": entity_of, "canon": [_row_json(r) for r in canon]}
    os.makedirs(te.OUT_DIR, exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        json.dump(snap, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)
    return snap


def atoms_of(canon, vecs) -> list:
    from newscrawler.core import event_atoms, timeline_build
    missing = [r.sitemap_id for r in canon if r.sitemap_id not in vecs]
    if missing:
        raise SystemExit(f"SYS-271: {len(missing)} snapshot rows have no e5 vector: {missing[:5]}")
    return event_atoms.build_atoms([te.card_article(r) for r in canon], [vecs[r.sitemap_id] for r in canon],
                                   timeline_build.MOMENT_ATOM_CUT, timeline_build.CORPUS_TARGET)


# ---------------------------------------------------------------------------------------------- GLM calls

def glm_provider(api_key: str, base_url: str):
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    return OpenAICompatProvider(GLM_MODEL, api_key, base_url, timeout_s=60, max_tokens=GLM_MAX_TOKENS,
                                reasoning_effort=GLM_EFFORT)


def ask_once(pairs: Dict[tuple, str], provider, replies_path: str, ledger: Ledger, kind: str, cap: float,
             usage) -> Tuple[Dict[tuple, dict], List[str]]:
    """GLM's reply to each prompt, asked once over every run: (replies by key, failures)."""
    from newscrawler.core import event_judge, judge_panel as jp
    from newscrawler.core.extraction_provider import ProviderTransientError
    from newscrawler.core.peak_hours import cost_usd
    done: Dict[tuple, dict] = {}
    if os.path.exists(replies_path):
        rows, torn = te.read_jsonl(replies_path)
        te.warn_torn(replies_path, torn)
        done = {tuple(r["key"]): r for r in rows if r["model"] == provider.name}
    lock, failures = threading.Lock(), []
    ceiling = cost_usd(event_judge.CALL_CEILING_TOKENS, GLM_MAX_TOKENS, model=provider.name)

    def one(key):
        if key in done:
            return
        if ledger.total(kind) + ceiling > cap or ledger.total() + ceiling > MAX_USD:
            with lock:
                failures.append(f"{key}: budget")
            return
        for attempt in range(event_judge.RETRIES + 1):
            try:
                reply = provider.complete(pairs[key])
                break
            except ProviderTransientError as e:
                if attempt == event_judge.RETRIES:
                    with lock:
                        failures.append(f"{key}: {type(e).__name__}: {e}"[:200])
                    return
                time.sleep(2.0 * 2 ** attempt)
        usd = cost_usd(reply.input_tokens, reply.output_tokens, model=provider.name)
        row = {"key": list(key), "model": provider.name, "text": reply.text, "in": reply.input_tokens,
               "out": reply.output_tokens, "cut_at": reply.cut_at, "usd": usd,
               "parsed": jp.parse_answer(jp.EVENT_PAIR, reply.text)}
        ledger.add(kind, provider.name, usd)
        usage.increment_api_call_count(f"eval:{provider.name}", reply.input_tokens, reply.output_tokens, usd)
        with lock:
            done[key] = row
            with open(replies_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        list(pool.map(one, sorted(pairs)))
    return {k: done[k] for k in pairs if k in done}, failures


def reply_stats(replies: Sequence[dict]) -> dict:
    outs = sorted(r["out"] for r in replies)
    n = len(replies)
    return {"n": n, "parsed": sum(r["parsed"] is not None for r in replies),
            "cut": sum(r["cut_at"] is not None for r in replies),
            "out_p50": outs[n // 2] if n else 0, "out_p95": outs[min(n - 1, int(n * 0.95))] if n else 0,
            "out_max": outs[-1] if n else 0, "usd_per_call": (sum(r["usd"] for r in replies) / n) if n else 0.0}


# ---------------------------------------------------------------------------------------------- runs

def run_dev_a(db, api_key: str, base_url: str, usage) -> int:
    """Tuning: GLM at the frozen settings on DEV_A_PAIRS pairs the dev A formation offers (answered `different`
    without a call, so the branches are single atoms); prints parse, cut and output tokens."""
    from newscrawler.core import event_atoms, event_judge, syndication, timeline_build
    encoder, _ = _encoder_and_vecs()
    vecs = r3.load_vec_cache(encoder)
    rows_by_entity, rows_by_id, event_types = r5s.load_dev_dataset(db, te.dev_entities(), vecs)
    rows = event_atoms.filter_evorg2(sorted(rows_by_id.values(), key=lambda r: (r.published_at, r.sitemap_id)),
                                     event_types)
    groups = syndication.collapse([te.syndication_article(r) for r in rows], rule=timeline_build.SYNDICATION_RULE)
    atoms = atoms_of([rows_by_id[g.canonical.sitemap_id] for g in groups], vecs)
    offered: Dict[tuple, str] = {}
    lock = threading.Lock()

    def offer(x, y):
        key, prompt = event_judge.pair_key(x, y)
        with lock:
            offered[key] = prompt
        return "different"

    timeline_build._judged_moments(atoms, offer)
    keys = random.Random(SEED).sample(sorted(offered), min(DEV_A_PAIRS, len(offered)))
    ledger = Ledger(os.path.join(te.OUT_DIR, SPEND))
    replies, failures = ask_once({k: offered[k] for k in keys}, glm_provider(api_key, base_url),
                                 os.path.join(te.OUT_DIR, "r16_dev_a_replies.jsonl"), ledger, "dev_a", 0.02, usage)
    s = reply_stats(list(replies.values()))
    labels = Counter(r["parsed"] for r in replies.values())
    print(f"dev A: {len(atoms)} atoms, {len(offered)} pairs offered, {len(keys)} asked of GLM at effort "
          f"{GLM_EFFORT!r}, max_tokens {GLM_MAX_TOKENS}: {s['parsed']}/{s['n']} parse, {s['cut']} cut; output "
          f"tokens p50 {s['out_p50']} p95 {s['out_p95']} max {s['out_max']}; ${s['usd_per_call']:.7f} a call; "
          f"labels {dict(labels)}", flush=True)
    for f in failures:
        print(f"FAILED {f}", flush=True)
    te.write_report("r16_glm_pair_judge_dev_a.json", {"stats": s, "labels": {str(k): v for k, v in labels.items()},
                                                      "failures": failures, "max_tokens": GLM_MAX_TOKENS})
    return 0 if not failures and s["cut"] == 0 and s["n"] else 1


def run_dev_b(db, api_key: str, base_url: str, usage) -> int:
    from newscrawler.core import event_judge, judge_panel as jp, timeline_build
    from newscrawler.core.constants import OPENAI_MODEL, TIMELINE_DAILY_COST_LIMIT_USD
    from newscrawler.core.extraction_provider import OpenAICompatProvider

    snap = dev_b_snapshot(db)
    canon = [_row(d) for d in snap["canon"]]
    rows_by_id = {r.sitemap_id: r for r in canon}
    entity_of = {int(k): v for k, v in snap["entity_of"].items()}
    names = {int(k): v for k, v in snap["names"].items()}
    _, vecs = _encoder_and_vecs()
    atoms = atoms_of(canon, vecs)
    print(f"dev B snapshot of {snap['taken']}: {snap['central_rows']} central rows, {snap['after_evorg2']} after "
          f"evorg2, {len(canon)} copy groups, {len(atoms)} atoms", flush=True)
    apply_fast_medoid()
    print(f"fast medoid: same atom as event_card.medoid on {check_fast_medoid(atoms)} random branches", flush=True)

    os.makedirs(te.OUT_DIR, exist_ok=True)
    ledger = Ledger(os.path.join(te.OUT_DIR, SPEND))
    print(f"resuming with ${ledger.total():.4f} already spent", flush=True)
    usage_lock = threading.Lock()

    def eval_usage(kind: str):
        def log(model_key: str, inp: int, out: int, usd: float) -> None:
            if not model_key.startswith("eval:"):
                raise ValueError(f"SYS-271: refusing non-eval usage key {model_key!r}")
            ledger.add(kind, model_key, usd)
            with usage_lock:
                usage.increment_api_call_count(model_key, inp, out, usd)
        return log

    incomplete: List[str] = []

    def form(name: str, provider, store, kind: str, cap: float, asked: Optional[dict] = None):
        judge = event_judge.PairJudge(provider, store, eval_usage(kind), cap=cap, spent=ledger.total(kind),
                                      usage_prefix="eval:")
        call = recording(judge, asked, threading.Lock()) if asked is not None else judge
        print(f"{name}: forming moments (${ledger.total(kind):.4f} of ${cap:.2f} spent before)...", flush=True)
        run = timeline_build._judged_moments(atoms, call)
        moments = [tuple(sorted({a.sitemap_id for atom in m for a in atom.articles})) for m in run.moments]
        non_single = sorted((m for m in moments if len(m) >= 2), key=r11._sid_key)
        print(f"  {len(moments)} moments, {len(non_single)} non-singleton, {len(run.judgments)} judgments, "
              f"{judge.calls} new calls ${ledger.total(kind):.4f} over every run"
              + (f"; STOPPED: {run.stopped}" if run.stopped else ""), flush=True)
        if run.stopped:
            incomplete.append(f"{name}: judge stopped: {run.stopped}")
        return moments, non_single, run

    # DeepSeek arm: the production judge
    ds_provider = Patient(OpenAICompatProvider(os.environ.get("OPENAI_MODEL") or OPENAI_MODEL, api_key, base_url,
                                               timeout_s=30, max_tokens=event_judge.MAX_OUTPUT_TOKENS,
                                               reasoning_effort="none"))
    asked: Dict[tuple, tuple] = {}
    ds_store = FileStore(os.path.join(te.OUT_DIR, DS_CACHE), seeds=(os.path.join(te.OUT_DIR, R12_PAIR_CACHE),))
    # One arm at a time: SumoPod dropped connections when both formed at once (16 calls in flight, EXPERIMENTS
    # 2026-12-02)
    ds_moments, ds_non_single, _ = form("DeepSeek arm", ds_provider, ds_store, "ds_form", DS_FORM_CAP_USD, asked)

    # GLM arm: the same atoms, GLM as the pair judge
    glm = Patient(glm_provider(api_key, base_url))
    glm_counted = CountCuts(glm)
    glm_moments, glm_non_single, _ = form("GLM arm", glm_counted, FileStore(os.path.join(te.OUT_DIR, GLM_CACHE)),
                                          "glm_form", GLM_FORM_CAP_USD)
    print(f"  GLM arm: {glm_counted.cut} new replies cut at max_tokens (read as unsure)", flush=True)

    # AC1 / AC2: GLM on a stratified draw of the pairs DeepSeek answered
    same_keys, diff_keys = stratified({k: v for k, (_, _, v) in asked.items()}, PER_STRATUM, SEED)
    for label, got in (("same", same_keys), ("different", diff_keys)):
        if len(got) < PER_STRATUM:
            incomplete.append(f"AC1: only {len(got)} pairs DeepSeek called {label} (need {PER_STRATUM})")
    prompts = {k: event_judge.pair_key(asked[k][0], asked[k][1])[1] for k in same_keys + diff_keys}
    print(f"AC1: GLM ({GLM_MODEL}, effort {GLM_EFFORT!r}, max_tokens {GLM_MAX_TOKENS}) on {len(same_keys)} same + "
          f"{len(diff_keys)} different DeepSeek pairs (seed {SEED})...", flush=True)
    replies, failures = ask_once(prompts, glm, os.path.join(te.OUT_DIR, AC1_REPLIES), ledger, "glm_ac1",
                                 AC1_CAP_USD, usage)
    incomplete += [f"AC1: {f}" for f in failures]
    stats = reply_stats(list(replies.values()))
    glm_label = {k: (r["parsed"] or "unsure") for k, r in replies.items()}
    agree = sum(glm_label[k] == asked[k][2] for k in glm_label)
    parse_rate = stats["parsed"] / stats["n"] if stats["n"] else 0.0
    print(f"AC1: {stats['parsed']}/{stats['n']} replies parse ({parse_rate:.3f}, bar {PARSE_BAR}), {stats['cut']} cut "
          f"at max_tokens; output tokens p50 {stats['out_p50']} p95 {stats['out_p95']} max {stats['out_max']}",
          flush=True)
    print(f"AC1: GLM agrees with DeepSeek on {agree}/{len(glm_label)} ({agree / max(1, len(glm_label)):.3f}); "
          f"${stats['usd_per_call']:.7f} per GLM call", flush=True)
    confusion = {lab: dict(Counter(glm_label[k] for k in keys if k in glm_label))
                 for lab, keys in (("same", same_keys), ("different", diff_keys))}
    print(f"     DeepSeek same -> GLM {confusion['same']}; DeepSeek different -> GLM {confusion['different']}",
          flush=True)
    n_diff = sum(k in glm_label for k in diff_keys)
    mixed = sum(glm_label.get(k) == "same" for k in diff_keys)
    mixing_ub = jp.wilson_upper(mixed, n_diff) if n_diff else 1.0
    n_same = sum(k in glm_label for k in same_keys)
    recall = sum(glm_label.get(k) == "same" for k in same_keys) / n_same if n_same else 0.0
    ac2 = n_diff >= PER_STRATUM and mixing_ub <= MIXING_UB
    print(f"AC2: GLM calls `same` {mixed}/{n_diff} of DeepSeek's `different` pairs, one-sided Wilson 95% UB "
          f"{mixing_ub:.4f} (bar {MIXING_UB}); recall on DeepSeek's `same` {recall:.3f} (not gated)", flush=True)
    print(f"AC2 {'PASS' if ac2 else 'FAIL'}", flush=True)

    # AC3: 200 GLM moments, each against the DeepSeek moment from the same atoms
    ds_of = {s: m for m in ds_moments for s in m}
    sample = random.Random(SEED).sample(glm_non_single, min(MOMENTS, len(glm_non_single)))
    if len(sample) < MOMENTS:
        incomplete.append(f"AC3: only {len(sample)} non-singleton GLM moments (need {MOMENTS})")
    pairs = [(g, counterpart(g, ds_of)) for g in sample]
    to_grade = {m for g, c in pairs for m in (g, c) if len(m) >= 2}
    atom_of = {}
    for a in atoms:
        for art in a.articles:
            atom_of[art.sitemap_id] = a
    items = {r11._sid_key(m): r4._moment_item(r11._moment_entity(m, entity_of, names),
                                              tuple({id(atom_of[s]): atom_of[s] for s in m}.values()), rows_by_id)
             for m in sorted(to_grade, key=r11._sid_key)}
    panel, _ = te.panel(jp.MOMENT, db)
    original = panel.log_usage

    def panel_log(model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-271: refusing non-eval usage key {model_key!r}")
        ledger.add("panel", model_key, usd)
        original(model_key, inp, out, usd)

    panel.log_usage = panel_log
    stop_at = max(0.0, panel.spent + (MAX_USD - ledger.total()) - WORKERS * 0.002)
    print(f"AC3: grading {len(items)} moments ({len(sample)} GLM moments and their DeepSeek counterparts)...",
          flush=True)
    verdicts, unjudged, stopped = te.judge_all_parallel(panel, items, stop_at, WORKERS)
    if unjudged or stopped or len(verdicts) < len(items):
        incomplete.append(f"AC3: moment panel judged {len(verdicts)}/{len(items)} ({len(unjudged)} unjudged"
                          f"{', stopped: ' + stopped if stopped else ''})")
    ds_judge = next(j.name for j in panel.judges if j.name != GLM_MODEL)

    def grades(m) -> Optional[dict]:
        if len(m) < 2:
            return {"strict": "pure", "judges": {}, "singleton": True}
        v = verdicts.get(r11._sid_key(m))
        if v is None:
            return None
        return {"strict": v.label, "singleton": False,
                "judges": {j.name: r11._judge_label(panel.cache.get((j.name, r11._sid_key(m)))) for j in panel.judges}}

    rows_out, cells = [], Counter()
    for g, c in pairs:
        gg, cg = grades(g), grades(c)
        if gg is None or cg is None:
            continue
        d_pure, g_pure = cg["strict"] == "pure", gg["strict"] == "pure"
        cells[("a" if d_pure and g_pure else "b" if d_pure else "c" if g_pure else "d")] += 1
        rows_out.append({"glm": list(g), "deepseek": list(c), "same_moment": g == c, "glm_grade": gg,
                         "deepseek_grade": cg})
    n = len(rows_out)
    a, b, c_, d = (cells[x] for x in "abcd")
    glm_pure, ds_pure = a + c_, a + b
    ub = paired_diff_upper(a, b, c_, d)
    glm_lb = wilson(glm_pure, n)[0] if n else 0.0
    glm_ds_alone = sum(r["glm_grade"]["judges"].get(ds_judge) == "pure" for r in rows_out)
    glm_ds_lb = wilson(glm_ds_alone, n)[0] if n else 0.0

    def disagree(side: str) -> Tuple[int, int]:
        graded = [r[side]["judges"] for r in rows_out if not r[side]["singleton"]]
        return sum(len(set(j.values())) > 1 for j in graded), len(graded)

    g_dis, g_n = disagree("glm_grade")
    d_dis, d_n = disagree("deepseek_grade")
    same_moment = sum(r["same_moment"] for r in rows_out)
    singles = sum(r["deepseek_grade"]["singleton"] for r in rows_out)
    print(f"AC3: {n} paired moments; {same_moment} identical in both arms, {n - same_moment} differ "
          f"({(n - same_moment) / max(1, n):.3f}); {singles} DeepSeek counterparts are one article (pure)", flush=True)
    print(f"AC3: strict-AND pure GLM {glm_pure}/{n} ({glm_pure / max(1, n):.3f}), DeepSeek {ds_pure}/{n} "
          f"({ds_pure / max(1, n):.3f}); paired a={a} b={b} c={c_} d={d}", flush=True)
    print(f"AC3 (a): one-sided 95% UB of DeepSeek - GLM pure share {ub:.4f} (bar {PAIRED_MARGIN})", flush=True)
    print(f"AC3 (b): GLM moments strict-AND pure LB {glm_lb:.4f}, {ds_judge}-alone pure {glm_ds_alone}/{n} LB "
          f"{glm_ds_lb:.4f} (bar {PURITY_LB})", flush=True)
    print(f"AC3: panel judges disagree on {g_dis}/{g_n} GLM moments, {d_dis}/{d_n} graded DeepSeek moments",
          flush=True)
    ac3 = n >= MOMENTS and ub <= PAIRED_MARGIN and glm_lb >= PURITY_LB and glm_ds_lb >= PURITY_LB
    print(f"AC3 {'PASS' if ac3 else 'FAIL'}", flush=True)

    # AC4: dollars a day
    r15 = json.load(open(os.path.join(te.OUT_DIR, R15), encoding="utf-8"))
    pair_calls, articles = sum(m["judged"] for m in r15["moments"]), r15["extraction"]["articles"]
    per_article = pair_calls / articles
    glm_day = stats["usd_per_call"] * per_article * DAILY_ARTICLES
    total_day = glm_day + EXTRACTOR_USD_DAY
    line = "WITHIN" if total_day <= TIMELINE_DAILY_COST_LIMIT_USD else "OVER"
    print(f"AC4: ${stats['usd_per_call']:.7f} a GLM call x {per_article:.3f} pair calls an article (SYS-270: "
          f"{pair_calls}/{articles}) x {DAILY_ARTICLES} = GLM pair judge ${glm_day:.4f} a day + extractor "
          f"${EXTRACTOR_USD_DAY:.3f} = ${total_day:.4f} against ${TIMELINE_DAILY_COST_LIMIT_USD:.2f}", flush=True)
    print(line, flush=True)

    spend = ledger.total()
    ok = (parse_rate >= PARSE_BAR and stats["cut"] == 0 and spend <= MAX_USD and not incomplete)
    report = {
        "seed": SEED, "snapshot": snap["taken"], "atoms": len(atoms), "glm": {"model": GLM_MODEL, "effort": GLM_EFFORT,
                                                                             "max_tokens": GLM_MAX_TOKENS},
        "deepseek_arm": {"moments": len(ds_moments), "non_singleton": len(ds_non_single), "pairs_asked": len(asked)},
        "glm_arm": {"moments": len(glm_moments), "non_singleton": len(glm_non_single), "new_cut": glm_counted.cut},
        "ac1": {**stats, "parse_rate": parse_rate, "agree": agree, "confusion": confusion,
                "replies": [{"key": list(k), "deepseek": asked[k][2], **r} for k, r in sorted(replies.items())]},
        "ac2": {"mixed": mixed, "n": n_diff, "ub": mixing_ub, "recall_same": recall, "passed": ac2},
        "ac3": {"n": n, "cells": {"a": a, "b": b, "c": c_, "d": d}, "glm_pure": glm_pure, "ds_pure": ds_pure,
                "paired_ub": ub, "glm_lb": glm_lb, "glm_ds_alone": glm_ds_alone, "glm_ds_alone_lb": glm_ds_lb,
                "panel_disagree": {"glm": [g_dis, g_n], "deepseek": [d_dis, d_n]}, "identical": same_moment,
                "singleton_counterparts": singles, "passed": ac3, "pairs": rows_out},
        "ac4": {"usd_per_call": stats["usd_per_call"], "pair_calls_per_article": per_article, "glm_day": glm_day,
                "extractor_day": EXTRACTOR_USD_DAY, "total_day": total_day,
                "limit": TIMELINE_DAILY_COST_LIMIT_USD, "line": line},
        "spend_usd": round(spend, 6), "spend_by_kind": {k: round(ledger.total(k), 6)
                                                        for k in ("dev_a", "ds_form", "glm_ac1", "glm_form", "panel")},
        "incomplete": incomplete, "exit_ok": ok}
    path = te.write_report("r16_glm_pair_judge_dev_b.json", report)
    print(f"spend ${spend:.4f} of <= ${MAX_USD:.2f} over every run ({report['spend_by_kind']}); usage eval: only; "
          f"wrote {path}", flush=True)
    for text_ in incomplete:
        print(f"INCOMPLETE {text_}", flush=True)
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-271: glm-5.3-flash as the timeline pair judge.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dev-a", action="store_true", help="tuning on R0's dev draw")
    group.add_argument("--dev-b", action="store_true", help="the bar on SYS-257's dev B draw")
    args = parser.parse_args()

    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    if not api_key:
        raise SystemExit("SYS-271 needs OPENAI_API_KEY (SumoPod)")
    base_url = os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL
    db = te.client()
    os.makedirs(te.OUT_DIR, exist_ok=True)
    with te.exclusive_run("timeline_r16", te.OUT_DIR):
        usage = SQLAlchemyKnowledgeDataSource(db)
        return (run_dev_a if args.dev_a else run_dev_b)(db, api_key, base_url, usage)


if __name__ == "__main__":
    sys.exit(main())
