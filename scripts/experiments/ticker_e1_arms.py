"""SYS-286 (#597): E1 method search arms -- two-sided rules (A) vs rules + out-of-family verifier (B).

Pure tagging, routing, and frozen-draw helpers (no DB side effects at import time).
"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import random
import re
import sys
from typing import Callable, Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple

_THIS_DIR = Path(__file__).resolve().parent
REPO_ROOT = _THIS_DIR.parents[1]
for _p in (str(_THIS_DIR), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ticker_tagger_e1 as tt  # noqa: E402
from newscrawler.core import judge_panel as jp  # noqa: E402


FLOW_RE = re.compile(
    r"\b(asing|net (?:buy|sell)|ihsg|indeks|lq45|idx80|idx30|kompas100|msci|hsc|bobot|penggerak|"
    r"dikoleksi|diserok|dilepas|diborong|borong|top gainers?|top losers?|daftar|"
    r"(?:\d+|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh) saham)\b",
    re.I,
)
FLOW_MULTI_RE = re.compile(r"\b(daftar|rombongan|top gainers?|top losers?)\b", re.I)
ROUNDUP_RE = re.compile(r"\b(berita populer|terpopuler|rangkuman|populer sepekan)\b", re.I)
LIST_COUNT_RE = re.compile(r"(?<![.,\d-])\b(?:[2-9]|[1-9]\d+)\s+(?:emiten|saham)\b", re.I)

_PROMPT_TEMPLATE_ITEM: Dict[str, str] = {
    "ticker": "{ticker}",
    "company": "{company}",
    "date": "{date}",
    "source": "{source}",
    "headline": "{headline}",
    "lead": "{lead}",
}
SYS286_VERIFIER_PROMPT_SHA256 = "d48ac94db23b607225228e3d10ea889c84d27ebbabb096fb8000936d1b715f1f"

# Brand, product, sponsorship, and subsidiary phrases where a single-word short alias
# refers to an event/sub-brand rather than the listed parent company's corporate/stock news.
BRAND_COLLISION_RE = re.compile(
    r"\b("
    r"bri\s+(?:liga\s*1|super\s+league|peduli|link|mo|fest|run|life|finance|insurance|multifinance|ventura|danareksa|mikro)"
    r"|brilink|brimo|piala\s+bri|liga\s+1\s+bri"
    r"|bca\s+(?:syariah|finance|life|insurance|sekuritas|digital|expo|multifinance|peduli)|blu\s+by\s+bca"
    r"|bni\s+(?:life|sekuritas|multifinance|asset|java\s+jazz|fleksi|wondr|peduli)"
    r"|btn\s+(?:run|syariah|properti|expo)"
    r"|bsi\s+(?:maslahat|international\s+expo|aceh|run)"
    r"|telkom\s+(?:university|akses|sigma|sat|infra|metra|edukasi|peduli)"
    r"|astra\s+(?:otoparts|agro|honda|daihatsu|isuzu|motor|infra|property|credit|life|financial|world|graphia|sedaya|international\s+foundation)"
    r"|indofood\s+(?:cbp|agri|sukses\s+makmur\s+cbp|fritolay)"
    r"|waskita\s+(?:beton|toll|karya\s+realty|precast)"
    r"|summarecon\s+(?:mall|mal|bekasi|serpong|bandung|bogor|kelapa\s+gading|crown|emerald|makassar|karawang)"
    r"|mitra\s+bukalapak"
    r")\b",
    re.I,
)

FORBIDDEN_VERIFIER_FAMILIES: Tuple[str, ...] = ("deepseek", "glm")
WIN_LB_BAR = 0.965
WIN_RECALL_BAR = 0.78

# Conservative per-1M token pricing (input, output) USD for non-panel verifier models.
VERIFIER_PRICE_PER_M: Dict[str, Tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-5-nano": (0.05, 0.40),
    "gpt-5-mini": (0.25, 2.00),
    "gpt-5.4-nano": (0.05, 0.40),
    "gpt-5.4-mini": (0.25, 2.00),
    "qwen3.8-flash": (0.10, 0.30),
    "gemini/gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini/gemini-3.1-flash-lite": (0.10, 0.40),
}


# ---------------------------------------------------------------------------
# Frozen draw helpers (AC1)
# ---------------------------------------------------------------------------


def draw_keys(
    pool: Sequence[Tuple[int, str]],
    n: int,
    seed: int,
    max_sitemap_id: Optional[int] = None,
    exclude: Optional[Iterable[Tuple[int, str]]] = None,
) -> Tuple[int, List[Tuple[int, str]]]:
    """Deterministically sample up to `n` `(sitemap_id, ticker)` keys capped at `max_sitemap_id`."""
    cleaned = {(int(sid), str(ticker)) for sid, ticker in pool}
    if max_sitemap_id is not None:
        cleaned = {(sid, t) for sid, t in cleaned if sid <= max_sitemap_id}
    if exclude is not None:
        cleaned -= {(int(sid), str(t)) for sid, t in exclude}
    sorted_pool = sorted(cleaned)
    cap_sid = max((sid for sid, _ in sorted_pool), default=0) if max_sitemap_id is None else int(max_sitemap_id)
    sampled = random.Random(seed).sample(sorted_pool, min(n, len(sorted_pool)))
    return cap_sid, sampled


def check_draw_writable(path: Path, out: Optional[Path] = None) -> Path:
    """Refuse overwriting an existing draw file unless `--out` is explicitly provided."""
    target = Path(out) if out is not None else Path(path)
    if out is None and target.exists():
        print(f"SYS-286: refusing to overwrite existing draw file {target} without --out", file=sys.stderr)
        raise SystemExit(2)
    return target


def write_draw_file(
    path: Path,
    pool: Sequence[Tuple[int, str]],
    n: int,
    seed: int,
    out: Optional[Path] = None,
    window: Tuple[int, int] = (20261101, 20261130),
    max_sitemap_id: Optional[int] = None,
    exclude: Optional[Iterable[Tuple[int, str]]] = None,
) -> dict:
    """Freeze a draw to JSON, exiting 2 if `path` exists and `out` is not supplied."""
    target = check_draw_writable(path, out=out)
    excluded = {(int(sid), str(t)) for sid, t in exclude} if exclude is not None else None
    max_sid, keys = draw_keys(pool, n, seed, max_sitemap_id=max_sitemap_id, exclude=excluded)
    eligible = {(int(sid), str(t)) for sid, t in pool}
    if max_sitemap_id is not None:
        eligible = {(sid, t) for sid, t in eligible if sid <= max_sid}
    if excluded is not None:
        eligible -= excluded
    payload: dict = {
        "seed": seed,
        "window": [int(window[0]), int(window[1])],
        "max_sitemap_id": max_sid,
        "n": len(keys),
        "pool_size": len(eligible),
        "keys": [[sid, t] for sid, t in keys],
    }
    if excluded is not None:
        payload["excluded_n"] = len(excluded)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def load_or_verify_draw(
    path: Path,
    pool: Sequence[Tuple[int, str]],
    seed: int,
    exclude: Optional[Iterable[Tuple[int, str]]] = None,
) -> List[Tuple[int, str]]:
    """Load a frozen draw and verify that redrawing up to `max_sitemap_id` reproduces its exact keys."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    max_sid = int(payload["max_sitemap_id"])
    stored = [(int(sid), str(t)) for sid, t in payload["keys"]]
    excluded = {(int(sid), str(t)) for sid, t in exclude} if exclude is not None else None
    if excluded is not None:
        overlap = set(stored) & excluded
        if overlap:
            raise ValueError(f"Frozen draw {path} overlaps excluded keys ({len(overlap)})")
    draw_seed = int(payload.get("seed", seed))
    _, redrawn = draw_keys(pool, len(stored), draw_seed, max_sitemap_id=max_sid, exclude=excluded)
    if redrawn != stored:
        raise ValueError(
            f"Frozen draw mismatch in {path} (max_sitemap_id={max_sid}): "
            f"expected {len(stored)} keys, redrawn {len(redrawn)}"
        )
    return stored


