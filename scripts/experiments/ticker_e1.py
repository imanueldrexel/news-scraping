"""ADR-037 pre-launch gate E1: dev-window precision and recall for the deterministic ticker tagger.

    venv\\Scripts\\python.exe scripts/experiments/ticker_e1.py --dev --seed 20261204

Grades on the Nov 2026 dev window (posted_at 2026-11-01..2026-11-30, 8 fast-lane sources):
- AC3: 150 Tier-A (article, ticker) pairs under strict-AND verdicts from the calibrated
  two-family `ticker` panel -> PRECISION PASS iff one-sided 95% Wilson LB >= 0.95 (<= 2 failures).
  Tier-F precision is also measured and printed (no bar).
- AC4: 200 other (article, ticker) pairs drawn from every listed-company code or multi-word
  alias in headline + lead -> population-weighted recall = tier-A & about / about with its
  95% Wilson interval, misses by tier (L / M / F / none) + Tier-L threshold breakdown,
  RECALL PASS iff recall >= 0.75, E1 PASS / E1 FAIL, and spend <= $1.00.

Read-only on corpus tables; logs LLM usage only as `eval:<model>` in api_usage_log.
"""
import argparse
import collections
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import random
import sys
import threading
from typing import Dict, List, Optional, Sequence, Tuple

import psycopg2
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
_THIS_DIR = Path(__file__).resolve().parent
for _p in (str(_THIS_DIR), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

load_dotenv(REPO_ROOT / ".env")

import ticker_tagger_e1 as tagger  # noqa: E402
from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL  # noqa: E402
from newscrawler.core.extraction_provider import OpenAICompatProvider, ProviderQuotaExhausted  # noqa: E402
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (  # noqa: E402
    SQLAlchemyKnowledgeDataSource,
)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402


FROZEN_GUIDE_PATH = "data/ticker_eval/ticker_guide.md"
FROZEN_GUIDE_SHA256 = "dc825c393690a290d913c1424395647009ff73b4d0351c7225f5caab6ba51a6d"
GLM_JUDGE = "glm-5.3-flash"

DEV_START = 20261101
DEV_END = 20261130
PRECISION_N = 150
RECALL_OTHER_N = 200
TIER_F_N = 50
PRECISION_LB_BAR = 0.95
RECALL_BAR = 0.75
MAX_USD = 1.00
LEAD_CHARS = 600
DEFAULT_WORKERS = 6

OUT_DIR = REPO_ROOT / "reports" / "ticker_eval"
CACHE_PATH = OUT_DIR / "e1_dev_cache.jsonl"
SPEND_PATH = OUT_DIR / "e1_dev_spend.jsonl"


@dataclass(frozen=True)
class PairItem:
    sitemap_id: int
    source: str
    posted_at: int
    ticker: str
    company: str
    headline: str
    lead: str
    tier: str                    # 'A', 'L', 'M', 'F', or 'none'
    l_reason: Optional[str] = None

    @property
    def key(self) -> str:
        return f"{self.sitemap_id}|{self.ticker}"

    @property
    def date_str(self) -> str:
        return f"{self.posted_at // 10000:04d}-{(self.posted_at // 100) % 100:02d}-{self.posted_at % 100:02d}"

    def to_panel_item(self) -> dict:
        return {
            "ticker": self.ticker,
            "company": self.company,
            "date": self.date_str,
            "source": self.source,
            "headline": self.headline,
            "lead": self.lead,
        }


def precision_wilson_lb(k_fail: int, n: int) -> float:
    """One-sided 95% Wilson lower bound for precision when k_fail of n items failed."""
    if n <= 0:
        return 0.0
    return 1.0 - jp.wilson_upper(k_fail, n)


def wilson_interval(k: float, n: float, z: float = 1.96) -> Tuple[float, float]:
    """Two-sided Wilson score interval at z (default 95%: z=1.96)."""
    if n <= 0:
        return 0.0, 0.0
    p = k / n
    denom = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / denom
    spread = z * math.sqrt(max(0.0, p * (1.0 - p) / n + z * z / (4.0 * n * n))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)


def stratified_recall(
    a_tier_a: int,
    n_tier_a: int,
    pop_tier_a: int,
    a_other: int,
    n_other: int,
    pop_other: int,
) -> Tuple[float, float, float, float]:
    """Population-weighted recall `tier-A & about / about` and its 95% Wilson interval via Kish n_eff."""
    if n_tier_a <= 0 or n_other <= 0:
        return 0.0, 0.0, 0.0, 0.0
    w_a = pop_tier_a / n_tier_a
    w_o = pop_other / n_other
    est_a_about = a_tier_a * w_a
    est_o_about = a_other * w_o
    denom = est_a_about + est_o_about
    if denom <= 0:
        return 0.0, 0.0, 0.0, 0.0
    recall = est_a_about / denom
    sum_w2 = a_tier_a * (w_a ** 2) + a_other * (w_o ** 2)
    n_eff = (denom ** 2) / sum_w2 if sum_w2 > 0 else 0.0
    lb, ub = wilson_interval(recall * n_eff, n_eff)
    return recall, lb, ub, n_eff


def _connect_readonly():
    con = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST"),
        port=os.getenv("POSTGRES_DB_PORT"),
        user=os.getenv("POSTGRES_DB_USER"),
        password=os.getenv("POSTGRES_DB_PASS"),
        dbname=os.getenv("POSTGRES_DB_NAME"),
    )
    con.set_session(readonly=True)
    return con


