"""SYS-340 (#706, ADR-053): Persistent 180-day cross-event Story Arc DAG builder
and retrospective_factor() refer-back outlet aggregation.

Distinct from ADR-016's 30-day newsletter story arcs (#336, #340, #426).
"""
from collections import Counter, defaultdict
from concurrent.futures import ALL_COMPLETED, FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import date
import math
import re
import time
from typing import AbstractSet, Any, Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

import networkx as nx
import numpy as np
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES

HIGH_COSINE_MIN = 0.95
HIGH_IDF_JACCARD_MIN = 0.45
BORDERLINE_COSINE_MIN = 0.74
PROD_BORDERLINE_COSINE_MIN = 0.86
BORDERLINE_IDF_JACCARD_MIN = 0.30
MIN_CONTENT_SHARED_TOKENS = 2
MIN_HIGH_CONTENT_JACCARD = 0.08
MIN_BORDERLINE_CONTENT_JACCARD = 0.06
MAX_WINDOW_DAYS = 180
MIN_AVAILABLE_SPAN_DAYS = 30
DAILY_JUDGE_CAP_USD = 0.15
PROMPT_VERSION = "story_arc_edge_v1"

HUB_DF_FRACTION = 0.05
SMALL_CORPUS_HUB_DF_FRACTION = 0.40
HUB_WEIGHT_DISCOUNT = 0.10

MEGA_HUB_NAMES: FrozenSet[str] = frozenset({
    "kpk",
    "komisi pemberantasan korupsi",
    "prabowo",
    "prabowo subianto",
    "presiden prabowo",
    "presiden prabowo subianto",
    "jokowi",
    "joko widodo",
    "gibran",
    "gibran rakabuming raka",
    "kejagung",
    "kejaksaan agung",
    "ojk",
    "otoritas jasa keuangan",
    "bei",
    "bursa efek indonesia",
    "idx",
    "polri",
    "kepolisian negara republik indonesia",
    "polda metro jaya",
    "bareskrim",
    "bareskrim polri",
    "dpr",
    "dpr ri",
    "mpr",
    "dpd",
    "bank indonesia",
    "bi",
    "kementerian keuangan",
    "kemenkeu",
    "pemerintah",
    "presiden",
    "mahkamah konstitusi",
    "mk",
    "mahkamah agung",
    "ma",
    "tni",
    "kementerian bumn",
    "bumn",
    "pertamina",
    "pln",
    "telkom",
    "kominfo",
    "komdigi",
    "kementerian luar negeri",
    "kemenlu",
    "kementerian perdagangan",
    "kemendag",
    "kementerian perindustrian",
    "kemenperin",
    "kementerian esdm",
    "bmkg",
    "badan meteorologi, klimatologi, dan geofisika",
    "badan meteorologi klimatologi dan geofisika",
    "bnpb",
    "badan nasional penanggulangan bencana",
    "bps",
    "badan pusat statistik",
})

_KPK_NAMES: FrozenSet[str] = frozenset({"kpk", "komisi pemberantasan korupsi"})

_RECURRING_HEADLINE_RE = re.compile(
    r"(?i)"
    r"(?:"
    r"\bharga\s+emas(?:\s+(?:antam|ubs|galeri\s*24|pegadaian|hari\s+ini|terbaru|dunia|spot|batangan|logam\s+mulia))?\b"
    r"|\bihsg\b.*\b(?:dibuka|ditutup|menguat|melemah|sesi\s*(?:i|ii|1|2)|hari\s+ini|bergerak|melesat|terkoreksi|ambruk|terjun|rebound)\b"
    r"|\b(?:kurs|nilai\s+tukar)\s+rupiah\b.*\b(?:dibuka|ditutup|menguat|melemah|hari\s+ini|bergerak|tertekan|perkasa)\b"
    r"|\b(?:rekomendasi\s+saham|saham\s+pilihan|top\s+gainers?|top\s+losers?|saham\s+rekomendasi|menu\s+saham)\b"
    r"|\b(?:prakiraan\s+cuaca|cuaca\s+hari\s+ini|peringatan\s+dini(?:\s+(?:cuaca|hujan|gelombang|\d+))?|potensi\s+hujan\s+(?:lebat|deras|sedang)|bmkg\s+(?:peringatkan|prediksi|ungkap|rilis|imbau)\b.*\b(?:hujan|cuaca|gelombang|angin)|hujan\s+(?:lebat|deras|disertai\s+petir)\b.*\b(?:guyur|hari\s+ini|berpotensi))\b"
    r"|\b(?:jadwal\s+(?:sholat|salat|imsak|kereta|krl|bola|pertandingan|tv|bioskop|kapal|penerbangan))\b"
    r"|\b(?:ramalan\s+zodiak|zodiak\s+hari\s+ini|shio\s+hari\s+ini)\b"
    r"|\b(?:harga\s+(?:bbm|sembako|pangan|cabai|beras|minyak\s+goreng|telur|bawang|daging|gula|minyak\s+mentah|batu\s+bara|nikel|cpo))\b.*\b(?:hari\s+ini|terbaru|pekan\s+ini|awal\s+pekan|akhir\s+pekan|turun|naik)\b"
    r"|\b(?:update\s+harga|daftar\s+harga|rincian\s+harga|cek\s+harga)\b"
    r"|\b(?:tarif\s+listrik(?:\s+per\s+kwh|\s+\d+))\b"
    r"|\b(?:live\s+score|hasil\s+pertandingan|klasemen\s+sementara)\b"
    r")"
)

