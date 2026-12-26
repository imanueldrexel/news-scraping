"""SYS-330 (#692, ADR-045): Composite Early-Warning Score (EWS) engine, 8-medoid novelty baselines,
and copyright-safe Telegram flash card formatter.

Zero LLM calls at runtime ($0/day), zero PyTorch/FAISS/SentenceTransformer imports,
< 200 MB RSS for baseline construction.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
import math
from pathlib import Path
import re
from typing import Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

import numpy as np
from sklearn.cluster import MiniBatchKMeans

from newscrawler.core.badge_anchors import BADGE_PATTERNS
from newscrawler.core.media_reach import load_media_groups, media_group_of

GLOBAL_WATCH_ID: int = 0
MAX_MEDOIDS: int = 8
VECTOR_DIM: int = 384
VELOCITY_WINDOW_MINUTES: float = 60.0
TELEGRAM_MAX_CHARS: int = 4096
MAX_DISPLAY_OUTLETS: int = 5

VALID_TIERS: Tuple[str, ...] = ("WATCH", "ELEVATED", "CRITICAL")
DEFAULT_WATCH_CUTOFF: float = 45.0
DEFAULT_ELEVATED_CUTOFF: float = 65.0
DEFAULT_CRITICAL_CUTOFF: float = 82.0

WIB = timezone(timedelta(hours=7))
EWS_ELIGIBILITY_PATH = Path(__file__).resolve().parents[2] / "data" / "intel_eval" / "ews_eligibility.json"


def is_ews_telegram_enabled(manifest_path: Optional[Path] = None) -> bool:
    """Read the frozen G45-3 eligibility manifest; fails closed (False = shadow log only)
    when missing, disabled, uncalibrated, or below precision/volume bars.
    """
    path = manifest_path or EWS_ELIGIBILITY_PATH
    if not path.exists():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False
    if not bool(data.get("telegram_enabled")):
        return False
    cal_ok = bool(data.get("calibration", {}).get("calibrated", False))
    res = data.get("heldout_result") or data.get("result") or {}
    n = int(res.get("n", 0))
    lb = float(res.get("wilson_lb_95", 0.0))
    med = float(res.get("median_daily_alerts_per_watchlist", 0.0))
    return cal_ok and n >= 150 and lb >= 0.85 and (1.0 <= med <= 5.0)

_ROUTINE_RECAP_RE = re.compile(
    r"\b(?:"
    r"harga\s+emas\s+(?:antam|pegadaian|galeri\s*24|ubs)|"
    r"daftar\s+harga\s+emas|"
    r"rekomendasi\s+saham|"
    r"saham\s+pilihan|"
    r"saham\s+layak\s+(?:beli|koleksi|pantau)|"
    r"top\s+(?:gainers?|losers?)|"
    r"ihsg\s+(?:dibuka|ditutup|menguat|melemah|parkir|hari\s+ini|sesi)|"
    r"kurs\s+(?:rupiah|dolar|bri|bca|mandiri|bni)|"
    r"jadwal\s+(?:sim\s+keliling|sholat|imsakiyah|kereta|kapal)|"
    r"promo\s+(?:diskon|cashback|spesial|hari\s+ini)|"
    r"cara\s+(?:daftar|cek|beli|transfer|buka\s+rekening|ajukan|aktivasi)|"
    r"syarat\s+(?:dan\s+ketentuan|daftar|pengajuan)|"
    r"tabel\s+angsuran|simulasi\s+cicilan|pinjaman\s+kur\s+bri\s+20\d\d|"
    r"lirik\s+lagu|sinopsis|ramalan\s+zodiak|skor\s+akhir|hasil\s+pertandingan"
    r")\b",
    re.IGNORECASE,
)


def is_routine_recap_headline(headline: str) -> bool:
    """Return True for recurring price-table, market-open/close recap, how-to, or promo boilerplate."""
    return bool(_ROUTINE_RECAP_RE.search(headline or ""))


MATERIAL_EVENT_TYPES = frozenset(
    {
        "earnings_report",
        "corporate_action",
        "legal_case",
        "crime",
        "regulation_law",
        "policy_announcement",
        "disaster",
    }
)

_SOFT_PR_NONMATERIAL_RE = re.compile(
    r"\b(?:"
    # Awards, trophies, PR recognition
    r"penghargaan|raih\s+juara|juara\s+umum|annual\s+report\s+award|ara\s+20\d\d|"
    r"award(?:s)?|apresiasi|prestasi\s+\d+|terbaik\s+(?:di|se-|versi)|"
    # CSR, community, UMKM, charity, education, sustainability fluff
    r"csr|umkm|umk\b|peduli\b|satgas\s+bencana|bakti\s+sosial|restorasi\s+lingkungan|"
    r"sekolah\s+berbasis|beasiswa|donasi|kampung\s+berseri|binaan|budaya\s+antikorupsi|"
    r"penggerak\s+integritas|literasi\s+keuangan|edukasi\s+keuangan|"
    # Events, promos, sponsorships, auctions, expos, forums
    r"official\s+.*partner|imbex|smexpo|expo\s+20\d\d|lelang\s+20\d\d|"
    r"forum\s+20\d\d|seminar|webinar|pameran|festival|bazar|marathon|turnamen|"
    r"kemitraan\s+strategis|terus\s+jaga\s+keandalan|perkuat\s+kolaborasi|"
    # Seasonal traffic / holiday / routine infrastructure readiness
    r"nataru|mudik|arus\s+balik|libur\s+natal|libur\s+panjang|musim\s+hujan|"
    r"rest\s+area|tol\s+fungsional|kesiapan\s+operasional|keselamatan\s+jalan|"
    r"ganjil\s+genap|lalu\s+lintas\s+tol|"
    # Market commentary / analyst fluff / incidental personal or traffic items
    r"belum\s+kehabisan\s+bensin|potensi\s+cuan|saham\s+.*menarik|"
    r"tutup\s+usia|meninggal\s+dunia|berbagi\s+pengalaman|tabrakan\s+maut|"
    r"profil\s+pembeli|siapkan\s+.*agen|bidik\s+\d+\s+juta\s+nasabah"
    r")\b",
    re.IGNORECASE,
)

_MATERIAL_EWS_SIGNAL_RE = re.compile(
    r"\b(?:"
    # Corporate actions, capital markets, debt, ratings
    r"dividen|laba\s+bersih|rugi\s+bersih|laporan\s+keuangan|kinerja\s+keuangan|"
    r"rights\s+issue|hmetd|private\s+placement|pmthmetd|penambahan\s+modal|"
    r"suspensi|disuspensi|unusual\s+market\s+activity|digembok|delisting|ipo\b|"
    r"akuisisi|mengakuisisi|diakuisisi|merger|caplok|ambil\s+alih|pengambilalihan|"
    r"divestasi|buyback|pembelian\s+kembali|stock\s+split|obligasi|sukuk|global\s+bond|"
    r"gagal\s+bayar|default|pkpu|pailit|restrukturisasi\s+utang|rating|peringkat\s+utang|"
    r"moody|fitch|pefindo|"
    # Governance & leadership
    r"rups|rupslb|rombak\s+direksi|ganti\s+direksi|direktur\s+utama\s+baru|mundur\s+dari|"
    # Regulatory, legal, enforcement, investigations
    r"ojk\b|kppu\b|kpk\b|kejagung|kejaksaan|bareskrim|polri\s+usut|geledah|tersangka|"
    r"korupsi|gugatan|sengketa|arbitrase|mahkamah\s+agung|pengadilan\s+niaga|"
    r"denda|sanksi|cabut\s+izin|audit\s+forensik|"
    # Major policy / tariff / capex / operational shock
    r"tarif|subsidi|hgbt|dmo\b|pajak|cukai|konsesi|tender|ekspansi|capex|belanja\s+modal|"
    r"smelter|pabrik\s+baru|investasi\s+(?:rp|us\$|\$)|kontrak\s+(?:rp|us\$|\$)|"
    r"kebakaran|ledakan|gangguan\s+(?:layanan|sistem|nasional)|henti\s+operasi|mogok\s+kerja|"
    r"phk\b|efisiensi\s+karyawan|kredit\s+macet|npl\b|anjlok|terjun\s+bebas"
    r")\b",
    re.IGNORECASE,
)


def is_soft_pr_or_nonmaterial_headline(headline: str) -> bool:
    """Return True for awards, CSR/UMKM, promo/sponsorship, seasonal-traffic, or soft-PR headlines."""
    return bool(_SOFT_PR_NONMATERIAL_RE.search(headline or ""))


def has_material_ews_signal(headline: str) -> bool:
    """Return True when the headline carries an ADR-045 / ADR-037 material corporate, financial,
    regulatory, legal, governance, or operational-shock signal ($0/day deterministic check).
    """
    h = headline or ""
    if any(pat.search(h) for pat in BADGE_PATTERNS.values()):
        return True
    return bool(_MATERIAL_EWS_SIGNAL_RE.search(h))


class EwsScoreResult(NamedTuple):
    ews_score: float
    tier: Optional[str]
    novelty_z: float
    blast_z: float
    velocity_z: float
    velocity_groups: int
    media_groups: Tuple[str, ...]


@dataclass(frozen=True)
class EarlyWarningSignalRecord:
    watch_id: int
    story_key: str
    entity_id: int
    novelty_z: Optional[float]
    blast_score: Optional[float]
    velocity_groups: Optional[int]
    ews_score: float
    tier: str
    first_seen_at: datetime
    emitted_at: Optional[datetime] = None


@dataclass(frozen=True)
class TelegramFlashCard:
    tier: str
    headline: str
    primary_outlet: str
    published_at: datetime
    url: str
    entity_name: str
    entity_ticker: Optional[str] = None
    watch_name: Optional[str] = None
    provenance: Optional[str] = None
    outlets: Tuple[str, ...] = ()
    is_paywall: bool = False


def _unit_normalize(vec: np.ndarray) -> Optional[np.ndarray]:
    arr = np.asarray(vec, dtype=np.float32).ravel()
    if arr.size == 0:
        return None
    norm = float(np.linalg.norm(arr))
    if not math.isfinite(norm) or norm <= 1e-12:
        return None
    return (arr / norm).astype(np.float32)


def encode_fp16(vec: np.ndarray) -> bytes:
    """Unit-normalize a float32 vector and pack as IEEE-754 float16 bytes for BYTEA storage."""
    unit = _unit_normalize(vec)
    if unit is None:
        raise ValueError("cannot encode zero or non-finite vector")
    return unit.astype(np.float16).tobytes()


def decode_fp16(raw: bytes, dim: int = VECTOR_DIM) -> np.ndarray:
    """Decode float16 BYTEA bytes back to a unit-normalized float32 vector."""
    arr = np.frombuffer(raw, dtype=np.float16).astype(np.float32)
    if dim and arr.size != dim:
        raise ValueError(f"expected {dim}-d vector, got {arr.size}-d")
    unit = _unit_normalize(arr)
    if unit is None:
        raise ValueError("decoded zero or non-finite vector")
    return unit


def build_entity_medoids(
    vectors: Sequence[np.ndarray],
    *,
    max_medoids: int = MAX_MEDOIDS,
    random_state: int = 42,
) -> List[np.ndarray]:
    """Compute up to `max_medoids` (<= 8) unit-normalized medoids from entity L1 vectors.

    Uses scikit-learn MiniBatchKMeans to partition the entity's historical vectors, then selects
    the real member vector closest (maximum cosine similarity) to each cluster centroid so every
    returned medoid is an actual observed unit-normalized vector.
    """
    if max_medoids < 1:
        raise ValueError(f"max_medoids must be >= 1, got {max_medoids}")

    cleaned: List[np.ndarray] = []
    for v in vectors:
        u = _unit_normalize(v)
        if u is not None:
            cleaned.append(u)

    if not cleaned:
        return []

    mat = np.vstack(cleaned).astype(np.float32)
    n = mat.shape[0]
    if n <= max_medoids:
        return [mat[i].copy() for i in range(n)]

    k = min(max_medoids, n)
    km = MiniBatchKMeans(
        n_clusters=k,
        random_state=random_state,
        n_init=3,
        batch_size=min(256, n),
        max_iter=100,
    )
    labels = km.fit_predict(mat)
    centers = km.cluster_centers_.astype(np.float32)

    medoids: List[np.ndarray] = []
    seen_idx = set()
    for cid in range(k):
        member_idx = np.flatnonzero(labels == cid)
        if member_idx.size == 0:
            continue
        centroid = _unit_normalize(centers[cid])
        if centroid is None:
            best_local = int(member_idx[0])
        else:
            sims = mat[member_idx] @ centroid
            best_local = int(member_idx[int(np.argmax(sims))])
        if best_local not in seen_idx:
            seen_idx.add(best_local)
            medoids.append(mat[best_local].copy())

    return medoids[:max_medoids]


def compute_novelty_distance(vec: np.ndarray, medoids: Sequence[np.ndarray]) -> float:
    """Return 1 - max_cosine against an entity's 8-medoid baseline."""
    unit = _unit_normalize(vec)
    if unit is None:
        return 0.0
    if not medoids:
        return 0.5
    med_mat = np.vstack([_unit_normalize(m) for m in medoids if _unit_normalize(m) is not None])
    if med_mat.size == 0:
        return 0.5
    max_cos = float(np.max(med_mat @ unit))
    max_cos = max(-1.0, min(1.0, max_cos))
    return max(0.0, 1.0 - max_cos)


