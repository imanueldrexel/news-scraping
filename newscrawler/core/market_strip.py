"""Unified Papan Pasar strip builder (SYS-310 #665).

Consolidates daily benchmark wraps (IHSG, USD/IDR, Emas Antam, Brent/WTI)
from `markets` and `commodities_energy` sections into a single ordered
`List[MarketTicker]`, with stale-day deduplication, `source_check.unsupported_number`
figure grounding, and optional local `LakePriceSource` verification for `_idx_JKSE`.
"""
import logging
import re
from datetime import date, timedelta
from typing import Dict, List, Optional, Sequence, Tuple

from newscrawler.core import newsletter_copy as copy
from newscrawler.core.newsletter_schema import MarketTicker
from newscrawler.core.price_source import PriceSource
from newscrawler.core.source_check import dates_in, resolve, unsupported_number

logger = logging.getLogger(__name__)

BENCHMARK_ORDER = ("IHSG", "USD/IDR", "EMAS_ANTAM", "MINYAK")
MARKET_STRIP_TOPICS = frozenset({"markets", "commodities_energy"})
IHSG_OUTSIZED_PCT = 2.0
LAKE_VERIFY_TOLERANCE = 0.01  # 1% relative tolerance against _idx_JKSE close

_BENCHMARK_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("IHSG", re.compile(r"\b(?:ihsg|indeks\s+harga\s+saham\s+gabungan)\b", re.IGNORECASE)),
    ("USD/IDR", re.compile(r"\b(?:rupiah|usd/idr|usd-idr|kurs\s+dolar|nilai\s+tukar\s+rupiah)\b", re.IGNORECASE)),
    (
        "EMAS_ANTAM",
        re.compile(r"\b(?:emas\s+(?:batangan\s+)?antam|logam\s+mulia\s+antam|harga\s+emas\s+antam)\b", re.IGNORECASE),
    ),
    ("MINYAK", re.compile(r"\b(?:brent|wti|minyak\s+(?:mentah|dunia))\b", re.IGNORECASE)),
)

_PCT_RE = re.compile(r"([+-]?\d+(?:[.,]\d+)?\s*(?:%|persen))", re.IGNORECASE)
_IHSG_LEVEL_RE = re.compile(
    r"(?:(?:ke|di)(?:\s+(?:level|posisi|angka))?|level|posisi|ditutup(?:\s+\w+){0,3}\s+(?:ke|di))"
    r"\s*(\d{1,2}\.\d{3}(?:,\d+)?|\d{1,2},\d{3}(?:\.\d+)?|\d{4}(?:[.,]\d+)?)",
    re.IGNORECASE,
)
_IHSG_FALLBACK_RE = re.compile(r"\b([5-9]\.\d{3}(?:,\d+)?|[1-9]\d\.\d{3}(?:,\d+)?)\b")
_RUPIAH_LEVEL_RE = re.compile(r"(Rp\s*\d{2}\.\d{3}(?:,\d+)?)", re.IGNORECASE)
_RUPIAH_FALLBACK_RE = re.compile(r"(?:level|ke|di|posisi)\s*(\d{2}\.\d{3}(?:,\d+)?)", re.IGNORECASE)
_EMAS_LEVEL_RE = re.compile(r"(Rp\s*\d\.\d{3}\.\d{3}(?:,\d+)?(?:\s*(?:per\s+gram|/gram))?)", re.IGNORECASE)
_EMAS_CHANGE_RP_RE = re.compile(
    r"(?:naik|turun|menguat|melemah|melonjak|merosot|bertambah|berkurang)\s+(Rp\s*\d{1,3}\.\d{3}(?:,\d+)?)",
    re.IGNORECASE,
)
_OIL_LEVEL_RE = re.compile(r"((?:US\$|USD|\$)\s*\d{2,3}(?:[.,]\d+)?(?:\s*(?:per\s+barel|/barel))?)", re.IGNORECASE)

