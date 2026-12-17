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
_FLAT_RE = re.compile(r"\b(?:stagnan|stabil|bertahan|tidak\s+berubah|tetap|datar|mendatar)\b", re.IGNORECASE)

# SYS-313 (#670): factual extraction guards for Papan Pasar.
_ICP_RE = re.compile(
    r"\b(?:icp|indonesian\s+crude\s+price|minyak\s+mentah\s+indonesia)\b",
    re.IGNORECASE,
)
_SPOT_OIL_BENCHMARK_RE = re.compile(r"\b(?:brent|wti)\b", re.IGNORECASE)
_IHSG_CLAUSE_RE = re.compile(r"\b(?:ihsg|indeks(?:\s+harga\s+saham\s+gabungan)?)\b", re.IGNORECASE)
_NON_IHSG_WEALTH_RE = re.compile(
    r"\b(?:orang\s+terkaya|harta\s+\d+|kekayaan\s+(?:gabungan|kolektif|\d+)|konglomerat|forbes|miliarder)\b",
    re.IGNORECASE,
)
_CURRENCY_PREFIX_RE = re.compile(r"(?:Rp|IDR|US\$|USD|\$)\s*$", re.IGNORECASE)
_SCALE_SUFFIX_RE = re.compile(r"^\s*(?:triliun|miliar|juta|ribu|poin|persen|%|T\b|M\b|B\b)", re.IGNORECASE)
_NON_DAILY_PERIOD_RE = re.compile(
    r"\b(?:"
    r"dari\s+posisi\s+awal\s+tahun|awal\s+tahun|sejak\s+awal(?:\s+(?:tahun|20\d{2}))?|"
    r"sepanjang\s+(?:tahun|20\d{2}|pekan|bulan|kuartal|semester|\d{1,2}\s*[-–]\s*\d{1,2})|"
    r"(?:pada|di|tahun)\s+20\d{2}|"
    r"ytd|year[- ]to[- ]date|"
    r"secara\s+tahunan|yoy|year[- ]on[- ]year|"
    r"secara\s+bulanan|mom|month[- ]on[- ]month|"
    r"sepekan|pekan\s+(?:ini|lalu)|mingguan|"
    r"sebulan|bulanan|setahun|tahunan|kuartal|semester"
    r")\b",
    re.IGNORECASE,
)
_FORECAST_VERB_RE = re.compile(
    r"\b(?:"
    r"diproyeksikan|diproyeksi|memproyeksikan|memproyeksi|"
    r"diprediksi|memprediksi|"
    r"diperkirakan|memperkirakan|"
    r"diramal|diramalkan|meramal|meramalkan|"
    r"berpotensi|berpeluang|"
    r"apbn\s+20\d{2}"
    r")\b",
    re.IGNORECASE,
)
_FORECAST_NOUN_RE = re.compile(
    r"(?<!di tengah\s)(?<!akibat\s)(?<!karena\s)\b(?:proyeksi|prediksi|perkiraan)\s+"
    r"(?:harga|rupiah|ihsg|minyak|emas|kurs|nilai\s+tukar)\b",
    re.IGNORECASE,
)
_CLAUSE_SPLIT_RE = re.compile(
    r"(?:\n+|(?<=[.!?])\s+|;\s*|,\s*(?=(?:kapitalisasi\s+pasar|nilai\s+transaksi|volume\s+transaksi|asing\s+net|dengan\s+asing)\b)|\b(?:sementara\s+itu|sedangkan|sebaliknya|di\s+sisi\s+lain)\b[,\s]*)",
    re.IGNORECASE,
)
_OIL_SPLIT_RE = re.compile(r"(?=\b(?:brent|wti)\b)", re.IGNORECASE)
_POLICY_RATE_PCT_RE = re.compile(
    r"\b(?:"
    r"suku\s+bunga(?:\s+acuan)?|bunga\s+acuan|bi[- ]?rate|bi7drr|"
    r"fed\s+funds?\s+rate|inflasi|ihk|cpi|imbal\s+hasil|yield|kupon|"
    r"ppn|pajak|tarif\s+(?:impor|bea)|bea\s+masuk"
    r")\b",
    re.IGNORECASE,
)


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


def _is_icp_only(text: str) -> bool:
    return bool(_ICP_RE.search(text) and not _SPOT_OIL_BENCHMARK_RE.search(text))


def _is_forecast_clause(text: str) -> bool:
    return bool(_FORECAST_VERB_RE.search(text) or _FORECAST_NOUN_RE.search(text))


def _split_clauses(text: str, symbol: str) -> List[str]:
    clauses: List[str] = []
    for raw in _CLAUSE_SPLIT_RE.split(text or ""):
        part = raw.strip()
        if not part:
            continue
        if symbol == "MINYAK":
            low = part.lower()
            if "brent" in low and "wti" in low:
                for sub in _OIL_SPLIT_RE.split(part):
                    sub = sub.strip(" ,")
                    if sub:
                        clauses.append(sub)
                continue
        clauses.append(part)
    return clauses


