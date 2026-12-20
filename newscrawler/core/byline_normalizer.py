"""SYS-329 (#690, ADR-044): Deterministic byline normalizer for articles.writer JSONB arrays.

Unpacks JSONB writer arrays safely, strips multiline/pipe editor & source wrappers
("Penulis: ... \\n\\n Editor: ...", "Reporter: ... | Editor: ...", "Sumber: ..."),
classifies generic desks, wire agencies, outlets, and initials-only tokens as
`is_desk_or_wire = True`, and normalizes individual journalists deterministically
to `(canonical_name, outlet)` without cross-outlet identity merging.
"""
import json
import re
from pathlib import Path
from typing import Iterable, List, NamedTuple, Optional, Sequence, Union

from newscrawler.core.clean_graph import load_credited_source_names
from newscrawler.core.comentions import is_initials_only

NO_BYLINE_DISCLOSURE_NAME = "__NO_BYLINE_DISCLOSURE__"
BYLINE_NORM_ELIGIBILITY_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "intel_eval" / "byline_norm_eligibility.json"
)
BYLINE_PRECISION_WILSON_LB_BAR = 0.90
BYLINE_MIN_SAMPLE_SIZE = 200


def is_byline_profiles_enabled(manifest: Optional[dict] = None) -> bool:
    """Return True only when the frozen ADR-044 G44-1 eligibility manifest passes LB >= 0.90 with 0 desk/wire leaks."""
    if manifest is None:
        if not BYLINE_NORM_ELIGIBILITY_PATH.exists():
            return False
        manifest = json.loads(BYLINE_NORM_ELIGIBILITY_PATH.read_text(encoding="utf-8"))
    if not bool(manifest.get("profiles_enabled")):
        return False
    cal_ok = bool(manifest.get("calibration", {}).get("calibrated", False))
    res = manifest.get("result", {})
    n = int(res.get("n", manifest.get("sample_size", 0)))
    lb = float(res.get("wilson_lb_95", 0.0))
    leaks = int(res.get("total_desk_wire_leaks", 1))
    return cal_ok and n >= BYLINE_MIN_SAMPLE_SIZE and lb >= BYLINE_PRECISION_WILSON_LB_BAR and leaks == 0


class NormalizedByline(NamedTuple):
    canonical_name: str
    outlet: str
    is_desk_or_wire: bool
    raw_variant: str


_EDITOR_OR_NON_REPORTER_PREFIX_RE = re.compile(
    r"^(?:editor|penyunting|redaktur(?:\s+pelaksana)?|copy\s*editor|foto|photo|video|"
    r"infografis|ilustrasi|grafis|dok(?:umentasi)?|pewarta\s+foto)\s*[:\-]\s*(.*)$",
    re.IGNORECASE,
)
_SOURCE_PREFIX_RE = re.compile(
    r"^(?:sumber|source|credit|kredit|kutipan)\s*[:\-]\s*(.*)$",
    re.IGNORECASE,
)
_REPORTER_PREFIX_RE = re.compile(
    r"^(?:penulis|reporter|wartawan|jurnalis|kontributor|koresponden|oleh|by|author|writer)\s*[:\-]\s*(.*)$",
    re.IGNORECASE,
)
_INLINE_EDITOR_SPLIT_RE = re.compile(
    r"(?:\s+\|\s*|\s*\|\s*|\s+(?=(?:editor|penyunting|redaktur(?:\s+pelaksana)?|copy\s*editor)\s*:))",
    re.IGNORECASE,
)

