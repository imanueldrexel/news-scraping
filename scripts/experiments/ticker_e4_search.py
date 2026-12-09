"""SYS-297 (#610, ADR-037 E4 method search): out-of-family LLM same-story judge + recurring-series rule
on the frozen Nov 2026 E4 dev draw (<= $0.25 eval:).

    venv\\Scripts\\python.exe scripts/experiments/ticker_e4_search.py --dev --seed 20261207

Arm A: out-of-family `qwen3.8-flash` same-story judge (thinking off, temp 0, JSON mode, fail-closed to split) alone.
Arm B: recurring-series exclusion (daily commodity/price posts never merge) + `core.syndication` MinHash >= 0.80
fast-path + `qwen3.8-flash` judge on remaining within-24h same-ticker pairs.

Reuses the frozen draw (`data/ticker_eval/e4_dev_20261207.json`) and cached strict-AND `ticker_story` panel
verdicts (`reports/ticker_eval/e4_dev_cache.jsonl`, guide sha256 `ff3c0f3b...733f`). Read-only on corpus tables;
logs LLM spend only under `eval:` in `api_usage_log`.

SYS-299 (#613) Arm B':

    venv\\Scripts\\python.exe scripts/experiments/ticker_e4_search.py --dev-b-prime --seed 20261208

Arm B with a strict-merge prompt that also returns a confidence; a pair merges only on `same_story` with
`confidence == "high"`, everything else splits. Scored on a fresh Nov 2026 draw disjoint from the SYS-297 draw
(`data/ticker_eval/e4_dev_b_prime_20261208.json`); the panel labels the new pairs. Panel and judge share one
$0.25 `eval:` cap; quota exhaustion or the cap stops the run INCOMPLETE, and a rerun resumes from the caches.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import random
import re
import sys
import threading
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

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
from newscrawler.core.ticker_story_anchors import panel_item  # noqa: E402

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
B_PRIME_SPEND_PATH = OUT_DIR / "e4_b_prime_spend.jsonl"
B_PRIME_DRAW_PATH = DRAW_PATH.parent / "e4_dev_b_prime_20261208.json"
SYS297_SEED = 20261207
B_PRIME_SEED = 20261208
NOV_MAX_SITEMAP_ID = 522298
CONFIDENCE_GATE = "high"
CONFIDENCES = ("high", "medium", "low")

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

B_PRIME_PROMPT_TEMPLATE = """You compare two Indonesian financial news articles about the same IDX listed company ({ticker} - {company}) published within 24 hours.
Decide if A and B report the SAME story or DIFFERENT stories. Wrongly merging two stories is far worse than splitting one story in two.

Answer "same_story" ONLY when both articles report one and the same real-world corporate event, announcement, disclosure, earnings report, deal, or regulatory action, and neither adds a separate event.
Answer "different_story" when:
- either article is multi-topic or composite: it bundles several corporate events (e.g., a board/management change together with a merger, earnings, rights issue, or deposit news), even when one of those events is shared;
- one article reports a cause and the other its effect or downstream consequence (e.g., a liquidity warning vs the exchange sanction after a coupon default), or one reports an event and the other a separate follow-up or reaction to it;
- they report distinct corporate events, different reporting periods, different commodities or metrics, a forecast vs an actual price movement, or price movements from different sessions/days;
- you have any doubt, or the case is borderline or ambiguous.

Set "confidence" to "high" only when you are certain of your verdict; otherwise use "medium" or "low".

Article A [{date_a}, {source_a}]:
Headline: {headline_a}
Lead: {lead_a}

Article B [{date_b}, {source_b}]:
Headline: {headline_b}
Lead: {lead_b}

