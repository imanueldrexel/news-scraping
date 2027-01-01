import logging
import re
from typing import Dict, List, Optional

from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES
from newscrawler.core.utils.utils import preprocess_text
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class RriCrawler(Crawler):
    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["RRI"]
    _NEWS_SITEMAP_RE = re.compile(r"^https://rri\.co\.id/([a-z0-9-]+)/sitemap_news\.xml$")
    _BODY_TAGS = ("p", "h2", "h3", "h4", "li")
    _REPORTER_RE = re.compile(r"^Oleh\s*[-:]\s*(.+)$", re.IGNORECASE)

    def __init__(self):
        super(RriCrawler, self).__init__()
        self.website_name = WebsiteName.RRI.value
        self.website_url = URL.RRI.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        branches = {}
        for loc in soup.find_all("loc"):
            link = loc.get_text(" ").strip()
            match = RriCrawler._NEWS_SITEMAP_RE.match(link)
            if match and match.group(1) != "en":
                branches[match.group(1)] = link
        return branches

    def _get_link(self, news_soup) -> Optional[str]:
        link = news_soup.find("loc")
        if link:
            return link.get_text(" ").strip()
        return None

    @staticmethod
    def _get_whole_text(soup) -> Optional[List[str]]:
        body = soup.find("div", id="body-berita")
        if not body:
            return None
        texts = []
        for tag in body.find_all(RriCrawler._BODY_TAGS):
            if tag.find_parent(class_="noncontent"):
                continue
            text = preprocess_text(tag.get_text(" "))
            if not text:
                continue
            if text.lower().startswith("kata kunci"):
                break
            texts.append(text)
        return texts

    def _get_reporter_from_text(self, soup) -> List[str]:
        reporters = []
        for item in soup.find_all("li", class_="author"):
            raw = " ".join(item.get_text(" ").split())
            match = self._REPORTER_RE.match(raw)
            if match:
                name = match.group(1).rstrip(", ").strip()
                if name and name not in reporters:
                    reporters.append(name)
        return reporters