# Trailing outlet suffixes attached to a person's name (e.g., "Dedi Sofian, JPNN.com")
_OUTLET_SUFFIX_RE = re.compile(
    r"(?:\s*[,/\-\u2013\u2014]\s*|\s+)"
    r"(?:jpnn\.com|detik(?:com|news|finance|jateng|jabar|jatim|sulsel|jogja|bali|sumut|kalimantan)?|"
    r"kompas\.com|kontan\.co\.id|kontan|bisnis\.com|cnn\s*indonesia|cnbc\s*indonesia|"
    r"sindonews\.com|sindonews|tribunnews\.com|tribun\s+\w+|viva\.co\.id|viva|"
    r"okezone\.com|okezone|liputan6\.com|merdeka\.com|suara\.com|tempo\.co|antara(?:news)?|"
    r"inews\.id|idx\s*channel|idxchannel|katadata\.co\.id|kumparan|investor\.id|"
    r"warta\s*ekonomi|pikiran\s*rakyat|rri\.co\.id|metro\s*tv|tvone(?:news)?|"
    r"inilah\.com|beritasatu|media\s*indonesia|idn\s*times|idn\s*financials|"
    r"bloomberg\s*technoz|fortune\s*indonesia|era\.id|infobanknews|suara\s*merdeka)\s*$",
    re.IGNORECASE,
)

# Whole-string parenthetical initials/codes like "(DH/MT)", "(ant/rtr)", "(A.B.)"
_PAREN_INITIALS_RE = re.compile(r"^\(\s*([A-Za-z.]{1,4}(?:\s*[/\-&,]\s*[A-Za-z.]{1,4})*)\s*\)$")
# Bare slash/dash-separated initials/codes like "DH/MT", "A/B/C", "ant/rtr"
_SLASH_INITIALS_RE = re.compile(r"^[A-Za-z.]{1,3}(?:\s*[/\-]\s*[A-Za-z.]{1,3})+$")
# Trailing parenthetical location/role/code annotation on a person's name
_TRAILING_PAREN_RE = re.compile(r"\s*\([^)]{1,40}\)\s*$")
# Trailing Indonesian academic degree suffixes that shouldn't cause comma-splitting
_DEGREE_SUFFIX_RE = re.compile(
    r"(?:,\s*|\s+)(?:S\.?H\.?|M\.?H\.?|S\.?E\.?|M\.?M\.?|M\.?Si\.?|S\.?Sos\.?|S\.?T\.?|"
    r"S\.?Kom\.?|S\.?Pd\.?|S\.?I\.?Kom\.?|Ph\.?D\.?|Dr\.?|Ir\.?)\s*$",
    re.IGNORECASE,
)

# Multi-author separator regex (slash, semicolon, comma, " dan ", " & ", " and ")
_MULTI_AUTHOR_SPLIT_RE = re.compile(r"\s*(?:/|;|,|\bdan\b|&|\band\b)\s*", re.IGNORECASE)

# Domain / URL / email / digit detector
_NON_PERSON_CHAR_RE = re.compile(
    r"(?:https?://|@|\.(?:com|co\.id|id|net|org|tv|news)\b|\d)",
    re.IGNORECASE,
)