Return JSON only: {{"verdict": "same_story" | "different_story", "confidence": "high" | "medium" | "low", "reason": "<= 15 words"}}"""

B_PRIME_PROMPT_SHA256 = hashlib.sha256(B_PRIME_PROMPT_TEMPLATE.encode("utf-8")).hexdigest()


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
    return _fill(SAME_STORY_PROMPT_TEMPLATE, a, b)


def format_prompt_b_prime(a: StoryItem, b: StoryItem) -> str:
    return _fill(B_PRIME_PROMPT_TEMPLATE, a, b)


def _fill(template: str, a: StoryItem, b: StoryItem) -> str:
    return template.format(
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


def _parse_decision(text: Optional[str]) -> Optional[JudgeDecision]:
    parsed = _parse_verdict(text)
    return None if parsed is None else JudgeDecision(parsed[0], parsed[1], False)


def parse_b_prime_verdict(text: Optional[str]) -> Optional[Tuple[str, str, str]]:
    """(verdict, confidence, reason) of a B' reply, or None when any field is missing or unknown."""
    try:
        obj = json.loads(text or "")
    except (ValueError, TypeError):
        return None
    if not isinstance(obj, dict):
        return None
    verdict, confidence, reason = obj.get("verdict"), obj.get("confidence"), obj.get("reason", "")
    if not (isinstance(verdict, str) and isinstance(confidence, str) and isinstance(reason, (str, type(None)))):
        return None
    v, c = verdict.strip().lower(), confidence.strip().lower()
    if v not in ("same_story", "different_story") or c not in CONFIDENCES:
        return None
    return v, c, (reason or "")[:120]


def b_prime_merges(verdict: str, confidence: str) -> bool:
    return verdict == "same_story" and confidence == CONFIDENCE_GATE


def parse_b_prime_decision(text: Optional[str]) -> Optional[JudgeDecision]:
    """B' merges only on a high-confidence `same_story`; a less confident one fails closed to a split."""
    parsed = parse_b_prime_verdict(text)
    if parsed is None:
        return None
    verdict, confidence, reason = parsed
    if b_prime_merges(verdict, confidence):
        return JudgeDecision(verdict, reason, False)
    if verdict == "same_story":
        return JudgeDecision(FAIL_CLOSED_RULE, f"fail_closed:confidence={confidence}:{reason}", True)
    return JudgeDecision(verdict, reason, False)


class SameStoryJudge:
    """Out-of-family judge that fails closed to `different_story` on any error except `reraise`, and logs
    spend under `eval:`."""

    def __init__(
        self,
        model: str,
        complete_fn: Callable[[str], Completion],
        log_usage: Callable[[str, int, int, float], None],
        cache: Optional[Dict[Tuple[str, str, str], str]] = None,
        on_answer: Optional[Callable[[str, str, str, str], None]] = None,
        prompt_fn: Callable[[StoryItem, StoryItem], str] = format_prompt,
        prompt_sha: str = PROMPT_SHA256,
        parse_fn: Callable[[Optional[str]], Optional[JudgeDecision]] = _parse_decision,
        reraise: Tuple[type, ...] = (),
    ):
        self.model = validate_judge_model(model)
        self.api_name = f"eval:{self.model}"
        self.complete_fn = complete_fn
        self.log_usage = log_usage
        self.cache = cache if cache is not None else {}
        self.on_answer = on_answer
        self.prompt_fn = prompt_fn
        self.prompt_sha = prompt_sha
        self.parse_fn = parse_fn
        self.reraise = reraise
        self._lock = threading.Lock()

    def judge_pair(self, a: StoryItem, b: StoryItem, key: Optional[str] = None) -> JudgeDecision:
        pair_key = key or f"{a.ticker}|{a.sitemap_id}|{b.sitemap_id}"
        cache_id = (self.model, self.prompt_sha, pair_key)
        with self._lock:
            cached = self.cache.get(cache_id)
        if cached is not None:
            decision = self.parse_fn(cached)
            if decision is None:
                return JudgeDecision(FAIL_CLOSED_RULE, "fail_closed:cached_bad_json", True)
            return decision

        prompt = self.prompt_fn(a, b)
        try:
            comp = self.complete_fn(prompt)
        except self.reraise:
            raise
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
        decision = self.parse_fn(comp.text)
        if decision is None:
            return JudgeDecision(FAIL_CLOSED_RULE, "fail_closed:bad_json", True)

        with self._lock:
            self.cache[cache_id] = comp.text or ""
        if self.on_answer is not None:
            self.on_answer(self.model, self.prompt_sha, pair_key, comp.text or "")
        return decision


def _body_minhash_jaccard(a: StoryItem, b: StoryItem) -> float:
    return e4._signature(a).jaccard(e4._signature(b))


def _arm_b_route(a: StoryItem, b: StoryItem) -> str:
    """How Arm B decides a pair: "recurring" (split), "syndication" (merge), or "judge"."""
    if is_recurring_series(a.headline) or is_recurring_series(b.headline):
        return "recurring"
    if _body_minhash_jaccard(a, b) >= MERGE_JACCARD:
        return "syndication"
    return "judge"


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
        route = _arm_b_route(a, b)
        if route == "recurring":
            skipped_recurring += 1
            continue
        if route == "syndication":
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


