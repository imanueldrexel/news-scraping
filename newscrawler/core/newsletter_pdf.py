"""OPS-40 (#235): render a digest (digests/YYYY-MM-DD.md) as a PDF; OPS-42 (#242):
render the 5-minute edition (digests/YYYY-MM-DD-ringkas.md) as a phone-sized PDF.

The input is the grammar the newsletter writes, nothing more general: `# title`,
`> ` lines, `---`, `## section`, `### story`, `- ` bullets, `**label:** ...`
lines, plain paragraphs, links `[label](url)` and `*italic*` notes. `parse`
turns it into blocks; `build_story` (A4 archive) and `build_edition_story`
(phone) lay the blocks out. Every line of the markdown ends up in the PDF; a
line the grammar does not know is printed as a paragraph, never dropped. Emoji
(the section headings carry them) have no glyph in the text font and are removed.

Page breaks (OPS-41 #238): in the A4 digest a whole story -- heading, summary,
bullets, source and link lines -- is one KeepTogether, so it moves to the next
page whole (only a story longer than a page is split), and a section heading
shares a KeepTogether with whatever follows it, so it never sits alone at a page
foot. On the phone page a story may continue on the next page, but only after
its title and first sentence, and never leaving its 'Baca di' line alone
(owner decision 2026-10-05, `_flow_phone_story`).
"""
import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import List, Optional, Union
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import HRFlowable, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table
from reportlab.platypus.flowables import KeepTogether

from newscrawler.core import newsletter_copy as copy
from newscrawler.core import public_safe
from newscrawler.core.newsletter_schema import EditionDoc, LeadStory, MarketTicker, QuickHit

# Dingbats, pictographs, variation selectors and joiners: none has a glyph in the body font.
# U+2192 (the "Baca di ... →" arrow) is kept: Arial and DejaVu both draw it.
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2190-\u2191\u2193-\u21FF\u2300-\u23FF\u2600-\u27BF\u2B00-\u2BFF"
                    "\uFE00-\uFE0F\u200D]")
_LINK = re.compile(r"\[([^\]]*)\]\((https?://[^)\s]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<![\w*])\*(?!\*)(.+?)(?<!\*)\*(?![\w*])")
_DATE_IN_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_REPORTED = re.compile(r"^\*\*" + re.escape(copy.REPORTED_BY).replace(r"\{n\}", r"(\d[\d.]*)") + r"\*\*\s*(?:·\s*)?")

LINK_COLOR = "#1a56b0"     # 7.0:1 on white
FOOTER_COLOR = "#666666"   # 5.7:1 on white (OPS-42: #777777 was 4.48:1, under WCAG AA)

# Fonts with the full Latin range, first found wins; reportlab's built-in Helvetica is the floor.
_FONT_CANDIDATES = (
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/ariali.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"),
)
_BODY_FONT = None


def _register_fonts():
    """(regular, bold, italic) font names; registered once."""
    global _BODY_FONT
    if _BODY_FONT:
        return _BODY_FONT
    for regular, bold, italic in _FONT_CANDIDATES:
        if all(os.path.exists(p) for p in (regular, bold, italic)):
            pdfmetrics.registerFont(TTFont("NewsBody", regular))
            pdfmetrics.registerFont(TTFont("NewsBody-Bold", bold))
            pdfmetrics.registerFont(TTFont("NewsBody-Italic", italic))
            pdfmetrics.registerFontFamily("NewsBody", normal="NewsBody", bold="NewsBody-Bold",
                                          italic="NewsBody-Italic", boldItalic="NewsBody-Bold")
            _BODY_FONT = ("NewsBody", "NewsBody-Bold", "NewsBody-Italic")
            return _BODY_FONT
    _BODY_FONT = ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique")
    return _BODY_FONT


def _drawable(text: str) -> str:
    """`text` with every character the body font has no glyph for (CJK, say) replaced by "?": a blank
    box on the page, in text a reader cannot search, would hide that something was there."""
    glyphs = getattr(getattr(pdfmetrics.getFont(_register_fonts()[0]), "face", None), "charToGlyph", None)
    if glyphs is None:   # built-in Helvetica: reportlab substitutes what it cannot encode
        return text
    return "".join(c if ord(c) in glyphs or c in "\t\n" else "?" for c in text)


def strip_emoji(text: str) -> str:
    return _EMOJI.sub("", text).strip()


def inline(text: str, link_color: str = LINK_COLOR) -> str:
    """Markdown inline (links, bold, italic) -> reportlab paragraph markup, text escaped."""
    tokens = []
    prefix = "XLNK"
    while prefix in text:
        prefix += "Z"

    def _stash_link(m):
        idx = len(tokens)
        href = escape(m.group(2), {'"': "&quot;"})
        label = _emphasis(m.group(1))
        tokens.append('<link href="%s" color="%s">%s</link>' % (href, link_color, label))
        return "%s%dX" % (prefix, idx)

    stashed = _LINK.sub(_stash_link, text)
    rendered = _emphasis(stashed)
    for idx, link_html in enumerate(tokens):
        rendered = rendered.replace("%s%dX" % (prefix, idx), link_html)
    return rendered


