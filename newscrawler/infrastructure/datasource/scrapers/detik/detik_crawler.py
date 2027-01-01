import re
import logging
from typing import List, Dict

from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES
from newscrawler.domain.utils.date_time_reader import DateTimeReader, parse_published_at
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler
from newscrawler.core.utils.utils import (
    preprocess_text,
)

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class DetikCrawler(Crawler):
    # The section path under any *.detik.com host -- `berita`, `bali/berita`,
    # `berita-ekonomi-bisnis`. Group 1 is the host label, group 2 the path: the
    # path is the branch key unless two hosts share it (SRC-109).
    _BRANCH_RE = re.compile(r"https?://([a-z0-9-]+)\.detik\.com/(.+)/sitemap_news\.xml$")
    # DETIK's English edition, on its own domain (SRC-43 #146).
    _INDONESIANOW_RE = re.compile(r"https?://(?:www\.)?indonesianow\.co/(.+)/sitemap_news\.xml$")
    # SRC-50 (#162): 58 soft leaves no vocabulary word reaches, each decided from
    # 3 stored titles (the evidence is on the set's definition).
    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["DETIK"]

    # SRC-66 (#547): news:publication_date is WIB wall-clock time labelled +00:00.
    _UTC_LABEL_RE = re.compile(r"\+00:00$")

    def __init__(self):
        super(DetikCrawler, self).__init__()
        self.website_name = WebsiteName.DETIK.value
        self.website_url = URL.DETIK.value

    @staticmethod
    def _publication_date_as_wib(news_soup):
        element = news_soup.find("news:publication_date")
        if not element:
            return None
        return DetikCrawler._UTC_LABEL_RE.sub("+07:00", element.get_text(" ").strip())

    @staticmethod
    def _get_timestamp(news_soup, date_time_reader: DateTimeReader):
        value = DetikCrawler._publication_date_as_wib(news_soup)
        if value is None:
            return Crawler._get_timestamp(news_soup, date_time_reader)
        return date_time_reader.convert_date(value)

    @staticmethod
    def _get_published_at(news_soup):
        return parse_published_at(DetikCrawler._publication_date_as_wib(news_soup))

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        branches = {}
        detik_paths = {}  # path -> {host: link}, latest entry last
        for sitemap in soup.find_all("sitemap"):
            link = sitemap.find("loc")
            if not link:
                continue
            link = link.get_text(" ").strip()
            if "sitemap_news" not in link:
                continue
            match = DetikCrawler._BRANCH_RE.match(link)
            if match:
                host, path = match.group(1), match.group(2).strip()
                by_host = detik_paths.setdefault(path, {})
                by_host.pop(host, None)
                by_host[host] = link
                continue
            match = DetikCrawler._INDONESIANOW_RE.match(link)
            if match:
                # SRC-43 (#146): indonesianow.co is DETIK's English edition and
                # is not under .detik.com, so the old re.sub left these five
                # branches keyed by their URL and SRC-35's drop never saw them
                # -- including `lifestyle-and-entertainment`. Named by host so
                # the vocabulary can decide; sampled 2026-09-23 (Influenza
                # cases, KM Virgo SAR toll, Anak Krakatau alert) = real news,
                # in English, duplicating desks we already list -- the same
                # ground on which `english`/`english_edition` are dropped.
                branches["indonesianow/%s" % match.group(1)] = link
                continue
            # SRC-39: a <loc> this crawler cannot name is skipped, never keyed
            # by its URL.
        # SRC-109 (#782): the soft deny list matches exact path keys, so only a
        # colliding key is qualified as host/path. The bare key stays with the
        # latest host that is not `news`, which is where it pointed before for
        # `berita` (oto) and `pilkada` (www), in either index order.
        for path, by_host in detik_paths.items():
            bare = next((h for h in reversed(by_host) if h != "news"), "news")
            for host, link in by_host.items():
                branches[path if host == bare else f"{host}/{path}"] = link
        return branches

    @staticmethod
    def _get_whole_text(soup) -> List[str]:
        layer = soup.find("div", attrs={"class": "detail__body"})
        if layer:
            sentences = layer.find_all("p")
            texts = []
            for sentence in sentences:
                sentence = preprocess_text(sentence.get_text(" ").strip())
                if sentence in ["ADVERTISEMENT", "SCROLL TO RESUME CONTENT"]:
                    continue
                texts.append(sentence)
            return texts

    def _get_reporter_from_text(self, soup) -> List[str]:
        reporters = []
        layer = soup.find("div", {"class": ["detail__author"]})
        if layer:
            reporter = layer.get_text(" ")
            if reporter:
                reporter = reporter.split("-")[0]
                reporters.append(reporter.strip())
        return reporters