def _canon_key(key) -> e4.Key:
    t, a, b = key
    a, b = int(a), int(b)
    return str(t), min(a, b), max(a, b)


def build_b_prime_draw(
    merged_pool: Sequence,
    unmerged_pool: Sequence,
    exclude_keys: Sequence,
    seed: int = B_PRIME_SEED,
    max_sid: int = NOV_MAX_SITEMAP_ID,
    n_m: int = 200,
    n_n: int = 200,
) -> dict:
    """`n_m` merged + `n_n` unmerged Nov pairs up to `max_sid`, none of them in `exclude_keys` (either order)."""
    excluded = {_canon_key(k) for k in exclude_keys}
    full_m = sorted({k for k in map(_canon_key, merged_pool) if k[2] <= max_sid})
    full_n = sorted({k for k in map(_canon_key, unmerged_pool) if k[2] <= max_sid})
    if set(full_m) & set(full_n):
        raise ValueError("merged and unmerged pools overlap")
    rem_m = [k for k in full_m if k not in excluded]
    rem_n = [k for k in full_n if k not in excluded]
    if len(rem_m) < n_m or len(rem_n) < n_n:
        raise ValueError(f"pool too small: {len(rem_m)}/{n_m} merged, {len(rem_n)}/{n_n} unmerged left")
    p_keys = random.Random(seed).sample(rem_m, n_m)
    r_keys = random.Random(seed + 1).sample(rem_n, n_n)
    return {
        "ticket": "SYS-299",
        "seed": seed,
        "window": [DEV_START, DEV_END],
        "max_sitemap_id": max_sid,
        "excluded_draw": DRAW_PATH.name,
        "precision": {"n": n_m, "pool_size": len(full_m), "pool_remaining": len(rem_m),
                      "keys": [list(k) for k in p_keys]},
        "recall": {"n": n_n, "pool_size": len(full_n), "pool_remaining": len(rem_n),
                   "keys": [list(k) for k in r_keys]},
    }


def _write_new_json(path: Path, payload: dict, out: Optional[Path]) -> Path:
    """Write `payload` to `out`, or to `path`, exiting 2 rather than overwriting `path`."""
    target = Path(out) if out is not None else Path(path)
    if out is None and target.exists():
        print(f"SYS-299: refusing to overwrite {target} without --out", file=sys.stderr)
        raise SystemExit(2)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, indent=2) + "\n")
    return target


def freeze_b_prime_draw(path: Path, payload: dict, out: Optional[Path] = None) -> Path:
    return _write_new_json(path, payload, out)


def b_prime_freeze_payload(result: dict, meta: dict) -> dict:
    return {
        **meta,
        "ticket": "SYS-299",
        "arm": "B'",
        "model": JUDGE_MODEL,
        "prompt_sha256": B_PRIME_PROMPT_SHA256,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "extra_body": {"enable_thinking": False},
        "recurring_series_regex": RECURRING_SERIES_REGEX,
        "corporate_event_exempt_regex": CORPORATE_EVENT_EXEMPT_REGEX,
        "syndication_jaccard": MERGE_JACCARD,
        "window_hours": MERGE_WINDOW.total_seconds() / 3600,
        "confidence_gate": CONFIDENCE_GATE,
        "fail_closed_rule": FAIL_CLOSED_RULE,
        "result": result,
    }


def freeze_b_prime(path: Path, result: dict, meta: dict, out: Optional[Path] = None) -> Optional[dict]:
    """Freeze Arm B' for T4 iff it meets both bars; None (and no file) otherwise."""
    if select_winner([result]) is None:
        return None
    payload = b_prime_freeze_payload(result, meta)
    _write_new_json(path, payload, out)
    return payload


def _matches_freeze(path: Path, expected: dict) -> bool:
    try:
        stored = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(stored, dict) and stored == expected


class IncompleteRunError(Exception):
    """The run stopped before every drawn pair was judged; a rerun resumes from the caches."""


def _over_cap(total_usd: float, new_usd: float) -> bool:
    """Cumulative spend above the cap; a run that spent nothing is only over it beyond float noise."""
    return total_usd > MAX_USD and not (new_usd == 0 and math.isclose(total_usd, MAX_USD))


