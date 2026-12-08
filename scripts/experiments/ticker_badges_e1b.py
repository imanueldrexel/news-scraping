"""SYS-278 (#586): Ticker news E1b -- per-badge precision under frozen Arm B' rules.

    venv\\Scripts\\python.exe scripts/experiments/ticker_badges_e1b.py --count
    venv\\Scripts\\python.exe scripts/experiments/ticker_badges_e1b.py --judge --seed 20261204

Pure `badges()` classifies fixed headlines into the five event badges plus `[Paywall]` (never `INSIDER`),
gating event badges on Tier A (Arm B' frozen rules) and finance context for `SUSPENSI/UMA`.
`--count` queries prod (read-only on corpus tables) across all history and all sources, resolves
ambiguous candidates via Arm B' (`qwen3.8-flash` logged as `eval:qwen3.8-flash`), and marks badges
with `< 73` positives as `DROPPED (supply)`. `--judge` evaluates `min(150, supply)` positives per
remaining badge via the calibrated strict-AND two-family `badge` panel (`LB >= 0.95 -> KEEP`).
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import random
import re
import sys
import threading
import time
from typing import Dict, List, Optional, Sequence, Set, Tuple
from urllib.parse import urlparse

from dotenv import load_dotenv
from sqlalchemy import text

REPO_ROOT = Path(__file__).resolve().parents[2]
_THIS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = REPO_ROOT / "scripts"
for _p in (str(_THIS_DIR), str(_SCRIPTS_DIR), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

load_dotenv(REPO_ROOT / ".env")

import ticker_e1_arms as arms  # noqa: E402
import ticker_tagger_e1 as tt  # noqa: E402
from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core.badge_anchors import BADGE_PATTERNS, EVENT_BADGES  # noqa: E402
from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL  # noqa: E402
from newscrawler.core.extraction_provider import (  # noqa: E402
    Completion,
    OpenAICompatProvider,
    ProviderQuotaExhausted,
    ProviderTransientError,
)
from newscrawler.core.summarizer import QuotaExhausted, SummarizerError, call_guarded  # noqa: E402
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (  # noqa: E402
    SQLAlchemyKnowledgeDataSource,
)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402


FROZEN_T2_PATH = REPO_ROOT / "data" / "ticker_eval" / "e1_t2_frozen.json"
BADGE_GUIDE_PATH = REPO_ROOT / "data" / "ticker_eval" / "badge_guide.md"
OUT_DIR = REPO_ROOT / "reports" / "ticker_eval"
EXT_VERIFY_CACHE_PATH = OUT_DIR / "e1_search_verify_cache.jsonl"
VERIFY_CACHE_PATH = OUT_DIR / "e1b_verify_cache.jsonl"
PANEL_CACHE_PATH = OUT_DIR / "e1b_panel_cache.jsonl"
SPEND_PATH = OUT_DIR / "e1b_spend.jsonl"
RESULTS_PATH = OUT_DIR / "e1b_results.json"

GLM_JUDGE = "glm-5.3-flash"
MIN_SUPPLY = 73
SAMPLE_CAP = 150
LB_BAR = 0.95
WILSON_Z = 1.96
MAX_USD = 1.50
LEAD_CHARS = 600
VERIFIER_WORKERS = 10
PANEL_WORKERS = 6
VERIFY_TIMEOUT_S = 30.0
VERIFY_MAX_TOKENS = 200
JUDGE_RETRIES = 4

SUSPENSI_CTX_RE = re.compile(
    r"\b(saham|emiten|bei|idx|ihsg|bursa|tbk|perseroan|fca|ara|arb|pasar modal)\b",
    re.I,
)
SQL_BADGE_REGEX = (
    r"(dividen|laba|rugi bersih|laporan keuangan|kinerja keuangan|pendapatan|"
    r"rights issue|hmetd|private placement|pmthmetd|penambahan modal|"
    r"suspensi|suspend|disuspensi|\muma\M|unusual market activity|digembok|"
    r"akuisisi|mengakuisisi|diakuisisi|merger|caplok|mencaplok|dicaplok|ambil alih|pengambilalihan)"
)


@dataclass(frozen=True)
class BadgeArticle:
    sitemap_id: int
    source: str
    posted_at: int
    ticker: str
    company: str
    headline: str
    lead: str
    url: str
    resolution: str  # "clear_A" | "verified_amb"

    @property
    def date_str(self) -> str:
        p = int(self.posted_at or 0)
        if p <= 0:
            return "unknown"
        return f"{p // 10000:04d}-{(p // 100) % 100:02d}-{p % 100:02d}"

    def to_badge_item(self, badge: str) -> dict:
        return {
            "badge": badge,
            "badge_definition": jp.BADGE_DEFINITIONS[badge],
            "ticker": self.ticker,
            "company": self.company,
            "date": self.date_str,
            "source": self.source,
            "headline": self.headline,
            "lead": self.lead,
        }


def is_paywall_url(url: str) -> bool:
    """Return True for known paywalled portals (Kontan Insight, Bisnis Premium)."""
    if not url:
        return False
    parsed = urlparse(url.strip())
    host = (parsed.netloc or "").lower().split(":")[0]
    path = (parsed.path or "").lower()
    if host == "insight.kontan.co.id":
        return True
    if (host == "kontan.co.id" or host.endswith(".kontan.co.id")) and path.startswith("/insight"):
        return True
    if host == "premium.bisnis.com":
        return True
    return False


def _candidate_tickers(
    headline: str,
    body: str,
    universe: tt.Universe,
    short_map: Dict[str, str],
    short_re: Optional[re.Pattern],
) -> List[str]:
    head = headline or ""
    body = body or ""
    lead = tt.lead_text(body)
    ctx = bool(tt.CTX_RE.search(head)) or bool(tt.CTX_RE.search(body))
    head_codes = {t for t in tt.CODE_RE.findall(head) if t in universe.valid_tickers}
    head_aliases = tt.find_aliases(head, universe)
    head_short = arms.find_short_aliases(head, short_map, short_re)
    lead_anchors = tt.find_anchors(lead, universe, ctx)
    lead_aliases = tt.find_aliases(lead, universe)
    all_cands = head_codes | head_aliases | head_short | lead_anchors | lead_aliases
    return sorted(all_cands, key=lambda t: (0 if head.find(t) >= 0 else 1, head.find(t), t))


def _has_deterministic_tier_a(
    headline: str,
    body: str,
    universe: tt.Universe,
    short_map: Dict[str, str],
    short_re: Optional[re.Pattern],
) -> bool:
    for ticker in _candidate_tickers(headline, body, universe, short_map, short_re):
        if arms.arm_b_route(headline, body, ticker, universe, short_map, short_re, b_prime=True) == "clear_A":
            return True
    return False


def event_badges(
    headline: str,
    body: str = "",
    *,
    has_tier_a: Optional[bool] = None,
    universe: Optional[tt.Universe] = None,
    short_map: Optional[Dict[str, str]] = None,
    short_re: Optional[re.Pattern] = None,
) -> List[str]:
    """Return matched event badge names (without brackets) for a headline/body; never returns INSIDER."""
    head = headline or ""
    if tt.TIER_F_RE.search(head):
        return []
    if has_tier_a is None:
        u = tt.load_default_universe() if universe is None else universe
        if short_map is None:
            sm, sr = arms._default_shorts()
        else:
            sm, sr = short_map, short_re
        has_tier_a = _has_deterministic_tier_a(head, body, u, sm, sr)
    if not has_tier_a:
        return []

    ctx_text = f"{head} {(body or '')[:600]}"
    out: List[str] = []
    for badge in EVENT_BADGES:
        if BADGE_PATTERNS[badge].search(head):
            if badge == "SUSPENSI/UMA" and not SUSPENSI_CTX_RE.search(ctx_text):
                continue
            out.append(badge)
    return out


def badges(
    headline: str,
    body: str = "",
    url: str = "",
    *,
    has_tier_a: Optional[bool] = None,
    universe: Optional[tt.Universe] = None,
    short_map: Optional[Dict[str, str]] = None,
    short_re: Optional[re.Pattern] = None,
) -> List[str]:
    """Return formatted badge tags (`[BADGE]`, `[Paywall]`) for a headline/body/URL; never INSIDER."""
    out = [
        f"[{b}]"
        for b in event_badges(
            headline,
            body,
            has_tier_a=has_tier_a,
            universe=universe,
            short_map=short_map,
            short_re=short_re,
        )
    ]
    if is_paywall_url(url):
        out.append("[Paywall]")
    return out


def wilson_lb(k_fail: int, n: int) -> float:
    """One-sided 95% Wilson lower bound for precision (`1 - wilson_upper(k_fail, n, z=1.96)`)."""
    if n <= 0:
        return 0.0
    return 1.0 - jp.wilson_upper(k_fail, n, z=WILSON_Z)


def supply_verdict(supply: int) -> Optional[str]:
    """Return `DROPPED (supply)` when `< 73` tier-A positives exist, else `None`."""
    return "DROPPED (supply)" if supply < MIN_SUPPLY else None


def badge_verdict(k_fail: int, n: int) -> str:
    """Return `KEEP` iff precision Wilson LB >= 0.95, else `DROP`."""
    return "KEEP" if wilson_lb(k_fail, n) >= LB_BAR else "DROP"


def draw_badge_sample(pool: Sequence, seed: int, badge: str, cap: int = SAMPLE_CAP) -> List:
    """Deterministically draw `min(cap, len(pool))` positives for `badge`."""
    ordered = sorted(pool, key=lambda x: (getattr(x, "sitemap_id", x), getattr(x, "ticker", "")))
    digest = hashlib.sha256(f"{seed}:{badge}".encode("utf-8")).hexdigest()
    badge_seed = int(digest[:16], 16)
    return random.Random(badge_seed).sample(ordered, min(cap, len(ordered)))


def load_frozen_arm_b_prime(path: Path = FROZEN_T2_PATH) -> dict:
    """Load and validate SYS-287's frozen Arm B' configuration."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("arm") != "B'":
        raise ValueError(f"SYS-278 requires frozen arm B', got {payload.get('arm')!r}")
    arms.validate_verifier_model(payload.get("verifier_model"))
    guide_path = REPO_ROOT / payload["guide_path"]
    guide_sha = hashlib.sha256(guide_path.read_bytes()).hexdigest()
    if guide_sha != payload.get("guide_sha256"):
        raise ValueError(f"Frozen Arm B' guide sha256 mismatch: {guide_sha} != {payload.get('guide_sha256')}")
    return payload


