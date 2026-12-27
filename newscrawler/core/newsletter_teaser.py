"""OPS-84 (#668): Telegram HTML and WhatsApp Markdown teaser renderers over EditionDoc.

Each teaser stays <= 4,096 characters and includes:
- Header (title + dateline)
- 1-line hook
- Compact Papan Pasar summary
- 3-4 lead story bullets
- Web edition URL
"""
from html import escape as html_escape
import re
from typing import List

from newscrawler.core import newsletter_copy as copy
from newscrawler.core import public_safe
from newscrawler.core.newsletter_schema import EditionDoc, MarketTicker

TEASER_MAX_CHARS = 4096
TEASER_MAX_LEADS = 4

_WS = re.compile(r"\s+")
_WA_SPECIAL = re.compile(r"([*_~`])")


def _one_line(text: str) -> str:
    return _WS.sub(" ", str(text or "")).strip()


def _truncate(text: str, limit: int) -> str:
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    if limit <= 1:
        return text[:limit]
    return text[: limit - 1].rstrip() + "…"


def _escape_md(text: str) -> str:
    """Escape WhatsApp/Markdown formatting control characters in dynamic text."""
    return _WA_SPECIAL.sub(r"\\\1", text)


def _hook_text(doc: EditionDoc) -> str:
    if getattr(doc, "hook", ""):
        return _one_line(doc.hook)
    if doc.sixty_seconds:
        return _one_line(doc.sixty_seconds[0])
    if doc.lead_stories:
        return _one_line(doc.lead_stories[0].judul or doc.lead_stories[0].inti)
    return ""


def _direction_marker(direction: str) -> str:
    d = (direction or "").strip().lower()
    if d == "up":
        return "▲ "
    if d == "down":
        return "▼ "
    return ""


def _market_summary_raw(tickers: List[MarketTicker]) -> str:
    parts = []
    for t in tickers:
        label = _one_line(t.label or t.symbol)
        val = _one_line(t.value)
        chg = _one_line(t.change)
        piece = f"{label} {val}" if val else label
        if chg:
            marker = "" if chg.startswith(("▲", "▼", "+", "-")) else _direction_marker(t.direction)
            piece += f" ({marker}{chg})"
        if piece:
            parts.append(piece)
    return " · ".join(parts)


def _lead_texts(doc: EditionDoc) -> List[str]:
    out = []
    for story in doc.lead_stories[:TEASER_MAX_LEADS]:
        title = _one_line(story.judul)
        if title:
            out.append(title)
    return out


def _assemble_telegram(
    header: str,
    hook: str,
    market: str,
    leads: List[str],
    web_url: str,
    stat: str = "",
) -> str:
    lines = [header]
    if hook:
        lines += ["", f"<i>{html_escape(hook, quote=False)}</i>"]
    if market:
        lines += ["", f"<b>{html_escape(copy.MARKET_STRIP, quote=False)}:</b> {html_escape(market, quote=False)}"]
    if stat:
        lines += ["", f"<b>{html_escape(copy.STAT_OF_DAY, quote=False)}:</b> {html_escape(stat, quote=False)}"]
    if leads:
        lines += ["", f"<b>{html_escape(copy.TOP_STORIES, quote=False)}</b>"]
        lines.extend(f"• {html_escape(item, quote=False)}" for item in leads)
    if web_url:
        href = html_escape(web_url, quote=True)
        label = html_escape(web_url, quote=False)
        lines += ["", f'Baca edisi lengkap: <a href="{href}">{label}</a>']
    return "\n".join(lines)


def _assemble_whatsapp(
    header: str,
    hook: str,
    market: str,
    leads: List[str],
    web_url: str,
    stat: str = "",
) -> str:
    lines = [header]
    if hook:
        lines += ["", f"_{_escape_md(hook)}_"]
    if market:
        lines += ["", f"*{copy.MARKET_STRIP}:* {_escape_md(market)}"]
    if stat:
        lines += ["", f"*{copy.STAT_OF_DAY}:* {_escape_md(stat)}"]
    if leads:
        lines.append("")
        lines.extend(f"• {_escape_md(item)}" for item in leads)
    if web_url:
        lines += ["", f"Baca edisi lengkap: {web_url}"]
    return "\n".join(lines)


def _fit_teaser(
    assembler,
    header: str,
    hook: str,
    market: str,
    leads: List[str],
    web_url: str,
    stat: str = "",
    max_chars: int = TEASER_MAX_CHARS,
) -> str:
    text = assembler(header, hook, market, leads, web_url, stat)
    if len(text) <= max_chars:
        return text

    for lead_cap, hook_cap, market_cap, stat_cap in (
        (220, 260, 280, 180),
        (140, 180, 200, 120),
        (90, 120, 140, 80),
        (50, 80, 100, 0),
    ):
        trimmed_leads = [_truncate(item, lead_cap) for item in leads]
        trimmed_hook = _truncate(hook, hook_cap)
        trimmed_market = _truncate(market, market_cap)
        trimmed_stat = _truncate(stat, stat_cap) if stat_cap else ""
        text = assembler(header, trimmed_hook, trimmed_market, trimmed_leads, web_url, trimmed_stat)
        if len(text) <= max_chars:
            return text

    text = assembler(header, "", "", [], web_url, "")
    if len(text) <= max_chars:
        return text
    return text[:max_chars]


def render_telegram_teaser(doc: EditionDoc, web_url: str = "") -> str:
    """Render a Telegram HTML teaser card (<= 4,096 chars, HTML-escaped)."""
    doc = public_safe.reorder_edition_doc(public_safe.scrub_if_public(doc))    # SYS-348, OPS-98
    title = html_escape(_one_line(doc.title or copy.TITLE), quote=False)
    dateline = html_escape(_one_line(doc.dateline), quote=False)
    header = f"<b>{title}</b> · {dateline}" if dateline else f"<b>{title}</b>"
    hook = _hook_text(doc)
    market = _market_summary_raw(doc.market_strip)
    stat = _one_line(getattr(doc, "stat_of_day", ""))
    leads = _lead_texts(doc)
    return _fit_teaser(_assemble_telegram, header, hook, market, leads, (web_url or "").strip(), stat)


def render_whatsapp_teaser(doc: EditionDoc, web_url: str = "") -> str:
    """Render a WhatsApp Markdown teaser card (<= 4,096 chars, Markdown-escaped)."""
    doc = public_safe.reorder_edition_doc(public_safe.scrub_if_public(doc))    # SYS-348, OPS-98
    title = _escape_md(_one_line(doc.title or copy.TITLE))
    dateline = _escape_md(_one_line(doc.dateline))
    header = f"*{title}* · {dateline}" if dateline else f"*{title}*"
    hook = _hook_text(doc)
    market = _market_summary_raw(doc.market_strip)
    stat = _one_line(getattr(doc, "stat_of_day", ""))
    leads = _lead_texts(doc)
    return _fit_teaser(_assemble_whatsapp, header, hook, market, leads, (web_url or "").strip(), stat)