# ---------------------------------------------------------------------------
# R1 single-word short aliases
# ---------------------------------------------------------------------------


def load_short_aliases(
    csv_path: Path = tt.ALIASES_CSV,
    valid_tickers: Optional[FrozenSet[str]] = None,
) -> Dict[str, str]:
    """Load single-word `kind='short'` aliases (`len >= 3`) from the reference CSV."""
    out: Dict[str, str] = {}
    for row in tt._iter_csv_rows(csv_path):
        if (row.get("kind") or "").strip() != "short":
            continue
        ticker = (row.get("ticker") or "").strip()
        if valid_tickers is not None and ticker not in valid_tickers:
            continue
        n = tt.norm(row.get("alias") or "")
        if len(n) >= 3 and " " not in n:
            out.setdefault(n, ticker)
    return out


def load_short_aliases_db(cur, valid_tickers: FrozenSet[str]) -> Dict[str, str]:
    """Load single-word `kind='short'` aliases (`len >= 3`) from Postgres."""
    cur.execute("SELECT ticker, alias FROM listed_company_aliases WHERE kind = %s", ("short",))
    out: Dict[str, str] = {}
    for ticker, alias in cur.fetchall():
        if ticker not in valid_tickers:
            continue
        n = tt.norm(alias or "")
        if len(n) >= 3 and " " not in n:
            out.setdefault(n, ticker)
    return out


