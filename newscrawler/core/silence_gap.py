"""SYS-336 (#700, ADR-049): Event voice-balance tracker & SILENCE_GAP corporate crisis detector.

Pure deterministic domain logic ($0/day LLM cost):
- Enforces ADR-035 / SYS-322 alert_eligible event_type gating or verified [SUSPENSI/UMA] tag.
- Deduplicates portals to independent media conglomerates via ADR-043 `media_groups.json`.
- Suppresses SILENCE_GAP on any valid non-former self/Corsec quote or official issuer written statement.
- Never suppresses on former officers (`is_former = True` / `mantan`/`eks`/`bekas`) or non-response mentions.
- Fails closed on replay pre-flight when < `min_role_days` (default 14) of post-SYS-319 `role_text` exist.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
from typing import AbstractSet, FrozenSet, List, Mapping, Optional, Sequence, Tuple

from newscrawler.core.badge_anchors import BADGE_PATTERNS
from newscrawler.core.media_reach import load_media_groups, media_group_of
from newscrawler.core.person_affiliations import CORSEC_SPOKESPERSON_RE, is_former_role

EVENT_TYPE_ELIGIBILITY_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "intel_eval" / "event_type_eligibility.json"
)

MIN_EXTERNAL_QUOTES = 3
MIN_INDEPENDENT_PORTALS = 3
MIN_SILENCE_GAP_HOURS = 4.0
DEFAULT_MIN_ROLE_DAYS = 14

_REGULATOR_RE = re.compile(
    r"\b(?:"
    r"ojk|otoritas\s+jasa\s+keuangan|"
    r"bei|idx|bursa\s+efek\s+indonesia|"
    r"kpk|komisi\s+pemberantasan\s+korupsi|"
    r"kppu|komisi\s+pengawas\s+persaingan\s+usaha|"
    r"bank\s+indonesia|"
    r"kejagung|kejaksaan\s+agung|kejaksaan\s+tinggi|"
    r"bareskrim|polri|kepolisian|polda|"
    r"bappebti|ppatk|bpk|lps|lembaga\s+penjamin\s+simpanan|"
    r"kominfo|komdigi|bpom|skk\s+migas|bph\s+migas|klhk|ombudsman|"
    r"kementerian\s+(?:keuangan|esdm|bumn|perdagangan|perindustrian|hukum|perhubungan|lingkungan)|"
    r"kemenkeu|kemendag|kemenperin|kemenkumham|"
    r"mahkamah\s+agung|pengadilan\s+(?:negeri|niaga|tipikor)|dpr\s+ri"
    r")\b",
    re.IGNORECASE,
)

_OFFICIAL_STATEMENT_VERB_RE = re.compile(
    r"\b(?:"
    r"menyatakan|menegaskan|menjelaskan|membantah|menyampaikan|mengatakan|"
    r"mengungkapkan|mengklarifikasi|klarifikasi|memastikan|menyebut(?:kan)?|"
    r"menuturkan|menerangkan|mengumumkan|merilis\s+(?:pernyataan|keterangan)|"
    r"dalam\s+(?:keterangan\s+(?:tertulis|resmi)|keterbukaan\s+informasi|siaran\s+pers|pernyataan\s+resmi)|"
    r"melalui\s+(?:keterangan\s+(?:tertulis|resmi)|keterbukaan\s+informasi|siaran\s+pers|surat\s+resmi)"
    r")\b",
    re.IGNORECASE,
)

_ISSUER_INSTITUTIONAL_ACTOR_RE = re.compile(
    r"\b(?:"
    r"corporate\s+secretary|corsec|sekretaris\s+perusahaan|"
    r"investor\s+relations?|hubungan\s+investor|"
    r"humas|juru\s+bicara|jubir|manajemen|perseroan|direksi|pihak\s+perusahaan"
    r")\b",
    re.IGNORECASE,
)

_NO_RESPONSE_RE = re.compile(
    r"\b(?:"
    r"belum\s+(?:memberikan\s+)?(?:tanggapan|respons|komentar|jawaban|keterangan|pernyataan|klarifikasi)|"
    r"belum\s+(?:merespons|menjawab|bersedia|mengeluarkan\s+pernyataan|mengomentari)|"
    r"tidak\s+(?:memberikan\s+)?(?:tanggapan|respons|komentar|jawaban)|"
    r"tidak\s+(?:merespons|menjawab|dapat\s+dihubungi|bisa\s+dihubungi)|"
    r"enggan\s+(?:berkomentar|menanggapi|memberikan\s+tanggapan)|"
    r"memilih\s+bungkam|bungkam|tak\s+kunjung\s+merespons|belum\s+ada\s+(?:tanggapan|keterangan|respons)"
    r")\b",
    re.IGNORECASE,
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass(frozen=True)
class QuoteVoiceInput:
    sitemap_id: int
    source: str
    speaker_entity_id: Optional[int]
    speaker_org_id: Optional[int]
    speaker_org_name: str = ""
    speaker_role: str = ""
    is_former_speaker: bool = False
    is_corsec_or_spokesperson: bool = False
    is_canonical_quote: bool = True
    quote_text: str = ""
    published_at: Optional[datetime] = None


@dataclass(frozen=True)
class ArticleStatementInput:
    sitemap_id: int
    source: str
    text: str
    published_at: Optional[datetime] = None


@dataclass(frozen=True)
class EventVoiceInput:
    event_id: int
    target_entity_id: int
    target_entity_name: str = ""
    target_ticker: Optional[str] = None
    is_watched: bool = True
    event_types: Sequence[str] = ()
    headline: str = ""
    event_label: str = ""
    tags: Sequence[str] = ()
    quotes: Sequence[QuoteVoiceInput] = ()
    articles: Sequence[ArticleStatementInput] = ()
    as_of: Optional[datetime] = None


@dataclass(frozen=True)
class EventVoiceBalanceRecord:
    event_id: int
    target_entity_id: int
    self_quote_count: int
    regulator_quote_count: int
    external_quote_count: int
    independent_portal_count: int
    first_external_at: Optional[datetime]
    first_self_at: Optional[datetime]
    silence_gap_hours: Optional[float]
    silence_gap_triggered: bool


@dataclass(frozen=True)
class RoleTextPreflightResult:
    ready: bool
    status: str
    has_role_text: bool
    distinct_role_days: int
    non_null_rows: int
    min_role_days: int
    reason: str
    earliest_eligible_date: Optional[date] = None


def load_alert_eligible_event_types(manifest_path: Optional[Path] = None) -> FrozenSet[str]:
    """Load SYS-322 alert-eligible event_types; fails closed to empty set when missing or invalid."""
    path = manifest_path or EVENT_TYPE_ELIGIBILITY_PATH
    if not path.exists():
        return frozenset()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return frozenset()
    classes = data.get("classes") or {}
    eligible = set()
    for et, meta in classes.items():
        if isinstance(meta, dict) and meta.get("status") == "alert_eligible" and bool(meta.get("alert_eligible")):
            eligible.add(str(et))
    return frozenset(eligible)


def has_suspensi_uma_tag(
    *,
    headline: str = "",
    event_label: str = "",
    tags: Sequence[str] = (),
) -> bool:
    """Return True if the event carries a verified [SUSPENSI/UMA] tag or matches BADGE_PATTERNS['SUSPENSI/UMA']."""
    for raw_tag in tags:
        norm = (raw_tag or "").strip().strip("[]").upper()
        if norm == "SUSPENSI/UMA":
            return True
    pat = BADGE_PATTERNS["SUSPENSI/UMA"]
    return bool(pat.search(headline or "") or pat.search(event_label or ""))


def is_event_silence_gap_eligible(
    event_types: Sequence[str],
    *,
    headline: str = "",
    event_label: str = "",
    tags: Sequence[str] = (),
    alert_eligible_types: Optional[AbstractSet[str]] = None,
) -> bool:
    """Return True iff the event is [SUSPENSI/UMA] or has a SYS-322 alert_eligible event_type (rejects browse_only)."""
    if has_suspensi_uma_tag(headline=headline, event_label=event_label, tags=tags):
        return True
    eligible = (
        alert_eligible_types
        if alert_eligible_types is not None
        else load_alert_eligible_event_types()
    )
    if not eligible:
        return False
    return any((et or "").strip() in eligible for et in event_types)


def is_regulator_voice(speaker_org_name: str = "", speaker_role: str = "") -> bool:
    """Return True when the speaker's organization or role identifies a regulator or enforcement authority."""
    combined = f"{speaker_org_name or ''} {speaker_role or ''}".strip()
    if not combined:
        return False
    return bool(_REGULATOR_RE.search(combined))