_UP_RE = re.compile(
    r"\b(?:menguat|naik|melonjak|melesat|menanjak|rebound|terbang|hijau|positif|bertambah)\b",
    re.IGNORECASE,
)
_DOWN_RE = re.compile(
    r"\b(?:melemah|turun|anjlok|terkoreksi|merosot|ambrol|tertekan|merah|negatif|berkurang)\b",
    re.IGNORECASE,
)
_FLAT_RE = re.compile(r"\b(?:stagnan|stabil|bertahan|tidak\s+berubah|tetap|datar)\b", re.IGNORECASE)


def _cluster_headline(cluster) -> str:
    parts = []
    if getattr(cluster, "summary", None) is not None and cluster.summary.judul:
        parts.append(cluster.summary.judul)
    if getattr(cluster, "headline", None):
        parts.append(cluster.headline)
    return " ".join(parts)


def _cluster_body(cluster) -> str:
    parts = [_cluster_headline(cluster)]
    summary = getattr(cluster, "summary", None)
    if summary is not None:
        if summary.inti:
            parts.append(summary.inti)
        if summary.sekilas:
            parts.append(summary.sekilas)
    if getattr(cluster, "source_text", None):
        parts.append(cluster.source_text)
    return " ".join(p for p in parts if p)


def _source_text(cluster) -> str:
    src = getattr(cluster, "source_text", "") or ""
    if src:
        return src
    arts = getattr(cluster, "related", None) or getattr(cluster, "articles", None) or []
    return " ".join(f"{a.get('headline', '')} {a.get('l1_text', '')}" for a in arts)


def classify_benchmark(cluster) -> Optional[str]:
    """Return the primary benchmark symbol ('IHSG', 'USD/IDR', 'EMAS_ANTAM', 'MINYAK')
    for a single-benchmark cluster, or None if it is not a benchmark wrap."""
    head = _cluster_headline(cluster)
    head_hits = [sym for sym, pat in _BENCHMARK_PATTERNS if pat.search(head)]
    if len(head_hits) == 1:
        return head_hits[0]
    if len(head_hits) > 1:
        # Prefer IHSG when headline leads with IHSG + rupiah (e.g. market crash lead)
        return head_hits[0]
    summary = getattr(cluster, "summary", None)
    inti = summary.inti if summary is not None else ""
    inti_hits = [sym for sym, pat in _BENCHMARK_PATTERNS if pat.search(inti)]
    if len(inti_hits) == 1:
        return inti_hits[0]
    return None


