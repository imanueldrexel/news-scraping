"""Unit checks for newscrawler/core/web_copy.py and template copy discipline (SYS-101 / SYS-312)."""
import re
from html.parser import HTMLParser
from pathlib import Path

from newscrawler.core import web_copy as copy

TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "newscrawler" / "web" / "templates"
ENGLISH_MONTHS = (
    "January", "February", "March", "May", "June", "July", "August",
    "October", "December", "Oct", "Aug", "Dec",
)


def _visible_text(html: str) -> str:
    out = []

    class _Parser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            out.extend(v for k, v in attrs if k in ("placeholder", "aria-label", "title", "alt") and v)

        def handle_data(self, data):
            out.append(data)

    _Parser().feed(re.sub(r"<script.*?</script>", "", html, flags=re.S))
    return " ".join(out)


def test_every_web_copy_string_is_indonesian():
    strings = [v for k, v in vars(copy).items() if k.isupper() and isinstance(v, str)]
    strings += list(copy.EXAMPLES)
    for text in strings:
        assert not re.search(r"\b(the|and|query|chunk|RAG|answer|source)\b", text, re.I), text
        assert not any(month in text for month in ENGLISH_MONTHS), text


def test_edisi_copy_constants_present():
    required = (
        "EDISI_TITLE",
        "EDISI_ARCHIVE_TITLE",
        "EDISI_PAGE_TITLE",
        "EDISI_MARKET_TITLE",
        "EDISI_SIXTY_TITLE",
        "EDISI_STORIES_TITLE",
        "EDISI_TERKAIT_LABEL",
        "EDISI_QUICK_HITS_TITLE",
        "EDISI_STAT_TITLE",
        "EDISI_WATCH_NEXT_TITLE",
        "EDISI_POLL_TITLE",
        "EDISI_NOT_FOUND",
        "EDISI_INVALID_DATE",
    )
    for name in required:
        val = getattr(copy, name, "")
        assert isinstance(val, str) and val.strip(), f"web_copy.{name} missing or empty"


def test_templates_have_no_literal_reader_prose():
    for path in sorted(TEMPLATES_DIR.glob("*.html")):
        source = path.read_text(encoding="utf-8")
        source = re.sub(r"\{#.*?#\}", "", source, flags=re.S)
        source = re.sub(r"\{%.*?%\}|\{\{.*?\}\}", "", source, flags=re.S)
        source = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", source, flags=re.S)
        words = re.findall(r"[A-Za-z]{2,}", _visible_text(source))
        assert words == [], f"{path.name} has literal reader text: {words[:10]}"