# Word-bounded desk, editorial, institutional, corporate, wire, and outlet tokens
_DESK_OR_WIRE_KEYWORD_RE = re.compile(
    r"\b(?:"
    # Generic desks / roles / editorial / column labels
    r"tim|team|redaksi|redaktur|editor|admin|administrator|desk|biro|bureau|humas|"
    r"advertorial|kontributor|koresponden|correspondent|wartawan|jurnalis|reporter|"
    r"penulis|staf|staff|divisi|riset|research|infografis|multimedia|foto|photo|video|"
    r"istimewa|dokumentasi|dok|sumber|source|anonim|anonymous|guest|tamu|press\s+release|"
    r"siaran\s+pers|newswire|newsroom|editorial|agency|kantor\s+berita|berbagai\s+sumber|"
    r"peliputan|liputan|rilis|release|publikasi|marketing|komersial|sponsor|partnership|"
    r"kerjasama|mitra|netizen|pembaca|warga|komunitas|"
    r"opini|kolom|kolumnis|columnist|tajuk|freelance|magang\w*|intern|content|konten|"
    r"crew|kru|produser|producer|presenter|host|anchor|"
    # Institutional / corporate / brokerage / government entities
    r"sekuritas|securities|pt|tbk|bank|asset\s+management|manajemen\s+aset|"
    r"capital|kapital|investama|investasi|institute|institut|foundation|yayasan|"
    r"asosiasi|himpunan|perkumpulan|kadin|apindo|persero|perum|bumn|bumd|"
    r"grup|group|holding|corp|corporation|ltd|inc|"
    r"pemkab|pemkot|pemprov|kementerian|polres|polda|polri|tni|dpr|kpk|ojk|bps|bmkg|bnpb|"
    # Wire agencies & international media / publications
    r"antara|antaranews|lkbn|reuters|bloomberg|afp|ap|associated\s+press|bbc|"
    r"deutsche\s+welle|dw|abc\s+australia|abc\s+news|voa|al\s+jazeera|xinhua|anadolu|"
    r"kyodo|bernama|tass|sputnik|yonhap|cna|channel\s+newsasia|nikkei|financial\s+times|"
    r"wsj|wall\s+street\s+journal|new\s+york\s+times|nyt|washington\s+post|guardian|"
    r"straits\s+times|scmp|forbes|fortune|economist|cnbc|cnn|euronews|france\s+24|nhk|"
    r"irna|axios|trading\s+economics|stockbit|"
    r"\w*news\w*|newsweek|standard|times|post|journal|press|scientific|magazine|"
    r"weekly|daily|herald|tribune|chronicle|gazette|observer|review|digest|monitor|"
    r"wire|broadcast|network|"
    # Indonesian portals & regional network brands
    r"detik\w*|20detik|kompas\w*|tribun\w*|kontan|kumparan|sindonews|sindo|inews|"
    r"okezone|idxchannel|idx\s+channel|liputan6|merdeka|suara|tempo|viva|jpnn|rri|"
    r"inilah|katadata|bisnis|investor|wartaekonomi|warta\s+ekonomi|infobank\w*|"
    r"metrotv\w*|metro\s+tv|tvone\w*|beritasatu|emitennews|mediaindonesia|media\s+indonesia|"
    r"idntimes|idn\s+times|idnfinancials|idn\s+financials|tirto|pikiran\s+rakyat|prfm|"
    r"kabar|portal|berita|media|warta|harian|koran|majalah|radio|tv|channel|"
    r"online|dotcom|update|jurnal|radar|haloyouth|arah\s+kata|"
    r"mantra\s+sukabumi|saba\s+cirebon|priangan|denpasar\s+update|gapura|"
    r"jabar|jateng|jatim|jogja|sulsel|sumut|sumbar|kaltim|kalsel|kalbar|papua|banten|"
    r"\w+kita"
    r")\b",
    re.IGNORECASE,
)

# Explicit role-wrapper prefix check for whole-entry body-leak guard
_EXPLICIT_ROLE_MARKER_RE = re.compile(
    r"^(?:penulis|reporter|wartawan|jurnalis|kontributor|koresponden|oleh|by|author|writer|"
    r"editor|penyunting|redaktur|sumber|source)\s*[:\-]",
    re.IGNORECASE,
)
MAX_BYLINE_ENTRY_CHARS = 150


def _clean_spaces(text: str) -> str:
    cleaned = text.replace("\xa0", " ").replace("\u200b", " ").replace("\r", " ")
    return re.sub(r"[ \t]+", " ", cleaned).strip()


def _strip_edge_punct(text: str) -> str:
    return text.strip(" \t\r\n-:;,|/*•\"'()[]{}")


def _canonical_case(name: str) -> str:
    tokens = name.split()
    if not tokens:
        return ""
    # Preserve initials/acronyms when short uppercase or slash-separated
    if _SLASH_INITIALS_RE.match(name):
        return name.upper()
    if name.isupper() or name.islower():
        return " ".join(t.capitalize() if not t.endswith(".") else t.upper() for t in tokens)
    return " ".join(tokens)