def compile_short_regex(short_map: Dict[str, str]) -> Optional[re.Pattern]:
    if not short_map:
        return None
    words = sorted(short_map.keys(), key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")\b", re.I)


def find_short_aliases(
    text: str,
    short_map: Dict[str, str],
    short_re: Optional[re.Pattern] = None,
) -> Set[str]:
    """Detect single-word short aliases after stripping brand-collision phrases."""
    if not text or not short_map:
        return set()
    rx = short_re if short_re is not None else compile_short_regex(short_map)
    if rx is None:
        return set()
    cleaned = BRAND_COLLISION_RE.sub(" ", text)
    return {short_map[m.group(1).lower()] for m in rx.finditer(cleaned)}


# ---------------------------------------------------------------------------
# Arm A: two-sided rules (L1-L7 + R1 + R2)
# ---------------------------------------------------------------------------


_DEFAULT_SHORT_MAP: Optional[Dict[str, str]] = None
_DEFAULT_SHORT_RE: Optional[re.Pattern] = None


def _default_shorts() -> Tuple[Dict[str, str], Optional[re.Pattern]]:
    global _DEFAULT_SHORT_MAP, _DEFAULT_SHORT_RE
    if _DEFAULT_SHORT_MAP is None:
        u = tt.load_default_universe()
        _DEFAULT_SHORT_MAP = load_short_aliases(valid_tickers=u.valid_tickers)
        _DEFAULT_SHORT_RE = compile_short_regex(_DEFAULT_SHORT_MAP)
    return _DEFAULT_SHORT_MAP, _DEFAULT_SHORT_RE


def _strong_in_text(text: str, valid_tickers: FrozenSet[str]) -> Set[str]:
    found: Set[str] = set()
    for pat in tt.STRONG_ANCHORS:
        for tok in pat.findall(text or ""):
            if tok in valid_tickers:
                found.add(tok)
    return found


