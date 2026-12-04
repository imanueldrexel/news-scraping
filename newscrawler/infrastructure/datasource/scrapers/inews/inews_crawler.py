import collections
import logging
import re
from typing import List, Dict, Optional

from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler, SitemapListing, is_gone_reason
from newscrawler.domain.entities.extraction.website_name import WebsiteName

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


# SRC-53 (#173): a www.inews.id section sitemap -- /<section>[/<leaf>...]/sitemap.xml.
# Regional subdomains (<city>.inews.id) do not match: SRC-29 retired them.
_WWW_SECTION = re.compile(r"^https?://www\.inews\.id/([a-z0-9-]+(?:/[a-z0-9-]+)*)/sitemap\.xml$")
# SRC-29 (#111): a regional-host article link, (host, article id).
_READ_ID = re.compile(r"^https?://([a-z0-9-]+)\.inews\.id/read/(\d+)/")


class INewsCrawler(Crawler):
    # DBT-05 (#24): this source's site selector had been dead for months (trafilatura
    # produced every saved article); trafilatura is its extractor by design.
    PRIMARY_EXTRACTOR = "trafilatura"

    # Soft leaves no vocabulary word reaches, decided from sampled titles (SRC-53).
    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["INEWS"]

    @staticmethod
    def branch_name_from_url(link: str) -> Optional[str]:
        """The section name of a www.inews.id section sitemap -- its path without
        `/sitemap.xml` (`inews-tv/talkshow`) -- or None when this crawler cannot
        name it. Never the URL itself (SRC-39).

        `scripts/fix_url_shaped_categories.py` uses it to rename the rows stored
        under a URL before SRC-27 (#109), and `_get_branches` keys every section
        with it (SRC-75), so stored categories cannot drift from the live keys."""
        match = _WWW_SECTION.match((link or "").strip())
        return match.group(1) if match else None

    def __init__(self):
        super(INewsCrawler, self).__init__()
        self.website_name = WebsiteName.INEWS.value
        self.website_url = URL.INEWS.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        """Every hard-news www.inews.id leaf section (SRC-75). A section with child
        sections in the index (`news`, `finance`, `inews-tv`) is their rollup, so only
        the leaves are keyed and each link is listed under its own section. The
        regional subdomains are never keyed (SRC-27: they mirror every regional
        article under ~112 hosts). A soft section is skipped by name."""
        sections = {}
        for sitemap in soup.find_all("sitemap"):
            link = sitemap.find("loc")
            name = INewsCrawler.branch_name_from_url(link.get_text(" ") if link else None)
            if name:
                sections[name] = link.get_text(" ").strip()
        parents = {name.rsplit("/", 1)[0] for name in sections if "/" in name}
        return {
            name: link for name, link in sections.items()
            if name not in parents and not INewsCrawler.is_soft_branch(name)
        }

    def get_news_in_bulk(self) -> SitemapListing:
        listing = super().get_news_in_bulk()
        listing[:] = self._one_copy_per_article(listing)
        return listing

    def _one_copy_per_article(self, entries: List[Dict]) -> List[Dict]:
        """SRC-29/SRC-75: an article listed under several hosts (`/read/<id>/` on
        bogor., gowa., ...) is served only by its home host. Copies are fetched in
        listing order until one is live; that one is kept. Only a 404/410 drops a
        copy: when none is live, the first copy that was not a 404 is kept."""
        copies = collections.defaultdict(list)
        for entry in entries:
            match = _READ_ID.match(entry.get("link") or "")
            if match:
                copies[match.group(2)].append(entry)
        dropped = set()
        for group in copies.values():
            if len({_READ_ID.match(e["link"]).group(1) for e in group}) < 2:
                continue
            keep, fallback = None, None
            for entry in group:
                soup, reason = self._load_page(entry["link"])
                if soup is not None:
                    keep = entry
                    break
                if fallback is None and not is_gone_reason(reason):
                    fallback = entry
            keep = keep or fallback
            dropped.update(id(e) for e in group if e is not keep)
        if dropped:
            logger.info(f"{self.website_name}: {len(dropped)} copies of {len(copies)} multi-host article(s) "
                        f"dropped, one kept per article id (SRC-75)")
        return [e for e in entries if id(e) not in dropped]

    def _get_reporter_from_text(self, soup) -> List[str]:
        reporters = []
        layers = soup.find_all("div", attrs={"class": "author"})
        for reporter in layers:
            reporter = reporter.find("a")
            if reporter:
                reporter = reporter.find("img")
                if reporter:
                    reporter = reporter["title"]
                    if reporter:
                        reporter = reporter.strip()
                        reporters.append(reporter)
        return reporters
