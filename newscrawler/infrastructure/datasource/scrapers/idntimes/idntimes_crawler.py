import logging
import re
from typing import List, Dict

from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler
from newscrawler.domain.entities.extraction.website_name import WebsiteName

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# SRC-73 (#571): the regional desks are sub-indexes on their own hosts, listed by
# the main index as <region>.idntimes.com/<region>/sitemap.xml (12 on 2026-12-03).
_REGIONS = ("bali", "banten", "jabar", "jateng", "jatim", "jogja", "kaltim", "lampung", "ntb", "sulsel",
            "sumsel", "sumut")


class IDNTimesCrawler(Crawler):
    # DBT-05 (#24): this source's site selector had been dead for months (trafilatura
    # produced every saved article); trafilatura is its extractor by design.
    PRIMARY_EXTRACTOR = "trafilatura"
    EXTRA_INDEX_URLS = tuple(f"https://{r}.idntimes.com/{r}/sitemap.xml" for r in _REGIONS)
    # Soft leaves no vocabulary word reaches (evidence on the set's definition).
    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["IDNTIMES"]
    # www.idntimes.com/<section>/sitemap-news.xml -> key <section>;
    # <region>.idntimes.com/<region>/<section>/sitemap-news.xml -> key <region>/<section>.
    # The sitemap-web/-image twins are lastmod-only (SRC-14) and never match.
    _WWW_LEAF_RE = re.compile(r"^https://www\.idntimes\.com/([a-z0-9-]+)/sitemap-news\.xml$")
    _REGIONAL_LEAF_RE = re.compile(r"^https://([a-z]+)\.idntimes\.com/\1/([a-z0-9-]+)/sitemap-news\.xml$")

    def __init__(self):
        super(IDNTimesCrawler, self).__init__()
        self.website_name = WebsiteName.IDNTIMES.value
        self.website_url = URL.IDNTIMES.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        """Every hard-news leaf (SRC-73): a soft section is skipped here, by its
        section name, so `jatim/life` goes with `life`. `re.match` and skip on no
        match, so a <loc> is never keyed by its URL (SRC-14)."""
        branches = {}
        for sitemap in soup.find_all("sitemap"):
            loc = sitemap.find("loc")
            if not loc:
                continue
            link = loc.get_text(" ").strip()
            www = IDNTimesCrawler._WWW_LEAF_RE.match(link)
            regional = IDNTimesCrawler._REGIONAL_LEAF_RE.match(link)
            if www:
                section, key = www.group(1), www.group(1)
            elif regional:
                section, key = regional.group(2), f"{regional.group(1)}/{regional.group(2)}"
            else:
                continue
            if not IDNTimesCrawler.is_soft_branch(section):
                branches[key] = link
        return branches

    def _get_reporter_from_text(self, soup) -> List[str]:
        reporters = []
        layers = soup.find_all("div", attrs={"class": "author-name"})
        for reporter in layers:
            reporter = reporter.find("a")
            if reporter:
                reporter = reporter.get_text(" ")
                if reporter:
                    reporter = reporter.strip()
                    reporters.append(reporter)

        return reporters