def arm_a_analyze(
    headline: str,
    body: str,
    universe: tt.Universe,
    short_map: Dict[str, str],
    short_re: Optional[re.Pattern] = None,
    *,
    open_cap: int = 5,
    non_head_open_cap: int = 3,
) -> Tuple[Dict[str, str], Dict[str, Optional[str]]]:
    """Arm A two-sided rules: precision levers L1-L7 plus recall levers R1 and R2."""
    head = headline or ""
    body = body or ""
    lead = tt.lead_text(body)
    opening = tt.opening_text(body)
    ctx = bool(tt.CTX_RE.search(head)) or bool(tt.CTX_RE.search(body))
    head_ctx = bool(tt.CTX_RE.search(head))

    head_codes = {t for t in tt.CODE_RE.findall(head) if t in universe.valid_tickers}
    head_aliases = tt.find_aliases(head, universe)
    head_short = find_short_aliases(head, short_map, short_re) if ctx else set()
    head_anchors = tt.find_anchors(head, universe, ctx)
    lead_anchors = tt.find_anchors(lead, universe, ctx)
    open_anchors = tt.find_anchors(opening, universe, ctx)
    body_anchors = tt.find_anchors(body, universe, ctx)
    open_aliases = tt.find_aliases(opening, universe)
    body_aliases = tt.find_aliases(body, universe)
    strong_body = _strong_in_text(body, universe.valid_tickers)

    is_f = bool(tt.TIER_F_RE.search(head))
    is_recap = bool(tt.RECAP_L_RE.search(head))
    is_roundup = bool(ROUNDUP_RE.search(head))
    is_flow = bool(FLOW_RE.search(head))
    is_exempt = any(rx.search(head) for rx in tt.EXEMPT_L_RES)

    # L3: multi-word alias_head requires finance context (head or body).
    head_eligible: Set[str] = set(head_aliases) if ctx else set()
    head_eligible |= head_short
    # L6: code in headline without finance word in headline needs a strong anchor in body (or alias_head).
    for tok in head_codes:
        if tok in universe.collisions:
            if tok in head_anchors or tok in body_anchors:
                head_eligible.add(tok)
        elif ctx:
            if head_ctx or tok in head_aliases or tok in strong_body:
                head_eligible.add(tok)

    # Market-flow / recap headlines still classify non-collision headline codes as Tier L.
    flow_head_cands = {t for t in head_codes if t not in universe.collisions} | head_aliases | head_short
    flow_demote = is_flow and (
        len(flow_head_cands) >= 2
        or len(head_eligible) >= 2
        or len(head_eligible) == 0
        or len(open_anchors | open_aliases | head_eligible) >= open_cap
        or bool(FLOW_MULTI_RE.search(head))
    )
    if not is_exempt and (flow_demote or is_recap or is_roundup):
        head_eligible |= flow_head_cands

    open_tickers = head_eligible | open_anchors | open_aliases
    body_tickers = body_anchors | body_aliases
    all_cands = head_codes | head_aliases | head_short | body_anchors | body_aliases

    # Keep un-promoted head_codes that failed ctx/L6 only if they had body evidence.
    cands = head_eligible | body_tickers

    # L5: when headline names no ticker, keep only the first lead-anchored ticker eligible for A.
    first_lead: Optional[str] = None
    if not head_eligible and lead_anchors:
        first_lead = min(lead_anchors, key=lambda t: (lead.find(t) if lead.find(t) >= 0 else 10**6, t))

    body_list_demote = len(body_tickers) >= 8

    tiers: Dict[str, str] = {}
    reasons: Dict[str, Optional[str]] = {}
    for tok in all_cands:
        if tok not in cands:
            continue
        in_head = tok in head_eligible
        in_lead_anchor = tok in lead_anchors

        # L4: if headline names a ticker, another ticker only in the lead is M.
        if not in_head and head_eligible:
            tiers[tok] = "M"
            reasons[tok] = None
            continue
        # L5: if headline names no ticker, only first lead anchor can reach A (unless exempt).
        if not in_head and not is_exempt and first_lead is not None and tok != first_lead:
            tiers[tok] = "M"
            reasons[tok] = None
            continue

        if in_head or in_lead_anchor:
            if not is_exempt and (is_recap or is_roundup):
                tiers[tok] = "L"
                reasons[tok] = "recap" if is_recap else "roundup"
                continue
            if is_f:
                tiers[tok] = "F"
                reasons[tok] = None
                continue
            reason: Optional[str] = None
            if not is_exempt:
                if flow_demote:
                    reason = "flow"
                elif body_list_demote and head_eligible != {tok}:
                    reason = "body>=8"
                elif len(open_tickers) >= open_cap:
                    # R2: re-admit headline ticker demoted by open>=5 when headline names <= 2 tickers.
                    if not (in_head and len(head_eligible) <= 2):
                        reason = f"open>={open_cap}"
                elif not in_head and len(open_tickers) >= non_head_open_cap:
                    reason = f"non_head_open>={non_head_open_cap}"
            if reason is not None:
                tiers[tok] = "L"
                reasons[tok] = reason
            else:
                tiers[tok] = "A"
                reasons[tok] = None
        else:
            tiers[tok] = "M"
            reasons[tok] = None
    return tiers, reasons


def arm_a_tag_article(
    headline: str,
    body: str,
    universe: Optional[tt.Universe] = None,
    short_map: Optional[Dict[str, str]] = None,
    short_re: Optional[re.Pattern] = None,
) -> Dict[str, str]:
    """Return `{ticker: tier}` under Arm A's two-sided rules."""
    u = tt.load_default_universe() if universe is None else universe
    if short_map is None:
        sm, sr = _default_shorts()
    else:
        sm, sr = short_map, short_re
    tiers, _ = arm_a_analyze(headline, body, u, sm, sr)
    return tiers


