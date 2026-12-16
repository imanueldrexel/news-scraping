import json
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

_NEWS_SITEMAP_RE = re.compile(r"^https://www\.fortuneidn\.com/([a-z0-9-]+)/sitemap-news\.xml$")
_ROBOT_AUTHOR_CODE = "-00-k4c38-"
_TRAILING_DOT_RE = re.compile(r"[\s.]+$")


class FortuneIdnCrawler(Crawler):
    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["FORTUNEIDN"]

    def __init__(self):
        super(FortuneIdnCrawler, self).__init__()
        self.website_name = WebsiteName.FORTUNEIDN.value
        self.website_url = URL.FORTUNEIDN.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        branches = {}
        for loc in soup.find_all("loc"):
            link = loc.get_text(" ").strip()
            match = _NEWS_SITEMAP_RE.match(link)
            if match:
                branches[match.group(1)] = link
        return branches

    def _get_link(self, news_soup) -> Optional[str]:
        link = news_soup.find("loc")
        if link:
            return link.get_text(" ").strip()

    def out_of_scope_reason(self, link: Optional[str]) -> Optional[str]:
        if link and _ROBOT_AUTHOR_CODE in link:
            return "timmy si robot (AI-generated market summary)"
        return None

    @staticmethod
    def _get_whole_text(soup) -> Optional[List[str]]:
        containers = [soup.find("div", id=cid) for cid in ("article-description", "article-listicle")]
        containers = [c for c in containers if c is not None]
        if not containers:
            return None
        texts = []
        for container in containers:
            for tag in container.find_all(["p", "h2", "h3", "h4", "li"]):
                if tag.name == "li" and tag.find(["p", "h2", "h3", "h4"]):
                    continue
                text = preprocess_text(tag.get_text(" ").strip())
                if text:
                    texts.append(text)
        return texts or None

    @staticmethod
    def _clean_author(name: str) -> str:
        return _TRAILING_DOT_RE.sub("", name).strip()

    def _get_reporter_from_text(self, soup) -> List[str]:
        reporters = []
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or "")
            except ValueError:
                continue
            nodes = data.get("@graph", [data]) if isinstance(data, dict) else []
            for node in nodes:
                if not isinstance(node, dict) or node.get("@type") != "NewsArticle":
                    continue
                authors = node.get("author") or []
                for author in authors if isinstance(authors, list) else [authors]:
                    if isinstance(author, dict) and author.get("name"):
                        cleaned = self._clean_author(author["name"])
                        if cleaned and cleaned not in reporters:
                            reporters.append(cleaned)
        if not reporters:
            meta = soup.find("meta", attrs={"name": "author"})
            if meta and meta.get("content"):
                cleaned = self._clean_author(meta["content"])
                if cleaned:
                    reporters.append(cleaned)
        return reporters