def compute_novelty_z(
    novelty_dist: float,
    *,
    baseline_mean: float = 0.25,
    baseline_std: float = 0.12,
) -> float:
    """Standardize novelty distance into a bounded z-score."""
    std = max(float(baseline_std), 1e-6)
    z = (float(novelty_dist) - float(baseline_mean)) / std
    return max(-4.0, min(4.0, z))


def compute_blast_z(
    *,
    ppr_ksei: float = 0.0,
    w_eff: float = 0.0,
    ppr_comention_damped: float = 0.0,
    is_direct_seed: bool = False,
) -> float:
    """Combine ADR-042 KSEI/W_eff exposure and damped-PPR co-mention blast into a z-score."""
    ksei_sig = max(0.0, min(1.0, float(ppr_ksei)))
    weff_sig = max(0.0, min(1.0, float(w_eff)))
    com_sig = max(0.0, min(1.0, float(ppr_comention_damped)))

    # Direct watch seed gets strong structural base; KSEI/W_eff dominates over damped co-mention
    raw = (0.75 if is_direct_seed else 0.0) + 1.6 * max(ksei_sig, weff_sig) + 0.5 * com_sig
    # Center around 0.60 so isolated low-exposure mentions are negative and high-exposure hits are positive
    z = (raw - 0.60) / 0.50
    return max(-4.0, min(4.0, z))