def _is_desk_or_wire_text(name: str, *, credited_names=None) -> bool:
    s = _clean_spaces(name)
    if not s:
        return True
    if _PAREN_INITIALS_RE.match(s) or _SLASH_INITIALS_RE.match(s):
        return True
    stripped = _strip_edge_punct(s)
    if not stripped:
        return True
    if is_initials_only(stripped):
        return True
    # Single-token short reporter-initial / code guard (<= 3 chars, e.g. "Sit", "Fah", "AB", "RN")
    if " " not in stripped and len(stripped) <= 3:
        return True
    # Single short all-caps code (e.g. "AFP", "BBC", "CNN", "RRI", "DW", "PRFM")
    if " " not in stripped and stripped.isupper() and len(stripped) <= 4:
        return True
    if _NON_PERSON_CHAR_RE.search(stripped):
        return True
    if len(stripped) > 60 or len(stripped.split()) > 6:
        return True
    if _DESK_OR_WIRE_KEYWORD_RE.search(stripped):
        return True
    names = load_credited_source_names() if credited_names is None else credited_names
    if stripped.casefold() in names:
        return True
    return False


def _unpack_raw_writers(raw_writers: Union[None, str, Sequence[str]]) -> List[str]:
    if raw_writers is None:
        return []
    if isinstance(raw_writers, str):
        s = raw_writers.strip()
        if not s:
            return []
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return [str(x) for x in parsed if x is not None and str(x).strip()]
            except (ValueError, TypeError):
                pass
        return [s]
    if isinstance(raw_writers, Iterable):
        out: List[str] = []
        for item in raw_writers:
            if item is None:
                continue
            s = str(item)
            if s.strip():
                out.append(s)
        return out
    return []


def _extract_segments(raw_entry: str) -> List[tuple]:
    """Return list of (text, forced_desk_or_wire) segments after stripping editor-only tags."""
    normalized_nl = raw_entry.replace("\xa0", " ").replace("\u200b", " ").replace("\r\n", "\n").replace("\r", "\n")
    stripped_entry = normalized_nl.strip()
    if not stripped_entry:
        return []
    # Whole-entry body-leak guard: reject long or multi-paragraph text blobs that lack explicit role markers
    # so leaked article bodies / tag clouds are never split on newlines into fake reporter names.
    has_role_marker = bool(_EXPLICIT_ROLE_MARKER_RE.match(stripped_entry))
    nonempty_lines = [ln.strip() for ln in stripped_entry.split("\n") if ln.strip()]
    if not has_role_marker and (len(stripped_entry) > MAX_BYLINE_ENTRY_CHARS or len(nonempty_lines) > 3):
        return []

    raw_lines: List[str] = []
    for line in normalized_nl.split("\n"):
        for part in _INLINE_EDITOR_SPLIT_RE.split(line):
            p = _clean_spaces(part)
            if p:
                raw_lines.append(p)

    results: List[tuple] = []
    for seg in raw_lines:
        # 1. Source wrapper ("Sumber: Reuters") -> strip wrapper and force is_desk_or_wire=True
        m_src = _SOURCE_PREFIX_RE.match(seg)
        if m_src:
            payload = _clean_spaces(m_src.group(1))
            if payload:
                results.append((payload, True))
            continue

        # 2. Editor / non-reporter wrapper -> drop so attribution credits the reporting journalist
        if _EDITOR_OR_NON_REPORTER_PREFIX_RE.match(seg):
            continue

        # 3. Reporter wrapper ("Penulis: Budi", "Reporter: Budi") -> strip wrapper
        m_rep = _REPORTER_PREFIX_RE.match(seg)
        if m_rep:
            payload = _clean_spaces(m_rep.group(1))
            if payload:
                results.append((payload, False))
            continue

        results.append((seg, False))

    return results


