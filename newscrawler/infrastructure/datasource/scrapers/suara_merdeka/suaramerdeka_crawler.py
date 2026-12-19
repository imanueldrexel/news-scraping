import re
from typing import Dict, List, Optional

from newscrawler.core.utils.utils import preprocess_text
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler

_NEWS_SITEMAP = "https://www.suaramerdeka.com/sitemap-news.xml"
_SECTION_RE = re.compile(r"https?://(?:www\.)?suaramerdeka\.com/([a-z0-9-]+)/")
_OUTLET_SUFFIX_RE = re.compile(r"\s*,\s*Suara\s+Merdeka\s*$", re.IGNORECASE)
_BODY_TAGS = ["p", "h2", "h3", "h4", "ul", "ol"]


class SuaraMerdekaCrawler(Crawler):
    def __init__(self):
        super(SuaraMerdekaCrawler, self).__init__()
        self.website_name = WebsiteName.SUARAMERDEKA.value
        self.website_url = URL.SUARAMERDEKA.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        for loc in soup.find_all("loc"):
            if loc.get_text(" ").strip() == _NEWS_SITEMAP:
                return {"news": _NEWS_SITEMAP}
        return {}

    @staticmethod
    def _get_branch_name_from_url(url) -> Optional[str]:
        match = _SECTION_RE.match(url or "")
        return match.group(1) if match else None

    @staticmethod
    def _get_whole_text(soup) -> Optional[List[str]]:
        body = soup.select_one("article.read__content")
        if body is None:
            return None
        texts = []
        for tag in body.find_all(_BODY_TAGS, recursive=False):
            items = tag.find_all("li") if tag.name in ("ul", "ol") else [tag]
            texts.extend(preprocess_text(item.get_text()) for item in items)
        return [text for text in texts if text]

    def _get_reporter_from_text(self, soup) -> List[str]:
        author = soup.select_one("div.read__info__author")
        if author is None:
            return []
        raw = author.get_text(" ", strip=True)
        name = _OUTLET_SUFFIX_RE.sub("", raw).strip()
        return [name] if name else []