def count_independent_media_groups(
    outlets: Sequence[Tuple[str, Optional[datetime]]],
    *,
    window_minutes: float = VELOCITY_WINDOW_MINUTES,
    media_groups: Optional[Mapping[str, str]] = None,
) -> Tuple[int, Tuple[str, ...]]:
    """Count distinct media conglomerates covering a story within `window_minutes` (default 60 min).

    Mirrored portals belonging to the same parent conglomerate (e.g. MNC: INEWS/SINDONEWS/OKEZONE/IDXCHANNEL;
    CT Corp: DETIK/CNN/CNBC) collapse to 1 media group.
    """
    if not outlets:
        return 0, ()

    group_map = media_groups if media_groups is not None else load_media_groups()
    timestamped = [(src, ts) for src, ts in outlets if (src or "").strip() and ts is not None]
    untimestamped = [src for src, ts in outlets if (src or "").strip() and ts is None]

    if timestamped:
        timestamped.sort(key=lambda item: item[1].timestamp())
        window_sec = max(0.0, float(window_minutes)) * 60.0
        best_groups: Tuple[str, ...] = ()
        n = len(timestamped)
        for i in range(n):
            t_start = timestamped[i][1].timestamp()
            seen = set()
            for j in range(i, n):
                if timestamped[j][1].timestamp() - t_start > window_sec:
                    break
                grp = media_group_of(timestamped[j][0], group_map)
                if grp:
                    seen.add(grp)
            if len(seen) > len(best_groups):
                best_groups = tuple(sorted(seen))
        return len(best_groups), best_groups

    groups = tuple(sorted({media_group_of(src, group_map) for src in untimestamped if media_group_of(src, group_map)}))
    return len(groups), groups