def _is_policy_rate_pct(clause: str, match: re.Match) -> bool:
    start = max(0, match.start() - 50)
    end = min(len(clause), match.end() + 25)
    prev_comma = clause.rfind(",", start, match.start())
    if prev_comma != -1:
        start = prev_comma + 1
    next_comma = clause.find(",", match.end(), end)
    if next_comma != -1:
        end = next_comma
    for other in _PCT_RE.finditer(clause):
        if other.end() <= match.start() and other.end() > start:
            start = other.end()
        elif other.start() >= match.end() and other.start() < end:
            end = other.start()
    return bool(_POLICY_RATE_PCT_RE.search(clause[start:end]))


def _is_non_daily_pct(clause: str, match: re.Match) -> bool:
    start = max(0, match.start() - 35)
    end = min(len(clause), match.end() + 55)
    # Keep window bounded by other % tokens so a daily % isn't tainted by a later YTD %
    for other in _PCT_RE.finditer(clause):
        if other.end() <= match.start() and other.end() > start:
            start = other.end()
        elif other.start() >= match.end() and other.start() < end:
            end = other.start()
    return bool(_NON_DAILY_PERIOD_RE.search(clause[start:end]))


def classify_benchmark(cluster) -> Optional[str]:
    """Return the primary benchmark symbol ('IHSG', 'USD/IDR', 'EMAS_ANTAM', 'MINYAK')
    for a single-benchmark cluster, or None if it is not a benchmark wrap."""
    head = _cluster_headline(cluster)
    summary = getattr(cluster, "summary", None)
    inti = summary.inti if summary is not None else ""
    sekilas = summary.sekilas if summary is not None else ""
    icp_scope = " ".join(p for p in (head, inti, sekilas) if p)

    head_hits = [sym for sym, pat in _BENCHMARK_PATTERNS if pat.search(head)]
    chosen: Optional[str] = None
    if len(head_hits) == 1:
        chosen = head_hits[0]
    elif len(head_hits) > 1:
        # Prefer IHSG when headline leads with IHSG + rupiah (e.g. market crash lead)
        chosen = head_hits[0]
    else:
        inti_hits = [sym for sym, pat in _BENCHMARK_PATTERNS if pat.search(inti)]
        if len(inti_hits) == 1:
            chosen = inti_hits[0]

    if chosen == "MINYAK" and _is_icp_only(icp_scope):
        return None
    if chosen == "IHSG" and _NON_IHSG_WEALTH_RE.search(icp_scope):
        judul = summary.judul if summary is not None and summary.judul else ""
        if not judul or not _IHSG_CLAUSE_RE.search(judul):
            return None
    return chosen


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


def _extract_value_from_clause(symbol: str, clause: str) -> str:
    if symbol == "IHSG":
        if not _IHSG_CLAUSE_RE.search(clause):
            return ""
        for pat in (_IHSG_LEVEL_RE, _IHSG_FALLBACK_RE):
            for m in pat.finditer(clause):
                num_span = m.span(1)
                if _CURRENCY_PREFIX_RE.search(clause[:num_span[0]]) or _SCALE_SUFFIX_RE.match(clause[num_span[1]:]):
                    continue
                return m.group(1).strip()
        return ""
    if symbol == "USD/IDR":
        m = _RUPIAH_LEVEL_RE.search(clause) or _RUPIAH_FALLBACK_RE.search(clause)
        return m.group(1).strip() if m else ""
    if symbol == "EMAS_ANTAM":
        m = _EMAS_LEVEL_RE.search(clause)
        return m.group(1).strip() if m else ""
    if symbol == "MINYAK":
        m = _OIL_LEVEL_RE.search(clause)
        return m.group(1).strip() if m else ""
    return ""


def _collect_non_daily_pct_mags(texts: Sequence[str]) -> set:
    mags = set()
    for text in texts:
        for clause in _split_clauses(text, ""):
            for m in _PCT_RE.finditer(clause):
                if _is_non_daily_pct(clause, m):
                    mag = _parse_float_id(m.group(1))
                    if mag is not None:
                        mags.add(abs(mag))
    return mags


def _extract_daily_change_from_clause(
    symbol: str,
    clause: str,
    src: str,
    non_daily_mags: Optional[set] = None,
) -> str:
    if symbol == "EMAS_ANTAM":
        cm = _EMAS_CHANGE_RP_RE.search(clause)
        if cm:
            cand = cm.group(1).strip()
            if unsupported_number(cand, src) is None:
                return cand
    for cm in _PCT_RE.finditer(clause):
        if _is_non_daily_pct(clause, cm) or _is_policy_rate_pct(clause, cm):
            continue
        if non_daily_mags:
            mag = _parse_float_id(cm.group(1))
            if mag is not None and abs(mag) in non_daily_mags:
                continue
        cand = cm.group(1).strip()
        if unsupported_number(cand, src) is None:
            return cand
    return ""


