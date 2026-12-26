"""Multi-profile autonomous briefing compiler (SYS-337 #701, ADR-050).

Compiles per-profile daily EditionDoc briefings (HTML, ReportLab PDF, Telegram)
and zero-LLM flash crisis cards under strict ADR-037 commercial copyright and
Pasal 93 UU Pasar Modal guardrails.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Protocol, Sequence, Tuple

from newscrawler.core import newsletter_copy as copy
from newscrawler.core import source_check
from newscrawler.core.newsletter_html import render_email_html
from newscrawler.core.newsletter_pdf import render_edition_doc_pdf
from newscrawler.core.newsletter_schema import EditionDoc, LeadStory, SourceRef
from newscrawler.core.peak_hours import cost_usd as calc_cost_usd
from newscrawler.core.peak_hours import is_peak

PROMPT_VERSION: str = "briefing_v1"
MAX_TELEGRAM_CHARS: int = 4096
WIB = timezone(timedelta(hours=7))

VALID_PERSONAS: Tuple[str, ...] = (
    "corpsec_ir",
    "equity_fund",
    "ministry_reg",
    "investigative",
)
VALID_DELIVERY_MODES: Tuple[str, ...] = (
    "headline_link_only",
    "private_internal_summary",
)
VALID_DELIVERY_KINDS: Tuple[str, ...] = (
    "daily_pdf",
    "daily_html",
    "telegram_digest",
    "flash_card",
)

_PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

PASAL93_ACTIONABLE_RE = re.compile(
    r"\b(?:"
    r"rekomendasi\s+beli|"
    r"rekomendasi\s+jual|"
    r"target\s+harga|"
    r"buy\s+rating|"
    r"strong\s+buy|"
    r"disarankan\s+beli|"
    r"disarankan\s+jual|"
    r"rekomendasi\s+saham|"
    r"akumulasi\s+saham"
    r")\b",
    re.IGNORECASE,
)


def has_actionable_pasal93(text: str) -> bool:
    """Return True if text contains actionable investment-advice phrasing under Pasal 93."""
    if not text:
        return False
    return bool(PASAL93_ACTIONABLE_RE.search(text))


def find_actionable_pasal93(text: str) -> List[str]:
    """Return all matched actionable Pasal 93 phrases in text."""
    if not text:
        return []
    return [m.group(0) for m in PASAL93_ACTIONABLE_RE.finditer(text)]


def verify_summary_numbers(
    summary_text: str,
    source_texts: Sequence[str],
    known_dates: Iterable[Tuple[int, int]] = (),
) -> Tuple[bool, Optional[str]]:
    """Verify every number/date in summary_text against canonical source texts."""
    combined = "\n".join(t for t in source_texts if t)
    bad = source_check.unsupported_number(summary_text, combined, dates=known_dates)
    return (bad is None, bad)


def format_wib_timestamp(dt_val: Optional[datetime]) -> str:
    """Format a datetime as 'YYYY-MM-DD HH:MM WIB' (or empty string if None)."""
    if dt_val is None:
        return ""
    if dt_val.tzinfo is None:
        dt_val = dt_val.replace(tzinfo=timezone.utc)
    return dt_val.astimezone(WIB).strftime("%Y-%m-%d %H:%M WIB")


def validate_profile_id(profile_id: str) -> str:
    if not isinstance(profile_id, str) or not _PROFILE_ID_RE.match(profile_id):
        raise ValueError(
            f"Invalid profile_id {profile_id!r}; must match {_PROFILE_ID_RE.pattern}"
        )
    return profile_id


def resolve_profile_output_dir(
    base_dir: Path,
    profile_id: str,
    digest_date: date,
) -> Path:
    """Resolve and validate strict tenant-isolated output path <base_dir>/<profile_id>/<YYYY-MM-DD>."""
    pid = validate_profile_id(profile_id)
    base_resolved = Path(base_dir).resolve()
    target = (base_resolved / pid / digest_date.isoformat()).resolve()
    common = Path(os.path.commonpath([str(base_resolved), str(target)]))
    if common != base_resolved or target == base_resolved:
        raise ValueError(f"Output path escapes base directory: {target}")
    return target


@dataclass(frozen=True)
class BriefingProfile:
    profile_id: str
    name: str
    watch_id: int
    persona: str
    delivery_mode: str = "headline_link_only"
    is_owner_internal: bool = False
    legal_clearance_ref: Optional[str] = None
    schedule_cron: str = "30 6 * * *"
    channels: Tuple[str, ...] = ("daily_html", "daily_pdf", "telegram_digest")
    output_dir: str = ""
    enabled: bool = True

    def __post_init__(self) -> None:
        validate_profile_id(self.profile_id)
        if self.persona not in VALID_PERSONAS:
            raise ValueError(
                f"Unsupported persona {self.persona!r}; expected one of {VALID_PERSONAS}"
            )
        if self.delivery_mode not in VALID_DELIVERY_MODES:
            raise ValueError(
                f"Unsupported delivery_mode {self.delivery_mode!r}; expected one of {VALID_DELIVERY_MODES}"
            )
        if self.delivery_mode == "private_internal_summary" and not self.is_owner_internal:
            if not (self.legal_clearance_ref and self.legal_clearance_ref.strip()):
                raise ValueError(
                    "AC4 governance gate: non-owner private_internal_summary requires "
                    "explicit owner approval and non-empty legal_clearance_ref"
                )


@dataclass(frozen=True)
class SourceArticle:
    sitemap_id: int
    headline: str
    outlet: str
    url: str
    published_at: Optional[datetime] = None
    extracted_text: str = ""
    paywalled: bool = False


@dataclass(frozen=True)
class BriefingEvent:
    event_id: int
    event_date: date
    label: str
    topic: str = "news"
    entity_ids: Tuple[int, ...] = ()
    entity_names: Tuple[str, ...] = ()
    media_group_count: int = 1
    ews_tier: Optional[str] = None
    w_eff_note: str = ""
    articles: Tuple[SourceArticle, ...] = ()


@dataclass(frozen=True)
class FlashAlert:
    kind: str
    entity_name: str
    headline: str
    outlet: str
    url: str
    detected_at: datetime
    tier: str = "WATCH"
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DisclosureCard:
    ticker: str
    title: str
    filed_at: Optional[datetime] = None
    url: str = ""


@dataclass(frozen=True)
class CachedSummary:
    event_id: int
    prompt_version: str
    summary_text: str
    numbers_verified: bool
    pasal93_clean: bool
    llm_cost_usd: float


@dataclass(frozen=True)
class CompiledFlashCard:
    profile_id: str
    kind: str
    text: str
    llm_calls: int = 0
    llm_cost_usd: float = 0.0


@dataclass(frozen=True)
class CompiledBriefing:
    profile: BriefingProfile
    digest_date: date
    edition_doc: EditionDoc
    html: str
    telegram_text: str
    disclosure_cards: Tuple[DisclosureCard, ...]
    llm_calls: int
    llm_cost_usd: float
    cache_hits: int
    vetoed_summaries: int
    unsupported_numbers_emitted: int
    actionable_pasal93_emitted: int


class SummaryCache(Protocol):
    def get(self, event_id: int, prompt_version: str) -> Optional[CachedSummary]:
        ...

    def put(self, entry: CachedSummary) -> None:
        ...


class EventSummarizer(Protocol):
    def summarize_event(self, event: BriefingEvent, prompt_version: str) -> Tuple[str, float]:
        ...


class InMemorySummaryCache:
    """In-memory shared cache for unit tests and read-only prod replays."""

    def __init__(self) -> None:
        self._store: Dict[Tuple[int, str], CachedSummary] = {}

    def get(self, event_id: int, prompt_version: str) -> Optional[CachedSummary]:
        return self._store.get((event_id, prompt_version))

    def put(self, entry: CachedSummary) -> None:
        self._store[(entry.event_id, entry.prompt_version)] = entry

    def __len__(self) -> int:
        return len(self._store)


class PostgresSummaryCache:
    """PostgreSQL-backed shared event_summaries_cache (PG 12.2 idempotent)."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def get(self, event_id: int, prompt_version: str) -> Optional[CachedSummary]:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT event_id, prompt_version, summary_text, numbers_verified, pasal93_clean, llm_cost_usd
                FROM event_summaries_cache
                WHERE event_id = %s AND prompt_version = %s
                """,
                (event_id, prompt_version),
            )
            row = cur.fetchone()
        if not row:
            return None
        return CachedSummary(
            event_id=int(row[0]),
            prompt_version=str(row[1]),
            summary_text=str(row[2]),
            numbers_verified=bool(row[3]),
            pasal93_clean=bool(row[4]),
            llm_cost_usd=float(row[5]),
        )

    def put(self, entry: CachedSummary) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO event_summaries_cache
                    (event_id, prompt_version, summary_text, numbers_verified, pasal93_clean, llm_cost_usd)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (event_id, prompt_version) DO NOTHING
                """,
                (
                    entry.event_id,
                    entry.prompt_version,
                    entry.summary_text,
                    entry.numbers_verified,
                    entry.pasal93_clean,
                    entry.llm_cost_usd,
                ),
            )
        self._conn.commit()