def _target_name_matches_sentence(sentence_low: str, target_entity_name: str, target_ticker: Optional[str]) -> bool:
    if target_ticker and re.search(rf"\b{re.escape(target_ticker.strip().lower())}\b", sentence_low):
        return True
    if "perseroan" in sentence_low:
        return True
    if not target_entity_name:
        return True
    cleaned = re.sub(r"\b(?:pt|tbk|persero|perum)\b", " ", target_entity_name.lower())
    cleaned = " ".join(cleaned.split())
    if cleaned and cleaned in sentence_low:
        return True
    tokens = [t for t in cleaned.split() if len(t) >= 4]
    return bool(tokens and sum(1 for t in tokens if t in sentence_low) >= min(2, len(tokens)))


def has_official_issuer_statement(
    text: str,
    *,
    target_entity_name: str = "",
    target_ticker: Optional[str] = None,
) -> bool:
    """Detect an explicit non-former Corsec/management/perseroan official statement, excluding non-response mentions."""
    if not text or not text.strip():
        return False
    for sent in _SENTENCE_SPLIT_RE.split(text):
        s = sent.strip()
        if not s:
            continue
        if is_former_role(s):
            continue
        if _NO_RESPONSE_RE.search(s):
            continue
        if not (_ISSUER_INSTITUTIONAL_ACTOR_RE.search(s) or CORSEC_SPOKESPERSON_RE.search(s)):
            continue
        if not _OFFICIAL_STATEMENT_VERB_RE.search(s):
            continue
        if _target_name_matches_sentence(s.lower(), target_entity_name, target_ticker):
            return True
    return False


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_event_voice_balance(
    ev: EventVoiceInput,
    *,
    media_groups: Optional[Mapping[str, str]] = None,
    alert_eligible_types: Optional[AbstractSet[str]] = None,
) -> EventVoiceBalanceRecord:
    """Compute voice balance and deterministic SILENCE_GAP trigger for one (event_id, target_entity_id)."""
    group_map = media_groups if media_groups is not None else load_media_groups()

    self_count = 0
    regulator_count = 0
    external_count = 0
    external_media_groups = set()
    self_times: List[datetime] = []
    external_times: List[datetime] = []

    for q in ev.quotes:
        if not q.is_canonical_quote:
            continue

        former = bool(q.is_former_speaker or is_former_role(q.speaker_role))
        pub_at = _ensure_utc(q.published_at)

        # Active non-former self / Corsec quote suppresses SILENCE_GAP
        is_self = (
            not former
            and q.speaker_org_id is not None
            and int(q.speaker_org_id) == int(ev.target_entity_id)
        )
        if is_self:
            self_count += 1
            if pub_at is not None:
                self_times.append(pub_at)
            continue

        # Skip unresolved pronoun abstentions (neither speaker nor org attributed)
        if q.speaker_entity_id is None and q.speaker_org_id is None:
            continue

        if is_regulator_voice(q.speaker_org_name, q.speaker_role) and not former:
            regulator_count += 1
        else:
            external_count += 1

        grp = media_group_of(q.source, group_map)
        if grp:
            external_media_groups.add(grp)
        if pub_at is not None:
            external_times.append(pub_at)

    # Check articles for explicit official issuer / Corsec written statements (ADR-049 suppression rule)
    for art in ev.articles:
        if has_official_issuer_statement(
            art.text,
            target_entity_name=ev.target_entity_name,
            target_ticker=ev.target_ticker,
        ):
            self_count += 1
            pub_at = _ensure_utc(art.published_at)
            if pub_at is not None:
                self_times.append(pub_at)

    first_external_at = min(external_times) if external_times else None
    first_self_at = min(self_times) if self_times else None

    silence_gap_hours: Optional[float] = None
    if first_external_at is not None:
        if first_self_at is not None:
            silence_gap_hours = round(
                max(0.0, (first_self_at - first_external_at).total_seconds() / 3600.0),
                4,
            )
        else:
            ref_time = _ensure_utc(ev.as_of) or max(external_times)
            silence_gap_hours = round(
                max(0.0, (ref_time - first_external_at).total_seconds() / 3600.0),
                4,
            )

    eligible = is_event_silence_gap_eligible(
        ev.event_types,
        headline=ev.headline,
        event_label=ev.event_label,
        tags=ev.tags,
        alert_eligible_types=alert_eligible_types,
    )
    total_external = regulator_count + external_count
    independent_portals = len(external_media_groups)

    triggered = bool(
        ev.is_watched
        and eligible
        and self_count == 0
        and total_external >= MIN_EXTERNAL_QUOTES
        and independent_portals >= MIN_INDEPENDENT_PORTALS
        and silence_gap_hours is not None
        and silence_gap_hours >= MIN_SILENCE_GAP_HOURS
    )

    return EventVoiceBalanceRecord(
        event_id=int(ev.event_id),
        target_entity_id=int(ev.target_entity_id),
        self_quote_count=self_count,
        regulator_quote_count=regulator_count,
        external_quote_count=external_count,
        independent_portal_count=independent_portals,
        first_external_at=first_external_at,
        first_self_at=first_self_at,
        silence_gap_hours=silence_gap_hours,
        silence_gap_triggered=triggered,
    )