def arm_a_tier(
    headline: str,
    body: str,
    ticker: str,
    universe: Optional[tt.Universe] = None,
    short_map: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """Return Arm A's tier (`A`, `F`, `L`, `M`, or None) for `ticker`."""
    return arm_a_tag_article(headline, body, universe=universe, short_map=short_map).get(ticker)


# ---------------------------------------------------------------------------
# Arm B: rules settle clear cases; out-of-family verifier decides ambiguous band
# ---------------------------------------------------------------------------


def validate_verifier_model(model: Optional[str]) -> str:
    """Enforce that Arm B's verifier is outside the deepseek and glm panel families (exit 2)."""
    m = (model or "").strip()
    low = m.lower()
    if not m or any(fam in low for fam in FORBIDDEN_VERIFIER_FAMILIES):
        print(
            f"SYS-286: verifier model {model!r} is in a forbidden panel family ({FORBIDDEN_VERIFIER_FAMILIES}); refusing to start",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return m


def verifier_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    p_in, p_out = VERIFIER_PRICE_PER_M.get(model, (0.15, 0.60))
    return (max(0, input_tokens) * p_in + max(0, output_tokens) * p_out) / 1_000_000


def arm_b_route(
    headline: str,
    body: str,
    ticker: str,
    universe: tt.Universe,
    short_map: Dict[str, str],
    short_re: Optional[re.Pattern] = None,
    *,
    b_prime: bool = False,
) -> str:
    """Classify `(article, ticker)` into `clear_A`, `clear_F`, `clear_L`, `clear_M`, `clear_none`, or `ambiguous`."""
    head = headline or ""
    body = body or ""
    lead = tt.lead_text(body)
    opening = tt.opening_text(body)
    ctx = bool(tt.CTX_RE.search(head)) or bool(tt.CTX_RE.search(body))
    head_ctx = bool(tt.CTX_RE.search(head))

    head_codes = {t for t in tt.CODE_RE.findall(head) if t in universe.valid_tickers}
    head_aliases = tt.find_aliases(head, universe)
    head_short_all = find_short_aliases(head, short_map, short_re)
    head_short = head_short_all if ctx else set()
    lead_anchors = tt.find_anchors(lead, universe, ctx)
    lead_aliases = tt.find_aliases(lead, universe)
    open_anchors = tt.find_anchors(opening, universe, ctx)
    open_aliases = tt.find_aliases(opening, universe)
    body_anchors = tt.find_anchors(body, universe, ctx)
    body_aliases = tt.find_aliases(body, universe)
    strong_all = _strong_in_text(head + "\n" + body, universe.valid_tickers)

    hc_base = head_codes | head_aliases
    hc_all = hc_base | head_short
    head_named = hc_base | head_short_all
    open_tickers = hc_base | open_anchors | open_aliases
    body_tickers = body_anchors | body_aliases

    is_f = bool(tt.TIER_F_RE.search(head))
    is_recap = bool(tt.RECAP_L_RE.search(head))
    is_roundup = bool(ROUNDUP_RE.search(head))
    is_flow = bool(FLOW_RE.search(head))
    is_list_head = b_prime and (len(head_named) >= 3 or bool(LIST_COUNT_RE.search(head)))
    is_exempt = any(rx.search(head) for rx in tt.EXEMPT_L_RES)
    has_q = "?" in head

    if is_f:
        return "clear_F"
    if not is_exempt and (
        is_recap
        or is_roundup
        or is_list_head
        or (is_flow and (len(hc_all) >= 2 or len(hc_all) == 0))
    ):
        return "clear_L"
    if not is_exempt and len(body_tickers) >= 8 and hc_all != {ticker}:
        return "clear_L"

    if (
        hc_all == {ticker}
        and ticker in hc_base
        and not is_flow
        and not has_q
        and ((ticker in strong_all) or (ticker in head_codes and ticker not in universe.collisions and head_ctx))
        and (is_exempt or len(open_tickers) < 5)
    ):
        return "clear_A"

    in_head_usable = ticker in hc_all and (
        ticker not in universe.collisions
        or ticker in strong_all
        or ticker in head_aliases
        or ticker in head_short
    )
    if in_head_usable or ticker in lead_anchors or (ticker in lead_aliases and ctx):
        return "ambiguous"

    if ticker in body_tickers:
        return "clear_M"
    return "clear_none"


@dataclass(frozen=True)
class ArmBDecision:
    route: str          # 'alert' | 'digest'
    tier: Optional[str] # 'A', 'F', 'L', 'M', or None
    band: str           # 'clear_A', 'clear_F', 'clear_L', 'clear_M', 'clear_none', 'ambiguous'
    verified: bool
    reason: str = ""


class ArmBVerifier:
    """Fail-closed verifier routing for Arm B (clear rules take 0 calls; ambiguous takes 1)."""

    def __init__(
        self,
        model: str,
        guide_text: str,
        complete_fn: Callable[[str], object],
        log_usage: Callable[[str, int, int, float], None],
        get_daily_spend: Optional[Callable[[str], float]] = None,
        daily_cap_usd: float = 1.0,
        universe: Optional[tt.Universe] = None,
        short_map: Optional[Dict[str, str]] = None,
        b_prime: bool = False,
    ):
        self.model = validate_verifier_model(model)
        self.api_name = f"ticker-verify:{self.model}"
        self.guide_text = guide_text
        self.complete_fn = complete_fn
        self.log_usage = log_usage
        self.get_daily_spend = get_daily_spend
        self.daily_cap_usd = float(daily_cap_usd)
        self.universe = tt.load_default_universe() if universe is None else universe
        if short_map is None:
            self.short_map, self.short_re = _default_shorts()
        else:
            self.short_map = short_map
            self.short_re = compile_short_regex(short_map)
        self.b_prime = bool(b_prime)

    def decide(
        self,
        headline: str,
        body: str,
        ticker: str,
        *,
        company: str = "",
        source: str = "",
        date_str: str = "",
    ) -> ArmBDecision:
        band = arm_b_route(headline, body, ticker, self.universe, self.short_map, self.short_re, b_prime=self.b_prime)
        if band == "clear_A":
            return ArmBDecision(route="alert", tier="A", band=band, verified=False, reason="clear_A")
        if band == "clear_F":
            return ArmBDecision(route="digest", tier="F", band=band, verified=False, reason="clear_F")
        if band == "clear_L":
            return ArmBDecision(route="digest", tier="L", band=band, verified=False, reason="clear_L")
        if band == "clear_M":
            return ArmBDecision(route="digest", tier="M", band=band, verified=False, reason="clear_M")
        if band == "clear_none":
            return ArmBDecision(route="digest", tier=None, band=band, verified=False, reason="clear_none")

        # Ambiguous band: check daily spend cap first, then make at most 1 call; fail closed to digest.
        if self.get_daily_spend is not None and self.get_daily_spend(self.api_name) >= self.daily_cap_usd:
            return ArmBDecision(route="digest", tier="M", band=band, verified=False, reason="daily_cap_spent")

        lead = " ".join((body or "").split())[:600]
        comp = company or self.universe.company_names.get(ticker, ticker)
        prompt = jp.TICKER.prompt(
            self.guide_text,
            {
                "ticker": ticker,
                "company": comp,
                "date": date_str or "2026-11-01",
                "source": source or "UNKNOWN",
                "headline": headline or "",
                "lead": lead,
            },
        )
        try:
            reply = self.complete_fn(prompt)
        except Exception as exc:  # noqa: BLE001 -- fail closed on error, timeout, or quota
            return ArmBDecision(route="digest", tier="M", band=band, verified=False, reason=f"error:{type(exc).__name__}")

        in_tok = int(getattr(reply, "input_tokens", 0) or 0)
        out_tok = int(getattr(reply, "output_tokens", 0) or 0)
        usd = verifier_cost_usd(self.model, in_tok, out_tok)
        self.log_usage(self.api_name, in_tok, out_tok, usd)

        if getattr(reply, "cut_at", None) is not None:
            return ArmBDecision(route="digest", tier="M", band=band, verified=True, reason="cut_at_max_tokens")
        label = jp.parse_answer(jp.TICKER, getattr(reply, "text", None))
        if label == "about":
            return ArmBDecision(route="alert", tier="A", band=band, verified=True, reason="verifier:about")
        return ArmBDecision(route="digest", tier="M", band=band, verified=True, reason=f"verifier:{label or 'invalid'}")


# ---------------------------------------------------------------------------
# Winner selection (AC4)
# ---------------------------------------------------------------------------


def pick_winner(
    arm_a_lb: float,
    arm_a_recall: float,
    arm_b_lb: float,
    arm_b_recall: float,
) -> str:
    """Return `A` if A clears LB >= 0.965 and recall >= 0.78, else `B` if B clears, else `NONE`."""
    if arm_a_lb >= WIN_LB_BAR and arm_a_recall >= WIN_RECALL_BAR:
        return "A"
    if arm_b_lb >= WIN_LB_BAR and arm_b_recall >= WIN_RECALL_BAR:
        return "B"
    return "NONE"


# ---------------------------------------------------------------------------
# SYS-287: B' vs B selection and T2 freeze helpers
# ---------------------------------------------------------------------------


def verifier_prompt_sha256(guide_text: str) -> str:
    """Return sha256 of the frozen `jp.TICKER.prompt` template over `guide_text`."""
    rendered = jp.TICKER.prompt(guide_text, _PROMPT_TEMPLATE_ITEM)
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def arm_rule_set(arm: str) -> dict:
    """Return the frozen deterministic rule set for Arm B or Arm B'."""
    if arm not in ("B", "B'"):
        raise ValueError(f"SYS-287: unsupported T2 arm {arm!r} (expected 'B' or \"B'\")")
    is_bp = arm == "B'"
    return {
        "b_prime": is_bp,
        "list_headline_demotion": is_bp,
        "list_headline_min_tickers": 3 if is_bp else None,
        "list_count_regex": LIST_COUNT_RE.pattern if is_bp else None,
        "flow_regex": FLOW_RE.pattern,
        "roundup_regex": ROUNDUP_RE.pattern,
        "brand_collision_regex": BRAND_COLLISION_RE.pattern,
        "tier_f_regex": tt.TIER_F_RE.pattern,
        "recap_l_regex": tt.RECAP_L_RE.pattern,
        "exempt_l_regexes": [rx.pattern for rx in tt.EXEMPT_L_RES],
        "ctx_regex": tt.CTX_RE.pattern,
        "clear_a_open_cap": 5,
        "body_list_cap": 8,
        "fail_closed_route": "digest",
        "verifier_extra_body": {"enable_thinking": False},
        "verifier_temperature": 0,
        "verifier_response_format": {"type": "json_object"},
        "verifier_usage_prefix": "ticker-verify:",
    }


def pick_t2_arm(
    b_lb: float,
    b_recall: float,
    b_prime_lb: float,
    b_prime_recall: float,
) -> str:
    """Pick B' iff LB(B') > LB(B) strictly and recall(B') >= 0.78; otherwise pick B."""
    if b_prime_lb > b_lb and b_prime_recall >= WIN_RECALL_BAR:
        return "B'"
    return "B"


def build_t2_freeze_payload(
    arm: str,
    verifier_model: str,
    guide_text: str,
    guide_path: str = "data/ticker_eval/ticker_guide.md",
    dev_results: Optional[dict] = None,
) -> dict:
    """Build the T2 freeze payload after validating the out-of-family verifier model."""
    model = validate_verifier_model(verifier_model)
    payload: dict = {
        "ticket": "SYS-287",
        "arm": arm,
        "verifier_model": model,
        "verifier_prompt_sha256": verifier_prompt_sha256(guide_text),
        "guide_path": guide_path,
        "guide_sha256": hashlib.sha256(guide_text.encode("utf-8")).hexdigest(),
        "rules": arm_rule_set(arm),
    }
    if dev_results is not None:
        payload["dev_results"] = dev_results
    return payload


def write_t2_freeze_file(
    path: Path,
    arm: str,
    verifier_model: str,
    guide_text: str,
    guide_path: str = "data/ticker_eval/ticker_guide.md",
    dev_results: Optional[dict] = None,
) -> dict:
    """Write the T2 freeze JSON, exiting 2 if `path` already exists."""
    target = Path(path)
    if target.exists():
        print(f"SYS-287: refusing to overwrite existing freeze file {target}", file=sys.stderr)
        raise SystemExit(2)
    payload = build_t2_freeze_payload(
        arm=arm,
        verifier_model=verifier_model,
        guide_text=guide_text,
        guide_path=guide_path,
        dev_results=dev_results,
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return payload


def verify_t2_freeze_file(path: Path, expected: dict) -> dict:
    """Verify an existing T2 freeze JSON matches `expected`; exit 2 on mismatch."""
    existing = json.loads(Path(path).read_text(encoding="utf-8"))
    for field in ("arm", "verifier_model", "verifier_prompt_sha256", "guide_sha256", "rules"):
        if existing.get(field) != expected.get(field):
            print(
                f"SYS-287: freeze file {path} mismatch on {field}: {existing.get(field)!r} != {expected.get(field)!r}",
                file=sys.stderr,
            )
            raise SystemExit(2)
    return existing