def compute_velocity_z(n_media_groups: int) -> float:
    """Map distinct independent media-group count (within 60 min) to a monotonic z-score."""
    g = max(0, int(n_media_groups))
    if g <= 0:
        return -2.5
    if g == 1:
        return -0.9
    if g == 2:
        return 0.4
    if g == 3:
        return 1.2
    if g == 4:
        return 1.8
    return min(4.0, 1.8 + 0.35 * (g - 4))


def normal_cdf(x: float) -> float:
    """Standard normal cumulative distribution function Phi(x)."""
    return 0.5 * (1.0 + math.erf(float(x) / math.sqrt(2.0)))


def compute_composite_ews(novelty_z: float, blast_z: float, velocity_z: float) -> float:
    """ADR-045 Composite EWS = 100 * (Phi(Novelty) * Phi(Blast) * Phi(Velocity))^(1/3)."""
    p_n = normal_cdf(novelty_z)
    p_b = normal_cdf(blast_z)
    p_v = normal_cdf(velocity_z)
    prod = max(0.0, p_n * p_b * p_v)
    return 100.0 * (prod ** (1.0 / 3.0))


def classify_ews_tier(
    ews_score: float,
    *,
    watch_cutoff: float = DEFAULT_WATCH_CUTOFF,
    elevated_cutoff: float = DEFAULT_ELEVATED_CUTOFF,
    critical_cutoff: float = DEFAULT_CRITICAL_CUTOFF,
) -> Optional[str]:
    """Deterministically map a numeric EWS score to WATCH / ELEVATED / CRITICAL (or None below watch_cutoff)."""
    score = float(ews_score)
    if score >= critical_cutoff:
        return "CRITICAL"
    if score >= elevated_cutoff:
        return "ELEVATED"
    if score >= watch_cutoff:
        return "WATCH"
    return None