def evaluate_role_text_preflight(
    *,
    has_role_text: bool,
    distinct_role_days: int,
    non_null_rows: int,
    min_role_days: int = DEFAULT_MIN_ROLE_DAYS,
    today: Optional[date] = None,
) -> RoleTextPreflightResult:
    """Fail-closed pre-flight gate for AC3 live shadow replay: requires >= min_role_days of post-SYS-319 role_text."""
    req = max(1, int(min_role_days))
    days = max(0, int(distinct_role_days))
    rows = max(0, int(non_null_rows))
    ref_day = today or date.today()

    if not has_role_text:
        return RoleTextPreflightResult(
            ready=False,
            status="HELD",
            has_role_text=False,
            distinct_role_days=0,
            non_null_rows=0,
            min_role_days=req,
            reason="entity_mentions.role_text column absent (SYS-319 not yet migrated to prod); failing closed without pre-SYS-319 historical replay.",
            earliest_eligible_date=ref_day + timedelta(days=req),
        )

    if days < req:
        remaining = req - days
        return RoleTextPreflightResult(
            ready=False,
            status="HELD",
            has_role_text=True,
            distinct_role_days=days,
            non_null_rows=rows,
            min_role_days=req,
            reason=f"only {days}/{req} distinct days of non-null entity_mentions.role_text accumulated post-SYS-319 ({rows} rows); failing closed without pre-SYS-319 replay.",
            earliest_eligible_date=ref_day + timedelta(days=remaining),
        )

    return RoleTextPreflightResult(
        ready=True,
        status="READY",
        has_role_text=True,
        distinct_role_days=days,
        non_null_rows=rows,
        min_role_days=req,
        reason=f"{days} distinct days of non-null entity_mentions.role_text available (>= {req}d threshold; {rows} rows).",
        earliest_eligible_date=ref_day,
    )
