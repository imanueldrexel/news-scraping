"""SYS-297 (#610, ADR-037 E4 method search): out-of-family LLM same-story judge + recurring-series rule
on the frozen Nov 2026 E4 dev draw (<= $0.25 eval:).

    venv\\Scripts\\python.exe scripts/experiments/ticker_e4_search.py --dev --seed 20261207

Arm A: out-of-family `qwen3.8-flash` same-story judge (thinking off, temp 0, JSON mode, fail-closed to split) alone.
Arm B: recurring-series exclusion (daily commodity/price posts never merge) + `core.syndication` MinHash >= 0.80
fast-path + `qwen3.8-flash` judge on remaining within-24h same-ticker pairs.

Reuses the frozen draw (`data/ticker_eval/e4_dev_20261207.json`) and cached strict-AND `ticker_story` panel
verdicts (`reports/ticker_eval/e4_dev_cache.jsonl`, guide sha256 `ff3c0f3b...733f`). Read-only on corpus tables;
logs LLM spend only under `eval:` in `api_usage_log`.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sys
import threading
from typing import Callable, Dict, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
_THIS_DIR = Path(__file__).resolve().parent
for _p in (str(_THIS_DIR), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ticker_e1 as e1  # noqa: E402  (loads .env)
import ticker_e4_stories as e4  # noqa: E402
from ticker_e4_stories import (  # noqa: E402
    CACHE_PATH as PANEL_CACHE_PATH,
    DEV_END,
    DEV_START,
    DRAW_PATH,
    GUIDE_PATH,
    GUIDE_SHA256,
    LB_BAR,
    MERGE_JACCARD,
    MERGE_WINDOW,
    OUT_DIR,
    RECALL_BAR,
    StoryItem,
    T4_FROZEN_PATH,
)
from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core import syndication  # noqa: E402
from newscrawler.core.extraction_provider import Completion, ProviderQuotaExhausted, ProviderTransientError  # noqa: E402

JUDGE_MODEL = "qwen3.8-flash"
FORBIDDEN_FAMILIES: Tuple[str, ...] = ("deepseek", "glm")
PRICE_PER_M = {"qwen3.8-flash": (0.10, 0.30)}   # USD per 1M (input, output) tokens
MAX_USD = 0.25
TIMEOUT_S = 30.0
MAX_TOKENS = 200
LEAD_CHARS = 600
DEFAULT_WORKERS = 8
FAIL_CLOSED_RULE = "different_story"

SEARCH_CACHE_PATH = OUT_DIR / "e4_search_cache.jsonl"
SEARCH_SPEND_PATH = OUT_DIR / "e4_search_spend.jsonl"

RECURRING_SERIES_REGEX = (
    r"\b(?:"
    r"harga\s+(?:buyback\s+)?(?:emas|perak|logam\s+mulia)"
    r"|buyback\s+(?:emas|perak|logam\s+mulia)"
    r"|harga\s+(?:bbm|pertalite|pertamax|solar|lpg)\s+(?:hari\s+ini|terbaru|per\s+\d)"
    r"|kurs\s+(?:rupiah|dolar|usd)\s+(?:hari\s+ini|pagi|sore)"
    r")\b"
)
CORPORATE_EVENT_EXEMPT_REGEX = (
    r"\b(?:"
    r"laba(?:\s+bersih)?|rugi(?:\s+bersih)?|pendapatan|dividen|rups|akuisisi|merger"
    r"|suspensi|uma|rights\s+issue|hmetd|buyback\s+saham|obligasi|ekspansi|smelter"
    r"|pabrik|kontrak|direksi|komisaris|ipo|emiten\s+baru"
    r")\b"
)
_RECURRING_RE = re.compile(RECURRING_SERIES_REGEX, re.IGNORECASE)
_EXEMPT_RE = re.compile(CORPORATE_EVENT_EXEMPT_REGEX, re.IGNORECASE)

SAME_STORY_PROMPT_TEMPLATE = """You compare two Indonesian financial news articles about the same IDX listed company ({ticker} - {company}) published within 24 hours.
Decide if A and B report the SAME story or DIFFERENT stories.