def _emphasis(text: str) -> str:
    text = escape(_drawable(_EMOJI.sub("", text)))   # not strip_emoji: the spaces around " · " are content
    text = _BOLD.sub(r"<b>\1</b>", text)
    return _ITALIC.sub(r"<i>\1</i>", text)


# ── Parsing ──────────────────────────────────────────────────────────────────

@dataclass
class Block:
    """One unit of the newsletter grammar. `kind` is title, quote, rule, section,
    story, bullets or para. A story's `items` are ("para", text), ("bullets",
    [text, ...]) and ("meta", text) in order; a top-level bullets block's
    `items` are its texts."""
    kind: str
    text: str = ""
    items: list = field(default_factory=list)


def parse(markdown: str) -> List[Block]:
    """The blocks of a newsletter, in the markdown's order. A `### ` heading
    opens a story that holds every following line up to the next heading,
    quote or `---`; outside a story, consecutive `- ` lines form one bullets
    block and anything else is a paragraph."""
    blocks: List[Block] = []
    story: Optional[Block] = None

    def close_story():
        nonlocal story
        if story is not None:
            blocks.append(story)
            story = None

    for raw in markdown.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.startswith("### "):
            close_story()
            story = Block("story", line[4:])
        elif line.startswith("## "):
            close_story()
            blocks.append(Block("section", line[3:]))
        elif line.startswith("# "):
            close_story()
            blocks.append(Block("title", line[2:]))
        elif line.startswith("> "):
            close_story()
            blocks.append(Block("quote", line[2:]))
        elif line.strip() == "---":
            close_story()
            blocks.append(Block("rule"))
        elif line.startswith("- "):
            target = story.items if story is not None else None
            if target is not None:
                if target and target[-1][0] == "bullets":
                    target[-1][1].append(line[2:])
                else:
                    target.append(("bullets", [line[2:]]))
            elif blocks and blocks[-1].kind == "bullets":
                blocks[-1].items.append(line[2:])
            else:
                blocks.append(Block("bullets", items=[line[2:]]))
        elif story is not None:
            story.items.append(("meta" if line.startswith("**") else "para", line))
        else:
            blocks.append(Block("para", line))
    close_story()
    return blocks


class _Flow:
    """The flowable list, holding a section heading back until the block after
    it arrives so the two share one KeepTogether (OPS-41)."""

    def __init__(self):
        self.flow, self.pending = [], []

    def hold(self, flowables):
        self.pending.extend(flowables)

    def keep(self, flowables):
        """One block that must not be split from its heading (if any)."""
        self.flow.append(KeepTogether(self.pending + list(flowables)))
        self.pending = []

    def free(self, flowables):
        """A block nothing needs to stay with; a held heading is released as is."""
        self.flow.extend(self.pending)
        self.pending = []
        self.flow.extend(flowables)

    def done(self):
        self.free([])
        return self.flow


def _bullet_list(texts, style, bullet_size=8):
    return ListFlowable([ListItem(Paragraph(inline(t), style), leftIndent=10) for t in texts],
                        bulletType="bullet", start="•", leftIndent=10, bulletFontSize=bullet_size)


# ── A4 archive (the full digest) ─────────────────────────────────────────────

def _styles():
    regular, bold, italic = _register_fonts()
    base = ParagraphStyle("base", fontName=regular, fontSize=9.5, leading=13, alignment=TA_LEFT)
    return {
        "title": ParagraphStyle("title", parent=base, fontName=bold, fontSize=20, leading=24, spaceAfter=4),
        "quote": ParagraphStyle("quote", parent=base, textColor=colors.HexColor("#555555"), spaceAfter=8),
        "section": ParagraphStyle("section", parent=base, fontName=bold, fontSize=14, leading=18, spaceBefore=10,
                                  spaceAfter=6, textColor=colors.HexColor("#0b3d7a")),
        "story": ParagraphStyle("story", parent=base, fontName=bold, fontSize=11, leading=14, spaceBefore=8,
                                spaceAfter=3),
        "bullet": ParagraphStyle("bullet", parent=base, spaceAfter=2),
        "meta": ParagraphStyle("meta", parent=base, fontSize=8.5, leading=11.5, textColor=colors.HexColor("#333333"),
                               spaceAfter=2),
        "para": base,
    }


