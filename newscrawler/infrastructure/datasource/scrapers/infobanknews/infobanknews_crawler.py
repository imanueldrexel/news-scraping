import json
import logging
import re
from typing import List, Dict, Optional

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
# The end-of-article marker, sometimes followed by a contributor's name: "... (*) Steven Widjaja".
_END_MARK = re.compile(r"\s*\(\*\)[^()]{0,60}$")
# "Editor: Galih Pratama", on its own line or closing a sentence.
_EDITOR = re.compile(r"(?:^|(?<=[.!?\"”)]))\s*Editor\s*:[^:]{0,60}$", re.IGNORECASE)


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
        # Removed from the soup, not skipped, so a fallback extractor never sees the box either.
        for heading in layer.find_all(["p", "h2", "h3"]):
            if heading.get_text(strip=True).rstrip(" :").lower() == _SUMMARY_HEADING:
                bullets = heading.find_next_sibling()
                if bullets is not None and bullets.name in ("ul", "ol"):
                    bullets.decompose()
                heading.decompose()
        for line_break in layer.find_all("br"):
            line_break.replace_with(" ")

        texts = []
        for element in layer.find_all(["p", "li", "h2", "h3"]):
            if element.find_parent("li"):
                continue
            # No separator: get_text(" ") would write "( fraud )" around inline <em>.
            text = " ".join(element.get_text().split())
            if text:
                texts.append(text)
        # "Baca juga" lines go first, so the tail is looked for on the article's own last line.
        return InfobanknewsCrawler._strip_tail(clean_body_paragraphs(texts))

    @staticmethod
    def _strip_tail(paragraphs: List[str]) -> List[str]:
        """Cut the "(*)" marker and editor credit from the end of the body only."""
        while paragraphs:
            last = _EDITOR.sub("", _END_MARK.sub("", paragraphs[-1])).strip()
            if last:
                paragraphs[-1] = last
                break
            paragraphs.pop()
        return paragraphs

    def _get_reporter_from_text(self, soup) -> List[str]:
        """The pages have no byline element; JSON-LD `author[]` lists Person names."""
        names = []
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or "")
            except json.JSONDecodeError:
                continue
            authors = data.get("author") if isinstance(data, dict) else None
            if isinstance(authors, dict):
                authors = [authors]
            if not isinstance(authors, list):
                continue
            for author in authors:
                if not isinstance(author, dict) or author.get("@type") != "Person":
                    continue
                name = author.get("name")
                if isinstance(name, str) and name.strip() and name.strip() not in names:
                    names.append(name.strip())
        return names
