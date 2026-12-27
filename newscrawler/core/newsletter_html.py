"""OPS-84 (#668): Responsive inline-CSS HTML email renderer over EditionDoc (SYS-310).

Uses the owner-locked Coastal Sky & Sunlit Butter pastel palette:
- Powder-sky masthead: #E5F2FB
- Warm milk paper:     #FCFDFE
- Ocean navy ink:      #162A3D
- Sunlit coral accent: #D97736
- Lemon-butter strip:  #FFF9EA
- Seafoam mint accent: #E8F7F2

Self-contained table-based HTML with inline CSS and zero external stylesheet
or font dependencies. All dynamic text and URLs are HTML-escaped.
"""
from html import escape
from typing import List

from newscrawler.core import newsletter_copy as copy
from newscrawler.core import public_safe
from newscrawler.core.newsletter_schema import EditionDoc, LeadStory, MarketTicker, QuickHit

# Coastal Sky & Sunlit Butter palette tokens
MASTHEAD_BG = "#E5F2FB"
PAPER_BG = "#FCFDFE"
INK_COLOR = "#162A3D"
ACCENT_COLOR = "#D97736"
MARKET_BG = "#FFF9EA"
MINT_BG = "#E8F7F2"

_MUTED_INK = "#455A6E"
_BORDER_COLOR = "#D6E4EE"
_UP_COLOR = "#1B7A4E"
_DOWN_COLOR = "#B83B2A"
_FONT_STACK = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


def _esc(text: str) -> str:
    return escape(str(text or ""), quote=True)


def _safe_url(url: str) -> str:
    """Allow http(s) and root-relative URLs; reject javascript:/data: schemes."""
    raw = (url or "").strip()
    if raw.startswith(("https://", "http://", "/")):
        return _esc(raw)
    return ""


def _direction_style(direction: str) -> str:
    d = (direction or "").strip().lower()
    if d == "up":
        return _UP_COLOR
    if d == "down":
        return _DOWN_COLOR
    return _MUTED_INK


def _direction_arrow(direction: str) -> str:
    d = (direction or "").strip().lower()
    if d == "up":
        return "▲"
    if d == "down":
        return "▼"
    return "•"


def _render_sixty_seconds(items: List[str]) -> str:
    if not items:
        return ""
    rows = "".join(
        f'<tr><td style="padding:4px 0;font-size:14px;line-height:1.5;color:{INK_COLOR};">'
        f'<span style="color:{ACCENT_COLOR};font-weight:700;">&#8226;</span> {_esc(item)}'
        f"</td></tr>"
        for item in items
    )
    return (
        f'<tr><td style="padding:16px 24px 8px 24px;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="background-color:{MINT_BG};border-radius:8px;border:1px solid {_BORDER_COLOR};">'
        f'<tr><td style="padding:14px 16px;">'
        f'<div style="font-size:12px;font-weight:700;letter-spacing:0.6px;text-transform:uppercase;'
        f'color:{INK_COLOR};margin:0 0 8px 0;">{_esc(copy.SIXTY_SECONDS)}</div>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{rows}</table>'
        f"</td></tr></table></td></tr>"
    )


def _render_market_strip(tickers: List[MarketTicker]) -> str:
    if not tickers:
        return ""
    cells = []
    for ticker in tickers:
        label = _esc(ticker.label or ticker.symbol)
        value = _esc(ticker.value)
        change = _esc(ticker.change)
        color = _direction_style(ticker.direction)
        arrow = _direction_arrow(ticker.direction)
        href = _safe_url(ticker.source_url)
        label_html = (
            f'<a href="{href}" style="color:{_MUTED_INK};text-decoration:none;font-weight:700;">{label}</a>'
            if href
            else f'<span style="color:{_MUTED_INK};font-weight:700;">{label}</span>'
        )
        change_html = (
            f'<div style="font-size:12px;font-weight:600;color:{color};margin-top:2px;">{arrow} {change}</div>'
            if change
            else ""
        )
        cells.append(
            f'<td style="padding:8px 10px;vertical-align:top;border-right:1px solid #EFE4C4;">'
            f'<div style="font-size:11px;letter-spacing:0.4px;text-transform:uppercase;">{label_html}</div>'
            f'<div style="font-size:15px;font-weight:700;color:{INK_COLOR};margin-top:2px;">{value}</div>'
            f"{change_html}"
            f"</td>"
        )
    return (
        f'<tr><td style="padding:12px 24px;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="background-color:{MARKET_BG};border:1px solid #EFE4C4;border-radius:8px;">'
        f'<tr><td colspan="{len(cells)}" style="padding:10px 12px 4px 12px;font-size:12px;font-weight:700;'
        f'letter-spacing:0.6px;text-transform:uppercase;color:{INK_COLOR};">{_esc(copy.MARKET_STRIP)}</td></tr>'
        f'<tr>{"".join(cells)}</tr>'
        f"</table></td></tr>"
    )