def score_ews(
    *,
    novelty_z: float,
    ppr_ksei: float = 0.0,
    w_eff: float = 0.0,
    ppr_comention_damped: float = 0.0,
    outlets: Sequence[Tuple[str, Optional[datetime]]] = (),
    is_direct_seed: bool = False,
    window_minutes: float = VELOCITY_WINDOW_MINUTES,
    media_groups: Optional[Mapping[str, str]] = None,
    watch_cutoff: float = DEFAULT_WATCH_CUTOFF,
    elevated_cutoff: float = DEFAULT_ELEVATED_CUTOFF,
    critical_cutoff: float = DEFAULT_CRITICAL_CUTOFF,
) -> EwsScoreResult:
    """Compute the full Composite EWS result for one candidate story."""
    v_groups, groups_tuple = count_independent_media_groups(
        outlets,
        window_minutes=window_minutes,
        media_groups=media_groups,
    )
    b_z = compute_blast_z(
        ppr_ksei=ppr_ksei,
        w_eff=w_eff,
        ppr_comention_damped=ppr_comention_damped,
        is_direct_seed=is_direct_seed,
    )
    v_z = compute_velocity_z(v_groups)
    ews = compute_composite_ews(novelty_z, b_z, v_z)
    tier = classify_ews_tier(
        ews,
        watch_cutoff=watch_cutoff,
        elevated_cutoff=elevated_cutoff,
        critical_cutoff=critical_cutoff,
    )
    return EwsScoreResult(
        ews_score=ews,
        tier=tier,
        novelty_z=float(novelty_z),
        blast_z=b_z,
        velocity_z=v_z,
        velocity_groups=v_groups,
        media_groups=groups_tuple,
    )


