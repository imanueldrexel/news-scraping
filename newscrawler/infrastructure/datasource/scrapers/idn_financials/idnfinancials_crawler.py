import json
import logging
import re
from typing import List, Dict, Optional

from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler
from newscrawler.core.utils.utils import preprocess_text

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# The reporter's initials closing the story: "... dilakukan.(DH)". Only after the end of a sentence,
# so a closing abbreviation inside one ("... Bank Indonesia (BI).") stays.
_REPORTER_INITIALS = re.compile(r"(?:^|(?<=[.!?\"'\u201d\u2019]))\s*\(\s*[A-Z]{2,4}(?:\s*/\s*[A-Z]{2,4})*\s*\)\s*$")
# The site's own promo ("... di atas 1%? Klik di sini.") and related-article list ("Terkait: 1. ...").
_SITE_CHROME = re.compile(r"^Terkait:|Klik di sini\.?$")


class IDNFinancialsCrawler(Crawler):
    """SRC-87 (#654): capital markets and corporate news in Indonesian.

    The index lists one news sitemap per language plus company, video and yearly archive children.
    Only the Indonesian news sitemap is read: the English one carries the same article ids."""

    _NEWS_SITEMAP = "sitemap-news-id.xml"

    def __init__(self):
        super(IDNFinancialsCrawler, self).__init__()
        self.website_name = WebsiteName.IDNFINANCIALS.value
        self.website_url = URL.IDNFINANCIALS.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        # Picked by exact name: `sitemap-news-archive-id-2026.xml` is a year partition that
        # is_archive_branch (YYYY-MM) would not drop.
        for loc in soup.find_all("loc"):
            link = loc.get_text(" ").strip()
            if link.rsplit("/", 1)[-1] == IDNFinancialsCrawler._NEWS_SITEMAP:
                return {"news": link}
        return {}

    def _get_link(self, news_soup) -> Optional[str]:
        # No "?page=all": the article page already carries the whole body.
        link = news_soup.find("loc")
        if link:
            return link.get_text(" ").strip()

    @staticmethod
    def _get_whole_text(soup) -> Optional[List[str]]:
        # A long article is split over several `article-page` blocks. The headline is outside them.
        pages = soup.find_all("div", class_="article-page")
        if not pages:
            return None
        texts = []
        for page in pages:
            # Direct children only: the "Baca Juga" box and embedded tweets are divs and blockquotes.
            for block in page.find_all(["p", "ul", "ol", "h2", "h3", "h4"], recursive=False):
                items = block.find_all("li") if block.name in ("ul", "ol") else [block]
                for item in items:
                    text = preprocess_text(item.get_text(" ").strip())
                    if text and not _SITE_CHROME.search(text):
                        texts.append(text)
        if texts:
            texts[-1] = _REPORTER_INITIALS.sub("", texts[-1])
        return [t for t in texts if t]

    def _get_reporter_from_text(self, soup) -> List[str]:
        # The NewsArticle's JSON-LD author, one object or a list. `div.idn-authors` also prints the
        # avatar initials, the date and the role around the name.
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or "")
            except ValueError:
                continue
            for node in data.get("@graph", [data]) if isinstance(data, dict) else []:
                if node.get("@type") != "NewsArticle":
                    continue
                authors = node.get("author") or []
                authors = authors if isinstance(authors, list) else [authors]
                return [a["name"].strip() for a in authors if a.get("@type") == "Person" and a.get("name")]
        return []