class _VerifierClient:
    """OpenAI-compatible single-call verifier (`qwen3.8-flash` with thinking disabled)."""

    def __init__(self, model: str, api_key: str, base_url: Optional[str]):
        from openai import OpenAI

        self.model = arms.validate_verifier_model(model)
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=VERIFY_TIMEOUT_S)

    def complete(self, prompt: str) -> Completion:
        extra = {"enable_thinking": False} if self.model.lower().startswith("qwen") else None
        try:
            response = call_guarded(
                lambda: self._client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0,
                    max_tokens=VERIFY_MAX_TOKENS,
                    response_format={"type": "json_object"},
                    extra_body=extra,
                )
            )
        except QuotaExhausted as e:
            raise ProviderQuotaExhausted(self.model, "unknown") from e
        except SummarizerError as e:
            raise ProviderTransientError(self.model, str(e)) from e
        choice = response.choices[0]
        usage = getattr(response, "usage", None)
        in_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
        out_tok = int(getattr(usage, "completion_tokens", 0) or 0)
        cut = "max_tokens" if getattr(choice, "finish_reason", None) == "length" else None
        return Completion(choice.message.content, in_tok, out_tok, cut_at=cut)


def _read_spend(spend_path: Path = SPEND_PATH) -> float:
    total = 0.0
    if spend_path.exists():
        for line in spend_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                total += float(json.loads(line).get("usd", 0.0))
    return total


