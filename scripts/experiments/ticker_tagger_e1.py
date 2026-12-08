"""ADR-037 pre-launch gate E1: deterministic evidence-tiered ticker tagger (pure, no I/O in tagging).

Implements ADR-037 section 2 rules:
- Evidence: `code_head` (4-letter uppercase code in headline with finance context),
  `alias_head` (multi-word legal/short alias in headline), `code_anchor` in lead/body,
  and `alias_body`.
- Collision list: corpus-built non-finance acronyms (Oct 2026 pre-dev window, min_count=10).
  Collision codes in the headline or soft body patterns require a strong stock anchor
  (`Tbk (XXXX)`, `(IDX/BEI: XXXX)`, `kode saham/emiten XXXX`, `$XXXX`) or a company alias.
- Tiers:
  - `A` (alertable): headline-eligible or lead code-anchored, unless demoted to `L` or `F`.
  - `L` (list article): ticker absent from headline and >= 3 distinct tickers in opening
    (lead + first 2 paragraphs), OR >= 5 distinct tickers in opening, OR top gainer/loser
    recap headline; exempt when headline carries a SUSPENSI/UMA or RIGHTS ISSUE/PP badge.
  - `F` (fluff / analyst opinion): headline matches opinion/SEO patterns (wins over badges).
  - `M` (mention): body evidence only.
"""
import collections
import csv
from dataclasses import dataclass, field
import functools
from pathlib import Path
import re
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple


REPO_ROOT = Path(__file__).resolve().parents[2]
COMPANIES_CSV = REPO_ROOT / "newscrawler" / "core" / "reference" / "idx_listed_companies.csv"
ALIASES_CSV = REPO_ROOT / "newscrawler" / "core" / "reference" / "listed_company_aliases.csv"

FASTLANE_SOURCES: Tuple[str, ...] = (
    "KONTAN",
    "IDXCHANNEL",
    "KOMPAS",
    "CNBC",
    "WARTAEKONOMI",
    "EMITENNEWS",
    "INVESTORID",
    "BERITASATU",
)

CTX_RE = re.compile(r"\b(saham|emiten|tbk|perseroan|bursa|ihsg)\b", re.I)
CODE_RE = re.compile(r"\b([A-Z]{4})\b")
STRIP_RE = re.compile(r"\b(pt|tbk|persero)\b|[().,]")
TIER_F_RE = re.compile(r"\b(rekomendasi|saham pilihan|target harga|layak dikoleksi|prospek saham)\b", re.I)
RECAP_L_RE = re.compile(r"\b(top gainers?|top losers?)\b", re.I)
EXEMPT_L_RES = (
    re.compile(r"\b(suspensi|suspend|disuspensi|uma|unusual market activity|digembok)\b", re.I),
    re.compile(r"\b(rights issue|hmetd|private placement|pmthmetd|penambahan modal)\b", re.I),
)

# Strong code anchors: unambiguous stock references even for collision acronyms.
# Keep ([A-Z]{4}) strictly case-sensitive inside (?i:...) keyword wrappers.
STRONG_ANCHORS = (
    re.compile(r"(?i:\btbk\.?\s*)\(\s*([A-Z]{4})\s*\)"),
    re.compile(r"\(\s*(?:IDX|BEI)\s*:?\s*([A-Z]{4})\s*\)"),
    re.compile(r"(?i:\bkode\s+(?:saham|emiten)\s*:?\s*)([A-Z]{4})\b"),
    re.compile(r"\$([A-Z]{4})\b"),
)

# Soft code anchors: valid only when finance context is present and the ticker is not on the collision list.
SOFT_ANCHORS = (
    re.compile(r"\(\s*([A-Z]{4})\s*\)"),
    re.compile(r"(?i:\b(?:emiten|saham)\s+)([A-Z]{4})\b"),
)

# Corpus-built from Oct 2026 non-finance articles without finance context (min_count >= 10, excluding self-source).
DEFAULT_COLLISIONS: FrozenSet[str] = frozenset({
    "AKSI", "AMAN", "ASPI", "ASRI", "BALI", "BIMA", "BNBA", "CASA", "CITY",
    "CSIS", "DATA", "JAWA", "JAYA", "KBRI", "KONI", "KOTA", "LIVE", "MICE",
    "NASA", "NATO", "NICE", "NUSA", "PADA", "PSSI", "PTSP", "SATU", "SEMA",
})


def norm(text: str) -> str:
    """Normalize company/article text for multi-word alias phrase matching."""
    return " ".join(STRIP_RE.sub(" ", (text or "").lower()).split())


