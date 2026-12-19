"""SYS-321 (#681, ADR-041): targeted Batch 2 high-impact hub canonicalisation manifest & planner.

Pure, deterministic matcher over the 4 verified split hubs:
  1. Danantara (ORGANIZATION)
  2. Andi Syamsuddin Arsyad / Haji Isam (PERSON)
  3. Kementerian ATR/BPN (ORGANIZATION)
  4. TRIM / PT Trimegah Sekuritas Indonesia Tbk (ORGANIZATION, ticker TRIM)

Safety invariants (ADR-034 / ADR-041):
  - Never merge LOCATION entities.
  - Never emit global single-word PERSON merges (e.g. Prabowo, Budi, Isam).
  - Never emit Prabowo / Listyo Sigit Prabowo / Budi cross-merges.
  - Exclude distinct entities: watchdogs, subsidiaries/operating PTs, relatives,
    business groups, regional offices/Kanwil/Kantor, directorates, and role titles.
"""
import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from newscrawler.core.entity_merge_rules import Entity

BATCH2_MANIFEST_NAME = "batch2_hubs"
TARGET_HUB_KEYS: Tuple[str, ...] = (
    "danantara",
    "haji_isam",
    "kementerian_atr_bpn",
    "trim",
)
CROSS_MERGE_PAIR = frozenset({"prabowo subianto", "listyo sigit prabowo"})


@dataclass(frozen=True)
class HubSpec:
    key: str
    label: str
    entity_type: str
    canonical_ticker: Optional[str] = None


HUB_SPECS: Dict[str, HubSpec] = {
    "danantara": HubSpec("danantara", "Danantara", "ORGANIZATION"),
    "haji_isam": HubSpec("haji_isam", "Andi Syamsuddin Arsyad / Haji Isam", "PERSON"),
    "kementerian_atr_bpn": HubSpec("kementerian_atr_bpn", "Kementerian ATR/BPN", "ORGANIZATION"),
    "trim": HubSpec("trim", "PT Trimegah Sekuritas Indonesia Tbk (TRIM)", "ORGANIZATION", "TRIM"),
}


class HubMergeGroup(NamedTuple):
    hub_key: str
    survivor: Entity
    merged: List[Entity]
    canonical_ticker: Optional[str] = None


_DANANTARA_EXCLUDE = re.compile(
    r"\b("
    r"monitor|koalisi|asset|aset|investment|investasi manajemen|sumberdaya|sumber daya|"
    r"development|fund|ddmf|dam|dim|dsi|trust|university|forum|expo|syariah|"
    r"wisma|gedung|auditorium|pt|persero|tbk|holding|bank|garuda|pln|pertamina|"
    r"telkom|mind id|bri|bni|mandiri|btn|semen|pupuk|krakatau|pelindo|angkasapura|"
    r"injourney|bio farma|len|pal|pindad|bulog|kai|damri|jasamarga|wika|waskita|"
    r"adhikarya|pp|hutamakarya|timah|antam|bukit asam|vale|freeport|citilink|"
    r"pelita|merpati|jiwasraya|asabri|taspen|pegadaian|pnm|bahana|ifg|kimia farma|"
    r"indofarma|peruri|pos|rni|id food|ptpn|perhutani|barata|boma|dok|iki|"
    r"komite|dewan|badan pengawas|badan pelaksana|direktorat|divisi|tim|satgas|task force|"
    r"kementerian|dpr|kpk|bpk|ojk|bi|komisi|fraksi|partai"
    r")\b"
)
_DANANTARA_ALLOW = re.compile(
    r"^(?:"
    r"danantara(?: indonesia)?|"
    r"bpi danantara(?: indonesia)?|"
    r"bp danantara(?: indonesia)?|"
    r"(?:bpi )?(?:daya|dana|data) anagat[ah]? nusan[at]?tara(?: (?:bpi )?danantara(?: indonesia)?)?|"
    r"danantara(?: indonesia)? (?:bpi )?(?:daya|dana|data) anagat[ah]? nusan[at]?tara|"
    r"danantara bpi danantara|"
    r"bpi danantara (?:danantara indonesia|badan pengelola investasi (?:daya|dana|data) anagat[ah]? nusan[at]?tara)|"
    r"badan pengelol(?:a|aan) investasi (?:bpi )?danantara(?: indonesia)?|"
    r"badan pengatur investasi (?:bpi )?danantara(?: indonesia)?|"
    r"badan (?:pengelol(?:a|aan)|investasi) (?:investasi )?(?:bpi )?(?:daya|dana|data|anagat[ah]?) ?(?:anagat[ah]? )?nusan[at]?tara(?: (?:bpi |bp )?(?:danantara|indonesia)(?: indonesia)?)?|"
    r"badan pengelola investasi daya anagata"
    r")$"
)

