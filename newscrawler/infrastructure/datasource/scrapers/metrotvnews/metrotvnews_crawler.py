import logging
import re
from typing import Dict, List, Optional

from bs4 import BeautifulSoup

from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES
from newscrawler.core.utils.utils import preprocess_text
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_SITEMAP_RE = re.compile(r"^https://www\.metrotvnews\.com/sitemap/sitemap-([a-z0-9-]+)\.xml$")
_AGGREGATE_LEAVES = frozenset({"read", "news"})
_NOISE_SELECTORS = "div.readother, div#href, a.add-google, div[id^='div-gpt-ad'], script, style"
_BLOCK_TAGS = ("p", "h2", "h3", "h4", "li", "blockquote")


class MetroTVNewsCrawler(Crawler):
    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["METROTVNEWS"]

    def __init__(self):
        super(MetroTVNewsCrawler, self).__init__()
        self.website_name = WebsiteName.METROTVNEWS.value
        self.website_url = URL.METROTVNEWS.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        branches = {}
        for loc in soup.find_all("loc"):
            link = loc.get_text(" ").strip()
            match = _SITEMAP_RE.match(link)
            if match and match.group(1) not in _AGGREGATE_LEAVES:
                branches[match.group(1)] = link
        return branches

    def _get_link(self, news_soup) -> Optional[str]:
        link = news_soup.find("loc")
        if link:
            return link.get_text(" ").strip()
        return None

    @staticmethod
    def _get_whole_text(soup) -> Optional[List[str]]:
        container = soup.select_one("div.news-text, div.news-content")
        if container is None:
            return None
        body = BeautifulSoup(str(container), "html.parser")
        for noise in body.select(_NOISE_SELECTORS):
            noise.decompose()
        for br in body.find_all("br"):
            br.replace_with("\n")
        for tag in body.find_all(_BLOCK_TAGS):
            tag.insert_before("\n")
            tag.insert_after("\n")
        paragraphs = [preprocess_text(line) for line in body.get_text().splitlines()]
        paragraphs = [p for p in paragraphs if p]
        return paragraphs or None

    def _get_reporter_from_text(self, soup) -> List[str]:
        author = soup.find("div", id="author")
        if not author:
            return []
        name = author.get_text(" ", strip=True).strip("() \t\r\n")
        return [name] if name else []