def build_story(markdown: str):
    """The A4 flowables of one digest, in the markdown's order."""
    s = _styles()
    out = _Flow()
    for block in parse(markdown):
        if block.kind == "story":
            flowables = [Paragraph(inline(block.text), s["story"])]
            for kind, value in block.items:
                if kind == "bullets":
                    flowables.append(_bullet_list(value, s["bullet"]))
                else:   # source and link lines are small print; "Mengapa penting" is part of the summary
                    small = kind == "meta" and not value.startswith("**" + copy.WHY_IT_MATTERS)
                    flowables.append(Paragraph(inline(value), s["meta" if small else "para"]))
            out.keep(flowables)
        elif block.kind == "section":
            out.hold([Paragraph(inline(block.text), s["section"])])
        elif block.kind == "title":
            out.free([Paragraph(inline(block.text), s["title"])])
        elif block.kind == "quote":
            out.keep([Paragraph(inline(block.text), s["quote"])])
        elif block.kind == "rule":
            out.free([Spacer(1, 3), HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#bbbbbb"))])
        elif block.kind == "bullets":
            out.keep([_bullet_list(block.items, s["bullet"])])
        else:
            out.keep([Paragraph(inline(block.text), s["para"])])
    return out.done()


# ── Phone edition (OPS-42) ───────────────────────────────────────────────────

PHONE_PAGE = (105 * mm, 228 * mm)    # a phone's ~9:19.5 (owner decision 2026-10-05; the ticket said 190 mm)
PHONE_MARGIN = 10 * mm
PHONE_BODY_SIZE = 11.5
BAND_BG = "#e6eef8"
BOX_BG = "#f2f5f9"
ACCENT = "#0b3d7a"
TEXT_COLOR = "#1a1a1a"


def _phone_styles():
    regular, bold, italic = _register_fonts()
    body = ParagraphStyle("p_body", fontName=regular, fontSize=PHONE_BODY_SIZE, leading=16, alignment=TA_LEFT,
                          textColor=colors.HexColor(TEXT_COLOR), spaceAfter=4)
    return {
        "title": ParagraphStyle("p_title", parent=body, fontName=bold, fontSize=20, leading=24, spaceAfter=2),
        "quote": ParagraphStyle("p_quote", parent=body, fontSize=10.5, leading=14, spaceAfter=6,
                                textColor=colors.HexColor("#555555")),
        "band": ParagraphStyle("p_band", parent=body, fontName=bold, fontSize=10, leading=13, spaceBefore=10,
                               spaceAfter=8, textColor=colors.HexColor(ACCENT), backColor=colors.HexColor(BAND_BG),
                               borderPadding=(4, 4, 4, 4)),
        "box_head": ParagraphStyle("p_box_head", parent=body, fontName=bold, fontSize=12, leading=16, spaceAfter=4,
                                   textColor=colors.HexColor(ACCENT)),
        "story": ParagraphStyle("p_story", parent=body, fontName=bold, fontSize=14, leading=18, spaceBefore=8,
                                spaceAfter=4),
        "lead": ParagraphStyle("p_lead", parent=body, fontName=bold, fontSize=16, leading=20, spaceBefore=4,
                               spaceAfter=4),
        "body": body,
        "bullet": ParagraphStyle("p_bullet", parent=body, spaceAfter=3),
        "read": ParagraphStyle("p_read", parent=body, fontSize=10.5, leading=16, spaceBefore=2, spaceAfter=6),
        "glance": ParagraphStyle("p_glance", parent=body, fontSize=10.5, leading=14.5, spaceAfter=3),
        "small": ParagraphStyle("p_small", parent=body, fontSize=9, leading=12.5, textColor=colors.HexColor("#444444")),
    }


def _badge(n: str) -> str:
    """'Diberitakan N portal' as a tinted label after the title; its spaces do not
    break, so it moves to the next line whole instead of splitting."""
    label = escape(copy.REPORTED_BY.format(n=n)).replace(" ", "&nbsp;")
    return ' <font size="9" color="%s" backColor="%s">&nbsp;%s&nbsp;</font>' % (ACCENT, BAND_BG, label)


def _edition_story(block: Block, s: dict, lead: bool) -> list:
    """Title (linked) with the portal badge beside it, the summary, the bullets,
    'Mengapa penting', and one 'Baca di' link on a line of its own (a tap target)."""
    badge, rest = "", []
    for kind, value in block.items:
        reported = _REPORTED.match(value) if kind == "meta" else None
        if reported:
            badge = _badge(reported.group(1))
            tail = value[reported.end():].strip()
            if tail:
                rest.append(("read", tail))
        else:
            rest.append((kind, value))
    # The title links to the lead article in the text colour: the visible link is the
    # "Baca di ... →" line, marked by colour and the arrow, never colour alone (OPS-42).
    flowables = [Paragraph(inline(block.text, link_color=TEXT_COLOR) + badge, s["lead" if lead else "story"])]
    for kind, value in rest:
        if kind == "bullets":
            flowables.append(_bullet_list(value, s["bullet"], bullet_size=9))
        elif kind == "read":
            flowables.append(Paragraph(inline(value), s["read"]))
        else:   # the summary sentence and "Mengapa penting" are body text, not small print
            flowables.append(Paragraph(inline(value), s["body"]))
    return flowables


def _flow_phone_story(out: "_Flow", flowables: list) -> None:
    """Owner decision 2026-10-05 (OPS-42) & OPS-84 (#668): on the phone page a top
    story may run on to the next page -- keeping each whole left one story per page
    and large blank gaps on pages 1-4 for 3-4-flowable arc stories -- but never
    from a bare heading or into a bare link: the title stays with the first
    sentence (and with a section band before it), and for 4+-flowable stories the
    'Baca di' line stays with the line before it. Only a 1-2-flowable story is
    wrapped in one indivisible KeepTogether."""
    if len(flowables) <= 2:
        out.keep(flowables)
        return
    if len(flowables) == 3:
        out.keep(flowables[:2])
        out.free(flowables[2:])
        return
    out.keep(flowables[:2])
    out.free(flowables[2:-2])
    out.keep(flowables[-2:])


def build_edition_story(markdown: str):
    """The phone flowables of one 5-minute edition."""
    s = _phone_styles()
    out = _Flow()
    blocks = parse(markdown)
    section, first_in_section = "", False
    for i, block in enumerate(blocks):
        if block.kind == "section":
            section, first_in_section = strip_emoji(block.text), True
            boxed = section == copy.SIXTY_SECONDS and i + 1 < len(blocks) and blocks[i + 1].kind == "bullets"
            if not boxed:   # (a 60-second heading with no bullets is an ordinary band: never lost)
                out.hold([Paragraph(escape(_drawable(section.upper())), s["band"])])
        elif block.kind == "bullets" and section == copy.SIXTY_SECONDS and blocks[i - 1].kind == "section":
            # the heading and its sentences, drawn together as one tinted box
            box = Table([[[Paragraph(escape(_drawable(section)), s["box_head"]),
                           _bullet_list(block.items, s["body"], bullet_size=9)]]],
                        colWidths=[PHONE_PAGE[0] - 2 * PHONE_MARGIN])
            box.setStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(BOX_BG)),
                          ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                          ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)])
            out.keep([Spacer(1, 4), box, Spacer(1, 4)])
            section = ""
        elif block.kind == "story":
            _flow_phone_story(out, _edition_story(block, s, lead=first_in_section and section == copy.TOP_STORIES))
            first_in_section = False
        elif block.kind == "bullets":
            # one line at a time, so a long Sekilas list fills the page it starts on;
            # the first line keeps the band above it company
            lines = [_bullet_list([item], s["glance"], bullet_size=8) for item in block.items]
            out.keep(lines[:1])
            out.free(lines[1:])
        elif block.kind == "title":
            out.free([Paragraph(inline(block.text), s["title"])])
        elif block.kind == "quote":
            out.keep([Paragraph(inline(block.text), s["quote"])])
        elif block.kind == "rule":
            out.free([Spacer(1, 4), HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#bbbbbb")),
                      Spacer(1, 2)])
        else:
            out.keep([Paragraph(inline(block.text), s["small"])])
    return out.done()