def load_dev_pools(start: int = DEV_START, end: int = DEV_END):
    """Build Tier-A and non-Tier-A headline+lead candidate pools on the Nov 2026 fast-lane corpus."""
    con = _connect_readonly()
    try:
        cur = con.cursor()
        universe = tagger.load_universe(cur)
        cur.execute(
            """
            SELECT s.sitemap_id, s.sources, s.posted_at, s.headline, a.extracted_text
            FROM sitemaps s
            JOIN articles a USING (sitemap_id)
            WHERE s.posted_at BETWEEN %s AND %s
              AND s.sources = ANY(%s)
            ORDER BY s.sitemap_id
            """,
            (start, end, list(tagger.FASTLANE_SOURCES)),
        )
        rows = cur.fetchall()
    finally:
        con.close()

    tier_a_pool: List[PairItem] = []
    other_pool: List[PairItem] = []
    tier_counts: collections.Counter = collections.Counter()

    for sid, src, posted_at, head, body in rows:
        head, body = head or "", body or ""
        lead = " ".join(body.split())[:LEAD_CHARS]
        tiers, l_reasons = tagger._analyze(head, body, universe)
        for t, tr in tiers.items():
            tier_counts[tr] += 1
        hl_cands = tagger.headline_lead_candidates(head, body, universe)
        all_hl = sorted(hl_cands | {t for t, tr in tiers.items() if tr == "A"})
        for t in all_hl:
            tr = tiers.get(t, "none")
            item = PairItem(
                sitemap_id=sid,
                source=src,
                posted_at=posted_at,
                ticker=t,
                company=universe.company_names.get(t, t),
                headline=head,
                lead=lead,
                tier=tr,
                l_reason=l_reasons.get(t),
            )
            if tr == "A":
                tier_a_pool.append(item)
            else:
                other_pool.append(item)

    tier_a_pool.sort(key=lambda x: (x.sitemap_id, x.ticker))
    other_pool.sort(key=lambda x: (x.sitemap_id, x.ticker))
    return len(rows), tier_counts, tier_a_pool, other_pool


def _load_frozen_guide() -> str:
    guide_abs = REPO_ROOT / FROZEN_GUIDE_PATH
    if not guide_abs.exists():
        raise SystemExit(f"SYS-277: missing frozen guide at {guide_abs}")
    raw = guide_abs.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != FROZEN_GUIDE_SHA256:
        raise SystemExit(f"SYS-277: {FROZEN_GUIDE_PATH} sha256 {sha} != frozen {FROZEN_GUIDE_SHA256}")
    return raw.decode("utf-8")


