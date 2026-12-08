import re
from datetime import date

from typing import List, Tuple, Dict

from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES
from newscrawler.core.page_loader.headless_page_loader import HeadlessPageLoader
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler
from newscrawler.core.utils.utils import (
    preprocess_text,
)
import logging

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class LiputanEnamCrawler(Crawler):
    # Soft leaves no vocabulary word reaches (evidence on the set's definition).
    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["LIPUTAN6"]
    _NEWS_LEAF_RE = re.compile(r"^https://www\.liputan6\.com/([a-z0-9-]+)/sitemap-news\.xml$")

    def __init__(self):
        super(LiputanEnamCrawler, self).__init__()
        self.website_name = WebsiteName.LIPUTAN6.value
        self.website_url = URL.LIPUTAN6.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        """Every hard-news section's news leaf (SRC-77). The index lists
        <section>/sitemap-news.xml (SRC-69) plus -archive.xml, which is not a news
        feed and never matches. A soft section is skipped by name; `re.match` and
        skip on no match, so a <loc> is never keyed by its URL."""
        branches = {}
        for sitemap in soup.find_all("sitemap"):
            link = sitemap.find("loc")
            if not link:
                continue
            link = link.get_text(" ").strip()
            match = LiputanEnamCrawler._NEWS_LEAF_RE.match(link)
            if match and not LiputanEnamCrawler.is_soft_branch(match.group(1)):
                branches[match.group(1)] = link
        return branches

    @staticmethod
    def _get_link(news_soup) -> str:
        # SRC-05 (#16): unlike most other outlets, liputan6.com's article
        # pages 404 with ?page=all appended -- the base Crawler._get_link
        # appends it to every URL except JPNN, which broke every article
        # fetch here once _get_branches started finding real links again.
        link = news_soup.find("loc")
        if link:
            return link.get_text(" ").strip()

    def _get_whole_text(self, soup):
        pages = soup.find_all(
            "div", attrs={"class": "article-content-body__item-content"}
        )
        full_text = []
        for page in pages:
            texts = self._get_text(page)
            if texts:
                full_text.extend(texts)
        return full_text

    @staticmethod
    def _get_text(soup):
        sentences = soup.find_all("p")
        texts = []
        for sentence in sentences:
            sentence_text = preprocess_text(sentence.get_text(" ").strip())
            if "Baca Juga" in sentence_text or sentence.find("em"):
                continue
            elif sentence_text:
                texts.append(sentence_text)
        return texts

    def _get_reporter_from_text(self, soup) -> List[str]:
        # SRC-25 (#105): this was a bare `pass` (implicit None) -- crashed
        # _fetch_news_details' reporter filter (caught by SYS-02's guard, no
        # article lost, but a WARNING on every single one). No reliable byline
        # selector found in the static HTML (likely client-rendered); return
        # [] explicitly rather than reintroduce the same bug.
        return []