def _append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _load_verify_cache(model: str, guide_sha256: str) -> Dict[str, str]:
    cache: Dict[str, str] = {}
    for path in (EXT_VERIFY_CACHE_PATH, VERIFY_CACHE_PATH):
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("model") == model and row.get("guide_sha256") == guide_sha256:
                cache[row["key"]] = row["reply"]
    return cache


def _verify_ambiguous_pairs(
    pairs: Sequence[Tuple[int, str, dict]],
    *,
    model: str,
    ticker_guide: str,
    ticker_guide_sha: str,
    usage_ds: SQLAlchemyKnowledgeDataSource,
    lock: threading.Lock,
) -> Tuple[Dict[str, str], Optional[str], float]:
    cache = _load_verify_cache(model, ticker_guide_sha)
    uncached = [(sid, ticker, item) for sid, ticker, item in pairs if f"{sid}|{ticker}" not in cache]
    prior = _read_spend()
    if uncached and not OPENAI_API_KEY:
        return {}, "OPENAI_API_KEY missing for uncached Arm B' verifier calls", 0.0
    if uncached and prior >= MAX_USD:
        return {}, f"spend cap ${MAX_USD:.2f} reached (${prior:.4f})", 0.0

    client = _VerifierClient(model, OPENAI_API_KEY, OPENAI_BASE_URL) if uncached else None
    stop_event = threading.Event()
    stop_reason: List[str] = []
    session_usd = [0.0]

    def verify_one(sid: int, ticker: str, item: dict) -> Tuple[str, Optional[str]]:
        key = f"{sid}|{ticker}"
        if key in cache:
            return key, jp.parse_answer(jp.TICKER, cache[key])
        if stop_event.is_set():
            return key, None
        prompt = jp.TICKER.prompt(ticker_guide, item)
        reply: Optional[Completion] = None
        last_exc: Optional[Exception] = None
        for attempt in range(JUDGE_RETRIES):
            try:
                reply = client.complete(prompt)
                break
            except ProviderQuotaExhausted as e:
                with lock:
                    if not stop_event.is_set():
                        stop_reason.append(f"verifier quota ({e.quota})")
                        stop_event.set()
                return key, None
            except Exception as e:
                last_exc = e
                time.sleep(min(4.0, 0.5 * (2 ** attempt)))
        if reply is None:
            with lock:
                if not stop_event.is_set():
                    stop_reason.append(f"verifier error ({str(last_exc)[:120]})")
            return key, None

        usd = arms.verifier_cost_usd(model, reply.input_tokens, reply.output_tokens)
        api_name = f"eval:{model}"
        with lock:
            usage_ds.increment_api_call_count(api_name, reply.input_tokens, reply.output_tokens, usd)
            session_usd[0] += usd
            _append_jsonl(
                SPEND_PATH,
                {"stage": "verifier", "api_name": api_name, "in": reply.input_tokens, "out": reply.output_tokens, "usd": usd},
            )
            if prior + session_usd[0] >= MAX_USD and not stop_event.is_set():
                stop_reason.append(f"spend cap ${MAX_USD:.2f}")
                stop_event.set()
            if reply.cut_at is None and reply.text is not None:
                cache[key] = reply.text
                _append_jsonl(
                    VERIFY_CACHE_PATH,
                    {
                        "model": model,
                        "key": key,
                        "guide_sha256": ticker_guide_sha,
                        "reply": reply.text,
                        "in_tok": reply.input_tokens,
                        "out_tok": reply.output_tokens,
                    },
                )
        if reply.cut_at is not None:
            return key, None
        return key, jp.parse_answer(jp.TICKER, reply.text)

    labels: Dict[str, str] = {}
    if uncached:
        with ThreadPoolExecutor(max_workers=VERIFIER_WORKERS) as pool:
            futs = [pool.submit(verify_one, sid, ticker, item) for sid, ticker, item in uncached]
            for fut in as_completed(futs):
                k, lab = fut.result()
                if lab is not None:
                    labels[k] = lab

    for sid, ticker, _ in pairs:
        k = f"{sid}|{ticker}"
        if k not in labels and k in cache:
            lab = jp.parse_answer(jp.TICKER, cache[k])
            if lab is not None:
                labels[k] = lab

    if len(labels) < len(pairs) and not stop_reason:
        stop_reason.append(f"{len(pairs) - len(labels)} ambiguous pairs unverified")
    return labels, (stop_reason[0] if stop_reason else None), session_usd[0]