def _extract_from_clause(
    symbol: str,
    clause: str,
    src: str,
    non_daily_mags: Optional[set] = None,
) -> Optional[Tuple[str, str, Optional[float], str, str]]:
    if _is_forecast_clause(clause):
        return None
    value = _extract_value_from_clause(symbol, clause)
    if not value or unsupported_number(value, src) is not None:
        return None
    change = _extract_daily_change_from_clause(symbol, clause, src, non_daily_mags=non_daily_mags)
    direction = _detect_direction(clause, change)
    if direction == "flat" and change and ("%" in change or "persen" in change.lower()):
        mag = _parse_float_id(change)
        if mag is None or abs(mag) > 0.0:
            change = ""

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
    return value, change, change_pct, direction, clause


def _pick_best_clause_match(
    symbol: str,
    matches: List[Tuple[str, str, Optional[float], str, str]],
) -> Tuple[str, str, Optional[float], str, str]:
    pool = matches
    if symbol == "MINYAK":
        brent_matches = [m for m in matches if "brent" in m[4].lower()]
        if brent_matches:
            pool = brent_matches
    for m in pool:
        if m[1]:
            return m
    return pool[0]


def _extract_figures(symbol: str, text: str, src: str) -> Tuple[str, str, Optional[float], str]:
    """Return (value, change, change_pct, direction), all grounded via `unsupported_number`."""
    non_daily_mags = _collect_non_daily_pct_mags([text])
    matches = []
    for clause in _split_clauses(text, symbol):
        hit = _extract_from_clause(symbol, clause, src, non_daily_mags=non_daily_mags)
        if hit is not None:
            matches.append(hit)
    if not matches:
        return "", "", None, "flat"
    value, change, change_pct, direction, _ = _pick_best_clause_match(symbol, matches)
    return value, change, change_pct, direction


def _cluster_primary_segments(cluster) -> List[str]:
    segments: List[str] = []
    summary = getattr(cluster, "summary", None)
    if summary is not None:
        for field in (summary.judul, summary.inti, summary.sekilas):
            if field:
                segments.append(field)
    headline = getattr(cluster, "headline", None)
    if headline:
        segments.append(headline)
    return segments


def _is_forecast_cluster(cluster) -> bool:
    """True when the cluster's own summary/headline frames the story as a forecast/projection."""
    summary = getattr(cluster, "summary", None)
    checks: List[str] = []
    if summary is not None:
        if summary.judul:
            checks.append(summary.judul)
        if summary.inti:
            checks.append(summary.inti)
    if not checks:
        headline = getattr(cluster, "headline", None)
        if headline:
            checks.append(headline)
    return bool(checks) and all(_is_forecast_clause(text) for text in checks)


def _extract_cluster_figures(
    symbol: str,
    cluster,
    src: str,
) -> Tuple[str, str, Optional[float], str, str]:
    primary_segments = _cluster_primary_segments(cluster)
    non_daily_mags = _collect_non_daily_pct_mags(primary_segments)
    primary_matches = []
    saw_ungrounded_primary_value = False
    for seg in primary_segments:
        for clause in _split_clauses(seg, symbol):
            if not _is_forecast_clause(clause):
                cand_value = _extract_value_from_clause(symbol, clause)
                if cand_value and unsupported_number(cand_value, src) is not None:
                    saw_ungrounded_primary_value = True
            hit = _extract_from_clause(symbol, clause, src, non_daily_mags=non_daily_mags)
            if hit is not None:
                primary_matches.append(hit)
    if primary_matches:
        return _pick_best_clause_match(symbol, primary_matches)
    if saw_ungrounded_primary_value or _is_forecast_cluster(cluster):
        return "", "", None, "flat", ""

    src_text = getattr(cluster, "source_text", None) or ""
    src_non_daily = non_daily_mags | _collect_non_daily_pct_mags([src_text])
    src_matches = []
    for clause in _split_clauses(src_text, symbol):
        hit = _extract_from_clause(symbol, clause, src, non_daily_mags=src_non_daily)
        if hit is not None:
            src_matches.append(hit)
    if not src_matches:
        return "", "", None, "flat", ""
    return _pick_best_clause_match(symbol, src_matches)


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
            value, change, change_pct, direction, matched_clause = _extract_cluster_figures(symbol, cluster, src)
            if not value:
                continue
            links = getattr(cluster, "links", None) or []
            lead = links[0] if links else None
            label = _label_for(symbol, matched_clause)
            if symbol == "MINYAK" and label == "Minyak":
                label = _label_for(symbol, text)
            ticker = MarketTicker(
                symbol=symbol,
                label=label,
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