def _render_sources(story: LeadStory) -> str:
    links = []
    for src in story.sources:
        href = _safe_url(src.url)
        outlet = _esc(src.outlet)
        if href:
            links.append(
                f'<a href="{href}" style="color:{ACCENT_COLOR};text-decoration:underline;font-weight:600;">'
                f"{outlet}</a>"
            )
        elif outlet:
            links.append(f'<span style="color:{_MUTED_INK};">{outlet}</span>')
    if not links:
        return ""
    return (
        f'<div style="font-size:13px;line-height:1.5;color:{_MUTED_INK};margin-top:8px;">'
        f'<strong>Sumber:</strong> {" &middot; ".join(links)}</div>'
    )


def _render_lead_story(story: LeadStory, index: int) -> str:
    section_pill = (
        f'<span style="display:inline-block;background-color:{MINT_BG};color:{INK_COLOR};'
        f'font-size:11px;font-weight:700;padding:2px 8px;border-radius:4px;text-transform:uppercase;">'
        f"{_esc(story.section_name)}</span>"
        if story.section_name
        else ""
    )
    portal_badge = (
        f' <span style="font-size:12px;color:{_MUTED_INK};">'
        f"{_esc(copy.REPORTED_BY.format(n=copy.angka(story.portals)))}</span>"
        if story.portals
        else ""
    )
    lead_href = _safe_url(story.sources[0].url) if story.sources else ""
    title_text = _esc(story.judul)
    title_html = (
        f'<a href="{lead_href}" style="color:{INK_COLOR};text-decoration:none;">{title_text}</a>'
        if lead_href
        else title_text
    )

    body_parts: List[str] = []
    if story.is_arc and story.prose:
        for para in story.prose.split("\n\n"):
            para = para.strip()
            if para:
                body_parts.append(
                    f'<p style="margin:8px 0 0 0;font-size:15px;line-height:1.6;color:{INK_COLOR};">'
                    f"{_esc(para)}</p>"
                )
    else:
        if story.inti:
            body_parts.append(
                f'<p style="margin:8px 0 0 0;font-size:15px;line-height:1.6;color:{INK_COLOR};">'
                f"{_esc(story.inti)}</p>"
            )
        if story.poin:
            bullet_rows = "".join(
                f'<li style="margin:4px 0;font-size:14px;line-height:1.55;color:{INK_COLOR};">{_esc(p)}</li>'
                for p in story.poin
            )
            body_parts.append(f'<ul style="margin:8px 0 0 18px;padding:0;">{bullet_rows}</ul>')
        if story.mengapa_penting:
            body_parts.append(
                f'<p style="margin:8px 0 0 0;font-size:14px;line-height:1.55;color:{INK_COLOR};">'
                f'<strong style="color:{ACCENT_COLOR};">{_esc(copy.WHY_IT_MATTERS)}</strong> '
                f"{_esc(story.mengapa_penting)}</p>"
            )

    if story.terkait_tickers:
        tickers_str = _esc(", ".join(story.terkait_tickers))
        body_parts.append(
            f'<p style="margin:6px 0 0 0;font-size:13px;line-height:1.5;color:{_MUTED_INK};">'
            f"<strong>{_esc(copy.GROUP_TERKAIT)}</strong> {tickers_str}</p>"
        )

    sources_html = _render_sources(story)
    border_top = f"border-top:1px solid {_BORDER_COLOR};" if index > 0 else ""

    return (
        f'<tr><td style="padding:16px 24px;{border_top}">'
        f'<div style="margin-bottom:6px;">{section_pill}{portal_badge}</div>'
        f'<h3 style="margin:0;font-size:18px;line-height:1.35;color:{INK_COLOR};font-weight:700;">'
        f"{title_html}</h3>"
        f'{"".join(body_parts)}'
        f"{sources_html}"
        f"</td></tr>"
    )


