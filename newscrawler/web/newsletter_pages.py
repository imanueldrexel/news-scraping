"""SYS-312 (#667): Web edition reader (/edisi) data layer and poll persistence.

Reads canonical `digests/YYYY-MM-DD-edition.json` files (SYS-310) with clean
fallback to pre-v2 `digests/YYYY-MM-DD-ringkas.md` archives and optional
Postgres `newsletter_digests` discovery. Resolves `terkait_tickers` safely to
`/entitas/{id}` for PERSON/ORGANIZATION entities only, sanitizes external links,
loads optional `sponsor_slot`, and stores aggregate-only poll counts (no PII)
in `newsletter_poll_votes`.

Postgres/file-only: never imports or loads MiniLM, Qdrant, or e5-large.
"""
import json
import logging
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlencode

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from newscrawler.core import safe_log
from newscrawler.core import comentions
from newscrawler.core import english_edition
from newscrawler.core import public_safe
from newscrawler.web.i18n import copy
from newscrawler.web import i18n
from newscrawler.core.newsletter_schema import EditionDoc, MarketTicker, QuickHit
from newscrawler.web.query_processor import safe_link

logger = logging.getLogger(__name__)

DEFAULT_DIGESTS_DIR = Path(__file__).resolve().parents[2] / "digests"
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_JSON_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-edition\.json$")
_MD_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-ringkas\.md$")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_PAGE_ENTITY_TYPES = ("PERSON", "ORGANIZATION")


def parse_digest_date(raw: str) -> Optional[date]:
    """Strictly parse YYYY-MM-DD; returns None on malformed input."""
    if not raw or not _ISO_DATE_RE.match(raw):
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


@dataclass(frozen=True)
class EditionSummary:
    digest_date: date
    iso_date: str
    dateline: str
    title: str
    has_json: bool
    has_markdown: bool
    article_count: int = 0
    outlet_count: int = 0
    preview: str = ""
    month_label: str = ""


@dataclass(frozen=True)
class EntityLinkView:
    ticker: str
    entity_id: Optional[int] = None
    name: str = ""
    entity_type: str = ""

    @property
    def href(self) -> Optional[str]:
        return f"/entitas/{self.entity_id}" if self.entity_id is not None else None

    @property
    def display_label(self) -> str:
        return self.name or self.ticker


@dataclass(frozen=True)
class SourceLinkView:
    outlet: str
    url: str
    headline: str = ""


@dataclass(frozen=True)
class StoryView:
    id: int
    topic: str
    section_name: str
    judul: str
    inti: str
    poin: Tuple[str, ...] = ()
    mengapa_penting: str = ""
    prose: str = ""
    portals: int = 0
    sources: Tuple[SourceLinkView, ...] = ()
    timeline: Tuple[dict, ...] = ()
    terkait_links: Tuple[EntityLinkView, ...] = ()
    is_arc: bool = False
    watch_next: str = ""
    ask_href: str = ""


@dataclass(frozen=True)
class StatView:
    value: str
    label: str = ""
    context: str = ""


@dataclass(frozen=True)
class SponsorView:
    label: str
    title: str
    body: str
    cta_text: str = ""
    cta_url: str = ""


@dataclass(frozen=True)
class PollOptionView:
    key: str
    label: str
    votes: int = 0
    pct: int = 0
    selected: bool = False


@dataclass(frozen=True)
class PollView:
    digest_date: str
    question: str
    options: Tuple[PollOptionView, ...]
    total_votes: int = 0
    voted_key: Optional[str] = None


@dataclass(frozen=True)
class FallbackBlock:
    kind: str  # "h2", "h3", "p", "ul", "link"
    text: str = ""
    items: Tuple[str, ...] = ()
    href: str = ""


@dataclass
class EditionView:
    iso_date: str
    digest_date: date
    title: str
    dateline: str
    hook: str = ""
    sixty_seconds: List[str] = field(default_factory=list)
    market_strip: List[MarketTicker] = field(default_factory=list)
    lead_stories: List[StoryView] = field(default_factory=list)
    quick_hits: List[QuickHit] = field(default_factory=list)
    quick_hit_topics: List[Tuple[str, str]] = field(default_factory=list)
    stat_of_day: Optional[StatView] = None
    watch_next: List[str] = field(default_factory=list)
    poll: Optional[PollView] = None
    sponsor_slot: Optional[SponsorView] = None
    article_count: int = 0
    outlet_count: int = 0
    degraded_notice: str = ""
    footer: str = ""
    is_fallback: bool = False
    fallback_blocks: List[FallbackBlock] = field(default_factory=list)
    lang: str = "id"   # SYS-369: the language of the edition's own text