def load_badge_pools(
    session,
    usage_ds: SQLAlchemyKnowledgeDataSource,
    frozen: dict,
    lock: threading.Lock,
) -> Tuple[Dict[str, List[BadgeArticle]], Dict[str, Tuple[int, int]], Optional[str], float]:
    """Query prod (read-only) across all history & all sources, returning Tier-A positives per badge."""
    universe = tt.load_default_universe()
    raw_conn = session.connection().connection
    with raw_conn.cursor() as cur:
        short_map = arms.load_short_aliases_db(cur, universe.valid_tickers)
    short_re = arms.compile_short_regex(short_map)

    rows = session.execute(
        text(
            "SELECT s.sitemap_id, s.sources, s.posted_at, s.headline, a.extracted_text, s.link "
            "FROM sitemaps s JOIN articles a USING (sitemap_id) "
            "WHERE s.headline IS NOT NULL AND a.extracted_text IS NOT NULL "
            "  AND length(trim(a.extracted_text)) > 0 AND s.headline ~* :rx"
        ),
        {"rx": SQL_BADGE_REGEX},
    ).fetchall()

    pools: Dict[str, List[BadgeArticle]] = {b: [] for b in EVENT_BADGES}
    breakdown: Dict[str, List[int]] = {b: [0, 0] for b in EVENT_BADGES}
    amb_rows: List[Tuple[int, str, int, str, str, str, str, List[str], List[str]]] = []
    amb_pair_items: Dict[Tuple[int, str], dict] = {}

    for sid, src, posted_at, head, body, url in rows:
        sid = int(sid)
        head = head or ""
        body = body or ""
        if tt.TIER_F_RE.search(head):
            continue
        matched = []
        ctx_text = f"{head} {body[:600]}"
        for b in EVENT_BADGES:
            if BADGE_PATTERNS[b].search(head):
                if b == "SUSPENSI/UMA" and not SUSPENSI_CTX_RE.search(ctx_text):
                    continue
                matched.append(b)
        if not matched:
            continue

        cands = _candidate_tickers(head, body, universe, short_map, short_re)
        if not cands:
            continue

        clear_t: List[str] = []
        amb_t: List[str] = []
        for t in cands:
            band = arms.arm_b_route(head, body, t, universe, short_map, short_re, b_prime=True)
            if band == "clear_A":
                clear_t.append(t)
            elif band == "ambiguous":
                amb_t.append(t)

        lead = " ".join(body.split())[:LEAD_CHARS]
        p = int(posted_at or 0)
        date_str = f"{p // 10000:04d}-{(p // 100) % 100:02d}-{p % 100:02d}" if p else "unknown"
        if clear_t:
            t = clear_t[0]
            art = BadgeArticle(
                sitemap_id=sid,
                source=src or "",
                posted_at=p,
                ticker=t,
                company=universe.company_names.get(t, t),
                headline=head,
                lead=lead,
                url=url or "",
                resolution="clear_A",
            )
            for b in matched:
                pools[b].append(art)
                breakdown[b][0] += 1
        elif amb_t:
            amb_rows.append((sid, src or "", p, head, lead, url or "", date_str, matched, amb_t))
            for t in amb_t:
                if (sid, t) not in amb_pair_items:
                    amb_pair_items[(sid, t)] = {
                        "ticker": t,
                        "company": universe.company_names.get(t, t),
                        "date": date_str,
                        "source": src or "",
                        "headline": head,
                        "lead": lead,
                    }

    ticker_guide = (REPO_ROOT / frozen["guide_path"]).read_text(encoding="utf-8")
    pair_list = [(sid, t, item) for (sid, t), item in sorted(amb_pair_items.items())]
    labels, stop_msg, verify_usd = _verify_ambiguous_pairs(
        pair_list,
        model=frozen["verifier_model"],
        ticker_guide=ticker_guide,
        ticker_guide_sha=frozen["guide_sha256"],
        usage_ds=usage_ds,
        lock=lock,
    )

    for sid, src, p, head, lead, url, _date_str, matched, amb_t in amb_rows:
        about_t = [t for t in amb_t if labels.get(f"{sid}|{t}") == "about"]
        if not about_t:
            continue
        t = about_t[0]
        art = BadgeArticle(
            sitemap_id=sid,
            source=src,
            posted_at=p,
            ticker=t,
            company=universe.company_names.get(t, t),
            headline=head,
            lead=lead,
            url=url,
            resolution="verified_amb",
        )
        for b in matched:
            pools[b].append(art)
            breakdown[b][1] += 1

    return pools, {b: (v[0], v[1]) for b, v in breakdown.items()}, stop_msg, verify_usd