def format_telegram_flash_card(card: TelegramFlashCard) -> str:
    """Render a copyright-safe Telegram flash card (ADR-045 G45-4).

    Strictly emits: [TIER] + headline + outlet (+ [Paywall] if gated, capped at top 5 + '+N sumber lainnya')
    + WIB timestamp + official URL + watched entity/group context.
    Zero LLM prose summaries, zero stock prices, strictly < 4,096 chars.
    """
    tier = (card.tier or "").strip().upper()
    if tier not in VALID_TIERS:
        raise ValueError(f"invalid EWS tier {card.tier!r}; expected one of {VALID_TIERS}")

    primary = (card.primary_outlet or "").strip().upper() or "UNKNOWN"
    ordered_outlets: List[str] = [primary]
    for src in card.outlets:
        norm = (src or "").strip().upper()
        if norm and norm not in ordered_outlets:
            ordered_outlets.append(norm)

    shown = ordered_outlets[:MAX_DISPLAY_OUTLETS]
    extra = len(ordered_outlets) - len(shown)
    first_label = f"{shown[0]} [Paywall]" if card.is_paywall else shown[0]
    outlet_parts = [first_label] + shown[1:]
    outlet_line = ", ".join(outlet_parts)
    if extra > 0:
        outlet_line += f" (+{extra} sumber lainnya)"

    dt_wib = (
        card.published_at.astimezone(WIB)
        if card.published_at.tzinfo is not None
        else card.published_at.replace(tzinfo=WIB)
    )
    time_line = dt_wib.strftime("%Y-%m-%d %H:%M WIB")

    entity_label = (card.entity_name or "").strip()
    if card.entity_ticker:
        entity_label = f"{entity_label} ({card.entity_ticker.strip().upper()})"
    context_parts = [f"Entitas: {entity_label}"]
    if card.watch_name:
        context_parts.append(f"Pantauan: {card.watch_name.strip()}")
    if card.provenance:
        context_parts.append(f"Jalur: {card.provenance.strip()}")
    context_line = " | ".join(context_parts)

    url_line = (card.url or "").strip()
    headline = " ".join((card.headline or "").split())

    def _assemble(h: str) -> str:
        return (
            f"[{tier}] {h}\n"
            f"Sumber: {outlet_line}\n"
            f"Waktu: {time_line}\n"
            f"{context_line}\n"
            f"{url_line}"
        )

    rendered = _assemble(headline)
    if len(rendered) >= TELEGRAM_MAX_CHARS:
        overhead = len(_assemble("")) + 3
        max_h = max(16, TELEGRAM_MAX_CHARS - 1 - overhead)
        rendered = _assemble(headline[:max_h].rstrip() + "...")

    assert len(rendered) < TELEGRAM_MAX_CHARS, f"card exceeded Telegram limit: {len(rendered)}"
    return rendered


def persist_entity_baselines(
    conn,
    *,
    entity_id: int,
    as_of: date,
    medoids: Sequence[np.ndarray],
    sample_count: int,
) -> int:
    """Replace an entity's `entity_semantic_baselines` rows for `as_of` with <= 8 fp16 medoids."""
    capped = list(medoids)[:MAX_MEDOIDS]
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM entity_semantic_baselines WHERE entity_id = %s AND as_of = %s",
            (int(entity_id), as_of),
        )
        for idx, vec in enumerate(capped):
            cur.execute(
                "INSERT INTO entity_semantic_baselines "
                "(entity_id, as_of, medoid_idx, vector_fp16, sample_count) "
                "VALUES (%s, %s, %s, %s, %s)",
                (int(entity_id), as_of, int(idx), encode_fp16(vec), int(sample_count)),
            )
    return len(capped)


def upsert_early_warning_signal(conn, signal: EarlyWarningSignalRecord) -> Optional[int]:
    """Idempotently insert an EWS alert using PG 12.2 NULL-safe watch_id (0 = global)."""
    if signal.tier not in VALID_TIERS:
        raise ValueError(f"invalid EWS tier {signal.tier!r}")
    watch_id = GLOBAL_WATCH_ID if signal.watch_id is None else int(signal.watch_id)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO early_warning_signals "
            "(watch_id, story_key, entity_id, novelty_z, blast_score, velocity_groups, "
            " ews_score, tier, first_seen_at, emitted_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (watch_id, story_key) DO NOTHING "
            "RETURNING signal_id",
            (
                watch_id,
                signal.story_key,
                int(signal.entity_id),
                signal.novelty_z,
                signal.blast_score,
                signal.velocity_groups,
                float(signal.ews_score),
                signal.tier,
                signal.first_seen_at,
                signal.emitted_at,
            ),
        )
        row = cur.fetchone()
    return int(row[0]) if row else None