# ── Rendering ────────────────────────────────────────────────────────────────

def date_of(markdown_path: str) -> Optional[date]:
    """The digest's date from its file name (YYYY-MM-DD.md, YYYY-MM-DD-ringkas.md), or None."""
    match = _DATE_IN_NAME.match(os.path.basename(markdown_path))
    if not match:
        return None
    try:
        return date.fromisoformat(match.group(1))
    except ValueError:
        return None


def footer_label(markdown_path: str) -> str:
    """'Rangkuman Berita · Minggu, 4 Okt 2026' (SYS-81: never the ISO date)."""
    d = date_of(markdown_path)
    return copy.caption(d) if d else copy.TITLE


def _numbered_canvas(label: str, page_width: float, right_margin: float):
    """A canvas that writes '<label> · page/total' at the foot of every page;
    the total is known only once every page is laid out, so pages are kept
    until save()."""
    class NumberedCanvas(pdfcanvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for state in self._pages:
                self.__dict__.update(state)
                self.saveState()
                self.setFont(_register_fonts()[0], 8)
                self.setFillColor(colors.HexColor(FOOTER_COLOR))
                self.drawRightString(page_width - right_margin, 6 * mm,
                                     _drawable("%s · %d/%d" % (label, self._pageNumber, total)))
                self.restoreState()
                super().showPage()
            super().save()
    return NumberedCanvas


def _build_pdf_atomic(pdf_path: str, label: str, flowables: list, pagesize, margins, canvasmaker) -> str:
    left, right, top, bottom = margins
    tmp = pdf_path + ".tmp"
    try:
        doc = SimpleDocTemplate(tmp, pagesize=pagesize, leftMargin=left, rightMargin=right, topMargin=top,
                                bottomMargin=bottom, title=label, author="NewsAggregator")
        doc.build(flowables, canvasmaker=canvasmaker)
        os.replace(tmp, pdf_path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return pdf_path


def _render(markdown_path: str, pdf_path: Optional[str], builder, pagesize, margins) -> str:
    """Write the PDF next to the markdown (or at `pdf_path`) and return its path.
    Written to a temporary name and renamed, so a failed render leaves no partial file."""
    public_safe.refuse_markdown_path(markdown_path)    # SYS-348: the markdown carries the market strip
    with open(markdown_path, encoding="utf-8") as f:
        markdown = f.read()
    pdf_path = pdf_path or os.path.splitext(markdown_path)[0] + ".pdf"
    label = footer_label(markdown_path)
    _, right, _, _ = margins
    return _build_pdf_atomic(
        pdf_path,
        label,
        builder(markdown),
        pagesize,
        margins,
        _numbered_canvas(label, pagesize[0], right),
    )


def render_digest_pdf(markdown_path: str, pdf_path: str = None) -> str:
    """The full digest as an A4 PDF (the archive)."""
    return _render(markdown_path, pdf_path, build_story, A4, (16 * mm, 16 * mm, 15 * mm, 16 * mm))


def render_edition_pdf(markdown_path: str, pdf_path: str = None) -> str:
    """The 5-minute edition as a narrow phone PDF (OPS-42)."""
    return _render(markdown_path, pdf_path, build_edition_story, PHONE_PAGE,
                   (PHONE_MARGIN, PHONE_MARGIN, PHONE_MARGIN, PHONE_MARGIN + 3 * mm))


# ── Coastal Sky & Sunlit Butter EditionDoc phone PDF (OPS-85) ────────────────

MASTHEAD_BG = "#E5F2FB"
PAPER_BG = "#FCFDFE"
INK_COLOR = "#162A3D"
CORAL_ACCENT = "#D97736"
MARKET_BG = "#FFF9EA"
MINT_BG = "#E8F7F2"

_COASTAL_MUTED = "#455A6E"
_COASTAL_BORDER = "#D6E4EE"
_COASTAL_MARKET_BORDER = "#EFE4C4"
_COASTAL_UP = "#1B7A4E"
_COASTAL_DOWN = "#B83B2A"
_COASTAL_MARGIN = 8 * mm
_COASTAL_BOTTOM = 11 * mm
_COASTAL_CONTENT_W = PHONE_PAGE[0] - 2 * _COASTAL_MARGIN


def _esc_pdf(text: str) -> str:
    return escape(_drawable(_EMOJI.sub("", str(text or ""))))


def _safe_href(url: str) -> str:
    raw = (url or "").strip()
    if raw.startswith(("https://", "http://")):
        return escape(raw, {'"': "&quot;"})
    return ""


def _coastal_styles() -> dict:
    regular, bold, italic = _register_fonts()
    ink = colors.HexColor(INK_COLOR)
    muted = colors.HexColor(_COASTAL_MUTED)
    coral = colors.HexColor(CORAL_ACCENT)
    body = ParagraphStyle(
        "c_body",
        fontName=regular,
        fontSize=10.0,
        leading=14.0,
        alignment=TA_LEFT,
        textColor=ink,
        spaceAfter=4,
    )
    return {
        "eyebrow": ParagraphStyle("c_eyebrow", parent=body, fontName=bold, fontSize=7.5, leading=10,
                                  textColor=coral, spaceAfter=2),
        "masthead_title": ParagraphStyle("c_mtitle", parent=body, fontName=bold, fontSize=18, leading=21.5,
                                         textColor=ink, spaceAfter=2),
        "masthead_date": ParagraphStyle("c_mdate", parent=body, fontSize=9.0, leading=12,
                                        textColor=muted, spaceAfter=0),
        "masthead_hook": ParagraphStyle("c_mhook", parent=body, fontName=italic, fontSize=9.5, leading=13,
                                        textColor=ink, spaceBefore=5, spaceAfter=0),
        "notice": ParagraphStyle("c_notice", parent=body, fontSize=8.5, leading=11.5, textColor=ink, spaceAfter=0),
        "card_label": ParagraphStyle("c_card_label", parent=body, fontName=bold, fontSize=8.0, leading=10.5,
                                     textColor=coral, spaceAfter=3),
        "ticker_label": ParagraphStyle("c_tlabel", parent=body, fontName=bold, fontSize=7.5, leading=9.5,
                                       textColor=muted, spaceAfter=1),
        "ticker_val": ParagraphStyle("c_tval", parent=body, fontName=bold, fontSize=10.5, leading=13,
                                     textColor=ink, spaceAfter=1),
        "ticker_chg": ParagraphStyle("c_tchg", parent=body, fontName=bold, fontSize=8.0, leading=10,
                                     textColor=muted, spaceAfter=0),
        "stat_text": ParagraphStyle("c_stat", parent=body, fontName=bold, fontSize=10.0, leading=13.5,
                                    textColor=ink, spaceAfter=0),
        "box_head": ParagraphStyle("c_box_head", parent=body, fontName=bold, fontSize=10.5, leading=13.5,
                                   textColor=ink, spaceAfter=4),
        "sixty_item": ParagraphStyle("c_sixty", parent=body, fontSize=9.5, leading=13.0, textColor=ink,
                                     leftIndent=9, firstLineIndent=-9, spaceAfter=3),
        "section_head": ParagraphStyle("c_sec_head", parent=body, fontName=bold, fontSize=8.5, leading=11,
                                       textColor=coral, spaceBefore=8, spaceAfter=2),
        "story_meta": ParagraphStyle("c_smeta", parent=body, fontSize=8.0, leading=11, textColor=muted,
                                     spaceBefore=4, spaceAfter=2),
        "lead_title": ParagraphStyle("c_ltitle", parent=body, fontName=bold, fontSize=13.5, leading=17,
                                     textColor=ink, spaceAfter=4),
        "story_title": ParagraphStyle("c_stitle", parent=body, fontName=bold, fontSize=12.5, leading=16,
                                      textColor=ink, spaceAfter=4),
        "body": body,
        "bullet": ParagraphStyle("c_bullet", parent=body, fontSize=9.5, leading=13.2, textColor=ink,
                                 leftIndent=9, firstLineIndent=-9, spaceAfter=3),
        "callout": ParagraphStyle("c_callout", parent=body, fontSize=9.2, leading=12.8, textColor=ink, spaceAfter=0),
        "sources": ParagraphStyle("c_sources", parent=body, fontSize=8.5, leading=12, textColor=muted,
                                  spaceBefore=3, spaceAfter=4),
        "glance": ParagraphStyle("c_glance", parent=body, fontSize=9.0, leading=12.2, textColor=ink,
                                 leftIndent=8, firstLineIndent=-8, spaceAfter=3),
        "footer": ParagraphStyle("c_footer", parent=body, fontSize=8.0, leading=11.0, textColor=muted,
                                 spaceBefore=4, spaceAfter=0),
    }


def _coastal_masthead(doc: EditionDoc, s: dict) -> Table:
    rows = [
        Paragraph("EDISI 5 MENIT", s["eyebrow"]),
        Paragraph(_esc_pdf(doc.title or copy.TITLE), s["masthead_title"]),
    ]
    if doc.dateline:
        rows.append(Paragraph(_esc_pdf(doc.dateline), s["masthead_date"]))
    if doc.hook:
        rows.append(Paragraph(_esc_pdf(doc.hook), s["masthead_hook"]))
    card = Table([[rows]], colWidths=[_COASTAL_CONTENT_W])
    card.setStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(MASTHEAD_BG)),
        ("LINEABOVE", (0, 0), (-1, 0), 3.0, colors.HexColor(CORAL_ACCENT)),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, colors.HexColor(_COASTAL_BORDER)),
        ("LINEBEFORE", (0, 0), (0, -1), 0.5, colors.HexColor(_COASTAL_BORDER)),
        ("LINEAFTER", (-1, 0), (-1, -1), 0.5, colors.HexColor(_COASTAL_BORDER)),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ])
    return card