def _load_panel_cache(guide_sha256: str) -> Dict[Tuple[str, str], str]:
    cache: Dict[Tuple[str, str], str] = {}
    if not PANEL_CACHE_PATH.exists():
        return cache
    for line in PANEL_CACHE_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("guide_sha256") != guide_sha256:
            continue
        cache[(row["judge"], row["key"])] = row["reply"]
    return cache


class _RetryingJudge:
    """Wrap OpenAICompatProvider with bounded transient retries so SumoPod drops leave 0 unjudged items."""

    def __init__(self, inner: OpenAICompatProvider):
        self._inner = inner
        self.name = inner.name
        self.priced = inner.priced

    def complete(self, prompt: str) -> Completion:
        for attempt in range(JUDGE_RETRIES):
            try:
                return self._inner.complete(prompt)
            except ProviderTransientError:
                if attempt + 1 >= JUDGE_RETRIES:
                    raise
                time.sleep(min(4.0, 0.5 * (2 ** attempt)))


def _build_panel_judges() -> List[_RetryingJudge]:
    if not OPENAI_API_KEY:
        raise SystemExit("SYS-278: OPENAI_API_KEY is required for the judge panel")
    return [
        _RetryingJudge(OpenAICompatProvider(OPENAI_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL)),
        _RetryingJudge(OpenAICompatProvider(GLM_JUDGE, OPENAI_API_KEY, OPENAI_BASE_URL, reasoning_effort="low")),
    ]