@dataclass(frozen=True)
class Universe:
    valid_tickers: FrozenSet[str]
    aliases: Dict[str, FrozenSet[str]]
    collisions: FrozenSet[str] = DEFAULT_COLLISIONS
    company_names: Dict[str, str] = field(default_factory=dict)
    _by_first: Dict[str, Tuple[Tuple[Tuple[str, ...], str], ...]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        buckets: Dict[str, Set[Tuple[Tuple[str, ...], str]]] = collections.defaultdict(set)
        for ticker, names in self.aliases.items():
            if ticker not in self.valid_tickers:
                continue
            for name in names:
                parts = tuple(name.split())
                if len(parts) >= 2:
                    buckets[parts[0]].add((parts, ticker))
        index = {first: tuple(sorted(entries)) for first, entries in buckets.items()}
        object.__setattr__(self, "_by_first", index)


def _iter_csv_rows(path: Path) -> Iterable[Dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as f:
        lines = (line for line in f if not line.lstrip().startswith("#"))
        yield from csv.DictReader(lines)


@functools.lru_cache(maxsize=1)
def load_default_universe() -> Universe:
    """Load active IDX tickers and multi-word legal/short aliases from committed reference CSVs."""
    company_names: Dict[str, str] = {}
    for row in _iter_csv_rows(COMPANIES_CSV):
        if (row.get("delisting_date") or "").strip():
            continue
        ticker = (row.get("ticker") or "").strip()
        if ticker:
            company_names[ticker] = (row.get("legal_name") or "").strip()
    valid = frozenset(company_names)

    raw_aliases: Dict[str, Set[str]] = collections.defaultdict(set)
    for row in _iter_csv_rows(ALIASES_CSV):
        if (row.get("kind") or "").strip() not in ("legal", "short"):
            continue
        ticker = (row.get("ticker") or "").strip()
        if ticker not in valid:
            continue
        n = norm(row.get("alias") or "")
        if len(n) >= 6 and " " in n:
            raw_aliases[ticker].add(n)

    aliases = {t: frozenset(names) for t, names in raw_aliases.items()}
    return Universe(valid_tickers=valid, aliases=aliases, collisions=DEFAULT_COLLISIONS, company_names=company_names)


def build_collisions(
    cur,
    start: int = 20261001,
    end: int = 20261031,
    min_count: int = 10,
) -> FrozenSet[str]:
    """Derive corpus collision tickers from non-finance articles lacking finance context."""
    cur.execute("SELECT ticker FROM listed_companies WHERE delisting_date IS NULL")
    valid = {r[0] for r in cur.fetchall()}
    fin_topics = ["markets", "corporate", "macro_policy", "commodities_energy", "consumer"]
    cur.execute(
        """
        SELECT s.sources, s.headline, left(a.extracted_text, 1500)
        FROM sitemaps s JOIN articles a USING (sitemap_id)
        WHERE s.posted_at BETWEEN %s AND %s
          AND (a.topic IS NULL OR a.topic <> ALL(%s))
        """,
        (start, end, fin_topics),
    )
    counts: collections.Counter = collections.Counter()
    for src, head, body in cur.fetchall():
        txt = (head or "") + "\n" + (body or "")
        if CTX_RE.search(txt):
            continue
        for tok in set(CODE_RE.findall(txt)):
            if tok in valid and tok != src:
                counts[tok] += 1
    return frozenset(t for t, c in counts.items() if c >= min_count)


def load_universe(cur, collisions: Optional[FrozenSet[str]] = None) -> Universe:
    """Load active IDX tickers and multi-word legal/short aliases from Postgres (read-only)."""
    cur.execute("SELECT ticker, legal_name FROM listed_companies WHERE delisting_date IS NULL")
    company_names = {t: name for t, name in cur.fetchall()}
    valid = frozenset(company_names)

    cur.execute("SELECT ticker, alias FROM listed_company_aliases WHERE kind IN ('legal', 'short')")
    raw_aliases: Dict[str, Set[str]] = collections.defaultdict(set)
    for ticker, alias in cur.fetchall():
        if ticker not in valid:
            continue
        n = norm(alias)
        if len(n) >= 6 and " " in n:
            raw_aliases[ticker].add(n)
    aliases = {t: frozenset(names) for t, names in raw_aliases.items()}
    return Universe(
        valid_tickers=valid,
        aliases=aliases,
        collisions=DEFAULT_COLLISIONS if collisions is None else collisions,
        company_names=company_names,
    )


def paragraphs(body: str) -> List[str]:
    return [p.strip() for p in re.split(r"\n\s*\n|\n", body or "") if p.strip()]


def lead_text(body: str) -> str:
    return "\n".join(paragraphs(body)[:2])


def opening_text(body: str) -> str:
    """Lead + first 2 paragraphs (up to 3 non-empty blocks)."""
    return "\n".join(paragraphs(body)[:3])


def find_aliases(text: str, universe: Universe) -> Set[str]:
    words = norm(text).split()
    out: Set[str] = set()
    n = len(words)
    by_first = universe._by_first
    for i, w in enumerate(words):
        cands = by_first.get(w)
        if not cands:
            continue
        for parts, ticker in cands:
            k = len(parts)
            if i + k <= n and tuple(words[i : i + k]) == parts:
                out.add(ticker)
    return out


def find_anchors(text: str, universe: Universe, ctx: bool) -> Set[str]:
    found: Set[str] = set()
    for pat in STRONG_ANCHORS:
        for tok in pat.findall(text):
            if tok in universe.valid_tickers:
                found.add(tok)
    if ctx:
        for pat in SOFT_ANCHORS:
            for tok in pat.findall(text):
                if tok in universe.valid_tickers and tok not in universe.collisions:
                    found.add(tok)
    return found


def _analyze(
    headline: str,
    body: str,
    universe: Universe,
    *,
    open_cap: int = 5,
    non_head_open_cap: int = 3,
) -> Tuple[Dict[str, str], Dict[str, Optional[str]]]:
    head = headline or ""
    body = body or ""
    lead = lead_text(body)
    opening = opening_text(body)
    ctx = bool(CTX_RE.search(head)) or bool(CTX_RE.search(body))

    head_codes = {t for t in CODE_RE.findall(head) if t in universe.valid_tickers}
    head_aliases = find_aliases(head, universe)
    head_anchors = find_anchors(head, universe, ctx)
    lead_anchors = find_anchors(lead, universe, ctx)
    open_anchors = find_anchors(opening, universe, ctx)
    body_anchors = find_anchors(body, universe, ctx)
    open_aliases = find_aliases(opening, universe)
    body_aliases = find_aliases(body, universe)

    head_eligible: Set[str] = set(head_aliases)
    for tok in head_codes:
        if tok in universe.collisions:
            if tok in head_anchors or tok in body_anchors:
                head_eligible.add(tok)
        elif ctx:
            head_eligible.add(tok)

    open_tickers = head_eligible | open_anchors | open_aliases
    all_cands = head_eligible | body_anchors | body_aliases

    is_f = bool(TIER_F_RE.search(head))
    is_recap = bool(RECAP_L_RE.search(head))
    is_exempt = any(rx.search(head) for rx in EXEMPT_L_RES)

    tiers: Dict[str, str] = {}
    l_reasons: Dict[str, Optional[str]] = {}
    for tok in all_cands:
        in_head = tok in head_eligible
        in_lead_anchor = tok in lead_anchors
        if in_head or in_lead_anchor:
            reason: Optional[str] = None
            if not is_exempt:
                if is_recap:
                    reason = "recap"
                elif len(open_tickers) >= open_cap:
                    reason = f"open>={open_cap}"
                elif not in_head and len(open_tickers) >= non_head_open_cap:
                    reason = f"non_head_open>={non_head_open_cap}"
            if reason is not None:
                tiers[tok] = "L"
                l_reasons[tok] = reason
            elif is_f:
                tiers[tok] = "F"
                l_reasons[tok] = None
            else:
                tiers[tok] = "A"
                l_reasons[tok] = None
        else:
            tiers[tok] = "M"
            l_reasons[tok] = None
    return tiers, l_reasons


def tag_article(
    headline: str,
    body: str,
    universe: Optional[Universe] = None,
    *,
    open_cap: int = 5,
    non_head_open_cap: int = 3,
) -> Dict[str, str]:
    """Return `{ticker: tier}` (`A`, `F`, `L`, or `M`) for every detected ticker in the article."""
    u = load_default_universe() if universe is None else universe
    tiers, _ = _analyze(headline, body, u, open_cap=open_cap, non_head_open_cap=non_head_open_cap)
    return tiers


def tier_l_reason(
    headline: str,
    body: str,
    ticker: str,
    universe: Optional[Universe] = None,
    *,
    open_cap: int = 5,
    non_head_open_cap: int = 3,
) -> Optional[str]:
    """Return the Tier-L demotion reason (`recap`, `open>=5`, `non_head_open>=3`) or None."""
    u = load_default_universe() if universe is None else universe
    _, reasons = _analyze(headline, body, u, open_cap=open_cap, non_head_open_cap=non_head_open_cap)
    return reasons.get(ticker)


def tier(
    headline: str,
    body: str,
    ticker: str,
    universe: Optional[Universe] = None,
) -> Optional[str]:
    """Return the tier (`A`, `F`, `L`, `M`) for `ticker` in the article, or None if untagged."""
    return tag_article(headline, body, universe).get(ticker)


def headline_lead_candidates(headline: str, body: str, universe: Optional[Universe] = None) -> Set[str]:
    """Every listed-company 4-letter uppercase code or multi-word alias appearing in headline + lead."""
    u = load_default_universe() if universe is None else universe
    head = headline or ""
    lead = lead_text(body)
    codes = {t for t in CODE_RE.findall(head + "\n" + lead) if t in u.valid_tickers}
    return codes | find_aliases(head, u) | find_aliases(lead, u)