def _render_quick_hits(items: List[QuickHit]) -> str:
    if not items:
        return ""
    rows = []
    for item in items:
        href = _safe_url(item.source_url)
        link_suffix = (
            f' <a href="{href}" style="color:{ACCENT_COLOR};text-decoration:underline;font-size:12px;">'
            f"{_esc(item.source_name or 'Baca')} &rarr;</a>"
            if href
            else ""
        )
        prefix = (
            f'<strong style="color:{INK_COLOR};">{_esc(item.section_short)} &middot;</strong> '
            if item.section_short
            else ""
        )
        rows.append(
            f'<tr><td style="padding:6px 0;font-size:14px;line-height:1.5;color:{INK_COLOR};'
            f'border-bottom:1px solid {_BORDER_COLOR};">'
            f"{prefix}{_esc(item.text)}{link_suffix}</td></tr>"
        )
    return (
        f'<tr><td style="padding:16px 24px 8px 24px;">'
        f'<div style="font-size:13px;font-weight:700;letter-spacing:0.6px;text-transform:uppercase;'
        f'color:{INK_COLOR};border-bottom:2px solid {ACCENT_COLOR};padding-bottom:4px;margin-bottom:8px;">'
        f"{_esc(copy.AT_A_GLANCE)}</div>"
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(rows)}</table>'
        f"</td></tr>"
    )


def render_email_html(doc: EditionDoc, web_url: str = "") -> str:
    """Render an EditionDoc as a self-contained responsive inline-CSS HTML email."""
    doc = public_safe.reorder_edition_doc(public_safe.scrub_if_public(doc))    # SYS-348, OPS-98
    safe_web = _safe_url(web_url)
    degraded_html = (
        f'<tr><td style="padding:10px 24px 0 24px;">'
        f'<div style="background-color:{MARKET_BG};border-left:3px solid {ACCENT_COLOR};padding:8px 12px;'
        f'font-size:13px;color:{INK_COLOR};">{_esc(doc.degraded_notice)}</div></td></tr>'
        if doc.degraded_notice
        else ""
    )

    leads_header = (
        f'<tr><td style="padding:16px 24px 0 24px;">'
        f'<div style="font-size:13px;font-weight:700;letter-spacing:0.6px;text-transform:uppercase;'
        f'color:{INK_COLOR};border-bottom:2px solid {ACCENT_COLOR};padding-bottom:4px;">'
        f"{_esc(copy.TOP_STORIES)}</div></td></tr>"
        if doc.lead_stories
        else ""
    )
    leads_html = "".join(_render_lead_story(story, idx) for idx, story in enumerate(doc.lead_stories))

    cta_html = (
        f'<tr><td align="center" style="padding:20px 24px 12px 24px;">'
        f'<a href="{safe_web}" style="display:inline-block;background-color:{ACCENT_COLOR};'
        f'color:#FFFFFF;font-size:14px;font-weight:700;text-decoration:none;'
        f'padding:12px 24px;border-radius:6px;">Baca Edisi Web Lengkap &rarr;</a>'
        f"</td></tr>"
        if safe_web
        else ""
    )

    footer_text = _esc(doc.footer) if doc.footer else _esc(copy.TITLE)
    top_web_link = (
        f'<div style="margin-top:8px;"><a href="{safe_web}" '
        f'style="font-size:12px;font-weight:600;color:{ACCENT_COLOR};text-decoration:underline;">'
        f"Buka di web &rarr;</a></div>"
        if safe_web
        else ""
    )

    return (
        "<!DOCTYPE html>\n"
        '<html lang="id">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1.0">\n'
        f"<title>{_esc(doc.title)} &middot; {_esc(doc.dateline)}</title>\n"
        "</head>\n"
        f'<body style="margin:0;padding:0;background-color:{PAPER_BG};color:{INK_COLOR};'
        f'font-family:{_FONT_STACK};">\n'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="background-color:{PAPER_BG};padding:16px 8px;">\n'
        '<tr><td align="center">\n'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="max-width:640px;background-color:{PAPER_BG};border:1px solid {_BORDER_COLOR};'
        f'border-radius:10px;overflow:hidden;">\n'
        f'<tr><td style="background-color:{MASTHEAD_BG};padding:22px 24px;border-bottom:3px solid {ACCENT_COLOR};">\n'
        f'<h1 style="margin:0;font-size:24px;line-height:1.25;color:{INK_COLOR};">{_esc(doc.title)}</h1>\n'
        f'<div style="margin-top:4px;font-size:14px;color:{_MUTED_INK};">{_esc(doc.dateline)}</div>\n'
        f"{top_web_link}"
        "</td></tr>\n"
        f"{degraded_html}"
        f"{_render_sixty_seconds(doc.sixty_seconds)}"
        f"{_render_market_strip(doc.market_strip)}"
        f"{leads_header}"
        f"{leads_html}"
        f"{_render_quick_hits(doc.quick_hits)}"
        f"{cta_html}"
        f'<tr><td style="padding:16px 24px 20px 24px;border-top:1px solid {_BORDER_COLOR};'
        f'background-color:{PAPER_BG};font-size:12px;line-height:1.5;color:{_MUTED_INK};">\n'
        f"{footer_text}\n"
        "</td></tr>\n"
        "</table>\n"
        "</td></tr>\n"
        "</table>\n"
        "</body>\n"
        "</html>\n"
    )