def _judge_badge_samples(
    samples: Dict[str, List[BadgeArticle]],
    badge_guide: str,
    badge_guide_sha: str,
    usage_ds: SQLAlchemyKnowledgeDataSource,
    lock: threading.Lock,
) -> Tuple[Dict[str, jp.Verdict], List[str], Optional[str], float]:
    cache = _load_panel_cache(badge_guide_sha)
    judges = _build_panel_judges()
    prior_spend = _read_spend()
    session_usd = [0.0]
    stop_event = threading.Event()
    stop_reason: List[str] = []

    def remember(judge: str, key: str, reply: str) -> None:
        with lock:
            cache[(judge, key)] = reply
            _append_jsonl(
                PANEL_CACHE_PATH,
                {"judge": judge, "key": key, "guide_sha256": badge_guide_sha, "reply": reply},
            )

    def log_usage(api_name: str, in_tok: int, out_tok: int, usd: float) -> None:
        with lock:
            usage_ds.increment_api_call_count(api_name, in_tok, out_tok, usd)
            session_usd[0] += usd
            _append_jsonl(
                SPEND_PATH,
                {"stage": "panel", "api_name": api_name, "in": in_tok, "out": out_tok, "usd": usd},
            )
            if prior_spend + session_usd[0] >= MAX_USD and not stop_event.is_set():
                stop_reason.append(f"spend cap ${MAX_USD:.2f}")
                stop_event.set()

    panel = jp.Panel(jp.BADGE, judges, log_usage, badge_guide, cache, remember)

    work: List[Tuple[str, dict]] = []
    for b in EVENT_BADGES:
        for art in samples.get(b, []):
            key = f"{art.sitemap_id}|{art.ticker}|{b}"
            work.append((key, art.to_badge_item(b)))

    verdicts: Dict[str, jp.Verdict] = {}
    unjudged: List[str] = []

    def judge_one(key: str, item: dict) -> Tuple[str, Optional[jp.Verdict]]:
        cached_only = all((j.name, key) in cache for j in judges)
        if not cached_only and stop_event.is_set():
            return key, None
        try:
            v = panel.judge(item, key=key)
            return key, v
        except jp.NoAnswer:
            return key, None
        except ProviderQuotaExhausted as e:
            with lock:
                if not stop_event.is_set():
                    stop_reason.append(f"panel quota ({e.quota})")
                    stop_event.set()
            return key, None

    with ThreadPoolExecutor(max_workers=PANEL_WORKERS) as pool:
        futs = [pool.submit(judge_one, k, it) for k, it in work]
        for fut in as_completed(futs):
            k, v = fut.result()
            if v is None:
                unjudged.append(k)
            else:
                verdicts[k] = v

    return verdicts, unjudged, (stop_reason[0] if stop_reason else None), session_usd[0]