def _load_cache() -> Dict[Tuple[str, str], str]:
    cache: Dict[Tuple[str, str], str] = {}
    if CACHE_PATH.exists():
        with open(CACHE_PATH, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("guide_sha256") != FROZEN_GUIDE_SHA256:
                    continue
                cache[(row["judge"], row["key"])] = row["reply"]
    return cache


def _load_prior_spend() -> float:
    total = 0.0
    if SPEND_PATH.exists():
        with open(SPEND_PATH, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    total += float(json.loads(line).get("usd", 0.0))
    return total


def _judge_pairs(items: Sequence[PairItem], guide: str, workers: int) -> Tuple[Dict[str, jp.Verdict], List[str], Optional[str], float, float]:
    """Judge unique PairItems with the two-family `ticker` panel, thread-safe and budget-capped."""
    if not OPENAI_API_KEY:
        raise SystemExit("SYS-277: OPENAI_API_KEY is required for the judge panel")
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    client = SQLAlchemyClient()
    usage = SQLAlchemyKnowledgeDataSource(client)
    cache = _load_cache()
    prior_spend = _load_prior_spend()
    lock = threading.Lock()
    stop_event = threading.Event()
    stop_reason: List[str] = []

    judges = [
        OpenAICompatProvider(OPENAI_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL),
        OpenAICompatProvider(GLM_JUDGE, OPENAI_API_KEY, OPENAI_BASE_URL, reasoning_effort="low"),
    ]

    # Pre-check budget before creating new calls
    if prior_spend >= MAX_USD:
        return {}, [it.key for it in items], f"spend cap ${MAX_USD:.2f} already reached (${prior_spend:.4f})", 0.0, prior_spend

    session_spend = [0.0]

    def log_usage(api_name: str, in_tok: int, out_tok: int, usd: float) -> None:
        with lock:
            usage.increment_api_call_count(api_name, in_tok, out_tok, usd)
            session_spend[0] += usd
            with open(SPEND_PATH, "a", encoding="utf-8", newline="\n") as sf:
                sf.write(json.dumps({"api_name": api_name, "in": in_tok, "out": out_tok, "usd": usd}) + "\n")
            if prior_spend + session_spend[0] >= MAX_USD and not stop_event.is_set():
                stop_reason.append(f"spend cap ${MAX_USD:.2f}")
                stop_event.set()

    def ask_one(judge, item: PairItem, prompt: str) -> Optional[str]:
        cache_key = (judge.name, item.key)
        with lock:
            if cache_key in cache:
                return cache[cache_key]
        if stop_event.is_set():
            raise jp.NoAnswer("stopped before call")
        try:
            reply = judge.complete(prompt)
        except ProviderQuotaExhausted as e:
            with lock:
                if not stop_event.is_set():
                    stop_reason.append(f"quota ({e.quota})")
                    stop_event.set()
            raise jp.NoAnswer(f"quota ({e.quota})") from e
        except Exception as e:
            raise jp.NoAnswer(f"{judge.name}: {str(e)[:140]}") from e

        usd = jp._cost(judge.name, reply.input_tokens, reply.output_tokens) if judge.priced else 0.0
        log_usage(f"eval:{judge.name}", reply.input_tokens, reply.output_tokens, usd)
        if reply.cut_at is not None:
            raise jp.NoAnswer(f"{judge.name}: cut at max_tokens={reply.cut_at} for {item.key}")
        with lock:
            cache[cache_key] = reply.text
            with open(CACHE_PATH, "a", encoding="utf-8", newline="\n") as cf:
                cf.write(
                    json.dumps(
                        {"judge": judge.name, "key": item.key, "guide_sha256": FROZEN_GUIDE_SHA256, "reply": reply.text},
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        return reply.text

    def eval_item(item: PairItem) -> Tuple[str, Optional[jp.Verdict]]:
        if stop_event.is_set():
            return item.key, None
        prompt = jp.TICKER.prompt(guide, item.to_panel_item())
        answers: Dict[str, Optional[str]] = {}
        try:
            for j in judges:
                raw = ask_one(j, item, prompt)
                answers[j.name] = jp.parse_answer(jp.TICKER, raw)
        except jp.NoAnswer:
            return item.key, None
        return item.key, jp.combine(jp.TICKER, answers)

    unique_items: Dict[str, PairItem] = {}
    for it in items:
        unique_items[it.key] = it

    verdicts: Dict[str, jp.Verdict] = {}
    unjudged: List[str] = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = [pool.submit(eval_item, it) for it in unique_items.values()]
        for fut in as_completed(futs):
            k, v = fut.result()
            if v is None:
                unjudged.append(k)
            else:
                verdicts[k] = v

    total_spent = prior_spend + session_spend[0]
    return verdicts, sorted(unjudged), (stop_reason[0] if stop_reason else None), session_spend[0], total_spent


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dev", action="store_true", required=True, help="run on the Nov 2026 dev window")
    ap.add_argument("--seed", type=int, default=20261204)
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    args = ap.parse_args(argv)

    guide = _load_frozen_guide()
    n_articles, tier_counts, tier_a_pool, other_pool = load_dev_pools()
    tier_f_pool = [p for p in other_pool if p.tier == "F"]

    rng = random.Random(args.seed)
    sample_a = rng.sample(tier_a_pool, min(PRECISION_N, len(tier_a_pool)))
    sample_other = rng.sample(other_pool, min(RECALL_OTHER_N, len(other_pool)))
    sample_f = rng.sample(tier_f_pool, min(TIER_F_N, len(tier_f_pool)))

    print(f"guide: {FROZEN_GUIDE_PATH} sha256={FROZEN_GUIDE_SHA256}")
    print(
        f"dev window {DEV_START}..{DEV_END} ({len(tagger.FASTLANE_SOURCES)} sources): "
        f"{n_articles} articles; all tags {dict(tier_counts)}"
    )
    print(
        f"headline+lead pools: tier-A={len(tier_a_pool)}, other={len(other_pool)} "
        f"(tier-F={len(tier_f_pool)}); draws: A={len(sample_a)}, other={len(sample_other)}, F={len(sample_f)}"
    )

    verdicts, unjudged, stopped, session_usd, total_usd = _judge_pairs(
        sample_a + sample_other + sample_f, guide, args.workers
    )
    if stopped or unjudged:
        print(
            f"INCOMPLETE: {len(verdicts)} judged, {len(unjudged)} unjudged"
            f"{', stopped: ' + stopped if stopped else ''}; "
            f"session ${session_usd:.4f}, cumulative ${total_usd:.4f}; rerun resumes from cache"
        )
        return 2

    # AC3: Tier-A precision & Tier-F precision
    a_not_about = [it for it in sample_a if verdicts[it.key].label == "not_about"]
    n_a = len(sample_a)
    k_fail_a = len(a_not_about)
    prec_a = (n_a - k_fail_a) / n_a
    lb_a = precision_wilson_lb(k_fail_a, n_a)
    prec_pass = lb_a >= PRECISION_LB_BAR

    f_about = [it for it in sample_f if verdicts[it.key].label == "about"]
    f_not_about = [it for it in sample_f if verdicts[it.key].label == "not_about"]
    n_f = len(sample_f)
    prec_f = len(f_about) / n_f if n_f else 0.0
    lb_f = precision_wilson_lb(len(f_not_about), n_f) if n_f else 0.0

    # AC4: Recall on headline+lead candidate universe
    a_about_in_a = n_a - k_fail_a
    other_about = [it for it in sample_other if verdicts[it.key].label == "about"]
    n_o = len(sample_other)
    a_about_in_o = len(other_about)
    recall, rec_lb, rec_ub, n_eff = stratified_recall(
        a_about_in_a, n_a, len(tier_a_pool), a_about_in_o, n_o, len(other_pool)
    )
    rec_pass = recall >= RECALL_BAR

    misses_by_tier = collections.Counter(it.tier for it in other_about)
    misses_by_l_reason = collections.Counter(it.l_reason for it in other_about if it.tier == "L")

    # Tier-L threshold counterfactual (ADR-037 E1 note): what if Tier-L demotion were removed or recap-only?
    l_non_recap_about = sum(1 for it in other_about if it.tier == "L" and it.l_reason != "recap")
    l_all_about = misses_by_tier.get("L", 0)

    e1_pass = prec_pass and rec_pass and total_usd <= MAX_USD

    print("\n=== AC3: Tier-A Precision (strict-AND panel) ===")
    print(
        f"Tier-A: n={n_a}, about={a_about_in_a}, not_about={k_fail_a}, "
        f"precision={prec_a:.4f}, one-sided 95% Wilson LB={lb_a:.4f} (bar >= {PRECISION_LB_BAR:.2f})"
    )
    print("PRECISION PASS" if prec_pass else "PRECISION FAIL")
    print(
        f"Tier-F (no bar): n={n_f}, about={len(f_about)}, not_about={len(f_not_about)}, "
        f"precision={prec_f:.4f}, one-sided 95% Wilson LB={lb_f:.4f}"
    )

    print("\n=== AC4: Recall on headline+lead candidate universe ===")
    print(
        f"Recall = tier-A & about / about = {recall:.4f}, 95% Wilson interval [{rec_lb:.4f}, {rec_ub:.4f}] "
        f"(Kish n_eff={n_eff:.1f}; tier-A about {a_about_in_a}/{n_a} of {len(tier_a_pool)}, "
        f"other about {a_about_in_o}/{n_o} of {len(other_pool)})"
    )
    print(
        f"Misses among 200 other pairs judged about ({a_about_in_o}/{n_o}): "
        f"L={misses_by_tier.get('L', 0)}, M={misses_by_tier.get('M', 0)}, "
        f"F={misses_by_tier.get('F', 0)}, none={misses_by_tier.get('none', 0)}"
    )
    if l_all_about:
        print(
            f"Tier-L misses by sub-rule: {dict(misses_by_l_reason)} "
            f"(non-recap L misses={l_non_recap_about})"
        )
    print("RECALL PASS" if rec_pass else "RECALL FAIL")
    print("E1 PASS" if e1_pass else "E1 FAIL")
    print(f"spend: session ${session_usd:.4f}, cumulative ${total_usd:.4f} (cap <= ${MAX_USD:.2f}, eval:<model>)")

    if a_not_about:
        print("\nTier-A not_about failures:")
        for it in a_not_about[:10]:
            print(f"  {it.sitemap_id} {it.source} {it.ticker}: {it.headline[:95]} [{verdicts[it.key].reason}]")
    if other_about:
        print("\nSample other-pool `about` misses:")
        for it in other_about[:12]:
            print(
                f"  {it.sitemap_id} {it.source} {it.ticker} tier={it.tier}({it.l_reason}): "
                f"{it.headline[:85]} [{verdicts[it.key].reason}]"
            )

    report = {
        "seed": args.seed,
        "guide_path": FROZEN_GUIDE_PATH,
        "guide_sha256": FROZEN_GUIDE_SHA256,
        "window": [DEV_START, DEV_END],
        "n_articles": n_articles,
        "all_tier_counts": dict(tier_counts),
        "pool_sizes": {"tier_a": len(tier_a_pool), "other": len(other_pool), "tier_f": len(tier_f_pool)},
        "ac3": {
            "n": n_a,
            "about": a_about_in_a,
            "not_about": k_fail_a,
            "precision": prec_a,
            "wilson_lb": lb_a,
            "pass": prec_pass,
            "tier_f": {"n": n_f, "about": len(f_about), "not_about": len(f_not_about), "precision": prec_f, "wilson_lb": lb_f},
        },
        "ac4": {
            "n_other": n_o,
            "other_about": a_about_in_o,
            "recall": recall,
            "wilson_ci": [rec_lb, rec_ub],
            "n_eff": n_eff,
            "misses_by_tier": {k: misses_by_tier.get(k, 0) for k in ("L", "M", "F", "none")},
            "misses_by_l_reason": dict(misses_by_l_reason),
            "pass": rec_pass,
        },
        "e1_pass": e1_pass,
        "spend": {"session_usd": session_usd, "cumulative_usd": total_usd},
        "tier_a_failures": [
            {"sitemap_id": it.sitemap_id, "source": it.source, "ticker": it.ticker, "headline": it.headline, "reason": verdicts[it.key].reason}
            for it in a_not_about
        ],
        "other_about_misses": [
            {"sitemap_id": it.sitemap_id, "source": it.source, "ticker": it.ticker, "tier": it.tier, "l_reason": it.l_reason, "headline": it.headline, "reason": verdicts[it.key].reason}
            for it in other_about
        ],
    }
    report_path = OUT_DIR / f"e1_dev_{args.seed}.json"
    with open(report_path, "w", encoding="utf-8", newline="\n") as rf:
        json.dump(report, rf, indent=2, ensure_ascii=False)
    print(f"wrote {report_path.relative_to(REPO_ROOT)}")

    return 0 if total_usd <= MAX_USD else 2


if __name__ == "__main__":
    sys.exit(main())