_HAJI_ISAM_EXCLUDE = re.compile(r"\b(putri|anak|istri|suami|keluarga|grup|group|pt|tbk|jhonlin)\b")
_HAJI_ISAM_EXACT = frozenset({
    "haji isam",
    "h isam",
    "andi syamsuddin arsyad",
    "haji andi syamsuddin arsyad",
    "h andi syamsuddin arsyad",
})
_HAJI_ISAM_GIVEN = re.compile(r"\b(syamsuddin|syamsudin|samsudin)\b")
_HAJI_ISAM_FAMILY = re.compile(r"\b(arsyad|arysad)\b")
_HAJI_ISAM_ALIAS = re.compile(r"\b(haji isam|h isam)\b")

_ATR_BPN_EXCLUDE = re.compile(
    r"\b("
    r"kantor|kanwil|wilayah|kabupaten|kota|provinsi|daerah|cabang|unit|"
    r"direktorat|dirjen|inspektorat|itjen|biro|pusat|pusdatin|bpsdm|pengembangan|"
    r"sekretariat|sekjen|balai|sekolah|stpn|satgas|tim|panitia|"
    r"menteri|wakil|kepala|pejabat|pegawai|staf|humas|aula|gedung|"
    r"jakarta|jawa|jatim|jabar|jateng|sumatera|kalimantan|sulawesi|papua|bali|ntb|ntt|"
    r"banten|aceh|riau|lampung|bengkulu|jambi|maluku|gorontalo|"
    r"solo|surakarta|palembang|karawang|magelang|menggala|makassar|tuban|serang|"
    r"nias|ketapang|gunungkidul|kubu raya|mojokerto|bandung|surabaya|semarang|medan|"
    r"bekasi|tangerang|bogor|depok|malang|denpasar|padang|pekanbaru|banjarmasin|pontianak"
    r")\b"
)
_ATR_BPN_ALLOW = re.compile(
    r"^(?:"
    r"kementerian agraria dan tata ruang(?:"
    r" ?(?:atr|atrbpn|atr-bpn|atr bpn)|"
    r" ?(?:badan perta(?:nahan|hanan)(?: nasional)?|bpn)(?: (?:kementerian |kemen )?(?:atrbpn|atr-bpn|atr bpn|bpn))?|"
    r" ?atrbadan perta(?:nahan|hanan) nasional bpn|"
    r"badan perta(?:nahan|hanan)(?: nasional)?(?: (?:kementerian |kemen )?(?:atrbpn|atr-bpn|atr bpn))?|"
    r"bpn"
    r")?|"
    r"kementerian atr(?:bpn| bpn|-bpn)?|"
    r"kemen atr(?:bpn| bpn|-bpn)|"
    r"atr-bpn|atr bpn|atrbpn|"
    r"ministry of agrarian affairs and spatial planning ?national land agency atrbpn"
    r")$"
)

_TRIM_EXCLUDE = re.compile(
    r"\b(bangun persada|karya pratama|asset management|aset manajemen|sumber mas|"
    r"reksa dana|chery|lepas|solusi|harita)\b"
)
_TRIM_EXACT = frozenset({
    "trimegah sekuritas indonesia",
    "pt trimegah sekuritas indonesia tbk",
    "trimegah sekuritas indonesia t",
    "pt trimegah sekuritas indonesia",
    "trimegah sekuritas",
    "pt trimegah securities indonesia tbk",
    "pt trimegah securities indonesia",
    "pt trimegah securities",
    "trimegah securities indonesia",
    "trimegah securities",
})


