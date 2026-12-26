import logging
import re
from typing import List, Dict, Optional, Union
from urllib.parse import urlparse

from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class KatadataCrawler(Crawler):
    """SRC-88 (#655): economy, finance, energy and data journalism.

    The index lists a news, an images and a web sitemap per section; only the news ones are read."""

    # No site selector: trafilatura reads the bodies clean (SRC-39 probe, 2026-12-14).
    PRIMARY_EXTRACTOR = "trafilatura"
    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["KATADATA"]
    _NEWS_SITEMAP_RE = re.compile(r"^https://katadata\.co\.id/sitemap/([a-z0-9-]+)/sitemap_news\.xml$")

    def __init__(self):
        super(KatadataCrawler, self).__init__()
        self.website_name = WebsiteName.KATADATA.value
        self.website_url = URL.KATADATA.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        branches = {}
        for loc in soup.find_all("loc"):
            link = loc.get_text(" ").strip()
            news = KatadataCrawler._NEWS_SITEMAP_RE.match(link)
            if news:
                branches[news.group(1)] = link
        return branches

    def _get_link(self, news_soup) -> Optional[str]:
        # No "?page=all": the article page already carries the whole body.
        link = news_soup.find("loc")
        if link:
            return link.get_text(" ").strip()

    @staticmethod
    def _get_branch_name_from_url(url) -> str:
        # /<section>/<sub>/<id>/<slug>; cek-data has no <sub>. "indepth/opini" is what the
        # category gate denies while "indepth/telaah" stays with the probe.
        return "/".join(urlparse(url or "").path.strip("/").split("/")[:-2])

    def _trafilatura_fallback(self, soup) -> Union[List[str], None]:
        # SRC-94 (#662): trafilatura keeps the page's <h1> as the body's first line.
        paragraphs = Crawler._trafilatura_fallback(soup)
        headline = soup.find("h1")
        if paragraphs and headline:
            first, _, rest = paragraphs[0].partition("\n")
            if first.split() == headline.get_text(" ").split():
                paragraphs = ([rest] if rest else []) + paragraphs[1:]
        return paragraphs

    def _get_reporter_from_text(self, soup) -> List[str]:
        # "Oleh Ade Rosman"; an opinion page repeats the name in its author box without "Oleh".
        reporters = []
        for byline in soup.find_all("div", class_="detail-author-name"):
            name = re.sub(r"^Oleh\s+", "", " ".join(byline.get_text(" ").split()))
            if name and name not in reporters:
                reporters.append(name)
        return reporters