def _coastal_market_card(tickers: List[MarketTicker], s: dict) -> Table:
    col_w = _COASTAL_CONTENT_W / 2.0

    def _cell(ticker: MarketTicker) -> list:
        label = _esc_pdf((ticker.label or ticker.symbol).upper())
        href = _safe_href(ticker.source_url)
        label_markup = (
            '<link href="%s" color="%s">%s</link>' % (href, _COASTAL_MUTED, label)
            if href else label
        )
        items = [
            Paragraph(label_markup, s["ticker_label"]),
            Paragraph(_esc_pdf(ticker.value), s["ticker_val"]),
        ]
        if ticker.change:
            direction = (ticker.direction or "").strip().lower()
            if direction == "up":
                arrow, col = "▲ ", _COASTAL_UP
            elif direction == "down":
                arrow, col = "▼ ", _COASTAL_DOWN
            else:
                arrow, col = "", _COASTAL_MUTED
            chg_text = _esc_pdf(ticker.change)
            items.append(Paragraph('<font color="%s">%s%s</font>' % (col, arrow, chg_text), s["ticker_chg"]))
        return items

    rows = [[Paragraph(_esc_pdf(copy.MARKET_STRIP.upper()), s["card_label"]), ""]]
    for idx in range(0, len(tickers), 2):
        left = _cell(tickers[idx])
        right = _cell(tickers[idx + 1]) if idx + 1 < len(tickers) else ""
        rows.append([left, right])

    tbl = Table(rows, colWidths=[col_w, col_w])
    style = [
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(MARKET_BG)),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor(_COASTAL_MARKET_BORDER)),
        ("SPAN", (0, 0), (1, 0)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, 0), 7),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
        ("TOPPADDING", (0, 1), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 6),
    ]
    if len(rows) > 1:
        style.append(("LINEAFTER", (0, 1), (0, -1), 0.5, colors.HexColor(_COASTAL_MARKET_BORDER)))
    for r in range(2, len(rows)):
        style.append(("LINEABOVE", (0, r), (-1, r), 0.5, colors.HexColor(_COASTAL_MARKET_BORDER)))
    tbl.setStyle(style)
    return tbl


