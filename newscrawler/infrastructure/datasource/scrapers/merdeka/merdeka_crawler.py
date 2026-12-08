import re
import logging
from typing import List, Dict, Optional
from urllib.parse import urlparse

from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class MerdekaCrawler(Crawler):
    # DBT-05 (#24): this source's site selector had been dead for months (trafilatura
    # produced every saved article); trafilatura is its extractor by design.
    PRIMARY_EXTRACTOR = "trafilatura"
    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["MERDEKA"]

    def __init__(self):
        super(MerdekaCrawler, self).__init__()
        self.website_name = WebsiteName.MERDEKA.value
        self.website_url = URL.MERDEKA.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        # SRC-70 (#568): the index no longer lists /uang/sitemap.xml; it lists one
        # mixed /sitemap-news.xml (every section) plus <section>/sitemap-archive.xml
        # back-catalogues, which are not crawled. The section is each URL's first
        # path segment (_get_branch_name_from_url); out_of_scope_reason drops soft ones.
        branches = {}
        for sitemap in soup.find_all("sitemap"):
            loc = sitemap.find("loc")
            link = loc.get_text(" ").strip() if loc else ""
            if re.match(r"https://www\.merdeka\.com/sitemap-news\.xml$", link):
                branches["news"] = link
        return branches

    def out_of_scope_reason(self, link: Optional[str]) -> Optional[str]:
        # SRC-70: the mixed feed lists the soft verticals next to the news desks, and
        # a branch name cannot say which (SRC-60 shape).
        section = urlparse(link or "").path.strip("/").split("/")[0].lower()
        if self.is_soft_branch(section):
            return f"soft section: {section}"
        return None

    def _get_reporter_from_text(self, soup) -> List[str]:
        reporters = []
        layer = soup.find("span", {"class": ["reporter"]})
        if layer:
            reporter = layer.get_text(" ")
            if reporter:
                reporter = reporter.replace("Reporter : ", "")
                reporters.append(reporter.strip())
        return reporters

    @staticmethod
    def _get_branch_name_from_url(url) -> str:
        branch_name = re.sub(r"(https://www.merdeka.com/)(\w+)(/.*)", r"\2", url)
        if branch_name:
            return branch_name.strip()