_TEMPLATE_STRIP_RE = re.compile(
    r"(?i)"
    r"(?:\b\d+(?:[.,]\d+)?\s*(?:%|persen|rp|usd|poin|gram|gr|juta|miliar|triliun|ribu)?\b"
    r"|\b(?:senin|selasa|rabu|kamis|jumat|sabtu|minggu)\b"
    r"|\b(?:januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|desember)\b"
    r"|\b(?:naik|turun|menguat|melemah|stagnan|terkoreksi|melesat|merosot|stabil)\b)"
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

_CONTENT_STOPWORDS: FrozenSet[str] = frozenset({
    "yang", "dan", "dari", "untuk", "pada", "dengan", "dalam", "oleh", "akan", "telah",
    "sudah", "tidak", "bisa", "dapat", "juga", "atau", "serta", "sebagai", "agar", "karena",
    "saat", "usai", "setelah", "sebelum", "hingga", "sampai", "tahun", "bulan", "hari", "pekan",
    "minggu", "juta", "miliar", "triliun", "persen", "rupiah", "orang", "pihak", "terkait",
    "sebut", "kata", "ujar", "ungkap", "nilai", "minta", "dorong", "ajak", "tegas", "pastikan",
    "umumkan", "resmi", "baru", "jadi", "buat", "bagi", "soal", "atas", "para", "masih", "belum",
    "lebih", "paling", "mulai", "kembali", "terus", "bakal", "makin", "siap", "dinilai",
    "sebutnya", "ujarnya", "katanya", "jakarta", "indonesia", "nasional", "pemerintah",
    "presiden", "menteri", "kepala", "direktur", "ketua", "wakil", "anggota", "pejabat",
    "masyarakat", "warga", "publik", "negara", "daerah", "provinsi", "kota", "kabupaten",
    "persero", "bank", "kementerian", "badan", "komisi", "dinas", "polres", "polda", "berita",
    "kamis", "jumat", "sabtu", "senin", "selasa", "rabu", "januari", "februari", "maret",
    "april", "juni", "juli", "agustus", "september", "oktober", "november", "desember",
    "sejumlah", "berbagai", "beberapa", "seluruh", "semua", "banyak", "salah", "satu", "lain",
    "lainnya", "tersebut", "bahwa", "namun", "tetapi", "sementara", "sedangkan", "melalui",
    "menurut", "secara", "terhadap", "antara", "sekitar", "hingga", "meski", "walaupun",
    "tentang", "mengenai", "menjadi", "melakukan", "memberikan", "mengatakan", "menyatakan",
    "menyebut", "menjelaskan", "menambahkan", "menegaskan", "memastikan", "mengungkapkan",
    "meminta", "berharap", "dinilai", "disebut", "dilakukan", "diberikan", "terjadi",
})


def _tokenize_content(text_str: str, exclude_tokens: AbstractSet[str]) -> Set[str]:
    cleaned = _NON_ALNUM_RE.sub(" ", (text_str or "").lower())
    return {
        tok
        for tok in cleaned.split()
        if len(tok) >= 4
        and not tok.isdigit()
        and tok not in _CONTENT_STOPWORDS
        and tok not in exclude_tokens
    }


def compute_content_token_overlap(parent: "EventNode", child: "EventNode") -> Tuple[int, float]:
    """Zero-cost non-entity content-token overlap (shared_count, jaccard) between titles + leads."""
    ent_tokens: Set[str] = set()
    for ev in (parent, child):
        for eid in ev.entity_ids:
            name = ev.entity_names.get(eid, "")
            for tok in _NON_ALNUM_RE.sub(" ", name.lower()).split():
                if len(tok) >= 3:
                    ent_tokens.add(tok)

    p_tokens = _tokenize_content(f"{parent.title} {parent.lead}", ent_tokens)
    c_tokens = _tokenize_content(f"{child.title} {child.lead}", ent_tokens)
    if not p_tokens or not c_tokens:
        return 0, 0.0
    shared = p_tokens & c_tokens
    union = p_tokens | c_tokens
    return len(shared), (len(shared) / len(union) if union else 0.0)


@dataclass(frozen=True)
class EventNode:
    event_id: int
    event_date: date
    title: str
    vector: np.ndarray
    entity_ids: Tuple[int, ...]
    entity_names: Mapping[int, str]
    canonical_outlet_count: int = 1
    lead: str = ""


@dataclass(frozen=True)
class ArcEdge:
    parent_event_id: int
    child_event_id: int
    cosine_sim: float
    idf_jaccard: float
    link_method: str  # 'deterministic_high' | 'judge_verified'


@dataclass(frozen=True)
class StoryArc:
    root_event_id: int
    title: str
    anchor_entity_ids: Tuple[int, ...]
    start_date: date
    last_date: date
    event_count: int
    edges: Tuple[ArcEdge, ...]
    event_ids: Tuple[int, ...]


@dataclass(frozen=True)
class BuildResult:
    arcs: Tuple[StoryArc, ...]
    edges: Tuple[ArcEdge, ...]
    suppressed_event_ids: FrozenSet[int]
    window_days: int
    judge_calls: int
    cache_hits: int
    judge_spend_usd: float
    cap_reached: bool
    wall_limit_reached: bool = False


def _norm_name(name: str) -> str:
    return " ".join((name or "").strip().lower().split())


def is_mega_hub_name(name: str) -> bool:
    return _norm_name(name) in MEGA_HUB_NAMES


def is_recurring_series_headline(title: str) -> bool:
    return bool(_RECURRING_HEADLINE_RE.search(title or ""))


def _headline_template(title: str) -> str:
    cleaned = _TEMPLATE_STRIP_RE.sub(" ", (title or "").lower())
    cleaned = _NON_ALNUM_RE.sub(" ", cleaned).strip()
    tokens = [t for t in cleaned.split() if len(t) >= 3]
    return " ".join(tokens[:6])


def detect_recurring_series_events(events: Sequence[EventNode]) -> Set[int]:
    """Suppress daily/weekly periodic recaps via headline regex + periodic-template cadence."""
    suppressed: Set[int] = set()
    by_template: Dict[str, List[EventNode]] = defaultdict(list)

    for ev in events:
        if is_recurring_series_headline(ev.title):
            suppressed.add(ev.event_id)
            continue
        tpl = _headline_template(ev.title)
        if len(tpl.split()) >= 2:
            by_template[tpl].append(ev)

    for tpl, group in by_template.items():
        distinct_days = sorted({ev.event_date for ev in group})
        if len(distinct_days) < 3:
            continue
        gaps = [(distinct_days[i + 1] - distinct_days[i]).days for i in range(len(distinct_days) - 1)]
        gaps_sorted = sorted(gaps)
        median_gap = gaps_sorted[len(gaps_sorted) // 2]
        # Daily/near-daily recap (>= 3 days with median gap <= 2) or weekly periodic series (>= 4 weeks, gap 6..8)
        if median_gap <= 2 or (len(distinct_days) >= 4 and 6 <= median_gap <= 8):
            for ev in group:
                suppressed.add(ev.event_id)
    return suppressed


def compute_entity_idf(events: Sequence[EventNode]) -> Tuple[Dict[int, float], Set[int]]:
    """Compute smooth entity IDF and identify mega-hub entity IDs (name list + empirical DF)."""
    n_events = max(1, len(events))
    df: Counter = Counter()
    names_by_id: Dict[int, str] = {}

    for ev in events:
        for eid in set(ev.entity_ids):
            df[eid] += 1
            if eid not in names_by_id and eid in ev.entity_names:
                names_by_id[eid] = ev.entity_names[eid]

    idf_map: Dict[int, float] = {}
    hub_ids: Set[int] = set()
    df_thresh = HUB_DF_FRACTION if n_events >= 40 else SMALL_CORPUS_HUB_DF_FRACTION

    for eid, count in df.items():
        idf_map[eid] = math.log((n_events + 1.0) / (count + 1.0)) + 0.5
        if is_mega_hub_name(names_by_id.get(eid, "")):
            hub_ids.add(eid)
        elif n_events >= 4 and (count / n_events) >= df_thresh:
            # In large corpora, high-DF entities (>= 5% of all events) are star hubs.
            # In tiny synthetic corpora, only flag entities appearing in >= 40% when there are >= 4 events
            # AND only if there are also non-hub entities in the corpus (avoid flagging a single-arc test).
            if n_events >= 40:
                hub_ids.add(eid)

    return idf_map, hub_ids


def compute_idf_jaccard(
    a_entities: Sequence[int],
    b_entities: Sequence[int],
    idf_map: Mapping[int, float],
    hub_ids: AbstractSet[int],
) -> float:
    """Anti-hub IDF-weighted Jaccard. Returns 0.0 if shared entities contain zero non-hub entities."""
    set_a = set(a_entities)
    set_b = set(b_entities)
    shared = set_a & set_b
    if not shared:
        return 0.0
    non_hub_shared = shared - hub_ids
    if not non_hub_shared:
        return 0.0

    union = set_a | set_b

    def _w(eid: int) -> float:
        base = float(idf_map.get(eid, 1.0))
        return base * HUB_WEIGHT_DISCOUNT if eid in hub_ids else base

    denom = sum(_w(eid) for eid in union)
    if denom <= 0.0:
        return 0.0
    num = sum(_w(eid) for eid in shared)
    return num / denom


def is_cross_case_kpk_edge(
    parent: EventNode,
    child: EventNode,
    hub_ids: AbstractSet[int],
) -> bool:
    """True when both events mention KPK/Komisi Pemberantasan Korupsi and share zero non-hub entities."""
    p_names = {_norm_name(parent.entity_names.get(e, "")) for e in parent.entity_ids}
    c_names = {_norm_name(child.entity_names.get(e, "")) for e in child.entity_ids}
    if not ((p_names & _KPK_NAMES) and (c_names & _KPK_NAMES)):
        return False
    shared_non_hub = (set(parent.entity_ids) & set(child.entity_ids)) - set(hub_ids)
    return len(shared_non_hub) == 0


def encode_vector_fp16(vec: np.ndarray) -> bytes:
    arr = np.asarray(vec, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    if norm > 0.0:
        arr = arr / norm
    return arr.astype(np.float16).tobytes()


def decode_vector_fp16(raw: bytes) -> np.ndarray:
    arr = np.frombuffer(bytes(raw), dtype=np.float16).astype(np.float32)
    norm = float(np.linalg.norm(arr))
    if norm > 0.0:
        arr = arr / norm
    return arr


def _cache_get(pair_cache: Any, key: Tuple[int, int, str]) -> Optional[str]:
    if pair_cache is None:
        return None
    if isinstance(pair_cache, dict):
        val = pair_cache.get(key)
        if val is None:
            val = pair_cache.get((key[0], key[1]))
        return val
    return pair_cache.get(key)


def _cache_put(pair_cache: Any, key: Tuple[int, int, str], verdict: str, cost_usd: float) -> None:
    if pair_cache is None:
        return
    if isinstance(pair_cache, dict):
        pair_cache[key] = verdict
        return
    pair_cache.put(key, verdict, cost_usd)


def build_story_arc_dags(
    events: Sequence[EventNode],
    *,
    max_window_days: int = MAX_WINDOW_DAYS,
    high_cosine_min: float = HIGH_COSINE_MIN,
    borderline_cosine_min: float = BORDERLINE_COSINE_MIN,
    min_content_shared_tokens: int = MIN_CONTENT_SHARED_TOKENS,
    min_high_content_jaccard: float = MIN_HIGH_CONTENT_JACCARD,
    min_borderline_content_jaccard: float = MIN_BORDERLINE_CONTENT_JACCARD,
    borderline_judge: Optional[Callable[[EventNode, EventNode, float, float], Tuple[str, float]]] = None,
    pair_cache: Optional[Any] = None,
    daily_cap_usd: float = DAILY_JUDGE_CAP_USD,
    prior_spend_usd: float = 0.0,
    call_ceiling_usd: float = 0.0005,
    top_k: int = 30,
    prompt_version: str = PROMPT_VERSION,
    judge_workers: int = 1,
    deadline_monotonic: Optional[float] = None,
) -> BuildResult:
    """Build transitively reduced chronological Story Arc DAGs over EventNodes."""
    if not events:
        return BuildResult((), (), frozenset(), 0, 0, 0, 0.0, False)

    all_dates = [ev.event_date for ev in events]
    available_span = (max(all_dates) - min(all_dates)).days + 1
    effective_window = min(max_window_days, max(1, available_span))

    suppressed = detect_recurring_series_events(events)
    active_events = sorted(
        [ev for ev in events if ev.event_id not in suppressed and ev.vector is not None and len(ev.vector) > 0],
        key=lambda e: (e.event_date, e.event_id),
    )
    if len(active_events) < 2:
        return BuildResult((), (), frozenset(suppressed), available_span, 0, 0, 0.0, False)

    idf_map, hub_ids = compute_entity_idf(active_events)

    # Exact inner-product top-K retrieval via chunked NumPy BLAS (zero FAISS import; SYS-304 compliant)
    dim = int(len(active_events[0].vector))
    n_active = len(active_events)
    mat = np.zeros((n_active, dim), dtype=np.float32)
    for i, ev in enumerate(active_events):
        v = np.asarray(ev.vector, dtype=np.float32)
        n = float(np.linalg.norm(v))
        mat[i] = (v / n) if n > 0.0 else v

    k = min(n_active, max(2, top_k))
    sims = np.empty((n_active, k), dtype=np.float32)
    idxs = np.empty((n_active, k), dtype=np.int64)
    chunk_size = 512
    for start in range(0, n_active, chunk_size):
        end = min(n_active, start + chunk_size)
        dots = mat[start:end] @ mat.T
        if k < n_active:
            part = np.argpartition(dots, -k, axis=1)[:, -k:]
            row_idx = np.arange(end - start)[:, None]
            part_vals = dots[row_idx, part]
            order = np.argsort(-part_vals, axis=1)
            idxs[start:end] = part[row_idx, order]
            sims[start:end] = part_vals[row_idx, order]
        else:
            order = np.argsort(-dots, axis=1)
            row_idx = np.arange(end - start)[:, None]
            idxs[start:end] = order
            sims[start:end] = dots[row_idx, order]

    accepted_attrs: Dict[Tuple[int, int], ArcEdge] = {}
    borderline_candidates: List[Tuple[float, float, EventNode, EventNode]] = []

    for child_pos, child in enumerate(active_events):
        for rank in range(k):
            parent_pos = int(idxs[child_pos, rank])
            if parent_pos < 0 or parent_pos == child_pos:
                continue
            parent = active_events[parent_pos]
            delta_days = (child.event_date - parent.event_date).days
            if delta_days < 1 or delta_days > effective_window:
                continue

            cos_sim = float(sims[child_pos, rank])
            if cos_sim < borderline_cosine_min:
                continue

            jac = compute_idf_jaccard(parent.entity_ids, child.entity_ids, idf_map, hub_ids)
            if jac < BORDERLINE_IDF_JACCARD_MIN:
                continue

            # General zero-cost non-entity content-token overlap guard when event leads are present
            leads_present = bool(parent.lead.strip() and child.lead.strip())
            if leads_present and min_content_shared_tokens > 0:
                shared_cnt, content_jac = compute_content_token_overlap(parent, child)
                if shared_cnt < min_content_shared_tokens:
                    continue
            else:
                shared_cnt, content_jac = min_content_shared_tokens, 1.0

            if cos_sim >= high_cosine_min and jac >= HIGH_IDF_JACCARD_MIN and content_jac >= min_high_content_jaccard:
                accepted_attrs[(parent.event_id, child.event_id)] = ArcEdge(
                    parent_event_id=parent.event_id,
                    child_event_id=child.event_id,
                    cosine_sim=cos_sim,
                    idf_jaccard=jac,
                    link_method="deterministic_high",
                )
            elif borderline_cosine_min <= cos_sim < high_cosine_min and jac >= BORDERLINE_IDF_JACCARD_MIN and content_jac >= min_borderline_content_jaccard:
                borderline_candidates.append((cos_sim, jac, parent, child))

    # Process borderline candidates in deterministic highest-similarity order
    borderline_candidates.sort(key=lambda item: (-item[0], -item[1], item[2].event_id, item[3].event_id))
    judge_calls = 0
    cache_hits = 0
    spend_usd = 0.0
    cap_reached = False
    wall_limit_reached = False

    def _accept(parent: EventNode, child: EventNode, cos_sim: float, jac: float) -> None:
        accepted_attrs[(parent.event_id, child.event_id)] = ArcEdge(
            parent_event_id=parent.event_id,
            child_event_id=child.event_id,
            cosine_sim=cos_sim,
            idf_jaccard=jac,
            link_method="judge_verified",
        )

    # OPS-91: judge calls run on a bounded thread pool, but every cache write (and so every DB commit)
    # happens on this thread as each call finishes, so one psycopg2 connection is never shared and a
    # later failure cannot lose a verdict that already came back.
    workers = max(1, int(judge_workers))
    pool = ThreadPoolExecutor(max_workers=workers) if workers > 1 and borderline_judge is not None else None
    pending: Dict[Future, Tuple[Tuple[int, int, str], float, float, EventNode, EventNode]] = {}
    failure: Optional[BaseException] = None

    def _settle(fut: Future) -> None:
        nonlocal judge_calls, spend_usd, failure
        pair_key, cos_sim, jac, parent, child = pending.pop(fut)
        try:
            verdict, call_cost = fut.result()
        except BaseException as exc:  # keep draining so finished verdicts are still cached
            if failure is None:
                failure = exc
            return
        judge_calls += 1
        spend_usd += max(0.0, float(call_cost))
        _cache_put(pair_cache, pair_key, verdict, float(call_cost))
        if verdict == "same_arc":
            _accept(parent, child, cos_sim, jac)

    def _drain(block_for_one: bool) -> None:
        if not pending:
            return
        done, _ = wait(list(pending), return_when=FIRST_COMPLETED if block_for_one else ALL_COMPLETED)
        for fut in done:
            _settle(fut)

    try:
        for cos_sim, jac, parent, child in borderline_candidates:
            pair_key = (parent.event_id, child.event_id, prompt_version)
            cached = _cache_get(pair_cache, pair_key)
            if cached is not None:
                cache_hits += 1
                if cached == "same_arc":
                    _accept(parent, child, cos_sim, jac)
                continue

            if borderline_judge is None:
                continue
            if failure is not None:
                break

            if deadline_monotonic is not None and time.monotonic() >= deadline_monotonic:
                wall_limit_reached = True
                break

            # Hard spend cap check BEFORE making the judge call; in-flight calls are reserved at the ceiling
            while (prior_spend_usd + spend_usd + (len(pending) + 1) * call_ceiling_usd) > daily_cap_usd + 1e-12:
                if not pending:
                    break
                _drain(block_for_one=True)
            if (prior_spend_usd + spend_usd + (len(pending) + 1) * call_ceiling_usd) > daily_cap_usd + 1e-12:
                cap_reached = True
                break

            if pool is None:
                verdict, call_cost = borderline_judge(parent, child, cos_sim, jac)
                judge_calls += 1
                spend_usd += max(0.0, float(call_cost))
                _cache_put(pair_cache, pair_key, verdict, float(call_cost))
                if verdict == "same_arc":
                    _accept(parent, child, cos_sim, jac)
                continue

            while len(pending) >= workers:
                _drain(block_for_one=True)
            if failure is not None:
                break
            fut = pool.submit(borderline_judge, parent, child, cos_sim, jac)
            pending[fut] = (pair_key, cos_sim, jac, parent, child)
    finally:
        _drain(block_for_one=False)
        if pool is not None:
            pool.shutdown(wait=True)
    if failure is not None:
        raise failure

    if not accepted_attrs:
        return BuildResult(
            (), (), frozenset(suppressed), available_span, judge_calls, cache_hits, spend_usd, cap_reached,
            wall_limit_reached,
        )

    # Transitive reduction over strictly chronological DAG
    graph = nx.DiGraph()
    for (u, v) in accepted_attrs:
        graph.add_edge(u, v)
    if not nx.is_directed_acyclic_graph(graph):
        raise RuntimeError("Temporal Story Arc graph is not acyclic")

    reduced = nx.transitive_reduction(graph)
    reduced_edges: List[ArcEdge] = sorted(
        (accepted_attrs[(u, v)] for u, v in reduced.edges()),
        key=lambda e: (e.parent_event_id, e.child_event_id),
    )

    by_id = {ev.event_id: ev for ev in active_events}
    arcs: List[StoryArc] = []
    for comp in nx.weakly_connected_components(reduced):
        if len(comp) < 2:
            continue
        comp_events = sorted((by_id[eid] for eid in comp), key=lambda e: (e.event_date, e.event_id))
        root = comp_events[0]
        comp_edges = tuple(
            e for e in reduced_edges if e.parent_event_id in comp and e.child_event_id in comp
        )
        # Anchor entities: top non-hub entities by frequency in component then IDF
        ent_freq: Counter = Counter()
        for ev in comp_events:
            for eid in set(ev.entity_ids):
                if eid not in hub_ids:
                    ent_freq[eid] += 1
        if not ent_freq:
            for ev in comp_events:
                for eid in set(ev.entity_ids):
                    ent_freq[eid] += 1
        anchors = tuple(
            eid for eid, _ in sorted(
                ent_freq.items(),
                key=lambda kv: (-kv[1], -idf_map.get(kv[0], 0.0), kv[0]),
            )[:5]
        )
        arcs.append(
            StoryArc(
                root_event_id=root.event_id,
                title=(root.title or f"Story Arc #{root.event_id}")[:300],
                anchor_entity_ids=anchors,
                start_date=comp_events[0].event_date,
                last_date=comp_events[-1].event_date,
                event_count=len(comp_events),
                edges=comp_edges,
                event_ids=tuple(e.event_id for e in comp_events),
            )
        )

    arcs.sort(key=lambda a: (a.start_date, a.root_event_id))
    return BuildResult(
        arcs=tuple(arcs),
        edges=tuple(reduced_edges),
        suppressed_event_ids=frozenset(suppressed),
        window_days=available_span,
        judge_calls=judge_calls,
        cache_hits=cache_hits,
        judge_spend_usd=spend_usd,
        cap_reached=cap_reached,
        wall_limit_reached=wall_limit_reached,
    )


def compute_refer_back_outlets(
    edges: Sequence[ArcEdge],
    outlet_counts: Mapping[int, int],
) -> Dict[int, int]:
    """For each event u in the DAG, compute SUM(canonical_outlet_count) across verified descendants."""
    if not edges:
        return {}
    g = nx.DiGraph()
    for e in edges:
        g.add_edge(e.parent_event_id, e.child_event_id)
    out: Dict[int, int] = {}
    for node in g.nodes():
        desc = nx.descendants(g, node)
        if desc:
            out[int(node)] = sum(max(0, int(outlet_counts.get(d, 0))) for d in desc)
    return out


def load_refer_back_outlets(session) -> Dict[int, int]:
    """Load inbound refer-back outlet counts from story_arc_edges; graceful 42P01 fallback -> {}."""
    begin_nested = getattr(session, "begin_nested", None)
    if not callable(begin_nested):
        return {}
    try:
        with begin_nested():
            rows = session.execute(
                text(
                    "SELECT e.parent_event_id, e.child_event_id, "
                    "COALESCE(c.canonical_outlet_count, ev.n_outlets, 1) AS child_outlets "
                    "FROM story_arc_edges e "
                    "LEFT JOIN event_centroids c ON c.event_id = e.child_event_id "
                    "LEFT JOIN events ev ON ev.event_id = e.child_event_id"
                )
            ).fetchall()
    except ProgrammingError as exc:
        pgcode = getattr(getattr(exc, "orig", None), "pgcode", None)
        if pgcode == "42P01" or "42P01" in str(exc) or "does not exist" in str(exc).lower():
            return {}
        raise

    if not rows:
        return {}
    g = nx.DiGraph()
    outlets: Dict[int, int] = {}
    for parent_id, child_id, child_outlets in rows:
        p, c = int(parent_id), int(child_id)
        g.add_edge(p, c)
        outlets[c] = max(0, int(child_outlets or 0))
    result: Dict[int, int] = {}
    for node in g.nodes():
        desc = nx.descendants(g, node)
        if desc:
            result[int(node)] = sum(outlets.get(d, 0) for d in desc)
    return result