def _parse_posted_date(raw) -> Optional[date]:
    if raw is None:
        return None
    if isinstance(raw, date):
        return raw
    if isinstance(raw, int):
        if 19000101 <= raw <= 29991231:
            try:
                return date(raw // 10000, raw // 100 % 100, raw % 100)
            except ValueError:
                return None
        return None
    if isinstance(raw, str):
        s = raw.strip()
        if len(s) == 8 and s.isdigit():
            return _parse_posted_date(int(s))
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            return None
    return None


def _is_stale_cluster(cluster, digest_date: date) -> bool:
    """True when the cluster's articles or explicit headline/inti dates are strictly
    earlier than `digest_date` (previous-day stale wrap)."""
    arts = getattr(cluster, "related", None) or getattr(cluster, "articles", None) or []
    posted_dates = [d for d in (_parse_posted_date(a.get("posted_at")) for a in arts) if d is not None]
    if posted_dates and max(posted_dates) < digest_date:
        return True

    summary = getattr(cluster, "summary", None)
    text = " ".join(p for p in (_cluster_headline(cluster), summary.inti if summary else "") if p)
    resolved = [d for day, month in dates_in(text) for d in (resolve(day, month, digest_date),) if d is not None]
    if resolved and all(d < digest_date for d in resolved):
        return True
    return False


def _parse_float_id(raw: str) -> Optional[float]:
    """Parse an Indonesian or English decimal/thousand number string to float."""
    m = re.search(r"([+-])?\s*(\d+(?:[.,]\d+)*)", raw)
    if not m:
        return None
    sign = -1.0 if m.group(1) == "-" else 1.0
    num = m.group(2)
    if "." in num and "," in num:
        if num.rfind(",") > num.rfind("."):
            num = num.replace(".", "").replace(",", ".")
        else:
            num = num.replace(",", "")
    elif "," in num:
        parts = num.split(",")
        if len(parts) == 2 and len(parts[1]) != 3:
            num = num.replace(",", ".")
        else:
            num = num.replace(",", "")
    elif "." in num:
        parts = num.split(".")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
            num = num.replace(".", "")
    try:
        return sign * float(num)
    except ValueError:
        return None


def _detect_direction(text: str, change_str: str) -> str:
    if change_str.lstrip().startswith("+"):
        return "up"
    if change_str.lstrip().startswith("-"):
        return "down"
    up = _UP_RE.search(text)
    down = _DOWN_RE.search(text)
    flat = _FLAT_RE.search(text)
    hits = [(m.start(), label) for m, label in ((up, "up"), (down, "down"), (flat, "flat")) if m is not None]
    if not hits:
        return "flat"
    hits.sort(key=lambda item: item[0])
    return hits[0][1]


def _extract_figures(symbol: str, text: str, src: str) -> Tuple[str, str, Optional[float], str]:
    """Return (value, change, change_pct, direction), all grounded via `unsupported_number`."""
    value = ""
    change = ""
    if symbol == "IHSG":
        m = _IHSG_LEVEL_RE.search(text) or _IHSG_FALLBACK_RE.search(text)
        value = m.group(1).strip() if m else ""
        cm = _PCT_RE.search(text)
        change = cm.group(1).strip() if cm else ""
    elif symbol == "USD/IDR":
        m = _RUPIAH_LEVEL_RE.search(text) or _RUPIAH_FALLBACK_RE.search(text)
        value = m.group(1).strip() if m else ""
        cm = _PCT_RE.search(text)
        change = cm.group(1).strip() if cm else ""
    elif symbol == "EMAS_ANTAM":
        m = _EMAS_LEVEL_RE.search(text)
        value = m.group(1).strip() if m else ""
        cm = _EMAS_CHANGE_RP_RE.search(text) or _PCT_RE.search(text)
        change = cm.group(1).strip() if cm else ""
    elif symbol == "MINYAK":
        m = _OIL_LEVEL_RE.search(text)
        value = m.group(1).strip() if m else ""
        cm = _PCT_RE.search(text)
        change = cm.group(1).strip() if cm else ""

    if value and unsupported_number(value, src) is not None:
        value = ""
    if change and unsupported_number(change, src) is not None:
        change = ""

    direction = _detect_direction(text, change)
    change_pct: Optional[float] = None
    if change and ("%" in change or "persen" in change.lower()):
        mag = _parse_float_id(change)
        if mag is not None:
            mag = abs(mag)
            if direction == "down":
                change_pct = -mag
            elif direction == "up":
                change_pct = mag
            else:
                change_pct = 0.0
    return value, change, change_pct, direction


def _label_for(symbol: str, text: str) -> str:
    if symbol == "IHSG":
        return "IHSG"
    if symbol == "USD/IDR":
        return "USD/IDR"
    if symbol == "EMAS_ANTAM":
        return "Emas Antam"
    if symbol == "MINYAK":
        low = text.lower()
        if "brent" in low:
            return "Minyak Brent"
        if "wti" in low:
            return "Minyak WTI"
        return "Minyak"
    return symbol


def _verify_ihsg_with_lake(ticker: MarketTicker, digest_date: date, price_source: Optional[PriceSource]) -> MarketTicker:
    if price_source is None:
        return ticker
    try:
        bars = price_source.index_bars(digest_date - timedelta(days=10), digest_date)
    except Exception as exc:  # noqa: BLE001 -- lake verification is optional and never breaks the edition
        logger.warning(f"LakePriceSource verification skipped: {exc}")
        return ticker
    today_bar = next((b for b in bars if b.date == digest_date), None)
    if today_bar is None or not today_bar.close:
        return ticker
    val = _parse_float_id(ticker.value)
    if val is None:
        return ticker
    if abs(val - today_bar.close) / abs(today_bar.close) <= LAKE_VERIFY_TOLERANCE:
        ticker.verified_by_lake = True
    return ticker


def build_market_strip(
    sections: Sequence[dict],
    digest_date: date,
    price_source: Optional[PriceSource] = None,
) -> List[MarketTicker]:
    """Consolidate IHSG, USD/IDR, Emas Antam, and Brent/WTI clusters from
    `markets` and `commodities_energy` into a single ordered `market_strip`."""
    candidates_by_sym: Dict[str, List[Tuple[tuple, MarketTicker]]] = {}
    for section in sections:
        if section.get("topic") not in MARKET_STRIP_TOPICS:
            continue
        for cluster in section.get("clusters", ()):
            symbol = classify_benchmark(cluster)
            if symbol is None:
                continue
            if _is_stale_cluster(cluster, digest_date):
                continue
            src = _source_text(cluster)
            text = _cluster_body(cluster)
            value, change, change_pct, direction = _extract_figures(symbol, text, src)
            if not value:
                continue
            links = getattr(cluster, "links", None) or []
            lead = links[0] if links else None
            ticker = MarketTicker(
                symbol=symbol,
                label=_label_for(symbol, text),
                value=value,
                change=change,
                change_pct=change_pct,
                direction=direction,
                source_url=lead["link"] if lead else "",
                source_name=copy.outlet(lead["source"]) if lead else "",
                verified_by_lake=False,
                as_of=digest_date.isoformat(),
            )
            portals = len(getattr(cluster, "outlets", ()) or ())
            rank = (1 if change else 0, portals)
            candidates_by_sym.setdefault(symbol, []).append((rank, ticker))

    strip: List[MarketTicker] = []
    for symbol in BENCHMARK_ORDER:
        bucket = candidates_by_sym.get(symbol)
        if not bucket:
            continue
        bucket.sort(key=lambda item: item[0], reverse=True)
        chosen = bucket[0][1]
        if symbol == "IHSG":
            chosen = _verify_ihsg_with_lake(chosen, digest_date, price_source)
        strip.append(chosen)
    return strip


def drop_superseded_stale_benchmarks(cands: Sequence, digest_date: date) -> List:
    """Drop stale previous-day benchmark wraps when a same-day wrap for that
    exact benchmark exists in `cands`."""
    fresh_symbols = {
        sym
        for c in cands
        if getattr(c, "topic", None) in MARKET_STRIP_TOPICS
        and (sym := classify_benchmark(c.cluster)) is not None
        and not _is_stale_cluster(c.cluster, digest_date)
    }
    if not fresh_symbols:
        return list(cands)
    filtered = [
        c
        for c in cands
        if not (
            getattr(c, "topic", None) in MARKET_STRIP_TOPICS
            and classify_benchmark(c.cluster) in fresh_symbols
            and _is_stale_cluster(c.cluster, digest_date)
        )
    ]
    if not any(getattr(c, "summarized", False) for c in filtered):
        return list(cands)
    return filtered


def filter_berita_utama_candidates(cands: Sequence, market_strip: Sequence[MarketTicker]) -> List:
    """Exclude routine single-benchmark wraps already represented in `market_strip`
    from competing as separate `Berita Utama` slots.

    An outsized IHSG move (`|IHSG| >= 2%`) may be elevated as at most ONE
    consolidated market lead (highest-portal IHSG candidate).
    """
    if not market_strip:
        return list(cands)
    by_sym = {t.symbol: t for t in market_strip}
    ihsg_ticker = by_sym.get("IHSG")
    ihsg_outsized = (
        ihsg_ticker is not None
        and ihsg_ticker.change_pct is not None
        and abs(ihsg_ticker.change_pct) >= IHSG_OUTSIZED_PCT
    )

    best_ihsg_id: Optional[int] = None
    if ihsg_outsized:
        ihsg_cands = [
            c for c in cands
            if getattr(c, "summarized", False) and classify_benchmark(c.cluster) == "IHSG"
        ]
        if ihsg_cands:
            best_ihsg_id = max(ihsg_cands, key=lambda c: (c.portals, -c.id)).id

    filtered = []
    for c in cands:
        sym = classify_benchmark(c.cluster)
        if sym is not None and sym in by_sym:
            if sym == "IHSG" and ihsg_outsized and c.id == best_ihsg_id:
                filtered.append(c)
            continue
        filtered.append(c)

    if not any(getattr(c, "summarized", False) for c in filtered):
        return list(cands)
    return filtered