def _safe_url(raw: str) -> str:
    return safe_link(raw) or ""


def _is_undefined_table(exc: Exception) -> bool:
    orig = getattr(exc, "orig", exc)
    return getattr(orig, "pgcode", None) == "42P01" or type(orig).__name__ == "UndefinedTable"


def _parse_stat(raw) -> Optional[StatView]:
    if not raw:
        return None
    if isinstance(raw, str):
        val = raw.strip()
        return StatView(value=val) if val else None
    if isinstance(raw, dict):
        value = str(raw.get("value") or raw.get("number") or raw.get("stat") or "").strip()
        label = str(raw.get("label") or raw.get("caption") or "").strip()
        context = str(raw.get("context") or raw.get("detail") or "").strip()
        if not (value or label):
            return None
        return StatView(value=value, label=label, context=context)
    return None


def _parse_watch_next(raw) -> List[str]:
    if not raw:
        return []
    if isinstance(raw, str):
        val = raw.strip()
        return [val] if val else []
    if isinstance(raw, list):
        out = []
        for item in raw:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
            elif isinstance(item, dict):
                txt = str(item.get("text") or item.get("title") or "").strip()
                if txt:
                    out.append(txt)
        return out
    return []


def _parse_sponsor(raw) -> Optional[SponsorView]:
    if not isinstance(raw, dict):
        return None
    title = str(raw.get("title") or raw.get("sponsor") or "").strip()
    body = str(raw.get("body") or raw.get("text") or "").strip()
    if not (title or body):
        return None
    label = str(raw.get("label") or copy.EDISI_SPONSOR_DEFAULT_LABEL).strip()
    cta_text = str(raw.get("cta_text") or "").strip()
    cta_url = _safe_url(str(raw.get("cta_url") or raw.get("url") or ""))
    return SponsorView(label=label, title=title, body=body, cta_text=cta_text, cta_url=cta_url)


def _parse_poll_config(raw) -> Optional[Tuple[str, List[Tuple[str, str]]]]:
    if not isinstance(raw, dict):
        return None
    question = str(raw.get("question") or "").strip()
    raw_opts = raw.get("options")
    if not question or not isinstance(raw_opts, list):
        return None
    options: List[Tuple[str, str]] = []
    seen = set()
    for item in raw_opts:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "").strip()
        label = str(item.get("label") or "").strip()
        if key and label and key not in seen:
            seen.add(key)
            options.append((key, label))
    if not options:
        return None
    return question, options


def build_poll_view(
    iso_date: str,
    question: str,
    options: Sequence[Tuple[str, str]],
    counts: Dict[str, int],
    voted_key: Optional[str] = None,
) -> PollView:
    total = sum(max(0, int(counts.get(k, 0))) for k, _ in options)
    views = []
    for key, label in options:
        votes = max(0, int(counts.get(key, 0)))
        pct = round((votes * 100) / total) if total > 0 else 0
        views.append(PollOptionView(
            key=key,
            label=label,
            votes=votes,
            pct=pct,
            selected=(voted_key == key),
        ))
    return PollView(
        digest_date=iso_date,
        question=question,
        options=tuple(views),
        total_votes=total,
        voted_key=voted_key,
    )


def _section_label(topic: str, raw: str, short: bool = False) -> str:
    """SYS-344: the section name shown on a story or quick hit. In Indonesian it is the edition's own
    text; in English it is derived from the topic (the edition JSON is written once, in Indonesian)."""
    if i18n.current_lang() == "id":
        return raw or (copy.topic_short(topic) if short else copy.topic_name(topic))
    return (copy.topic_short(topic) if short else copy.topic_name(topic)) or raw