def build_event_summary_prompt(event: BriefingEvent, max_source_chars: int = 1200) -> str:
    """Build a compact grounded Indonesian summary prompt for owner-internal cache."""
    parts: List[str] = [f"Judul peristiwa: {event.label}"]
    budget = max_source_chars
    for idx, art in enumerate(event.articles[:2], start=1):
        snippet = " ".join((art.extracted_text or "").split())[: max(200, budget // 2)]
        line = f"[{idx}] ({art.outlet}) {art.headline}: {snippet}"
        parts.append(line)
        budget -= len(snippet)
        if budget <= 0:
            break
    source_block = "\n".join(parts)
    return (
        "Ringkas peristiwa berita Indonesia berikut dalam 1-2 kalimat bahasa Indonesia yang faktual, "
        "netral, dan padat untuk briefing internal eksekutif.\n"
        "ATURAN WAJIB:\n"
        "1. Hanya gunakan fakta dan angka yang tertulis eksplisit di sumber; JANGAN mengarang angka, "
        "persentase, tanggal, atau harga saham baru.\n"
        "2. DILARANG keras memberikan rekomendasi investasi (jangan pernah menulis rekomendasi beli/jual, "
        "target harga, buy rating, strong buy, disarankan beli/jual, rekomendasi saham, akumulasi saham).\n"
        "3. Balas HANYA JSON valid berbentuk {\"summary\": \"...\"}.\n\n"
        f"SUMBER:\n{source_block}"
    )


class SumoPodEventSummarizer:
    """OpenAI-compatible SumoPod summarizer with thinking disabled and exact token costing."""

    def __init__(
        self,
        model_name: str,
        api_key: str,
        base_url: Optional[str] = None,
        timeout_s: float = 30.0,
        max_tokens: int = 160,
        client: Any = None,
    ) -> None:
        self.model_name = model_name
        self._max_tokens = max_tokens
        if client is None:
            from openai import OpenAI
            client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_s)
        self._client = client

    def summarize_event(self, event: BriefingEvent, prompt_version: str) -> Tuple[str, float]:
        prompt = build_event_summary_prompt(event)
        response = self._client.chat.completions.create(
            model=self.model_name,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
            max_tokens=self._max_tokens,
            response_format={"type": "json_object"},
            reasoning_effort="none",
            extra_body={"thinking": {"type": "disabled"}},
        )
        usage = getattr(response, "usage", None)
        in_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
        out_tok = int(getattr(usage, "completion_tokens", 0) or 0)
        cost = calc_cost_usd(in_tok, out_tok, peak=is_peak(), model=self.model_name)

        choices = getattr(response, "choices", None) or []
        raw = (choices[0].message.content if choices else "") or ""
        summary = ""
        try:
            parsed = json.loads(raw)
            summary = str(parsed.get("summary") or "").strip()
        except Exception:
            summary = raw.strip()
        return summary, cost


def _headline_link_line(event: BriefingEvent) -> str:
    """Format strictly ADR-037 compliant metadata line (headline + outlet + WIB + derived tags)."""
    lead = event.articles[0] if event.articles else None
    pieces: List[str] = []
    if lead:
        outlet_tag = f"{lead.outlet} [Paywall]" if lead.paywalled else lead.outlet
        pieces.append(outlet_tag)
        ts = format_wib_timestamp(lead.published_at)
        if ts:
            pieces.append(ts)
    if event.media_group_count > 1:
        pieces.append(f"{event.media_group_count} grup media")
    if event.w_eff_note:
        pieces.append(event.w_eff_note)
    if event.ews_tier:
        pieces.append(f"EWS:{event.ews_tier}")
    return " · ".join(pieces)


def _format_telegram_digest(
    profile: BriefingProfile,
    digest_date: date,
    stories: Sequence[LeadStory],
    disclosure_cards: Sequence[DisclosureCard],
) -> str:
    lines: List[str] = [
        f"*{profile.name}* ({digest_date.isoformat()})",
        f"Mode: {profile.delivery_mode} | Persona: {profile.persona}",
        "",
    ]
    for idx, story in enumerate(stories, start=1):
        lines.append(f"{idx}. {story.judul}")
        if story.inti:
            lines.append(f"   {story.inti}")
        if story.sources:
            src = story.sources[0]
            lines.append(f"   Sumber: {src.outlet} — {src.url}")
    if disclosure_cards:
        lines.append("")
        lines.append("Keterbukaan Informasi IDX:")
        for card in disclosure_cards:
            lines.append(f"- [{card.ticker}] {card.title} ({card.url})")
    text = "\n".join(lines).strip()
    if len(text) >= MAX_TELEGRAM_CHARS:
        text = text[: MAX_TELEGRAM_CHARS - 4].rstrip() + "..."
    return text


def compile_flash_card(alert: FlashAlert, profile: BriefingProfile) -> CompiledFlashCard:
    """Compile a deterministic zero-LLM intraday flash crisis card (< 4096 chars)."""
    ts = format_wib_timestamp(alert.detected_at)
    meta_parts = [f"{k}={v}" for k, v in sorted(alert.metadata.items())]
    meta_str = " | ".join(meta_parts)

    header = f"[{alert.kind}] [{alert.tier}] {alert.entity_name}"
    footer_lines = [
        f"Profile: {profile.profile_id}",
        f"Sumber: {alert.outlet} ({ts})",
    ]
    if meta_str:
        footer_lines.append(f"Metrik: {meta_str}")
    if alert.url:
        footer_lines.append(alert.url)
    footer = "\n".join(footer_lines)

    overhead = len(header) + len(footer) + 4
    max_headline = max(40, MAX_TELEGRAM_CHARS - overhead - 8)
    headline = alert.headline.strip()
    if len(headline) > max_headline:
        headline = headline[: max_headline - 3].rstrip() + "..."

    text = f"{header}\n{headline}\n\n{footer}"
    if len(text) >= MAX_TELEGRAM_CHARS:
        text = text[: MAX_TELEGRAM_CHARS - 4].rstrip() + "..."

    return CompiledFlashCard(
        profile_id=profile.profile_id,
        kind=alert.kind,
        text=text,
        llm_calls=0,
        llm_cost_usd=0.0,
    )


def compile_profile_briefing(
    profile: BriefingProfile,
    digest_date: date,
    events: Sequence[BriefingEvent],
    summary_cache: Optional[SummaryCache] = None,
    summarizer: Optional[EventSummarizer] = None,
    idx_disclosures: Optional[Sequence[DisclosureCard]] = None,
    prompt_version: str = PROMPT_VERSION,
) -> CompiledBriefing:
    """Compile one profile's daily briefing into EditionDoc, HTML, and Telegram text."""
    cache = summary_cache if summary_cache is not None else InMemorySummaryCache()
    disclosures = tuple(idx_disclosures) if idx_disclosures else ()

    llm_calls = 0
    llm_cost_usd = 0.0
    cache_hits = 0
    vetoed_summaries = 0
    unsupported_numbers_emitted = 0
    actionable_pasal93_emitted = 0

    lead_stories: List[LeadStory] = []
    outlets_seen = set()
    article_total = 0

    for event in events:
        article_total += len(event.articles)
        sources: List[SourceRef] = []
        for art in event.articles:
            outlets_seen.add(art.outlet)
            sources.append(
                SourceRef(
                    outlet=art.outlet,
                    url=art.url,
                    headline=art.headline,
                    sitemap_id=art.sitemap_id,
                )
            )

        meta_line = _headline_link_line(event)
        emitted_summary = ""

        if profile.delivery_mode == "private_internal_summary":
            cached = cache.get(event.event_id, prompt_version)
            if cached is not None:
                cache_hits += 1
                entry = cached
            elif summarizer is not None:
                raw_text, call_cost = summarizer.summarize_event(event, prompt_version)
                llm_calls += 1
                llm_cost_usd += call_cost

                source_texts = [event.label] + [
                    f"{a.headline}\n{a.extracted_text}" for a in event.articles
                ]
                known_dates = [(event.event_date.day, event.event_date.month)]
                nums_ok, _ = verify_summary_numbers(raw_text, source_texts, known_dates=known_dates)
                p93_ok = not has_actionable_pasal93(raw_text)
                entry = CachedSummary(
                    event_id=event.event_id,
                    prompt_version=prompt_version,
                    summary_text=raw_text,
                    numbers_verified=nums_ok,
                    pasal93_clean=p93_ok,
                    llm_cost_usd=call_cost,
                )
                cache.put(entry)
            else:
                entry = None

            if entry is not None:
                if entry.numbers_verified and entry.pasal93_clean and entry.summary_text.strip():
                    emitted_summary = entry.summary_text.strip()
                    # Double-check emitted text invariants
                    source_texts = [event.label] + [
                        f"{a.headline}\n{a.extracted_text}" for a in event.articles
                    ]
                    known_dates = [(event.event_date.day, event.event_date.month)]
                    nums_ok, _ = verify_summary_numbers(emitted_summary, source_texts, known_dates=known_dates)
                    if not nums_ok:
                        unsupported_numbers_emitted += 1
                    if has_actionable_pasal93(emitted_summary):
                        actionable_pasal93_emitted += 1
                else:
                    vetoed_summaries += 1

        # In headline_link_only mode or veto fallback: strictly metadata + headline + link, zero body prose
        inti_text = f"{emitted_summary} ({meta_line})" if emitted_summary else meta_line

        lead_stories.append(
            LeadStory(
                id=event.event_id,
                topic=event.topic,
                section_name=event.topic.upper(),
                judul=event.label,
                inti=inti_text,
                poin=[],
                mengapa_penting="",
                prose="",
                portals=event.media_group_count,
                sources=sources,
                terkait_tickers=[],
            )
        )

    dateline = copy.caption(digest_date)
    edition_doc = EditionDoc(
        date=digest_date.isoformat(),
        title=profile.name,
        dateline=dateline,
        sixty_seconds=[],
        market_strip=[],
        lead_stories=lead_stories,
        quick_hits=[],
        article_count=article_total,
        outlet_count=len(outlets_seen),
        digest_stories=len(lead_stories),
        footer=f"{profile.name} · {profile.delivery_mode} · ADR-037 & Pasal 93 compliant",
    )

    html = render_email_html(edition_doc)
    telegram_text = _format_telegram_digest(profile, digest_date, lead_stories, disclosures)

    return CompiledBriefing(
        profile=profile,
        digest_date=digest_date,
        edition_doc=edition_doc,
        html=html,
        telegram_text=telegram_text,
        disclosure_cards=disclosures,
        llm_calls=llm_calls,
        llm_cost_usd=llm_cost_usd,
        cache_hits=cache_hits,
        vetoed_summaries=vetoed_summaries,
        unsupported_numbers_emitted=unsupported_numbers_emitted,
        actionable_pasal93_emitted=actionable_pasal93_emitted,
    )


def write_profile_artifacts(
    compiled: CompiledBriefing,
    base_output_dir: Path,
    write_pdf: bool = True,
    write_html: bool = True,
) -> Dict[str, str]:
    """Write HTML and PDF artifacts strictly inside <base_output_dir>/<profile_id>/<YYYY-MM-DD>/."""
    out_dir = resolve_profile_output_dir(base_output_dir, compiled.profile.profile_id, compiled.digest_date)
    out_dir.mkdir(parents=True, exist_ok=True)

    written: Dict[str, str] = {}
    if write_html:
        html_path = out_dir / "briefing.html"
        html_path.write_text(compiled.html, encoding="utf-8")
        written["daily_html"] = str(html_path.relative_to(Path(base_output_dir).resolve())).replace("\\", "/")
    if write_pdf:
        pdf_path = out_dir / "briefing.pdf"
        render_edition_doc_pdf(compiled.edition_doc, pdf_path)
        written["daily_pdf"] = str(pdf_path.relative_to(Path(base_output_dir).resolve())).replace("\\", "/")
    return written