def run_count(frozen: dict) -> int:
    client = SQLAlchemyClient()
    usage_ds = SQLAlchemyKnowledgeDataSource(client)
    lock = threading.Lock()
    with client.get_session() as session:
        pools, breakdown, stop_msg, verify_usd = load_badge_pools(session, usage_ds, frozen, lock)

    cum_usd = _read_spend()
    print(
        f"E1b badge supply (all history, all sources; frozen Arm {frozen['arm']} verifier={frozen['verifier_model']}):"
    )
    for b in EVENT_BADGES:
        supply = len(pools[b])
        c_a, v_a = breakdown[b]
        status = supply_verdict(supply) or f"ELIGIBLE (judge {min(SAMPLE_CAP, supply)})"
        print(f"  {b:<18} supply={supply:>5} (clear_A={c_a:>4}, verified_amb={v_a:>4})  {status}")
    print(f"spend: session=${verify_usd:.4f} cumulative=${cum_usd:.4f} cap=${MAX_USD:.2f} (eval:<model>)")
    if stop_msg:
        print(f"ERROR: {stop_msg}", file=sys.stderr)
        return 2
    if cum_usd > MAX_USD:
        print(f"ERROR: cumulative spend ${cum_usd:.4f} exceeds cap ${MAX_USD:.2f}", file=sys.stderr)
        return 1
    return 0