class _CacheOnlyJudge:
    """Stands in for a judge when every reply is cached: no client, no key, and any call halts the run."""

    priced = False

    def __init__(self, name: str):
        self.name = name

    def complete(self, prompt: str) -> Completion:
        raise ProviderQuotaExhausted(f"{self.name}: no client for an uncached call", "cache-only")


def _run_capped(fn: Callable[[e4.Key], tuple], keys: Sequence[e4.Key], spent: Callable[[], float],
                workers: int, uncached: Optional[Set[e4.Key]] = None) -> List[tuple]:
    """`fn` over `keys`, raising IncompleteRunError once the spend cap is reached before a live call (every key
    unless `uncached` names the ones that need one) or the provider quota runs out."""
    stop = threading.Event()

    def guarded(k: e4.Key) -> tuple:
        if stop.is_set():
            raise IncompleteRunError("stopped")
        if (uncached is None or k in uncached) and spent() >= MAX_USD:
            stop.set()
            raise IncompleteRunError(f"spend cap ${MAX_USD:.2f}")
        try:
            return fn(k)
        except ProviderQuotaExhausted as exc:
            stop.set()
            raise IncompleteRunError(f"quota ({exc.quota})") from exc

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        return list(pool.map(guarded, list(dict.fromkeys(keys))))


def judge_b_prime_keys(judge: SameStoryJudge, pairs: Dict[e4.Key, tuple], keys: Sequence[e4.Key],
                       spent: Callable[[], float], workers: int = DEFAULT_WORKERS,
                       uncached: Optional[Set[e4.Key]] = None) -> Dict[e4.Key, JudgeDecision]:
    def one(k: e4.Key) -> tuple:
        a, b = pairs[k][:2]
        return k, judge.judge_pair(a, b, key="|".join(map(str, k)))

    return dict(_run_capped(one, keys, spent, workers, uncached))


def judge_panel_keys(panel, pairs: Dict[e4.Key, tuple], keys: Sequence[e4.Key], spent: Callable[[], float],
                     workers: int = DEFAULT_WORKERS, uncached: Optional[Set[e4.Key]] = None) -> Dict[e4.Key, str]:
    """Strict-AND `ticker_story` panel labels for `keys`; IncompleteRunError when any pair is left unlabelled."""
    def one(k: e4.Key) -> tuple:
        a, b = pairs[k][:2]
        try:
            return k, panel.judge(panel_item(k[0], a.company, a, b), "|".join(map(str, k))).label
        except jp.NoAnswer:
            return k, None

    labels = dict(_run_capped(one, keys, spent, workers, uncached))
    unlabelled = [k for k, v in labels.items() if v is None]
    if unlabelled:
        raise IncompleteRunError(f"{len(unlabelled)} pairs got no panel answer (e.g. {unlabelled[:3]})")
    return labels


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


def _jsonl_rows(path: Path) -> List[dict]:
    if not path.exists():
        return []
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _prior_spend(path: Path = SEARCH_SPEND_PATH) -> float:
    return sum(float(row.get("usd", 0.0)) for row in _jsonl_rows(path))


def _append_jsonl(path: Path, row: dict) -> None:
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dev", action="store_true", help="SYS-297 Arms A/B on the frozen Nov 2026 dev draw")
    mode.add_argument("--dev-b-prime", action="store_true", help="SYS-299 Arm B' on a fresh disjoint Nov 2026 draw")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    ap.add_argument("--out", type=Path, default=None,
                    help="--dev: freeze output path; --dev-b-prime: draw output path (instead of the default)")
    ap.add_argument("--freeze-out", type=Path, default=None, help="--dev-b-prime: freeze output path")
    args = ap.parse_args(argv)
    if args.seed is None:
        args.seed = B_PRIME_SEED if args.dev_b_prime else SYS297_SEED
    return main_dev_b_prime(args) if args.dev_b_prime else main_dev(args)