def _coastal_stat_card(stat: str, s: dict) -> Table:
    content = [
        Paragraph(_esc_pdf(copy.STAT_OF_DAY.upper()), s["card_label"]),
        Paragraph(_esc_pdf(stat), s["stat_text"]),
    ]
    card = Table([[content]], colWidths=[_COASTAL_CONTENT_W])
    card.setStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(MINT_BG)),
        ("LINEBEFORE", (0, 0), (0, -1), 3.0, colors.HexColor(CORAL_ACCENT)),
        ("LINEABOVE", (0, 0), (-1, 0), 0.5, colors.HexColor(_COASTAL_BORDER)),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, colors.HexColor(_COASTAL_BORDER)),
        ("LINEAFTER", (-1, 0), (-1, -1), 0.5, colors.HexColor(_COASTAL_BORDER)),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ])
    return card


def _coastal_sixty_card(items: List[str], s: dict) -> Table:
    rows = [Paragraph(_esc_pdf(copy.SIXTY_SECONDS), s["box_head"])]
    for item in items:
        rows.append(
            Paragraph('<font color="%s">•</font> %s' % (CORAL_ACCENT, _esc_pdf(item)), s["sixty_item"])
        )
    card = Table([[rows]], colWidths=[_COASTAL_CONTENT_W])
    card.setStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFFFFF")),
        ("LINEBEFORE", (0, 0), (0, -1), 2.5, colors.HexColor(INK_COLOR)),
        ("LINEABOVE", (0, 0), (-1, 0), 0.6, colors.HexColor(_COASTAL_BORDER)),
        ("LINEBELOW", (0, -1), (-1, -1), 0.6, colors.HexColor(_COASTAL_BORDER)),
        ("LINEAFTER", (-1, 0), (-1, -1), 0.6, colors.HexColor(_COASTAL_BORDER)),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ])
    return card