Answer "same_story" ONLY when both articles report the same real-world corporate event, announcement, disclosure, earnings report, deal, regulatory action, or analyst/market reaction to that single event.
Answer "different_story" when they report:
- distinct corporate events (e.g., dividend vs quarterly earnings, leadership change vs merger, different milestones);
- different reporting periods (e.g., H1/semester I vs Q3 results);
- different commodities or metrics (e.g., gold price vs silver price);
- a price forecast/outlook vs an actual daily price movement, or daily price movements from different sessions/days;
- unrelated sector/peer news, or when unsure.

Article A [{date_a}, {source_a}]:
Headline: {headline_a}
Lead: {lead_a}

Article B [{date_b}, {source_b}]:
Headline: {headline_b}
Lead: {lead_b}

Return JSON only: {{"verdict": "same_story" or "different_story", "reason": "<= 15 words"}}"""

PROMPT_SHA256 = hashlib.sha256(SAME_STORY_PROMPT_TEMPLATE.encode("utf-8")).hexdigest()


def is_recurring_series(headline: str) -> bool:
    """True for recurring daily commodity/price/FX posts that must never merge across items."""
    text = (headline or "").strip()
    if not text:
        return False
    return bool(_RECURRING_RE.search(text)) and not bool(_EXEMPT_RE.search(text))


def validate_judge_model(model: Optional[str]) -> str:
    m = (model or "").strip()
    if not m or any(fam in m.lower() for fam in FORBIDDEN_FAMILIES):
        raise ValueError(f"same-story judge model {model!r} is empty or in forbidden families {FORBIDDEN_FAMILIES}")
    if m not in PRICE_PER_M:
        raise ValueError(f"same-story judge model {model!r} has no configured price")
    return m


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    p_in, p_out = PRICE_PER_M[model]
    return (max(0, input_tokens) * p_in + max(0, output_tokens) * p_out) / 1_000_000


def format_prompt(a: StoryItem, b: StoryItem) -> str:
    return SAME_STORY_PROMPT_TEMPLATE.format(
        ticker=a.ticker,
        company=a.company or a.ticker,
        date_a=a.published_at.strftime("%Y-%m-%d %H:%M %z"),
        source_a=a.source,
        headline_a=a.headline,
        lead_a=" ".join((a.body or "").split())[:LEAD_CHARS],
        date_b=b.published_at.strftime("%Y-%m-%d %H:%M %z"),
        source_b=b.source,
        headline_b=b.headline,
        lead_b=" ".join((b.body or "").split())[:LEAD_CHARS],
    )


@dataclass(frozen=True)
class JudgeDecision:
    verdict: str         # "same_story" | "different_story"
    reason: str
    failed_closed: bool


class SumoPodSameStoryClient:
    """OpenAI-compatible client: qwen3.8-flash, enable_thinking=False, temperature=0, json_object."""

    def __init__(self, model: str, api_key: str, base_url: Optional[str], timeout_s: float = TIMEOUT_S, client=None):
        self.model = validate_judge_model(model)
        if client is None:
            from openai import OpenAI
            client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_s)
        self._client = client

    def complete(self, prompt: str) -> Completion:
        from newscrawler.core.summarizer import QuotaExhausted, SummarizerError, call_guarded

        try:
            response = call_guarded(
                lambda: self._client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0,
                    max_tokens=MAX_TOKENS,
                    response_format={"type": "json_object"},
                    extra_body={"enable_thinking": False},
                )
            )
        except QuotaExhausted as exc:
            raise ProviderQuotaExhausted(str(exc), exc.quota) from exc
        except SummarizerError as exc:
            raise ProviderTransientError(str(exc)) from exc
        choices = getattr(response, "choices", None) or []
        usage = getattr(response, "usage", None)
        cut_at = MAX_TOKENS if choices and getattr(choices[0], "finish_reason", None) == "length" else None
        return Completion(
            choices[0].message.content if choices else None,
            max(0, int(getattr(usage, "prompt_tokens", 0) or 0)),
            max(0, int(getattr(usage, "completion_tokens", 0) or 0)),
            cut_at,
        )


def _parse_verdict(text: Optional[str]) -> Optional[Tuple[str, str]]:
    try:
        obj = json.loads(text or "")
    except (ValueError, TypeError):
        return None
    if not isinstance(obj, dict):
        return None
    verdict = obj.get("verdict")
    if not isinstance(verdict, str):
        return None
    v = verdict.strip().lower()
    if v not in ("same_story", "different_story"):
        return None
    reason = str(obj.get("reason") or "")[:120]
    return v, reason


class SameStoryJudge:
    """Out-of-family judge that always fails closed to `different_story` and logs spend under `eval:`."""

    def __init__(
        self,
        model: str,
        complete_fn: Callable[[str], Completion],
        log_usage: Callable[[str, int, int, float], None],
        cache: Optional[Dict[Tuple[str, str, str], str]] = None,
        on_answer: Optional[Callable[[str, str, str, str], None]] = None,
    ):
        self.model = validate_judge_model(model)
        self.api_name = f"eval:{self.model}"
        self.complete_fn = complete_fn
        self.log_usage = log_usage
        self.cache = cache if cache is not None else {}
        self.on_answer = on_answer
        self._lock = threading.Lock()

    def judge_pair(self, a: StoryItem, b: StoryItem, key: Optional[str] = None) -> JudgeDecision:
        pair_key = key or f"{a.ticker}|{a.sitemap_id}|{b.sitemap_id}"
        cache_id = (self.model, PROMPT_SHA256, pair_key)
        with self._lock:
            cached = self.cache.get(cache_id)
        if cached is not None:
            parsed = _parse_verdict(cached)
            if parsed is None:
                return JudgeDecision(FAIL_CLOSED_RULE, "fail_closed:cached_bad_json", True)
            return JudgeDecision(parsed[0], parsed[1], False)

        prompt = format_prompt(a, b)
        try:
            comp = self.complete_fn(prompt)
        except Exception as exc:  # noqa: BLE001 -- fail closed on any error or timeout
            return JudgeDecision(FAIL_CLOSED_RULE, f"fail_closed:{type(exc).__name__}", True)

        self.log_usage(
            self.api_name,
            comp.input_tokens,
            comp.output_tokens,
            cost_usd(self.model, comp.input_tokens, comp.output_tokens),
        )
        if comp.cut_at is not None:
            return JudgeDecision(FAIL_CLOSED_RULE, "fail_closed:cut_at_max_tokens", True)
        parsed = _parse_verdict(comp.text)
        if parsed is None:
            return JudgeDecision(FAIL_CLOSED_RULE, "fail_closed:bad_json", True)

        with self._lock:
            self.cache[cache_id] = comp.text or ""
        if self.on_answer is not None:
            self.on_answer(self.model, PROMPT_SHA256, pair_key, comp.text or "")
        return JudgeDecision(parsed[0], parsed[1], False)


def _body_minhash_jaccard(a: StoryItem, b: StoryItem) -> float:
    return e4._signature(a).jaccard(e4._signature(b))


def run_arm_a(
    pairs: Dict[e4.Key, Tuple[StoryItem, StoryItem]],
    keys: Sequence[e4.Key],
    judge_fn: Callable[[e4.Key, StoryItem, StoryItem], JudgeDecision],
) -> Tuple[Set[e4.Key], dict]:
    merged: Set[e4.Key] = set()
    fail_closed = 0
    for k in keys:
        a, b = pairs[k][:2]
        dec = judge_fn(k, a, b)
        if dec.failed_closed:
            fail_closed += 1
        elif dec.verdict == "same_story":
            merged.add(k)
    return merged, {"llm_calls": len(keys), "fail_closed": fail_closed}


def run_arm_b(
    pairs: Dict[e4.Key, Tuple[StoryItem, StoryItem]],
    keys: Sequence[e4.Key],
    judge_fn: Callable[[e4.Key, StoryItem, StoryItem], JudgeDecision],
) -> Tuple[Set[e4.Key], dict]:
    merged: Set[e4.Key] = set()
    skipped_recurring = 0
    fastpath_syndication = 0
    llm_calls = 0
    fail_closed = 0
    for k in keys:
        a, b = pairs[k][:2]
        if is_recurring_series(a.headline) or is_recurring_series(b.headline):
            skipped_recurring += 1
            continue
        if _body_minhash_jaccard(a, b) >= MERGE_JACCARD:
            fastpath_syndication += 1
            merged.add(k)
            continue
        llm_calls += 1
        dec = judge_fn(k, a, b)
        if dec.failed_closed:
            fail_closed += 1
        elif dec.verdict == "same_story":
            merged.add(k)
    return merged, {
        "skipped_recurring": skipped_recurring,
        "fastpath_syndication": fastpath_syndication,
        "llm_calls": llm_calls,
        "fail_closed": fail_closed,
    }


def score_arm(
    arm: str,
    precision_keys: Sequence[e4.Key],
    recall_keys: Sequence[e4.Key],
    merged: Set[e4.Key],
    verdicts: Dict[e4.Key, str],
    pop_merged: int,
    pop_unmerged: int,
) -> dict:
    """Stratum-weighted precision Wilson LB and stratum-weighted recall with Kish-n_eff Wilson CI."""
    w_m = pop_merged / len(precision_keys) if precision_keys else 0.0
    w_n = pop_unmerged / len(recall_keys) if recall_keys else 0.0

    merged_m = [k for k in precision_keys if k in merged]
    merged_n = [k for k in recall_keys if k in merged]
    fail_m = sum(verdicts[k] != "same" for k in merged_m)
    fail_n = sum(verdicts[k] != "same" for k in merged_n)
    ok_m = len(merged_m) - fail_m
    ok_n = len(merged_n) - fail_n

    n_total = len(merged_m) + len(merged_n)
    failures_total = fail_m + fail_n
    if len(merged_n) == 0:
        precision = ok_m / len(merged_m) if merged_m else 0.0
        wilson_lb = e1.precision_wilson_lb(fail_m, len(merged_m))
        n_eff_prec = float(len(merged_m))
    else:
        est_ok = ok_m * w_m + ok_n * w_n
        est_merged = len(merged_m) * w_m + len(merged_n) * w_n
        precision = est_ok / est_merged if est_merged else 0.0
        sum_w2_p = len(merged_m) * (w_m ** 2) + len(merged_n) * (w_n ** 2)
        n_eff_prec = (est_merged ** 2) / sum_w2_p if sum_w2_p else 0.0
        wilson_lb = e1.wilson_interval(precision * n_eff_prec, n_eff_prec, z=jp.Z_ONE_SIDED_95)[0]

    same_m = [k for k in precision_keys if verdicts[k] == "same"]
    same_n = [k for k in recall_keys if verdicts[k] == "same"]
    caught_m = sum(k in merged for k in same_m)
    caught_n = sum(k in merged for k in same_n)
    est_caught = caught_m * w_m + caught_n * w_n
    est_all = len(same_m) * w_m + len(same_n) * w_n
    recall = est_caught / est_all if est_all else 0.0
    sum_w2 = len(same_m) * (w_m ** 2) + len(same_n) * (w_n ** 2)
    n_eff = (est_all ** 2) / sum_w2 if sum_w2 else 0.0
    ci = e1.wilson_interval(recall * n_eff, n_eff)

    return {
        "arm": arm,
        "n": n_total,
        "failures": failures_total,
        "n_m": len(merged_m),
        "failures_m": fail_m,
        "n_n": len(merged_n),
        "failures_n": fail_n,
        "precision": precision,
        "wilson_lb": wilson_lb,
        "n_eff_precision": n_eff_prec,
        "recall": recall,
        "recall_ci": list(ci),
        "n_eff": n_eff,
        "caught_m": caught_m,
        "same_merged_stratum": len(same_m),
        "caught_n": caught_n,
        "same_unmerged_stratum": len(same_n),
    }


def select_winner(results: Sequence[dict]) -> Optional[dict]:
    ok = [r for r in results if r["wilson_lb"] >= LB_BAR and r["recall"] >= RECALL_BAR]
    if not ok:
        return None
    return max(ok, key=lambda r: (r["recall"], r["wilson_lb"], r["arm"] == "arm_b"))


def write_t4_frozen(path: Path, winner: dict, meta: dict, out: Optional[Path] = None) -> dict:
    """Freeze the winning config for T4; exit 2 rather than overwrite `path` unless `--out` is passed."""
    target = Path(out) if out is not None else Path(path)
    if out is None and target.exists():
        print(f"SYS-297: refusing to overwrite {target} without --out", file=sys.stderr)
        raise SystemExit(2)
    payload = {
        **meta,
        "ticket": "SYS-297",
        "arm": winner["arm"],
        "model": JUDGE_MODEL,
        "prompt_sha256": PROMPT_SHA256,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "extra_body": {"enable_thinking": False},
        "recurring_series_regex": RECURRING_SERIES_REGEX,
        "corporate_event_exempt_regex": CORPORATE_EVENT_EXEMPT_REGEX,
        "syndication_jaccard": MERGE_JACCARD,
        "window_hours": MERGE_WINDOW.total_seconds() / 3600,
        "fail_closed_rule": FAIL_CLOSED_RULE,
        "result": winner,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, indent=2) + "\n")
    return payload


def _load_panel_verdicts(keys: Sequence[e4.Key]) -> Dict[e4.Key, str]:
    if not PANEL_CACHE_PATH.exists():
        raise SystemExit(f"SYS-297: missing cached panel verdicts at {PANEL_CACHE_PATH}")
    raw: Dict[str, Dict[str, str]] = {}
    for ln in PANEL_CACHE_PATH.read_text(encoding="utf-8").splitlines():
        if ln.strip():
            row = json.loads(ln)
            if row.get("guide_sha256") == GUIDE_SHA256:
                raw.setdefault(row["key"], {})[row["judge"]] = row["reply"]
    verdicts: Dict[e4.Key, str] = {}
    missing = []
    for k in dict.fromkeys(keys):
        key_str = "|".join(map(str, k))
        replies = raw.get(key_str, {})
        parsed = {j: jp.parse_answer(jp.TICKER_STORY, rep) for j, rep in replies.items()}
        if len(parsed) < 2:
            missing.append(key_str)
        else:
            verdicts[k] = jp.combine(jp.TICKER_STORY, parsed).label
    if missing:
        raise SystemExit(f"SYS-297: {len(missing)} drawn keys missing from {PANEL_CACHE_PATH} (e.g. {missing[:3]})")
    return verdicts


def _prior_spend() -> float:
    if not SEARCH_SPEND_PATH.exists():
        return 0.0
    return sum(
        float(json.loads(ln).get("usd", 0.0))
        for ln in SEARCH_SPEND_PATH.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dev", action="store_true", required=True, help="frozen Nov 2026 dev window")
    ap.add_argument("--seed", type=int, default=20261207)
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    ap.add_argument("--out", type=Path, default=None, help="explicit freeze output path instead of default")
    args = ap.parse_args(argv)

    if not DRAW_PATH.exists():
        raise SystemExit(f"SYS-297: missing frozen draw {DRAW_PATH}")
    e4._load_guide()
    draw = json.loads(DRAW_PATH.read_text(encoding="utf-8"))
    frozen_max = int(draw["max_sitemap_id"])

    items, undated = e4.load_tier_a_items(DEV_START, DEV_END, frozen_max)
    if not items:
        raise SystemExit("SYS-297: no clear_A items in dev window")
    pairs_full = e4.candidate_pairs(items)
    pairs = {k: (v[0], v[1]) for k, v in pairs_full.items()}
    p_keys = [(str(t), int(a), int(b)) for t, a, b in draw["precision"]["keys"]]
    r_keys = [(str(t), int(a), int(b)) for t, a, b in draw["recall"]["keys"]]
    pop_m, pop_n = int(draw["precision"]["pool_size"]), int(draw["recall"]["pool_size"])

    verdicts = _load_panel_verdicts(p_keys + r_keys)

    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cache: Dict[Tuple[str, str, str], str] = {}
    if SEARCH_CACHE_PATH.exists():
        for ln in SEARCH_CACHE_PATH.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                row = json.loads(ln)
                cache[(row["model"], row["prompt_sha256"], row["key"])] = row["reply"]

    prior_usd = _prior_spend()
    lock = threading.Lock()
    session_usd = [0.0]
    session_calls = [0]
    stopped: list = []
    usage = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())

    def log_usage(api_name: str, in_tok: int, out_tok: int, usd: float) -> None:
        with lock:
            usage.increment_api_call_count(api_name, in_tok, out_tok, usd)
            session_usd[0] += usd
            session_calls[0] += 1
            with open(SEARCH_SPEND_PATH, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps({"api_name": api_name, "in": in_tok, "out": out_tok, "usd": usd}) + "\n")

    def remember(model: str, p_sha: str, key: str, reply: str) -> None:
        with lock:
            with open(SEARCH_CACHE_PATH, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps({"model": model, "prompt_sha256": p_sha, "key": key, "reply": reply},
                                    ensure_ascii=False) + "\n")

    if not OPENAI_API_KEY and len(cache) < len(set(p_keys + r_keys)):
        raise SystemExit("SYS-297: OPENAI_API_KEY is required for live same-story judge calls")

    client = SumoPodSameStoryClient(JUDGE_MODEL, OPENAI_API_KEY or "", OPENAI_BASE_URL)
    judge = SameStoryJudge(JUDGE_MODEL, client.complete, log_usage, cache=cache, on_answer=remember)

    all_drawn_keys = list(dict.fromkeys(p_keys + r_keys))

    def _eval_key(k: e4.Key) -> Tuple[e4.Key, JudgeDecision]:
        with lock:
            over_cap = (prior_usd + session_usd[0]) >= MAX_USD
            if over_cap and not stopped:
                stopped.append(f"spend cap ${MAX_USD:.2f}")
        if over_cap:
            return k, JudgeDecision(FAIL_CLOSED_RULE, "fail_closed:spend_cap", True)
        a, b = pairs[k]
        return k, judge.judge_pair(a, b, key="|".join(map(str, k)))

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        decisions = dict(pool.map(_eval_key, all_drawn_keys))

    def _cached_judge_fn(k: e4.Key, _a: StoryItem, _b: StoryItem) -> JudgeDecision:
        return decisions[k]

    arm_a_merged, arm_a_stats = run_arm_a(pairs, all_drawn_keys, _cached_judge_fn)
    arm_b_merged, arm_b_stats = run_arm_b(pairs, all_drawn_keys, _cached_judge_fn)

    res_a = dict(score_arm("arm_a", p_keys, r_keys, arm_a_merged, verdicts, pop_m, pop_n), stats=arm_a_stats)
    res_b = dict(score_arm("arm_b", p_keys, r_keys, arm_b_merged, verdicts, pop_m, pop_n), stats=arm_b_stats)
    results = [res_a, res_b]

    print(f"guide: {GUIDE_PATH.relative_to(REPO_ROOT).as_posix()} sha256={GUIDE_SHA256}")
    print(f"judge: {JUDGE_MODEL} prompt_sha256={PROMPT_SHA256[:12]}... (fail-closed -> {FAIL_CLOSED_RULE})")
    print(f"dev window {DEV_START}..{DEV_END} (max_sitemap_id={frozen_max}): {len(items)} clear_A items "
          f"({undated} undated), {len(pairs)} within-24h pairs (|M|={pop_m}, |N|={pop_n})")

    for r in results:
        lo, hi = r["recall_ci"]
        print(
            f"{r['arm']:<6} precision {r['n'] - r['failures']}/{r['n']} (weighted {r['precision']:.4f}), "
            f"Wilson LB {r['wilson_lb']:.4f} (bar >= {LB_BAR:.2f}); "
            f"recall {r['recall']:.4f} 95% CI [{lo:.4f}, {hi:.4f}] (n_eff {r['n_eff']:.1f}; bar >= {RECALL_BAR:.2f}); "
            f"stats={r['stats']}"
        )

    winner = select_winner(results)
    if winner is None:
        print("E4 SEARCH VERDICT: FAIL")
    else:
        print(f"E4 SEARCH VERDICT: PASS ({winner['arm']})")
        write_t4_frozen(
            T4_FROZEN_PATH,
            winner,
            {"seed": draw["seed"], "draw": DRAW_PATH.name, "guide_sha256": GUIDE_SHA256},
            out=args.out,
        )

    # Monthly production call & cost estimate over all Nov within-24h same-ticker pairs
    all_pairs_keys = list(pairs.keys())
    monthly_recurring = sum(
        1 for k in all_pairs_keys if is_recurring_series(pairs[k][0].headline) or is_recurring_series(pairs[k][1].headline)
    )
    monthly_synd = sum(
        1 for k in all_pairs_keys
        if not (is_recurring_series(pairs[k][0].headline) or is_recurring_series(pairs[k][1].headline))
        and _body_minhash_jaccard(pairs[k][0], pairs[k][1]) >= MERGE_JACCARD
    )
    monthly_b_calls = len(all_pairs_keys) - monthly_recurring - monthly_synd
    total_usd = prior_usd + session_usd[0]
    avg_call_usd = (session_usd[0] / session_calls[0]) if session_calls[0] else (total_usd / max(1, len(all_drawn_keys)))
    print(
        f"monthly estimate (Nov {len(all_pairs_keys)} pairs): Arm A {len(all_pairs_keys)} calls "
        f"(~${len(all_pairs_keys) * avg_call_usd:.4f}/mo); "
        f"Arm B {monthly_b_calls} calls (skipped {monthly_recurring} recurring, {monthly_synd} syndication; "
        f"~${monthly_b_calls * avg_call_usd:.4f}/mo)"
    )
    print(f"spend: eval: ${session_usd[0]:.4f} this run; cumulative ${total_usd:.4f} (cap <= ${MAX_USD:.2f})")
    if stopped:
        print(f"WARNING: stopped early ({stopped[0]})")

    report = {
        "draw": str(DRAW_PATH),
        "items": len(items),
        "undated": undated,
        "pairs": len(pairs),
        "results": results,
        "verdict": "FAIL" if winner is None else f"PASS ({winner['arm']})",
        "monthly_estimate": {
            "total_pairs": len(all_pairs_keys),
            "arm_a_calls": len(all_pairs_keys),
            "arm_a_usd": len(all_pairs_keys) * avg_call_usd,
            "arm_b_calls": monthly_b_calls,
            "arm_b_skipped_recurring": monthly_recurring,
            "arm_b_fastpath_syndication": monthly_synd,
            "arm_b_usd": monthly_b_calls * avg_call_usd,
        },
        "spend_usd": total_usd,
    }
    (OUT_DIR / f"e4_search_{draw['seed']}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0 if total_usd <= MAX_USD else 1


if __name__ == "__main__":
    sys.exit(main())