def run_judge(frozen: dict, seed: int) -> int:
    if not BADGE_GUIDE_PATH.exists():
        print(f"ERROR: missing guide {BADGE_GUIDE_PATH}", file=sys.stderr)
        return 2
    badge_guide_bytes = BADGE_GUIDE_PATH.read_bytes()
    badge_guide_sha = hashlib.sha256(badge_guide_bytes).hexdigest()
    badge_guide = badge_guide_bytes.decode("utf-8")

    client = SQLAlchemyClient()
    usage_ds = SQLAlchemyKnowledgeDataSource(client)
    lock = threading.Lock()
    with client.get_session() as session:
        pools, breakdown, stop_msg, verify_usd = load_badge_pools(session, usage_ds, frozen, lock)

    if stop_msg:
        print(f"ERROR (supply/verifier): {stop_msg}", file=sys.stderr)
        return 2

    samples: Dict[str, List[BadgeArticle]] = {}
    dropped_supply: List[str] = []
    for b in EVENT_BADGES:
        supply = len(pools[b])
        if supply_verdict(supply) is not None:
            dropped_supply.append(b)
        else:
            samples[b] = draw_badge_sample(pools[b], seed, b, cap=SAMPLE_CAP)

    verdicts, unjudged, panel_stop, panel_usd = _judge_badge_samples(
        samples, badge_guide, badge_guide_sha, usage_ds, lock
    )
    cum_usd = _read_spend()
    session_usd = verify_usd + panel_usd

    print(f"E1b per-badge precision (seed={seed}, guide={BADGE_GUIDE_PATH.as_posix()} sha256={badge_guide_sha}):")
    kept: List[str] = []
    dropped: List[str] = []
    badge_rows: Dict[str, dict] = {}
    incomplete = bool(unjudged) or bool(panel_stop)

    for b in EVENT_BADGES:
        supply = len(pools[b])
        c_a, v_a = breakdown[b]
        if b in dropped_supply:
            dropped.append(b)
            print(f"  {b:<18} supply={supply:<4} DROPPED (supply)")
            badge_rows[b] = {"supply": supply, "clear_A": c_a, "verified_amb": v_a, "verdict": "DROPPED (supply)"}
            continue
        drawn = samples[b]
        n = len(drawn)
        b_verdicts = [(art, verdicts.get(f"{art.sitemap_id}|{art.ticker}|{b}")) for art in drawn]
        missing = sum(1 for _, v in b_verdicts if v is None)
        if missing:
            incomplete = True
            print(f"  {b:<18} supply={supply:<4} n={n:<3} INCOMPLETE ({missing} unjudged)")
            badge_rows[b] = {"supply": supply, "n": n, "missing": missing, "verdict": "INCOMPLETE"}
            continue
        fails = [(art, v) for art, v in b_verdicts if v.label != "correct"]
        k_fail = len(fails)
        lb = wilson_lb(k_fail, n)
        verdict = badge_verdict(k_fail, n)
        if verdict == "KEEP":
            kept.append(b)
        else:
            dropped.append(b)
        print(
            f"  {b:<18} supply={supply:<4} n={n:<3} failures={k_fail:<2} Wilson_LB={lb:.4f} -> {verdict}"
        )
        for art, v in fails:
            print(f"      FAIL [{art.sitemap_id}|{art.ticker}] {art.headline[:95]} ({v.reason})")
        badge_rows[b] = {
            "supply": supply,
            "clear_A": c_a,
            "verified_amb": v_a,
            "n": n,
            "failures": k_fail,
            "wilson_lb": round(lb, 6),
            "verdict": verdict,
            "failed_examples": [
                {
                    "sitemap_id": art.sitemap_id,
                    "ticker": art.ticker,
                    "source": art.source,
                    "headline": art.headline,
                    "reason": v.reason,
                }
                for art, v in fails
            ],
        }

    print(f"kept={kept} dropped={dropped}")
    print(f"spend: session=${session_usd:.4f} cumulative=${cum_usd:.4f} cap=${MAX_USD:.2f} (eval:<model>)")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(
        json.dumps(
            {
                "ticket": "SYS-278",
                "seed": seed,
                "frozen_t2_arm": frozen["arm"],
                "verifier_model": frozen["verifier_model"],
                "badge_guide_sha256": badge_guide_sha,
                "badges": badge_rows,
                "kept": kept,
                "dropped": dropped,
                "spend_session_usd": round(session_usd, 6),
                "spend_cumulative_usd": round(cum_usd, 6),
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    if panel_stop:
        print(f"ERROR: {panel_stop}", file=sys.stderr)
        return 2
    if incomplete:
        print(f"ERROR: {len(unjudged)} items unjudged", file=sys.stderr)
        return 2
    if cum_usd > MAX_USD:
        print(f"ERROR: cumulative spend ${cum_usd:.4f} exceeds cap ${MAX_USD:.2f}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--count", action="store_true", help="print all-history tier-A positives per badge (read-only)")
    parser.add_argument("--judge", action="store_true", help="judge min(150, supply) positives per eligible badge")
    parser.add_argument("--seed", type=int, default=20261204, help="deterministic draw seed for --judge")
    args = parser.parse_args()
    if args.count == args.judge:
        parser.error("pass exactly one of --count or --judge")
    frozen = load_frozen_arm_b_prime()
    if args.count:
        return run_count(frozen)
    return run_judge(frozen, args.seed)


if __name__ == "__main__":
    sys.exit(main())