def _parse_ringkas_markdown(raw: str, digest_date: date) -> Tuple[str, str, List[FallbackBlock]]:
    """Convert pre-v2 `-ringkas.md` into safe structured blocks (no raw HTML)."""
    title = copy.EDISI_TITLE
    dateline = copy.tanggal_panjang(digest_date)
    blocks: List[FallbackBlock] = []
    bullet_buf: List[str] = []

    def _flush_bullets():
        if bullet_buf:
            blocks.append(FallbackBlock(kind="ul", items=tuple(bullet_buf)))
            bullet_buf.clear()

    for line in raw.splitlines():
        s = line.strip()
        if not s or s == "---":
            _flush_bullets()
            continue
        if s.startswith("# "):
            _flush_bullets()
            title = s[2:].strip() or title
            continue
        if s.startswith("*") and s.endswith("*") and len(s) > 2 and not s.startswith("**"):
            _flush_bullets()
            if i18n.current_lang() == "id":   # SYS-344: the English dateline is derived from the date
                dateline = s.strip("*").strip() or dateline
            continue
        if s.startswith("## "):
            _flush_bullets()
            blocks.append(FallbackBlock(kind="h2", text=s[3:].strip()))
            continue
        if s.startswith("### "):
            _flush_bullets()
            blocks.append(FallbackBlock(kind="h3", text=s[4:].strip()))
            continue
        if s.startswith("- ") or s.startswith("* "):
            bullet_buf.append(s[2:].strip())
            continue
        _flush_bullets()
        m = _MD_LINK_RE.fullmatch(s)
        if m:
            href = _safe_url(m.group(2).strip())
            if href:
                blocks.append(FallbackBlock(kind="link", text=m.group(1).strip(), href=href))
            else:
                blocks.append(FallbackBlock(kind="p", text=m.group(1).strip()))
            continue
        blocks.append(FallbackBlock(kind="p", text=s))

    _flush_bullets()
    return title, dateline, blocks


def _extract_ringkas_preview(raw: str) -> str:
    """Extract hook paragraph or first lead headline from pre-v2 `-ringkas.md`."""
    in_section = False
    first_h3 = ""
    first_bullet = ""
    for line in raw.splitlines():
        s = line.strip()
        if not s or s == "---" or s.startswith("# ") or s.startswith(">"):
            continue
        if s.startswith("*") and s.endswith("*") and len(s) > 2 and not s.startswith("**"):
            continue
        if s.startswith("## "):
            in_section = True
            continue
        if s.startswith("### "):
            if not first_h3:
                heading = s[4:].strip()
                m = _MD_LINK_RE.search(heading)
                first_h3 = m.group(1).strip() if m else heading
            continue
        if s.startswith("- ") or s.startswith("* "):
            if not first_bullet:
                item = s[2:].strip()
                if not item.startswith("**"):
                    first_bullet = _MD_LINK_RE.sub(r"\1", item)
            continue
        if not in_section and not s.startswith("**"):
            return _MD_LINK_RE.sub(r"\1", s)
    return first_h3 or first_bullet


def group_editions_by_month(editions: Sequence[EditionSummary]) -> List[dict]:
    """Group ordered EditionSummary items by Indonesian month heading (copy.bulan_tahun)."""
    groups: List[dict] = []
    by_month: Dict[str, dict] = {}
    for item in editions:
        label = item.month_label or copy.bulan_tahun(item.digest_date)
        grp = by_month.get(label)
        if grp is None:
            grp = {"month": label, "editions": []}
            by_month[label] = grp
            groups.append(grp)
        grp["editions"].append(item)
    return groups