def _coastal_section_header(title: str, s: dict) -> list:
    return [
        Paragraph(_esc_pdf(title.upper()), s["section_head"]),
        HRFlowable(width="100%", thickness=1.4, color=colors.HexColor(CORAL_ACCENT), spaceBefore=0, spaceAfter=5),
    ]


def _coastal_callout(label: str, text: str, s: dict, bg: str = MINT_BG) -> Table:
    markup = '<font color="%s"><b>%s</b></font> %s' % (CORAL_ACCENT, _esc_pdf(label), _esc_pdf(text))
    tbl = Table([[Paragraph(markup, s["callout"])]], colWidths=[_COASTAL_CONTENT_W])
    tbl.setStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg)),
        ("LINEBEFORE", (0, 0), (0, -1), 2.0, colors.HexColor(CORAL_ACCENT)),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ])
    return tbl


def _coastal_lead_flowables(story: LeadStory, s: dict, is_first: bool) -> list:
    flowables = []
    meta_parts = []
    if story.section_name:
        pill = _esc_pdf(story.section_name.upper()).replace(" ", "&nbsp;")
        meta_parts.append(
            '<font size="7.5" color="%s" backColor="%s"><b>&nbsp;%s&nbsp;</b></font>'
            % (INK_COLOR, MINT_BG, pill)
        )
    if story.portals:
        portal_text = _esc_pdf(copy.REPORTED_BY.format(n=copy.angka(story.portals)))
        meta_parts.append('<font size="8" color="%s">%s</font>' % (_COASTAL_MUTED, portal_text))
    if meta_parts:
        flowables.append(Paragraph(" &nbsp;·&nbsp; ".join(meta_parts), s["story_meta"]))

    lead_href = _safe_href(story.sources[0].url) if story.sources else ""
    title_txt = _esc_pdf(story.judul)
    title_markup = (
        '<link href="%s" color="%s">%s</link>' % (lead_href, INK_COLOR, title_txt)
        if lead_href else title_txt
    )
    flowables.append(Paragraph(title_markup, s["lead_title"] if is_first else s["story_title"]))

    why_text = story.mengapa_penting or story.why_it_matters

    if story.is_arc and story.prose:
        prose_body = story.prose.strip()
        for extracted in (why_text, story.watch_next):
            frag = (extracted or "").strip()
            if frag and frag in prose_body:
                prose_body = prose_body.replace(frag, "")
        for para in prose_body.split("\n\n"):
            para = " ".join(para.split())
            if para:
                flowables.append(Paragraph(_esc_pdf(para), s["body"]))
    else:
        if story.inti:
            flowables.append(Paragraph(_esc_pdf(story.inti), s["body"]))
        for p in story.poin:
            flowables.append(
                Paragraph('<font color="%s">•</font> %s' % (CORAL_ACCENT, _esc_pdf(p)), s["bullet"])
            )

    if why_text:
        flowables.append(Spacer(1, 2))
        flowables.append(_coastal_callout(copy.WHY_IT_MATTERS, why_text, s, bg=MINT_BG))

    if story.watch_next:
        flowables.append(Spacer(1, 3))
        flowables.append(_coastal_callout(copy.WATCH_NEXT, story.watch_next, s, bg=MARKET_BG))

    if story.terkait_tickers:
        tickers = _esc_pdf(", ".join(story.terkait_tickers))
        flowables.append(
            Paragraph("<b>%s</b> %s" % (_esc_pdf(copy.GROUP_TERKAIT), tickers), s["sources"])
        )

    src_links = []
    for src in story.sources:
        href = _safe_href(src.url)
        outlet = _esc_pdf(src.outlet)
        if href and outlet:
            src_links.append('<link href="%s" color="%s">%s</link>' % (href, LINK_COLOR, outlet))
        elif outlet:
            src_links.append(outlet)
    if src_links:
        flowables.append(
            Paragraph("<b>%s</b> %s" % (_esc_pdf(copy.SOURCES_LABEL), " · ".join(src_links)), s["sources"])
        )

    return flowables


def _coastal_quick_hit(item: QuickHit, s: dict) -> Paragraph:
    prefix = "<b>%s ·</b> " % _esc_pdf(item.section_short) if item.section_short else ""
    href = _safe_href(item.source_url)
    suffix = (
        ' <link href="%s" color="%s">%s&nbsp;→</link>' % (href, LINK_COLOR, _esc_pdf(item.source_name or "Baca"))
        if href else ""
    )
    return Paragraph('<font color="%s">•</font> %s%s%s' % (CORAL_ACCENT, prefix, _esc_pdf(item.text), suffix),
                     s["glance"])


