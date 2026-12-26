"""SYS-335 (#699, ADR-049): Zero-cost person-organization affiliation builder with is_former guard.

Combines persisted `entity_mentions.role_text` (SYS-319) with SYS-320 clean-graph
`('PERSON', 'ORGANIZATION')` entities and high-NPMI co-mentions at $0/day LLM cost.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
import re
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from newscrawler.core.clean_graph import (
    CLEAN_ENTITY_TYPES,
    COLLISION_TICKERS,
    is_clean_node,
    is_ksei_person_guarded,
    load_credited_source_names,
)
from newscrawler.core.entity_normalizer import EntityNormalizer

_NORMALIZER = EntityNormalizer()

# Strict guard for former officers: mantan, eks, eks-, bekas, purnawirawan, ex-, former
FORMER_ROLE_RE = re.compile(
    r"(?:\b(?:mantan|eks|bekas|purnawirawan|former|ex)\b|\beks-|\bex-)",
    re.IGNORECASE,
)

# Corporate Secretary, IR, Humas, Dirut, Juru Bicara, and C-suite/management spokesperson roles
CORSEC_SPOKESPERSON_RE = re.compile(
    r"\b(?:"
    r"corporate\s+secretary|corsec|sekretaris\s+perusahaan|"
    r"investor\s+relations?|hubungan\s+investor|"
    r"humas|public\s+relations?|corporate\s+communications?|komunikasi\s+perusahaan|komunikasi\s+korporat|"
    r"juru\s+bicara|jubir|spokesperson|spokesman|spokeswoman|"
    r"direktur\s+utama|dirut|presiden\s+direktur|presdir|ceo|chief\s+executive\s+officer|"
    r"wakil\s+direktur\s+utama|wadirut|direktur\s+keuangan|cfo|direktur\s+operasional|coo|"
    r"direktur\s+kepatuhan|direktur\s+komersial|direktur\s+bisnis|direktur\s+manajemen\s+risiko|"
    r"direktur|komisaris\s+utama|komut|manajemen\s+perusahaan|manajemen\s+perseroan|"
    r"kepala\s+departemen\s+komunikasi|kepala\s+biro\s+humas|kepala\s+divisi\s+sekretaris"
    r")\b",
    re.IGNORECASE,
)

_LEGAL_STOPWORDS: Set[str] = {
    "pt", "tbk", "persero", "perum", "cv", "ud", "inc", "ltd", "corp", "co",
    "group", "grup", "indonesia", "nasional", "republik", "negara", "dan",
    "of", "the", "bank", "kementerian", "badan", "lembaga", "komisi", "dinas",
    "direktorat", "jenderal", "pusat", "dewan", "perusahaan", "perseroan",
}

# Well-known Indonesian institutional/corporate shorthands -> canonical distinctive keywords
_ORG_ACRONYM_MAP: Dict[str, Tuple[str, ...]] = {
    "bri": ("bank rakyat indonesia", "bbri"),
    "bni": ("bank negara indonesia", "bbni"),
    "btn": ("bank tabungan negara", "bbtn"),
    "bca": ("bank central asia", "bbca"),
    "bsi": ("bank syariah indonesia", "bris"),
    "bi": ("bank indonesia",),
    "ojk": ("otoritas jasa keuangan",),
    "bei": ("bursa efek indonesia", "idx"),
    "idx": ("bursa efek indonesia", "bei"),
    "kpk": ("komisi pemberantasan korupsi",),
    "pln": ("perusahaan listrik negara", "pln"),
    "telkom": ("telekomunikasi indonesia", "telkom", "tlkm"),
    "pertamina": ("pertamina",),
    "garuda": ("garuda indonesia", "giaa"),
    "mandiri": ("bank mandiri", "bmri"),
    "antam": ("aneka tambang", "antm"),
    "kemenkeu": ("kementerian keuangan",),
    "esdm": ("energi dan sumber daya mineral", "kementerian esdm"),
    "bumn": ("kementerian bumn", "badan usaha milik negara"),
    "kemendag": ("kementerian perdagangan",),
    "kemenperin": ("kementerian perindustrian",),
    "kemenhub": ("kementerian perhubungan",),
    "kemenkes": ("kementerian kesehatan",),
    "kementan": ("kementerian pertanian",),
    "kemensos": ("kementerian sosial",),
    "kejagung": ("kejaksaan agung",),
    "polri": ("kepolisian negara republik indonesia", "polri"),
    "tni": ("tentara nasional indonesia", "tni"),
    "dpr": ("dewan perwakilan rakyat", "dpr"),
    "mpr": ("majelis permusyawaratan rakyat", "mpr"),
    "mk": ("mahkamah konstitusi",),
    "ma": ("mahkamah agung",),
    "kpu": ("komisi pemilihan umum",),
    "bpk": ("badan pemeriksa keuangan",),
    "lps": ("lembaga penjamin simpanan",),
    "bps": ("badan pusat statistik",),
    "bpjs": ("bpjs",),
    "danantara": ("danantara",),
    "goto": ("goto gojek tokopedia", "goto"),
    "astra": ("astra international", "asii"),
    "indofood": ("indofood", "indf", "icbp"),
    "unilever": ("unilever", "unvr"),
    "indosat": ("indosat", "isat"),
    "xl": ("xl axiata", "excl"),
}

# Generic titles that do not themselves specify which organization
_GENERIC_TITLE_TOKENS: Set[str] = {
    "direktur", "utama", "dirut", "wakil", "presiden", "presdir", "komisaris",
    "independen", "komut", "ketua", "sekretaris", "perusahaan", "corporate",
    "secretary", "corsec", "investor", "relations", "humas", "juru", "bicara",
    "jubir", "menteri", "gubernur", "deputi", "kepala", "biro", "divisi",
    "departemen", "manajemen", "pejabat", "staf", "khusus", "ahli", "pengamat",
    "ekonom", "analis", "peneliti", "anggota", "mantan", "eks", "bekas",
    "purnawirawan", "former", "ex", "ceo", "cfo", "coo", "vp", "svp", "evp",
    "head", "of", "public", "communication", "communications", "keuangan",
    "operasional", "kepatuhan", "bisnis", "komersial", "risiko", "umum",
    "pelaksana", "tugas", "plt", "plh", "jenderal", "dirjen", "inspektur",
    "irjen", "kapolda", "kapolri", "panglima", "jaksa", "agung", "hakim",
    "kuasa", "hukum", "pengacara", "ketua", "dewan", "komisioner", "eksekutif",
}


@dataclass(frozen=True)
class EntityNode:
    entity_id: int
    name: str
    entity_type: str
    ticker: Optional[str] = None
    subtype: Optional[str] = None


@dataclass(frozen=True)
class MentionInput:
    sitemap_id: int
    entity_id: int
    role_text: Optional[str] = None
    posted_at: Optional[int] = None


@dataclass(frozen=True)
class ComentionInput:
    entity_a: int
    entity_b: int
    co_count: int
    npmi: float


@dataclass(frozen=True)
class AffiliationRecord:
    person_entity_id: int
    org_entity_id: int
    role_label: str
    is_former: bool
    is_corsec_or_spokesperson: bool
    evidence_count: int
    confidence: float
    first_seen: Optional[date]
    last_seen: Optional[date]


def is_former_role(role_text: Optional[str]) -> bool:
    """Return True if role_text indicates a former officer (mantan/eks/bekas/purnawirawan/ex-)."""
    if not role_text:
        return False
    return bool(FORMER_ROLE_RE.search(role_text))


def is_corsec_or_spokesperson_role(role_text: Optional[str]) -> bool:
    """Return True if role_text indicates a Corporate Secretary, IR, Humas, Dirut, or official spokesperson."""
    if not role_text:
        return False
    return bool(CORSEC_SPOKESPERSON_RE.search(role_text))


def _posted_at_to_date(posted_at: Optional[object]) -> Optional[date]:
    if posted_at is None:
        return None
    if isinstance(posted_at, date):
        return posted_at
    if isinstance(posted_at, int) and posted_at >= 19000101:
        y = posted_at // 10000
        m = (posted_at // 100) % 100
        d = posted_at % 100
        try:
            return date(y, m, d)
        except ValueError:
            return None
    return None


def _norm(text: str) -> str:
    return _NORMALIZER.normalize(text or "")


def _org_signature(org: EntityNode) -> Tuple[str, str, Set[str], Optional[str]]:
    """Return (full_norm, short_norm, distinctive_tokens, safe_ticker) for an ORGANIZATION node."""
    full_norm = _norm(org.name)
    tokens = [t for t in full_norm.split() if t]
    short_tokens = [t for t in tokens if t not in {"pt", "tbk", "persero", "perum"}]
    short_norm = " ".join(short_tokens)
    distinctive = {t for t in short_tokens if len(t) >= 3 and t not in _LEGAL_STOPWORDS}
    ticker = (org.ticker or "").strip().upper() or None
    if ticker and ticker in COLLISION_TICKERS:
        ticker = None
    return full_norm, short_norm, distinctive, ticker


def _role_org_match_score(role_norm: str, role_tokens: Set[str], org: EntityNode) -> float:
    """Score how explicitly `role_text` names `org`. Returns 0.0 when no match."""
    if not role_norm:
        return 0.0
    full_norm, short_norm, distinctive, ticker = _org_signature(org)

    # 1. Exact full or short normalized org name inside role_text (word-bounded)
    if short_norm and len(short_norm) >= 3 and re.search(rf"\b{re.escape(short_norm)}\b", role_norm):
        return 1.0 + min(0.2, 0.02 * len(short_norm.split()))
    if full_norm and len(full_norm) >= 3 and re.search(rf"\b{re.escape(full_norm)}\b", role_norm):
        return 1.0

    # 2. Non-collision ticker mention inside role_text
    if ticker and ticker.lower() in role_tokens:
        return 0.95

    # 3. Known Indonesian org acronym/shorthand match
    for acro, expansions in _ORG_ACRONYM_MAP.items():
        if acro in role_tokens:
            for exp in expansions:
                if exp in full_norm or exp in short_norm or (ticker and exp == ticker.lower()):
                    return 0.92

    # 4. Distinctive token overlap (e.g. "pertamina" in "mantan dirut pertamina")
    overlap = distinctive & role_tokens
    if overlap:
        # Require either all distinctive tokens, >=2 tokens, or a strong >=5-char distinctive token
        if len(overlap) >= 2 or len(overlap) == len(distinctive) or any(len(t) >= 5 for t in overlap):
            ratio = len(overlap) / max(1, len(distinctive))
            return 0.70 + 0.20 * ratio

    return 0.0


def _role_has_explicit_org_cue(role_norm: str, role_tokens: Set[str]) -> bool:
    """Return True if role_text appears to name a specific org (beyond generic title words)."""
    if not role_tokens:
        return False
    if any(tok in _ORG_ACRONYM_MAP for tok in role_tokens):
        return True
    non_title = [t for t in role_tokens if t not in _GENERIC_TITLE_TOKENS and len(t) >= 3]
    return len(non_title) >= 1


def build_affiliations(
    *,
    entities: Sequence[EntityNode],
    mentions: Sequence[MentionInput],
    comentions: Sequence[ComentionInput] = (),
    min_comention_count: int = 5,
    min_comention_npmi: float = 0.45,
    allow_comention_fallback: bool = True,
) -> List[AffiliationRecord]:
    """Build person-organization affiliations at $0/day LLM cost.

    Enforces:
    - SYS-320 CLEAN_ENTITY_TYPES = ('PERSON', 'ORGANIZATION') and credited-source filtering.
    - Multi-word & KSEI homonym guard on PERSON entities (0 single-word homonym merges).
    - Strict `mantan`/`eks`/`bekas` -> `is_former = True` separation.
    """
    credited = load_credited_source_names()
    clean_persons: Dict[int, EntityNode] = {}
    clean_orgs: Dict[int, EntityNode] = {}

    for ent in entities:
        if ent.entity_type not in CLEAN_ENTITY_TYPES:
            continue
        if not is_clean_node(ent, credited_names=credited):
            continue
        if ent.entity_type == "PERSON":
            if is_ksei_person_guarded(ent.name):
                continue
            clean_persons[ent.entity_id] = ent
        elif ent.entity_type == "ORGANIZATION":
            clean_orgs[ent.entity_id] = ent

    # Index clean person-org co-mention NPMI for disambiguation and fallback
    comention_map: Dict[Tuple[int, int], ComentionInput] = {}
    for cm in comentions:
        a, b = cm.entity_a, cm.entity_b
        if a in clean_persons and b in clean_orgs:
            comention_map[(a, b)] = cm
        elif b in clean_persons and a in clean_orgs:
            comention_map[(b, a)] = cm

    # Group mentions by sitemap_id
    orgs_by_sitemap: Dict[int, List[int]] = defaultdict(list)
    person_role_mentions: List[MentionInput] = []
    for m in mentions:
        if m.entity_id in clean_orgs:
            if m.entity_id not in orgs_by_sitemap[m.sitemap_id]:
                orgs_by_sitemap[m.sitemap_id].append(m.entity_id)
        elif m.entity_id in clean_persons and m.role_text and m.role_text.strip():
            person_role_mentions.append(m)

    # Accumulator keyed by (person_entity_id, org_entity_id, is_former)
    role_counts: Dict[Tuple[int, int, bool], Counter] = defaultdict(Counter)
    ev_sitemaps: Dict[Tuple[int, int, bool], Set[int]] = defaultdict(set)
    score_sum: Dict[Tuple[int, int, bool], float] = defaultdict(float)
    corsec_flag: Dict[Tuple[int, int, bool], bool] = defaultdict(bool)
    first_seen_map: Dict[Tuple[int, int, bool], date] = {}
    last_seen_map: Dict[Tuple[int, int, bool], date] = {}

    for m in person_role_mentions:
        role_raw = " ".join(m.role_text.split())
        role_norm = _norm(role_raw)
        role_tokens = set(role_norm.split())
        former = is_former_role(role_raw)
        corsec = is_corsec_or_spokesperson_role(role_raw)

        article_orgs = orgs_by_sitemap.get(m.sitemap_id, ())
        matched_org_id: Optional[int] = None
        base_conf = 0.0

        # 1. Explicit org match among article's clean ORGANIZATION mentions
        scored: List[Tuple[float, int]] = []
        for oid in article_orgs:
            sc = _role_org_match_score(role_norm, role_tokens, clean_orgs[oid])
            if sc > 0.0:
                scored.append((sc, oid))
        if scored:
            scored.sort(key=lambda x: (-x[0], x[1]))
            if len(scored) == 1 or scored[0][0] > scored[1][0]:
                matched_org_id = scored[0][1]
                base_conf = min(0.95, 0.84 + 0.10 * min(1.0, scored[0][0]))
        else:
            # 2. Generic role_text (no conflicting org named inside role_text)
            if not _role_has_explicit_org_cue(role_norm, role_tokens):
                if len(article_orgs) == 1:
                    matched_org_id = article_orgs[0]
                    base_conf = 0.78
                elif len(article_orgs) > 1:
                    cm_scored = [
                        (comention_map[(m.entity_id, oid)].npmi, comention_map[(m.entity_id, oid)].co_count, oid)
                        for oid in article_orgs
                        if (m.entity_id, oid) in comention_map
                        and comention_map[(m.entity_id, oid)].npmi >= 0.35
                        and comention_map[(m.entity_id, oid)].co_count >= 3
                    ]
                    if cm_scored:
                        cm_scored.sort(key=lambda x: (-x[0], -x[1], x[2]))
                        matched_org_id = cm_scored[0][2]
                        base_conf = 0.75

        if matched_org_id is None:
            continue

        key = (m.entity_id, matched_org_id, former)
        if m.sitemap_id in ev_sitemaps[key]:
            continue
        ev_sitemaps[key].add(m.sitemap_id)
        role_counts[key][role_raw] += 1
        score_sum[key] += base_conf
        if corsec:
            corsec_flag[key] = True
        dt = _posted_at_to_date(m.posted_at)
        if dt is not None:
            if key not in first_seen_map or dt < first_seen_map[key]:
                first_seen_map[key] = dt
            if key not in last_seen_map or dt > last_seen_map[key]:
                last_seen_map[key] = dt

    results: Dict[Tuple[int, int, bool], AffiliationRecord] = {}
    for key, sids in ev_sitemaps.items():
        pid, oid, former = key
        cnt = len(sids)
        top_role = role_counts[key].most_common(1)[0][0]
        avg_conf = score_sum[key] / cnt
        conf = round(min(0.99, avg_conf + min(0.05, 0.01 * (cnt - 1))), 4)
        results[key] = AffiliationRecord(
            person_entity_id=pid,
            org_entity_id=oid,
            role_label=top_role,
            is_former=former,
            is_corsec_or_spokesperson=corsec_flag[key],
            evidence_count=cnt,
            confidence=conf,
            first_seen=first_seen_map.get(key),
            last_seen=last_seen_map.get(key),
        )

    # Secondary high-NPMI co-mention fallback (only when no role_text affiliation exists for (pid, oid))
    if allow_comention_fallback:
        existing_pairs = {(pid, oid) for pid, oid, _ in results}
        for (pid, oid), cm in sorted(comention_map.items()):
            if (pid, oid) in existing_pairs:
                continue
            if cm.co_count < min_comention_count or cm.npmi < min_comention_npmi:
                continue
            conf = round(min(0.85, 0.55 + 0.30 * min(1.0, cm.npmi)), 4)
            key = (pid, oid, False)
            results[key] = AffiliationRecord(
                person_entity_id=pid,
                org_entity_id=oid,
                role_label="co_mentioned_affiliate",
                is_former=False,
                is_corsec_or_spokesperson=False,
                evidence_count=int(cm.co_count),
                confidence=conf,
                first_seen=None,
                last_seen=None,
            )

    return sorted(
        results.values(),
        key=lambda r: (r.person_entity_id, r.org_entity_id, r.is_former),
    )