class NewsletterStore:
    """File + Postgres store for `/edisi` and `/api/edisi/{date}/poll`."""

    def __init__(
        self,
        db_client=None,
        digests_dir: Optional[Path] = None,
        sponsor_path: Optional[Path] = None,
    ):
        self._db = db_client
        env_dir = os.environ.get("NEWSLETTER_DIGESTS_DIR", "").strip()
        self.digests_dir = Path(digests_dir) if digests_dir is not None else (Path(env_dir) if env_dir else DEFAULT_DIGESTS_DIR)
        self.sponsor_path = Path(sponsor_path) if sponsor_path is not None else None
        self._mem_lock = threading.Lock()
        self._mem_votes: Dict[Tuple[date, str], int] = {}

    def _json_path(self, iso_date: str) -> Path:
        return self.digests_dir / f"{iso_date}-edition.json"

    def _md_path(self, iso_date: str) -> Path:
        return self.digests_dir / f"{iso_date}-ringkas.md"

    def _load_external_sponsor(self, iso_date: str) -> Optional[SponsorView]:
        if self.sponsor_path is None or not self.sponsor_path.is_file():
            return None
        try:
            raw = json.loads(self.sponsor_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("Could not read sponsor config %s: %s", self.sponsor_path, safe_log.describe(exc))
            return None
        if isinstance(raw, dict):
            if iso_date in raw and isinstance(raw[iso_date], dict):
                return _parse_sponsor(raw[iso_date])
            if "default" in raw and isinstance(raw["default"], dict):
                return _parse_sponsor(raw["default"])
            return _parse_sponsor(raw)
        return None

    def _db_digest_rows(self, limit: int = 60) -> Dict[str, dict]:
        if self._db is None:
            return {}
        try:
            with self._db.get_session() as session:
                rows = session.execute(
                    text(
                        "SELECT digest_date, file_path, article_count, source_ids "
                        "FROM newsletter_digests "
                        "ORDER BY digest_date DESC "
                        "LIMIT :limit"
                    ),
                    {"limit": limit},
                ).fetchall()
        except SQLAlchemyError as exc:
            logger.warning("Could not read newsletter_digests: %s", safe_log.describe(exc))
            return {}
        out: Dict[str, dict] = {}
        for row in rows:
            d = row[0]
            if isinstance(d, date):
                iso = d.isoformat()
                out[iso] = {
                    "digest_date": d,
                    "file_path": str(row[1] or ""),
                    "article_count": int(row[2] or 0),
                    "outlet_count": 0,
                }
        return out

    def latest_edition_date(self) -> Optional[str]:
        """`list_editions(limit=1)`'s date, from file names alone: every page shell asks for it, and reading
        each edition made that cost over 100 ms (SYS-382 AC5)."""
        public = public_safe.is_public_safe()
        dates = []
        if self.digests_dir.is_dir():
            for entry in self.digests_dir.iterdir():
                m = _JSON_FILE_RE.match(entry.name) or (None if public else _MD_FILE_RE.match(entry.name))
                if m and entry.is_file() and parse_digest_date(m.group(1)) is not None:
                    dates.append(m.group(1))
        if not public:
            dates += [iso for iso, row in self._db_digest_rows(limit=1).items()
                      if row["file_path"] and Path(row["file_path"]).is_file()]
        return max(dates, default=None)

    def latest_edition_summary(self) -> Optional[dict]:
        """SYS-317: Lightweight, _reader_leaks-safe latest edition summary (dateline, counts, numeric Papan Pasar)."""
        editions = self.list_editions(limit=1)
        if not editions:
            return None
        latest = editions[0]
        market_strip = []
        if latest.has_json:
            fp = self.digests_dir / f"{latest.iso_date}-edition.json"
            try:
                payload = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(payload, dict) and public_safe.is_public_safe():
                    payload = public_safe.scrub_edition_payload(payload)
                if isinstance(payload, dict):
                    for item in (payload.get("market_strip") or [])[:4]:
                        if not isinstance(item, dict):
                            continue
                        label = str(item.get("label") or "").strip()
                        value = str(item.get("value") or "").strip()
                        if not (label and value):
                            continue
                        direction = str(item.get("direction") or "flat").strip().lower()
                        if direction not in ("up", "down", "flat"):
                            direction = "flat"
                        market_strip.append({
                            "label": label,
                            "value": value,
                            "change": str(item.get("change") or "").strip(),
                            "direction": direction,
                        })
            except (OSError, ValueError):
                pass
        return {
            "iso_date": latest.iso_date,
            "dateline": latest.dateline,
            "article_count": latest.article_count,
            "outlet_count": latest.outlet_count,
            "market_strip": market_strip,
        }

    def list_editions(self, limit: int = 60) -> List[EditionSummary]:
        by_date: Dict[str, dict] = {}
        if self.digests_dir.is_dir():
            for entry in self.digests_dir.iterdir():
                if not entry.is_file():
                    continue
                mj = _JSON_FILE_RE.match(entry.name)
                if mj:
                    iso = mj.group(1)
                    d = parse_digest_date(iso)
                    if d is None:
                        continue
                    rec = by_date.setdefault(iso, {
                        "digest_date": d, "has_json": False, "has_markdown": False,
                        "title": copy.EDISI_TITLE, "dateline": copy.tanggal_panjang(d),
                        "article_count": 0, "outlet_count": 0, "preview": "",
                    })
                    rec["has_json"] = True
                    try:
                        payload = json.loads(entry.read_text(encoding="utf-8"))
                        if isinstance(payload, dict) and public_safe.is_public_safe():
                            payload = public_safe.scrub_edition_payload(payload)
                        if isinstance(payload, dict):
                            rec["title"] = str(payload.get("title") or rec["title"])
                            if i18n.current_lang() == "id":
                                rec["dateline"] = str(payload.get("dateline") or rec["dateline"])
                            rec["article_count"] = int(payload.get("article_count") or 0)
                            rec["outlet_count"] = int(payload.get("outlet_count") or 0)
                            hook = str(payload.get("hook") or "").strip()
                            if hook:
                                rec["preview"] = hook
                            else:
                                leads = payload.get("lead_stories") or []
                                sixty = payload.get("sixty_seconds") or []
                                if leads and isinstance(leads[0], dict) and leads[0].get("judul"):
                                    rec["preview"] = str(leads[0]["judul"]).strip()
                                elif sixty and isinstance(sixty[0], str):
                                    rec["preview"] = sixty[0].strip()
                    except (OSError, ValueError):
                        pass
                    continue
                mm = _MD_FILE_RE.match(entry.name)
                if mm and public_safe.is_public_safe():
                    continue    # SYS-348: a markdown edition carries the full market strip
                if mm:
                    iso = mm.group(1)
                    d = parse_digest_date(iso)
                    if d is None:
                        continue
                    rec = by_date.setdefault(iso, {
                        "digest_date": d, "has_json": False, "has_markdown": False,
                        "title": copy.EDISI_TITLE, "dateline": copy.tanggal_panjang(d),
                        "article_count": 0, "outlet_count": 0, "preview": "",
                    })
                    rec["has_markdown"] = True
                    if not rec["preview"]:
                        try:
                            rec["preview"] = _extract_ringkas_preview(entry.read_text(encoding="utf-8"))
                        except OSError:
                            pass

        for iso, row in self._db_digest_rows(limit=limit).items():
            if iso in by_date:
                if not by_date[iso]["article_count"] and row["article_count"]:
                    by_date[iso]["article_count"] = row["article_count"]
                if not by_date[iso]["outlet_count"] and row["outlet_count"]:
                    by_date[iso]["outlet_count"] = row["outlet_count"]
            elif not public_safe.is_public_safe():
                fp = Path(row["file_path"]) if row["file_path"] else None
                if fp and fp.is_file():
                    preview = ""
                    try:
                        preview = _extract_ringkas_preview(fp.read_text(encoding="utf-8"))
                    except OSError:
                        pass
                    by_date[iso] = {
                        "digest_date": row["digest_date"],
                        "has_json": False,
                        "has_markdown": True,
                        "title": copy.EDISI_TITLE,
                        "dateline": copy.tanggal_panjang(row["digest_date"]),
                        "article_count": row["article_count"],
                        "outlet_count": row["outlet_count"],
                        "preview": preview,
                    }

        ordered = sorted(by_date.items(), key=lambda kv: kv[1]["digest_date"], reverse=True)[:limit]
        return [
            EditionSummary(
                digest_date=rec["digest_date"],
                iso_date=iso,
                dateline=rec["dateline"],
                title=rec["title"],
                has_json=rec["has_json"],
                has_markdown=rec["has_markdown"],
                article_count=rec["article_count"],
                outlet_count=rec["outlet_count"],
                preview=rec.get("preview", ""),
                month_label=copy.bulan_tahun(rec["digest_date"]),
            )
            for iso, rec in ordered
        ]

    def resolve_entity_links(self, tickers: Sequence[str]) -> Dict[str, int]:
        """Resolve IDX tickers to `/entitas/{id}` for PERSON/ORGANIZATION entities only."""
        cleaned = sorted({t.strip().upper() for t in tickers if t and t.strip()})
        if not cleaned or self._db is None:
            return {}
        try:
            with self._db.get_session() as session:
                rows = session.execute(
                    text(
                        "SELECT UPPER(ticker), entity_id "
                        "FROM entities "
                        "WHERE UPPER(ticker) = ANY(:tickers) "
                        "  AND entity_type = ANY(:types)"
                    ),
                    {"tickers": cleaned, "types": list(_PAGE_ENTITY_TYPES)},
                ).fetchall()
            return {str(r[0]).upper(): int(r[1]) for r in rows if r[0] and r[1] is not None}
        except SQLAlchemyError as exc:
            logger.warning("Could not resolve entity links for %s: %s", cleaned, safe_log.describe(exc))
            return {}

    def resolve_story_entities(self, sitemap_ids: Sequence[int]) -> Dict[int, List[Tuple[int, str, str, Optional[str]]]]:
        """SYS-316: Postgres-only PERSON/ORGANIZATION entities mentioned in story source articles."""
        ids = sorted({int(i) for i in sitemap_ids if i is not None})
        if not ids or self._db is None:
            return {}
        try:
            credited = comentions.load_credited_source_ids()
            with self._db.get_session() as session:
                rows = session.execute(
                    text(
                        "SELECT m.sitemap_id, e.entity_id, e.name, e.entity_type, e.ticker "
                        "FROM entity_mentions m "
                        "JOIN entities e ON e.entity_id = m.entity_id "
                        "WHERE m.sitemap_id = ANY(:ids) "
                        "  AND e.entity_type = ANY(:types) "
                        "ORDER BY e.mention_count DESC, e.name"
                    ),
                    {"ids": ids, "types": list(_PAGE_ENTITY_TYPES)},
                ).fetchall()
            out: Dict[int, List[Tuple[int, str, str, Optional[str]]]] = {}
            for r in rows:
                eid = int(r[1])
                name = str(r[2] or "").strip()
                etype = str(r[3] or "")
                if not name or eid in credited:
                    continue
                if etype == "PERSON" and comentions.is_initials_only(name):
                    continue
                out.setdefault(int(r[0]), []).append((eid, name, etype, str(r[4]) if r[4] else None))
            return out
        except SQLAlchemyError as exc:
            logger.warning("Could not resolve story entities for %s: %s", ids[:5], safe_log.describe(exc))
            return {}

    def _mem_poll_counts(self, digest_date: date) -> Dict[str, int]:
        with self._mem_lock:
            return {
                key: count
                for (d, key), count in self._mem_votes.items()
                if d == digest_date
            }

    def _record_mem_poll_vote(self, digest_date: date, option_key: str) -> Dict[str, int]:
        with self._mem_lock:
            self._mem_votes[(digest_date, option_key)] = (
                self._mem_votes.get((digest_date, option_key), 0) + 1
            )
            return {
                key: count
                for (d, key), count in self._mem_votes.items()
                if d == digest_date
            }

    def get_poll_counts(self, digest_date: date) -> Dict[str, int]:
        if self._db is None:
            return self._mem_poll_counts(digest_date)
        try:
            with self._db.get_session() as session:
                rows = session.execute(
                    text(
                        "SELECT option_key, vote_count "
                        "FROM newsletter_poll_votes "
                        "WHERE digest_date = :d"
                    ),
                    {"d": digest_date},
                ).fetchall()
            return {str(r[0]): int(r[1]) for r in rows}
        except SQLAlchemyError as exc:
            if _is_undefined_table(exc):
                return self._mem_poll_counts(digest_date)
            logger.warning("Could not read poll counts for %s: %s", digest_date, safe_log.describe(exc))
            return {}

    def record_poll_vote(self, digest_date: date, option_key: str) -> Dict[str, int]:
        """Atomically increment aggregate vote count (no PII) and return updated counts."""
        if self._db is None:
            return self._record_mem_poll_vote(digest_date, option_key)
        try:
            with self._db.get_session() as session:
                session.execute(
                    text(
                        "INSERT INTO newsletter_poll_votes (digest_date, option_key, vote_count, updated_at) "
                        "VALUES (:d, :k, 1, NOW()) "
                        "ON CONFLICT (digest_date, option_key) "
                        "DO UPDATE SET vote_count = newsletter_poll_votes.vote_count + 1, updated_at = NOW()"
                    ),
                    {"d": digest_date, "k": option_key},
                )
                session.commit()
                rows = session.execute(
                    text(
                        "SELECT option_key, vote_count "
                        "FROM newsletter_poll_votes "
                        "WHERE digest_date = :d"
                    ),
                    {"d": digest_date},
                ).fetchall()
            return {str(r[0]): int(r[1]) for r in rows}
        except SQLAlchemyError as exc:
            if _is_undefined_table(exc):
                return self._record_mem_poll_vote(digest_date, option_key)
            raise

    def load_poll_config(self, digest_date: date) -> Optional[Tuple[str, List[Tuple[str, str]]]]:
        json_path = self._json_path(digest_date.isoformat())
        if not json_path.is_file():
            return None
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        return _parse_poll_config(data.get("poll"))

    def load_edition(self, digest_date: date) -> Optional[EditionView]:
        iso = digest_date.isoformat()
        json_path = self._json_path(iso)
        if json_path.is_file():
            try:
                raw_data = json.loads(json_path.read_text(encoding="utf-8"))
                lang, english = "id", None
                if isinstance(raw_data, dict) and i18n.current_lang() == "en":    # SYS-369
                    english = english_edition.load_matching(self.digests_dir / f"{iso}-en.json", raw_data)
                if isinstance(raw_data, dict) and public_safe.is_public_safe():
                    raw_data = public_safe.scrub_edition_payload(raw_data)
                id_titles: Dict[int, str] = {}
                if english is not None:
                    # the Indonesian titles and order (OPS-98) are kept; only the text is swapped
                    id_doc = public_safe.reorder_edition_doc(EditionDoc.from_dict(raw_data))
                    id_titles = {s.id: s.judul for s in id_doc.lead_stories}
                    order = {story_id: n for n, story_id in enumerate(id_titles)}
                    raw_data = public_safe.scrub_edition_payload(english, lang="en") \
                        if public_safe.is_public_safe() else english
                    raw_data = {**raw_data, "lead_stories": sorted(
                        raw_data.get("lead_stories") or [], key=lambda s: order[int(s["id"])])}
                    lang = "en"
                if isinstance(raw_data, dict) and isinstance(raw_data.get("quick_hits"), list):
                    normalized_qh = []
                    for idx, qh in enumerate(raw_data["quick_hits"], start=1):
                        if isinstance(qh, dict):
                            item = dict(qh)
                            item.setdefault("id", idx)
                            item.setdefault("section_short", item.get("section_name", ""))
                            item.setdefault("text", item.get("headline", ""))
                            item.setdefault("source_url", item.get("url", ""))
                            item.setdefault("source_name", item.get("outlet", ""))
                            normalized_qh.append(item)
                    raw_data = {**raw_data, "quick_hits": normalized_qh}
                doc = EditionDoc.from_dict(raw_data)
                if lang == "id":
                    doc = public_safe.reorder_edition_doc(doc)    # OPS-98
            except (OSError, ValueError, KeyError) as exc:
                logger.warning("Invalid edition JSON %s: %s", json_path, safe_log.describe(exc))
                return None

            all_tickers = [t for s in doc.lead_stories for t in s.terkait_tickers]
            ticker_map = self.resolve_entity_links(all_tickers)
            all_sids = [
                src.sitemap_id
                for s in doc.lead_stories
                for src in s.sources
                if src.sitemap_id is not None
            ]
            story_entities_by_sid = self.resolve_story_entities(all_sids)

            stories: List[StoryView] = []
            for s in doc.lead_stories:
                sources = tuple(
                    SourceLinkView(outlet=src.outlet, url=_safe_url(src.url), headline=src.headline)
                    for src in s.sources
                )
                terkait_list: List[EntityLinkView] = []
                seen_entity_ids = set()
                seen_tickers = set()
                for t in s.terkait_tickers:
                    cleaned_t = (t or "").strip()
                    if not cleaned_t:
                        continue
                    upper_t = cleaned_t.upper()
                    if upper_t in seen_tickers:
                        continue
                    seen_tickers.add(upper_t)
                    eid = ticker_map.get(upper_t)
                    if eid is not None:
                        seen_entity_ids.add(eid)
                    terkait_list.append(EntityLinkView(ticker=cleaned_t, entity_id=eid))

                for src in s.sources:
                    if src.sitemap_id is None:
                        continue
                    for eid, ent_name, ent_type, ent_ticker in story_entities_by_sid.get(src.sitemap_id, ()):
                        if eid in seen_entity_ids:
                            continue
                        if ent_ticker and ent_ticker.upper() in seen_tickers:
                            continue
                        seen_entity_ids.add(eid)
                        if ent_ticker:
                            seen_tickers.add(ent_ticker.upper())
                        terkait_list.append(EntityLinkView(
                            ticker=ent_ticker or "",
                            entity_id=eid,
                            name=ent_name,
                            entity_type=ent_type,
                        ))
                        if len(terkait_list) >= 6:
                            break
                    if len(terkait_list) >= 6:
                        break

                timeline = tuple(
                    {"date": tp.date, "label": tp.label, "source": tp.source}
                    for tp in s.timeline
                )
                asked = id_titles.get(s.id, s.judul)    # the search reads Indonesian best
                ask_href = "/?" + urlencode({"q": copy.EDISI_ASK_QUESTION.format(title=asked)}) if asked else ""
                stories.append(StoryView(
                    id=s.id,
                    topic=s.topic,
                    section_name=_section_label(s.topic, s.section_name),
                    judul=s.judul,
                    inti=s.inti,
                    poin=tuple(s.poin),
                    mengapa_penting=s.mengapa_penting,
                    prose=s.prose,
                    portals=s.portals,
                    sources=sources,
                    timeline=timeline,
                    terkait_links=tuple(terkait_list),
                    is_arc=s.is_arc,
                    watch_next=s.watch_next.strip(),
                    ask_href=ask_href,
                ))

            safe_strip = [
                MarketTicker(
                    symbol=m.symbol,
                    label=m.label,
                    value=m.value,
                    change=m.change,
                    change_pct=m.change_pct,
                    direction=m.direction if m.direction in ("up", "down", "flat") else "flat",
                    source_url=_safe_url(m.source_url),
                    source_name=m.source_name,
                    verified_by_lake=m.verified_by_lake,
                    as_of=copy.format_as_of(m.as_of),
                )
                for m in doc.market_strip
            ]
            safe_hits = [
                QuickHit(
                    id=q.id,
                    topic=q.topic,
                    section_short=_section_label(q.topic, q.section_short, short=True),
                    text=q.text,
                    guaranteed=q.guaranteed,
                    source_url=_safe_url(q.source_url),
                    source_name=q.source_name,
                )
                for q in doc.quick_hits
            ]
            seen_qh_topics = set()
            qh_topics: List[Tuple[str, str]] = []
            for q in safe_hits:
                if q.topic and q.topic not in seen_qh_topics:
                    seen_qh_topics.add(q.topic)
                    qh_topics.append((q.topic, q.section_short or copy.topic_name(q.topic) or q.topic))

            poll_cfg = _parse_poll_config(raw_data.get("poll"))
            poll_view: Optional[PollView] = None
            if poll_cfg is not None:
                question, options = poll_cfg
                counts = self.get_poll_counts(digest_date)
                poll_view = build_poll_view(iso, question, options, counts)

            sponsor = _parse_sponsor(raw_data.get("sponsor_slot")) or self._load_external_sponsor(iso)

            return EditionView(
                iso_date=iso,
                digest_date=digest_date,
                title=doc.title or copy.EDISI_TITLE,
                dateline=(doc.dateline if i18n.current_lang() == "id" else "") or copy.tanggal_panjang(digest_date),
                lang=lang,
                hook=str(raw_data.get("hook") or "").strip(),
                sixty_seconds=list(doc.sixty_seconds),
                market_strip=safe_strip,
                lead_stories=stories,
                quick_hits=safe_hits,
                quick_hit_topics=qh_topics,
                stat_of_day=_parse_stat(raw_data.get("stat_of_day")),
                watch_next=_parse_watch_next(raw_data.get("watch_next")),
                poll=poll_view,
                sponsor_slot=sponsor,
                article_count=doc.article_count,
                outlet_count=doc.outlet_count,
                degraded_notice=doc.degraded_notice,
                footer=doc.footer or copy.EDISI_FOOTER_DEFAULT,
                is_fallback=False,
            )

        if public_safe.is_public_safe():
            return None     # SYS-348: no markdown fallback; its market strip is not scrubbed
        md_path = self._md_path(iso)
        if not md_path.is_file():
            db_row = self._db_digest_rows(limit=120).get(iso)
            if db_row and db_row.get("file_path"):
                candidate = Path(db_row["file_path"])
                if candidate.is_file():
                    md_path = candidate
        if md_path.is_file():
            try:
                raw_md = md_path.read_text(encoding="utf-8")
            except OSError as exc:
                logger.warning("Could not read fallback markdown %s: %s", md_path, safe_log.describe(exc))
                return None
            title, dateline, blocks = _parse_ringkas_markdown(raw_md, digest_date)
            return EditionView(
                iso_date=iso,
                digest_date=digest_date,
                title=title,
                dateline=dateline,
                footer=copy.EDISI_FOOTER_DEFAULT,
                is_fallback=True,
                fallback_blocks=blocks,
            )

        return None
