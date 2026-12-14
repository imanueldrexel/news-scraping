import json
import logging
import re
from typing import Iterator, List, Dict, Optional

from bs4 import NavigableString

from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler
from newscrawler.core.utils.utils import (
    clean_body_paragraphs,
)

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Every body opens with this box: the heading plus a list that restates the article.
_SUMMARY_HEADING = "poin penting"
_HEADINGS = ("p", "h2", "h3", "h4")
_PROSE = ("p", "li", "h2", "h3", "h4", "ul", "ol")
# The end-of-article marker: bare, or closing a sentence with a contributor's name,
# "... (*) Steven Widjaja". A "(*)" footnote inside prose matches neither.
_END_MARK = re.compile(
    r"\s*\(\*\)\s*$"
    r"|(?:^|(?<=[.!?\"”’)]))\s*\(\*\)(?:\s+[A-Z][\w.'’-]*){0,6}\s*$"
)
# "Editor: Galih Pratama": a line of its own, or closing a sentence with names only.
_EDITOR = re.compile(
    r"^(?i:editor)\s*:[^:]{0,60}$"
    r"|(?<=[.!?\"”’)])\s*(?i:editor)\s*:\s*"
    r"(?:[A-Z][\w.'’-]*(?:(?:\s*[,&]\s*|\s+)[A-Z][\w.'’-]*){0,5})?\s*$"
)
# A JSON-LD script may be wrapped in, or carry, HTML comments; they are not JSON.
_LD_COMMENT = re.compile(r"<!--\s*(?=[\[{])|(?<=[\]}])\s*-->|<!--.*?-->", re.DOTALL)


def _types(node: dict) -> list:
    kind = node.get("@type")
    return kind if isinstance(kind, list) else [kind]


def _ld_nodes(data, in_graph: bool = False) -> Iterator[dict]:
    """The dicts of one JSON-LD script, top-level lists and "@graph" flattened. A graph
    also lists things such as reader comments, whose author did not write the article."""
    if isinstance(data, list):
        for item in data:
            yield from _ld_nodes(item, in_graph)
    elif isinstance(data, dict):
        kinds = [kind for kind in _types(data) if isinstance(kind, str)]
        if not in_graph or not kinds or any(k.endswith("Article") or k == "BlogPosting" for k in kinds):
            yield data
        yield from _ld_nodes(data.get("@graph"), True)


class InfobanknewsCrawler(Crawler):
    """SRC-86 (#653): a WordPress site behind a Next.js front end. The rolling
    Google-News sitemap is the only branch; the Yoast index (post, tag and author
    archives) is never read."""

    def __init__(self):
        super(InfobanknewsCrawler, self).__init__()
        self.website_name = WebsiteName.INFOBANKNEWS.value
        self.website_url = URL.INFOBANKNEWS.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        branches = {"news": URL.INFOBANKNEWS.value}
        return branches

    @staticmethod
    def _get_whole_text(soup) -> Optional[List[str]]:
        layer = soup.find("div", class_="article-content")
        if layer is None:
            return None
        InfobanknewsCrawler._drop_summary_box(layer)
        # Only a <br> may break a paragraph into lines; a newline in the page source may not.
        for node in list(layer.find_all(string=True)):
            if type(node) is NavigableString and "\n" in node:
                node.replace_with(node.replace("\n", " "))
        for line_break in layer.find_all("br"):
            line_break.replace_with("\n")

        texts = []
        for element in layer.find_all(["p", "li", "h2", "h3"]):
            if element.find_parent("li"):
                continue
            # No separator: get_text(" ") would write "( fraud )" around inline <em>.
            lines = [" ".join(line.split()) for line in element.get_text().split("\n")]
            text = "\n".join(line for line in lines if line)
            if text:
                texts.append(text)
        # "Baca juga" lines go first, so the tail is looked for on the article's own last line.
        return InfobanknewsCrawler._strip_tail(clean_body_paragraphs(texts))

    @staticmethod
    def _drop_summary_box(layer) -> None:
        """Only what opens the body: a section of that name further down is the article's own.
        Removed from the soup, not skipped, so a fallback extractor never sees the box either."""
        while True:
            head = next((child for child in layer.find_all(recursive=False)
                         if child.get_text(strip=True) and (child.name in _PROSE or child.find(_PROSE))), None)
            if head is None or head.name not in _HEADINGS:
                return
            if " ".join(head.get_text(" ").split()).rstrip(" :").lower() != _SUMMARY_HEADING:
                return
            bullets = head.find_next_sibling()
            while bullets is not None and not bullets.get_text(strip=True):
                bullets = bullets.find_next_sibling()
            if bullets is not None and bullets.name in ("ul", "ol"):
                bullets.decompose()
            head.decompose()

    @staticmethod
    def _strip_tail(paragraphs: List[str]) -> List[str]:
        """Cut the "(*)" marker and editor credit from the end of the body only, one <br>
        line at a time, then join each paragraph's lines."""
        body = [paragraph.split("\n") for paragraph in paragraphs]
        while body:
            last, cut = None, body[-1][-1]
            while cut != last:
                last = cut
                cut = _END_MARK.sub("", _EDITOR.sub("", last)).strip()
            if cut:
                body[-1][-1] = cut
                break
            body[-1].pop()
            if not body[-1]:
                body.pop()
        return [" ".join(lines) for lines in body]

    def _get_reporter_from_text(self, soup) -> List[str]:
        """The pages have no byline element; JSON-LD `author[]` lists Person names."""
        names = []
        for script in soup.find_all("script", type="application/ld+json"):
            # Not get_text(): bs4 4.9.3 returns "" for a <script>.
            text = "".join(script.contents)
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                try:
                    data = json.loads(_LD_COMMENT.sub("", text))
                except json.JSONDecodeError:
                    continue
            for node in _ld_nodes(data):
                authors = node.get("author")
                for author in authors if isinstance(authors, list) else [authors]:
                    if not isinstance(author, dict) or "Person" not in _types(author):
                        continue
                    name = author.get("name")
                    if isinstance(name, str) and name.strip() and name.strip() not in names:
                        names.append(name.strip())
        return names
