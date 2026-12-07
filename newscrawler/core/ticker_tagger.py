"""Ticker-news tagger (ADR-037 §3.1, SYS-291): the frozen Arm B' rules, pure, no I/O.

Each (article, ticker) pair is routed to one band:
- `clear_A`: alertable without a verifier call (one anchored headline ticker);
- `clear_L`: list/recap/market-flow article (digest);
- `F`: analyst-opinion / SEO headline (digest; wins over badges);
- `M`: body-only mention (digest);
- `ambiguous`: headline or lead evidence the rules cannot settle; `ticker_verifier` decides it.
A ticker with no evidence is not tagged (`route` returns None).

`RULE_SET` is `data/ticker_eval/e1_t2_frozen.json` "rules" (SYS-287) and must not drift from it:
changing a rule means a new freeze and a new held-out run. The universe (tickers, aliases,
collision list) is passed in; `ticker_reference` loads it from the committed reference files.
"""
import collections
from dataclasses import dataclass, field
import re
from typing import Dict, FrozenSet, Iterable, Optional, Set, Tuple


RULE_SET: dict = {
    "b_prime": True,
    "list_headline_demotion": True,
    "list_headline_min_tickers": 3,
    "list_count_regex": r"(?<![.,\d-])\b(?:[2-9]|[1-9]\d+)\s+(?:emiten|saham)\b",
    "flow_regex": (
        r"\b(asing|net (?:buy|sell)|ihsg|indeks|lq45|idx80|idx30|kompas100|msci|hsc|bobot|penggerak|"
        r"dikoleksi|diserok|dilepas|diborong|borong|top gainers?|top losers?|daftar|"
        r"(?:\d+|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh) saham)\b"
    ),
    "roundup_regex": r"\b(berita populer|terpopuler|rangkuman|populer sepekan)\b",
    "brand_collision_regex": (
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
        r")\b"
    ),
    "tier_f_regex": r"\b(rekomendasi|saham pilihan|target harga|layak dikoleksi|prospek saham)\b",
    "recap_l_regex": r"\b(top gainers?|top losers?)\b",
    "exempt_l_regexes": [
        r"\b(suspensi|suspend|disuspensi|uma|unusual market activity|digembok)\b",
        r"\b(rights issue|hmetd|private placement|pmthmetd|penambahan modal)\b",
    ],
    "ctx_regex": r"\b(saham|emiten|tbk|perseroan|bursa|ihsg)\b",
    "clear_a_open_cap": 5,
    "body_list_cap": 8,
    "fail_closed_route": "digest",
    "verifier_extra_body": {"enable_thinking": False},
    "verifier_temperature": 0,
    "verifier_response_format": {"type": "json_object"},
    "verifier_usage_prefix": "ticker-verify:",
}

BANDS: Tuple[str, ...] = ("clear_A", "clear_L", "ambiguous", "F", "M")

LIST_COUNT_RE = re.compile(RULE_SET["list_count_regex"], re.I)
FLOW_RE = re.compile(RULE_SET["flow_regex"], re.I)
ROUNDUP_RE = re.compile(RULE_SET["roundup_regex"], re.I)
BRAND_COLLISION_RE = re.compile(RULE_SET["brand_collision_regex"], re.I)
TIER_F_RE = re.compile(RULE_SET["tier_f_regex"], re.I)
RECAP_L_RE = re.compile(RULE_SET["recap_l_regex"], re.I)
EXEMPT_L_RES = tuple(re.compile(p, re.I) for p in RULE_SET["exempt_l_regexes"])
CTX_RE = re.compile(RULE_SET["ctx_regex"], re.I)
CODE_RE = re.compile(r"\b([A-Z]{4})\b")
STRIP_RE = re.compile(r"\b(pt|tbk|persero)\b|[().,]")

# Strong code anchors: unambiguous stock references even for collision acronyms.
STRONG_ANCHORS = (
    re.compile(r"(?i:\btbk\.?\s*)\(\s*([A-Z]{4})\s*\)"),
    re.compile(r"\(\s*(?:IDX|BEI)\s*:?\s*([A-Z]{4})\s*\)"),
    re.compile(r"(?i:\bkode\s+(?:saham|emiten)\s*:?\s*)([A-Z]{4})\b"),
    re.compile(r"\$([A-Z]{4})\b"),
)
# Soft code anchors: only with finance context and for a code off the collision list.
SOFT_ANCHORS = (
    re.compile(r"\(\s*([A-Z]{4})\s*\)"),
    re.compile(r"(?i:\b(?:emiten|saham)\s+)([A-Z]{4})\b"),
)


