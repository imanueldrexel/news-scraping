"""Canonical Smart-Brevity EditionDoc schema (SYS-310 #665).

Structured JSON representation of the 5-minute edition, written to
`digests/YYYY-MM-DD-edition.json` alongside `digests/YYYY-MM-DD-ringkas.md`
so downstream consumers (PDF, Telegram, web UI, story memory) read typed
fields instead of regex-parsing rendered Markdown.
"""
import json
from dataclasses import asdict, dataclass, field
from typing import List, Optional

SCHEMA_VERSION = "2.0"


@dataclass
class MarketTicker:
    symbol: str
    label: str
    value: str
    change: str = ""
    change_pct: Optional[float] = None
    direction: str = "flat"
    source_url: str = ""
    source_name: str = ""
    verified_by_lake: bool = False
    as_of: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> "MarketTicker":
        return cls(
            symbol=str(data["symbol"]),
            label=str(data["label"]),
            value=str(data["value"]),
            change=str(data.get("change", "")),
            change_pct=float(data["change_pct"]) if data.get("change_pct") is not None else None,
            direction=str(data.get("direction", "flat")),
            source_url=str(data.get("source_url", "")),
            source_name=str(data.get("source_name", "")),
            verified_by_lake=bool(data.get("verified_by_lake", False)),
            as_of=str(data.get("as_of", "")),
        )


@dataclass
class TimelinePoint:
    date: str
    label: str
    sitemap_id: Optional[int] = None
    source: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> "TimelinePoint":
        sid = data.get("sitemap_id")
        return cls(
            date=str(data["date"]),
            label=str(data["label"]),
            sitemap_id=int(sid) if sid is not None else None,
            source=str(data.get("source", "")),
        )


@dataclass
class SourceRef:
    outlet: str
    url: str
    headline: str = ""
    sitemap_id: Optional[int] = None

    @classmethod
    def from_dict(cls, data: dict) -> "SourceRef":
        sid = data.get("sitemap_id")
        return cls(
            outlet=str(data["outlet"]),
            url=str(data["url"]),
            headline=str(data.get("headline", "")),
            sitemap_id=int(sid) if sid is not None else None,
        )


@dataclass
class LeadStory:
    id: int
    topic: str
    section_name: str
    judul: str
    inti: str
    poin: List[str] = field(default_factory=list)
    mengapa_penting: str = ""
    prose: str = ""
    portals: int = 0
    sources: List[SourceRef] = field(default_factory=list)
    timeline: List[TimelinePoint] = field(default_factory=list)
    terkait_tickers: List[str] = field(default_factory=list)
    is_arc: bool = False
    what: str = ""
    why_it_matters: str = ""
    watch_next: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> "LeadStory":
        return cls(
            id=int(data["id"]),
            topic=str(data["topic"]),
            section_name=str(data["section_name"]),
            judul=str(data["judul"]),
            inti=str(data["inti"]),
            poin=[str(p) for p in data.get("poin", [])],
            mengapa_penting=str(data.get("mengapa_penting", "")),
            prose=str(data.get("prose", "")),
            portals=int(data.get("portals", 0)),
            sources=[SourceRef.from_dict(s) for s in data.get("sources", [])],
            timeline=[TimelinePoint.from_dict(t) for t in data.get("timeline", [])],
            terkait_tickers=[str(t) for t in data.get("terkait_tickers", [])],
            is_arc=bool(data.get("is_arc", False)),
            what=str(data.get("what", "")),
            why_it_matters=str(data.get("why_it_matters", "")),
            watch_next=str(data.get("watch_next", "")),
        )


@dataclass
class QuickHit:
    id: int
    topic: str
    section_short: str
    text: str
    guaranteed: bool = False
    source_url: str = ""
    source_name: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> "QuickHit":
        return cls(
            id=int(data["id"]),
            topic=str(data["topic"]),
            section_short=str(data["section_short"]),
            text=str(data["text"]),
            guaranteed=bool(data.get("guaranteed", False)),
            source_url=str(data.get("source_url", "")),
            source_name=str(data.get("source_name", "")),
        )


@dataclass
class EditionDoc:
    date: str
    title: str
    dateline: str
    sixty_seconds: List[str] = field(default_factory=list)
    market_strip: List[MarketTicker] = field(default_factory=list)
    lead_stories: List[LeadStory] = field(default_factory=list)
    quick_hits: List[QuickHit] = field(default_factory=list)
    article_count: int = 0
    outlet_count: int = 0
    digest_stories: int = 0
    unsummarized: int = 0
    editor_fallback: bool = False
    arcs_enabled: bool = False
    degraded_notice: str = ""
    footer: str = ""
    format: str = "v1"
    schema_version: str = SCHEMA_VERSION
    hook: str = ""
    stat_of_day: str = ""

    def to_dict(self) -> dict:
        data = asdict(self)
        if not data["market_strip"]:
            del data["market_strip"]    # SYS-348: an edition without a strip does not mention one (`from_dict` defaults to [])
        return data

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_dict(cls, data: dict) -> "EditionDoc":
        if not isinstance(data, dict):
            raise ValueError("EditionDoc payload must be a JSON object")
        return cls(
            date=str(data["date"]),
            title=str(data["title"]),
            dateline=str(data["dateline"]),
            sixty_seconds=[str(s) for s in data.get("sixty_seconds", [])],
            market_strip=[MarketTicker.from_dict(t) for t in data.get("market_strip", [])],
            lead_stories=[LeadStory.from_dict(s) for s in data.get("lead_stories", [])],
            quick_hits=[QuickHit.from_dict(q) for q in data.get("quick_hits", [])],
            article_count=int(data.get("article_count", 0)),
            outlet_count=int(data.get("outlet_count", 0)),
            digest_stories=int(data.get("digest_stories", 0)),
            unsummarized=int(data.get("unsummarized", 0)),
            editor_fallback=bool(data.get("editor_fallback", False)),
            arcs_enabled=bool(data.get("arcs_enabled", False)),
            degraded_notice=str(data.get("degraded_notice", "")),
            footer=str(data.get("footer", "")),
            format=str(data.get("format", "v1")),
            schema_version=str(data.get("schema_version", SCHEMA_VERSION)),
            hook=str(data.get("hook", "")),
            stat_of_day=str(data.get("stat_of_day", "")),
        )

    @classmethod
    def from_json(cls, raw: str) -> "EditionDoc":
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid EditionDoc JSON: {exc}") from exc
        return cls.from_dict(data)


def to_json(doc: EditionDoc, indent: int = 2) -> str:
    return doc.to_json(indent=indent)


def from_json(raw: str) -> EditionDoc:
    return EditionDoc.from_json(raw)