def _clean_norm(normalized_name: str) -> str:
    return " ".join((normalized_name or "").strip().lower().split())


def match_batch2_hub(entity: Entity) -> Optional[str]:
    if entity.entity_type == "LOCATION":
        return None
    norm = _clean_norm(entity.normalized_name)
    if not norm:
        return None
    if entity.entity_type == "PERSON":
        if len(norm.split()) < 2:
            return None
        if _HAJI_ISAM_EXCLUDE.search(norm):
            return None
        if norm in _HAJI_ISAM_EXACT:
            return "haji_isam"
        if _HAJI_ISAM_GIVEN.search(norm) and _HAJI_ISAM_FAMILY.search(norm):
            return "haji_isam"
        if _HAJI_ISAM_ALIAS.search(norm) and (
            "andi" in norm.split() or _HAJI_ISAM_GIVEN.search(norm) or _HAJI_ISAM_FAMILY.search(norm)
        ):
            return "haji_isam"
        return None

    if entity.entity_type != "ORGANIZATION":
        return None

    if "danantara" in norm or "anagata" in norm or "anagatha" in norm:
        if not _DANANTARA_EXCLUDE.search(norm) and _DANANTARA_ALLOW.match(norm):
            return "danantara"

    if "agraria" in norm or "atrbpn" in norm or "atr-bpn" in norm or "atr bpn" in norm or "kementerian atr" in norm or "kemen atr" in norm:
        if not _ATR_BPN_EXCLUDE.search(norm) and _ATR_BPN_ALLOW.match(norm):
            return "kementerian_atr_bpn"

    if "trimegah" in norm:
        if entity.ticker and entity.ticker.upper() != "TRIM":
            return None
        if _TRIM_EXCLUDE.search(norm):
            return None
        if norm in _TRIM_EXACT:
            return "trim"
        if (entity.ticker or "").upper() == "TRIM" and ("sekuritas" in norm or "securities" in norm):
            return "trim"

    return None


def _survivor_key(hub_key: str, entity: Entity) -> tuple:
    norm = _clean_norm(entity.normalized_name)
    is_truncated = hub_key == "trim" and norm.endswith(" t")
    return (1 if is_truncated else 0, -entity.mentions, entity.entity_id)


def _assert_plan_invariants(groups: List[HubMergeGroup]) -> None:
    for g in groups:
        members = [g.survivor] + list(g.merged)
        names = {_clean_norm(e.normalized_name) for e in members}
        if CROSS_MERGE_PAIR <= names:
            raise ValueError(f"Batch 2 invariant violation: Prabowo/Listyo cross-merge in {g.hub_key}")
        for e in members:
            if e.entity_type == "LOCATION":
                raise ValueError(f"Batch 2 invariant violation: LOCATION entity {e.entity_id} in {g.hub_key}")
            if e.entity_type == "PERSON" and len(_clean_norm(e.normalized_name).split()) < 2:
                raise ValueError(f"Batch 2 invariant violation: single-word PERSON {e.entity_id} in {g.hub_key}")


def build_batch2_hub_plan(entities: Iterable[Entity]) -> List[HubMergeGroup]:
    buckets: Dict[str, List[Entity]] = {k: [] for k in TARGET_HUB_KEYS}
    for entity in entities:
        hub_key = match_batch2_hub(entity)
        if hub_key is not None:
            buckets[hub_key].append(entity)

    groups: List[HubMergeGroup] = []
    for hub_key in TARGET_HUB_KEYS:
        members = buckets[hub_key]
        if len(members) < 2:
            continue
        spec = HUB_SPECS[hub_key]
        ranked = sorted(members, key=lambda e: _survivor_key(hub_key, e))
        survivor = ranked[0]
        merged = sorted(ranked[1:], key=lambda e: (-e.mentions, e.entity_id))
        groups.append(HubMergeGroup(hub_key, survivor, merged, spec.canonical_ticker))

    _assert_plan_invariants(groups)
    return groups