def norm(text: str) -> str:
    """Company/article text normalised for multi-word alias phrase matching."""
    return " ".join(STRIP_RE.sub(" ", (text or "").lower()).split())


@dataclass(frozen=True)
class Universe:
    valid_tickers: FrozenSet[str]
    aliases: Dict[str, FrozenSet[str]]          # ticker -> normalised multi-word aliases
    short_aliases: Dict[str, str]               # normalised single-word alias -> ticker
    collisions: FrozenSet[str]
    company_names: Dict[str, str] = field(default_factory=dict)
    _by_first: Dict[str, Tuple[Tuple[Tuple[str, ...], str], ...]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _short_re: Optional[re.Pattern] = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        buckets: Dict[str, Set[Tuple[Tuple[str, ...], str]]] = collections.defaultdict(set)
        for ticker, names in self.aliases.items():
            if ticker not in self.valid_tickers:
                continue
            for name in names:
                parts = tuple(name.split())
                if len(parts) >= 2:
                    buckets[parts[0]].add((parts, ticker))
        object.__setattr__(self, "_by_first", {k: tuple(sorted(v)) for k, v in buckets.items()})
        if self.short_aliases:
            words = sorted(self.short_aliases, key=len, reverse=True)
            object.__setattr__(
                self, "_short_re", re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")\b", re.I)
            )


def build_universe(
    companies: Iterable[Tuple[str, str, str]],
    aliases: Iterable[Tuple[str, str, str]],
    collisions: Iterable[str],
) -> Universe:
    """Universe from `(ticker, legal_name, delisting_date)` and `(alias, ticker, kind)` rows (row order kept)."""
    names = {t.strip(): (n or "").strip() for t, n, d in companies if t and t.strip() and not (d or "").strip()}
    valid = frozenset(names)
    multi: Dict[str, Set[str]] = collections.defaultdict(set)
    short: Dict[str, str] = {}
    for alias, ticker, kind in aliases:
        ticker, kind = (ticker or "").strip(), (kind or "").strip()
        if ticker not in valid or kind not in ("legal", "short"):
            continue
        n = norm(alias or "")
        if len(n) >= 6 and " " in n:
            multi[ticker].add(n)
        if kind == "short" and len(n) >= 3 and " " not in n:
            short.setdefault(n, ticker)
    return Universe(
        valid_tickers=valid,
        aliases={t: frozenset(v) for t, v in multi.items()},
        short_aliases=short,
        collisions=frozenset(collisions),
        company_names=names,
    )


def paragraphs(body: str):
    return [p.strip() for p in re.split(r"\n\s*\n|\n", body or "") if p.strip()]


def lead_text(body: str) -> str:
    return "\n".join(paragraphs(body)[:2])


def opening_text(body: str) -> str:
    """Lead + first 2 paragraphs (up to 3 non-empty blocks)."""
    return "\n".join(paragraphs(body)[:3])


def find_aliases(text: str, universe: Universe) -> Set[str]:
    words = norm(text).split()
    out: Set[str] = set()
    for i, w in enumerate(words):
        for parts, ticker in universe._by_first.get(w, ()):
            if tuple(words[i : i + len(parts)]) == parts:
                out.add(ticker)
    return out


def find_short_aliases(text: str, universe: Universe) -> Set[str]:
    """Single-word short aliases, after removing brand/sub-brand phrases (`BRI Liga 1`, `BCA Syariah`)."""
    if not text or universe._short_re is None:
        return set()
    cleaned = BRAND_COLLISION_RE.sub(" ", text)
    return {universe.short_aliases[m.group(1).lower()] for m in universe._short_re.finditer(cleaned)}


def find_anchors(text: str, universe: Universe, ctx: bool) -> Set[str]:
    found = strong_anchors(text, universe)
    if ctx:
        for pat in SOFT_ANCHORS:
            for tok in pat.findall(text):
                if tok in universe.valid_tickers and tok not in universe.collisions:
                    found.add(tok)
    return found