def _normalize_segment(seg: str, forced_desk_or_wire: bool, outlet: str, raw_variant: str, credited_names) -> List[NormalizedByline]:
    s = _clean_spaces(seg)
    if not s:
        return []

    # Check whole-string parenthetical initials first, e.g. "(DH/MT)"
    m_paren_init = _PAREN_INITIALS_RE.match(s)
    if m_paren_init:
        code = re.sub(r"\s+", "", m_paren_init.group(1)).upper()
        return [NormalizedByline(code, outlet, True, raw_variant)]

    # Check whole-string slash initials, e.g. "DH/MT"
    if _SLASH_INITIALS_RE.match(s):
        code = re.sub(r"\s+", "", s).upper()
        return [NormalizedByline(code, outlet, True, raw_variant)]

    # If forced desk/wire (from "Sumber: ...") or already a desk/wire/outlet as a whole
    if forced_desk_or_wire:
        cleaned = _strip_edge_punct(s)
        if not cleaned:
            return []
        return [NormalizedByline(_canonical_case(cleaned), outlet, True, raw_variant)]

    # Check desk/wire BEFORE stripping trailing parens (catches "Deutsche Welle (DW)")
    if _is_desk_or_wire_text(s, credited_names=credited_names):
        # Exception: "Dedi Sofian, JPNN.com" has a person name before an outlet suffix!
        without_outlet_suffix = _OUTLET_SUFFIX_RE.sub("", s).strip(" ,/-")
        if (
            without_outlet_suffix
            and without_outlet_suffix != s
            and not _is_desk_or_wire_text(without_outlet_suffix, credited_names=credited_names)
        ):
            s = without_outlet_suffix
        else:
            cleaned = _strip_edge_punct(s)
            if not cleaned:
                return []
            return [NormalizedByline(_canonical_case(cleaned), outlet, True, raw_variant)]

    # Strip trailing parenthetical location/code annotations (e.g. "Elok Aprianto (jombang)")
    s_no_paren = _TRAILING_PAREN_RE.sub("", s).strip()
    if s_no_paren:
        s = s_no_paren

    # Strip trailing outlet suffix if present
    s_no_outlet = _OUTLET_SUFFIX_RE.sub("", s).strip(" ,/-")
    if s_no_outlet:
        s = s_no_outlet

    # Strip trailing academic degree before splitting on commas
    s = _DEGREE_SUFFIX_RE.sub("", s).strip()

    # Split multi-author strings
    parts = [p for p in _MULTI_AUTHOR_SPLIT_RE.split(s) if p and _strip_edge_punct(p)]
    if not parts:
        return []

    out: List[NormalizedByline] = []
    for part in parts:
        p = _TRAILING_PAREN_RE.sub("", part).strip()
        p = _OUTLET_SUFFIX_RE.sub("", p).strip(" ,/-")
        p = _DEGREE_SUFFIX_RE.sub("", p).strip()
        p = _strip_edge_punct(p)
        if not p:
            continue
        is_dw = _is_desk_or_wire_text(p, credited_names=credited_names)
        out.append(NormalizedByline(_canonical_case(p), outlet, is_dw, raw_variant))
    return out


def normalize_byline(
    raw_writers: Union[None, str, Sequence[str]],
    outlet: str,
    *,
    credited_names: Optional[Iterable[str]] = None,
) -> List[NormalizedByline]:
    """Normalize an article's `articles.writer` JSONB value for a specific outlet.

    Returns deduplicated `NormalizedByline(canonical_name, outlet, is_desk_or_wire, raw_variant)`
    entries in deterministic order. Never merges identities across different outlets.
    """
    norm_outlet = (outlet or "").strip().upper()
    entries = _unpack_raw_writers(raw_writers)
    if not entries:
        return []

    c_names = load_credited_source_names() if credited_names is None else frozenset(n.casefold() for n in credited_names)
    deduped: List[NormalizedByline] = []
    seen = set()

    for raw_entry in entries:
        for seg, forced_dw in _extract_segments(raw_entry):
            for nb in _normalize_segment(seg, forced_dw, norm_outlet, raw_entry, c_names):
                key = (nb.canonical_name.casefold(), nb.outlet, nb.is_desk_or_wire)
                if key not in seen:
                    seen.add(key)
                    deduped.append(nb)

    return deduped