def build_edition_doc_story(doc: EditionDoc) -> list:
    """Build Coastal Sky & Sunlit Butter phone PDF flowables directly from EditionDoc."""
    s = _coastal_styles()
    out = _Flow()

    out.free([_coastal_masthead(doc, s), Spacer(1, 6)])

    if doc.degraded_notice:
        notice_tbl = Table([[Paragraph(_esc_pdf(doc.degraded_notice), s["notice"])]], colWidths=[_COASTAL_CONTENT_W])
        notice_tbl.setStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(MARKET_BG)),
            ("LINEBEFORE", (0, 0), (0, -1), 2.5, colors.HexColor(CORAL_ACCENT)),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ])
        out.free([notice_tbl, Spacer(1, 5)])

    if doc.market_strip:
        out.keep([_coastal_market_card(doc.market_strip, s), Spacer(1, 6)])

    if doc.stat_of_day:
        out.keep([_coastal_stat_card(doc.stat_of_day, s), Spacer(1, 6)])

    if doc.sixty_seconds:
        out.keep([_coastal_sixty_card(doc.sixty_seconds, s), Spacer(1, 4)])

    if doc.lead_stories:
        out.hold(_coastal_section_header(copy.TOP_STORIES, s))
        for idx, story in enumerate(doc.lead_stories):
            if idx > 0:
                out.free([HRFlowable(width="100%", thickness=0.5, color=colors.HexColor(_COASTAL_BORDER),
                                     spaceBefore=3, spaceAfter=3)])
            story_flow = _coastal_lead_flowables(story, s, is_first=(idx == 0))
            if len(story_flow) <= 3:
                out.keep(story_flow)
            else:
                head_n = 3 if story.section_name or story.portals else 2
                head_n = min(head_n, len(story_flow) - 1)
                out.keep(story_flow[:head_n])
                middle = story_flow[head_n:-2]
                tail = story_flow[-2:] if len(story_flow) - head_n >= 2 else story_flow[head_n:]
                if middle:
                    out.free(middle)
                out.keep(tail)

    footer_flow = []
    if doc.footer:
        footer_flow = [
            Spacer(1, 4),
            HRFlowable(width="100%", thickness=0.6, color=colors.HexColor(_COASTAL_BORDER),
                       spaceBefore=2, spaceAfter=3),
            Paragraph(_esc_pdf(doc.footer), s["footer"]),
        ]

    if doc.quick_hits:
        out.hold(_coastal_section_header(copy.AT_A_GLANCE, s))
        hits = [_coastal_quick_hit(item, s) for item in doc.quick_hits]
        if len(hits) <= 2:
            out.keep(hits + footer_flow)
        else:
            out.keep(hits[:1])
            if len(hits) > 3:
                out.free(hits[1:-2])
            out.keep(hits[-2:] + footer_flow)
    elif footer_flow:
        if out.flow and isinstance(out.flow[-1], KeepTogether):
            out.flow[-1] = KeepTogether(list(out.flow[-1]._content) + footer_flow)
        else:
            out.keep(footer_flow)

    return out.done()


def _coastal_canvas(label: str, page_width: float, page_height: float, right_margin: float):
    class CoastalNumberedCanvas(pdfcanvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pages = []
            self._paint_paper_bg()

        def _paint_paper_bg(self):
            self.saveState()
            self.setFillColor(colors.HexColor(PAPER_BG))
            self.rect(0, 0, page_width, page_height, fill=1, stroke=0)
            self.restoreState()

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()
            self._paint_paper_bg()

        def save(self):
            total = len(self._pages)
            for state in self._pages:
                self.__dict__.update(state)
                self.saveState()
                self.setStrokeColor(colors.HexColor(_COASTAL_BORDER))
                self.setLineWidth(0.5)
                self.line(right_margin, 9 * mm, page_width - right_margin, 9 * mm)
                self.setFont(_register_fonts()[0], 7.5)
                self.setFillColor(colors.HexColor(_COASTAL_MUTED))
                self.drawRightString(
                    page_width - right_margin,
                    5.5 * mm,
                    _drawable("%s · %d/%d" % (label, self._pageNumber, total)),
                )
                self.restoreState()
                super().showPage()
            super().save()

    return CoastalNumberedCanvas


def _edition_doc_footer_label(doc: EditionDoc) -> str:
    try:
        return copy.caption(date.fromisoformat(doc.date))
    except (TypeError, ValueError):
        return doc.title or copy.TITLE


def render_edition_doc_pdf(doc: EditionDoc, output_path: Union[str, Path]) -> str:
    """Render an EditionDoc directly as a Coastal Sky & Sunlit Butter phone PDF."""
    doc = public_safe.scrub_if_public(doc)    # SYS-348
    pdf_path = str(output_path)
    os.makedirs(os.path.dirname(os.path.abspath(pdf_path)), exist_ok=True)
    label = _edition_doc_footer_label(doc)
    return _build_pdf_atomic(
        pdf_path,
        label,
        build_edition_doc_story(doc),
        PHONE_PAGE,
        (_COASTAL_MARGIN, _COASTAL_MARGIN, _COASTAL_MARGIN, _COASTAL_BOTTOM),
        _coastal_canvas(label, PHONE_PAGE[0], PHONE_PAGE[1], _COASTAL_MARGIN),
    )