def strong_anchors(text: str, universe: Universe) -> Set[str]:
    return {tok for pat in STRONG_ANCHORS for tok in pat.findall(text or "") if tok in universe.valid_tickers}


@dataclass(frozen=True)
class _Evidence:
    head_codes: Set[str]
    head_aliases: Set[str]
    head_short: Set[str]          # short aliases counted only with finance context
    head_named: Set[str]          # every ticker the headline names, context or not
    lead_anchors: Set[str]
    lead_aliases: Set[str]
    body_tickers: Set[str]
    strong_all: Set[str]
    open_count: int
    ctx: bool
    head_ctx: bool
    is_f: bool
    is_list: bool                 # recap / roundup / list headline (unless exempt)
    is_flow: bool
    is_exempt: bool
    has_q: bool


def _evidence(headline: str, body: str, u: Universe) -> _Evidence:
    head, body = headline or "", body or ""
    lead, opening = lead_text(body), opening_text(body)
    ctx = bool(CTX_RE.search(head)) or bool(CTX_RE.search(body))
    head_codes = {t for t in CODE_RE.findall(head) if t in u.valid_tickers}
    head_aliases = find_aliases(head, u)
    head_short_all = find_short_aliases(head, u)
    hc_base = head_codes | head_aliases
    head_named = hc_base | head_short_all
    is_exempt = any(rx.search(head) for rx in EXEMPT_L_RES)
    is_list_head = len(head_named) >= RULE_SET["list_headline_min_tickers"] or bool(LIST_COUNT_RE.search(head))
    return _Evidence(
        head_codes=head_codes,
        head_aliases=head_aliases,
        head_short=head_short_all if ctx else set(),
        head_named=head_named,
        lead_anchors=find_anchors(lead, u, ctx),
        lead_aliases=find_aliases(lead, u),
        body_tickers=find_anchors(body, u, ctx) | find_aliases(body, u),
        strong_all=strong_anchors(head + "\n" + body, u),
        open_count=len(hc_base | find_anchors(opening, u, ctx) | find_aliases(opening, u)),
        ctx=ctx,
        head_ctx=bool(CTX_RE.search(head)),
        is_f=bool(TIER_F_RE.search(head)),
        is_list=bool(RECAP_L_RE.search(head)) or bool(ROUNDUP_RE.search(head)) or is_list_head,
        is_flow=bool(FLOW_RE.search(head)),
        is_exempt=is_exempt,
        has_q="?" in head,
    )


def _band(e: _Evidence, ticker: str, u: Universe) -> Optional[str]:
    hc_base = e.head_codes | e.head_aliases
    hc_all = hc_base | e.head_short
    if e.is_f:
        return "F"
    if not e.is_exempt and (e.is_list or (e.is_flow and (len(hc_all) >= 2 or len(hc_all) == 0))):
        return "clear_L"
    if not e.is_exempt and len(e.body_tickers) >= RULE_SET["body_list_cap"] and hc_all != {ticker}:
        return "clear_L"
    if (
        hc_all == {ticker}
        and ticker in hc_base
        and not e.is_flow
        and not e.has_q
        and (ticker in e.strong_all or (ticker in e.head_codes and ticker not in u.collisions and e.head_ctx))
        and (e.is_exempt or e.open_count < RULE_SET["clear_a_open_cap"])
    ):
        return "clear_A"
    in_head_usable = ticker in hc_all and (
        ticker not in u.collisions or ticker in e.strong_all or ticker in e.head_aliases or ticker in e.head_short
    )
    if in_head_usable or ticker in e.lead_anchors or (ticker in e.lead_aliases and e.ctx):
        return "ambiguous"
    if ticker in e.body_tickers:
        return "M"
    return None


def route(headline: str, body: str, ticker: str, universe: Universe) -> Optional[str]:
    """The frozen Arm B' band of `(article, ticker)`, or None when the article gives no evidence for it."""
    return _band(_evidence(headline, body, universe), ticker, universe)


def tag_article(headline: str, body: str, universe: Universe) -> Dict[str, str]:
    """`{ticker: band}` for every ticker the article gives evidence for."""
    e = _evidence(headline, body, universe)
    cands = e.head_named | e.lead_anchors | e.lead_aliases | e.body_tickers
    out = {}
    for t in sorted(cands):
        band = _band(e, t, universe)
        if band is not None:
            out[t] = band
    return out