def main_dev_b_prime(args: argparse.Namespace) -> int:
    guide = e4._load_guide()
    sys297_draw = json.loads(DRAW_PATH.read_text(encoding="utf-8"))
    max_sid = int(sys297_draw["max_sitemap_id"])
    items, undated = e4.load_tier_a_items(DEV_START, DEV_END, max_sid)
    if not items:
        raise SystemExit("SYS-299: no clear_A items in dev window")
    pairs = e4.candidate_pairs(items)
    loosest = min(e4.TITLE_TAUS)
    merged_pool = {k for k, (_, _, s) in pairs.items() if e4.merges(s, loosest)}
    unmerged_pool = set(pairs) - merged_pool
    draw = build_b_prime_draw(merged_pool, unmerged_pool,
                              sys297_draw["precision"]["keys"] + sys297_draw["recall"]["keys"],
                              seed=args.seed, max_sid=max_sid)
    if args.out is None and _matches_freeze(B_PRIME_DRAW_PATH, draw):
        draw_target = B_PRIME_DRAW_PATH
    else:
        draw_target = freeze_b_prime_draw(B_PRIME_DRAW_PATH, draw, out=args.out)

    p_keys = [_canon_key(k) for k in draw["precision"]["keys"]]
    r_keys = [_canon_key(k) for k in draw["recall"]["keys"]]
    pop_m, pop_n = int(draw["precision"]["pool_size"]), int(draw["recall"]["pool_size"])
    all_keys = list(dict.fromkeys(p_keys + r_keys))
    judge_keys = [k for k in all_keys if _arm_b_route(*pairs[k][:2]) == "judge"]

    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    prior_usd = _prior_spend(B_PRIME_SPEND_PATH)
    session_usd = [0.0]
    usage = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())

    def log_usage(api_name: str, in_tok: int, out_tok: int, usd: float) -> None:
        with lock:
            usage.increment_api_call_count(api_name, in_tok, out_tok, usd)
            session_usd[0] += usd
            _append_jsonl(B_PRIME_SPEND_PATH, {"api_name": api_name, "in": in_tok, "out": out_tok, "usd": usd})

    def spent() -> float:
        with lock:
            return prior_usd + session_usd[0]

    panel_cache: Dict[Tuple[str, str], str] = {}
    for row in _jsonl_rows(PANEL_CACHE_PATH):
        if row.get("guide_sha256") == GUIDE_SHA256:
            panel_cache[(row["judge"], row["key"])] = row["reply"]

    def remember_panel(judge_name: str, key: str, reply: str) -> None:
        with lock:
            _append_jsonl(PANEL_CACHE_PATH, {"judge": judge_name, "key": key, "guide_sha256": GUIDE_SHA256,
                                             "reply": reply})

    judge_cache: Dict[Tuple[str, str, str], str] = {
        (row["model"], row["prompt_sha256"], row["key"]): row["reply"] for row in _jsonl_rows(SEARCH_CACHE_PATH)
    }

    def remember_judge(model: str, p_sha: str, key: str, reply: str) -> None:
        with lock:
            _append_jsonl(SEARCH_CACHE_PATH, {"model": model, "prompt_sha256": p_sha, "key": key, "reply": reply})

    uncached_panel = {k for k in all_keys
                      if any((name, "|".join(map(str, k))) not in panel_cache
                             for name in (OPENAI_MODEL, e1.GLM_JUDGE))}
    uncached_judge = {k for k in judge_keys
                      if (JUDGE_MODEL, B_PRIME_PROMPT_SHA256, "|".join(map(str, k))) not in judge_cache}
    if uncached_panel or uncached_judge:
        if not OPENAI_API_KEY:
            raise SystemExit(f"SYS-299: OPENAI_API_KEY is required for {len(uncached_panel)} uncached panel and "
                             f"{len(uncached_judge)} uncached B' judge pairs")
        panel_judges = [OpenAICompatProvider(OPENAI_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL),
                        OpenAICompatProvider(e1.GLM_JUDGE, OPENAI_API_KEY, OPENAI_BASE_URL, reasoning_effort="low")]
        complete = SumoPodSameStoryClient(JUDGE_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL).complete
    else:
        panel_judges = [_CacheOnlyJudge(OPENAI_MODEL), _CacheOnlyJudge(e1.GLM_JUDGE)]
        complete = _CacheOnlyJudge(JUDGE_MODEL).complete

    panel = jp.Panel(jp.TICKER_STORY, panel_judges, log_usage, guide, panel_cache, remember_panel)
    judge = SameStoryJudge(JUDGE_MODEL, complete, log_usage, cache=judge_cache, on_answer=remember_judge,
                           prompt_fn=format_prompt_b_prime, prompt_sha=B_PRIME_PROMPT_SHA256,
                           parse_fn=parse_b_prime_decision, reraise=(ProviderQuotaExhausted,))

    print(f"guide: {GUIDE_PATH.relative_to(REPO_ROOT).as_posix()} sha256={GUIDE_SHA256}")
    print(f"judge: {JUDGE_MODEL} B' prompt_sha256={B_PRIME_PROMPT_SHA256[:12]}... "
          f"(merge only on confidence={CONFIDENCE_GATE}; else -> {FAIL_CLOSED_RULE})")
    print(f"dev window {DEV_START}..{DEV_END} (max_sitemap_id={max_sid}): {len(items)} clear_A items "
          f"({undated} undated), {len(pairs)} within-24h pairs (|M|={pop_m}, |N|={pop_n}); "
          f"draw {draw_target.name} seed {draw['seed']}, disjoint from {DRAW_PATH.name}")

    def check_cap(stage: str) -> None:
        if _over_cap(spent(), session_usd[0]):
            raise IncompleteRunError(f"spend cap ${MAX_USD:.2f} overshot after {stage} "
                                     f"(cumulative ${spent():.4f} > ${MAX_USD:.2f})")

    try:
        verdicts = judge_panel_keys(panel, pairs, all_keys, spent, args.workers, uncached_panel)
        check_cap("panel")
        decisions = judge_b_prime_keys(judge, pairs, judge_keys, spent, args.workers, uncached_judge)
        check_cap("B' judge")
    except IncompleteRunError as exc:
        print(f"INCOMPLETE: {exc}; spend ${session_usd[0]:.4f} this run, cumulative ${spent():.4f} "
              f"(cap <= ${MAX_USD:.2f}); no verdict, no freeze; rerun resumes from cache")
        return 2

    merged, stats = run_arm_b(pairs, all_keys, lambda k, _a, _b: decisions[k])
    res = dict(score_arm("arm_b_prime", p_keys, r_keys, merged, verdicts, pop_m, pop_n), stats=stats)
    lo, hi = res["recall_ci"]
    print(f"arm_b_prime precision {res['n'] - res['failures']}/{res['n']} (weighted {res['precision']:.4f}), "
          f"Wilson LB {res['wilson_lb']:.4f} (bar >= {LB_BAR:.2f}); stratum-weighted recall {res['recall']:.4f} "
          f"95% CI [{lo:.4f}, {hi:.4f}] (n_eff {res['n_eff']:.1f}; bar >= {RECALL_BAR:.2f}); stats={stats}")

    passed = select_winner([res]) is not None
    print(f"E4 B' VERDICT: {'PASS' if passed else 'FAIL'}")
    if passed:
        meta = {"seed": draw["seed"], "draw": draw_target.name, "guide_sha256": GUIDE_SHA256}
        if args.freeze_out is not None or not _matches_freeze(T4_FROZEN_PATH, b_prime_freeze_payload(res, meta)):
            freeze_b_prime(T4_FROZEN_PATH, res, meta, out=args.freeze_out)
    frozen_arm = "B'" if passed else "NONE"
    print(f"FROZEN FOR T4: {frozen_arm}")

    routes = [_arm_b_route(a, b) for a, b, _ in pairs.values()]
    monthly_calls = routes.count("judge")
    judge_rows = [r for r in _jsonl_rows(B_PRIME_SPEND_PATH) if r.get("api_name") == judge.api_name]
    avg_call_usd = sum(float(r["usd"]) for r in judge_rows) / len(judge_rows) if judge_rows else 0.0
    total_usd = spent()
    print(f"monthly estimate (Nov {len(routes)} pairs): Arm B' {monthly_calls} calls "
          f"(skipped {routes.count('recurring')} recurring, {routes.count('syndication')} syndication; "
          f"~${monthly_calls * avg_call_usd:.4f}/mo at ${avg_call_usd:.6f}/call)")
    print(f"spend: eval: ${session_usd[0]:.4f} this run; cumulative B' ${total_usd:.4f} (cap <= ${MAX_USD:.2f})")

    report = {
        "draw": str(draw_target),
        "items": len(items),
        "undated": undated,
        "pairs": len(pairs),
        "result": res,
        "verdict": "PASS" if passed else "FAIL",
        "monthly_estimate": {"total_pairs": len(routes), "arm_b_prime_calls": monthly_calls,
                             "arm_b_prime_usd": monthly_calls * avg_call_usd},
        "spend_usd": {"this_run": session_usd[0], "cumulative_b_prime": total_usd},
    }
    (OUT_DIR / f"e4_b_prime_{draw['seed']}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0


def main_dev(args: argparse.Namespace) -> int:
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
