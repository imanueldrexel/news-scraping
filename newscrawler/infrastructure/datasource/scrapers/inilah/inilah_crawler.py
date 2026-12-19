import json
import logging
from typing import List, Dict, Optional

from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler
from newscrawler.core.utils.utils import preprocess_text

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_NEWS_SITEMAP = "https://www.inilah.com/sitemap-news.xml"
_BODY_TAGS = ["p", "h2", "h3", "h4", "ul", "ol"]


class InilahCrawler(Crawler):
    def __init__(self):
        super(InilahCrawler, self).__init__()
        self.website_name = WebsiteName.INILAH.value
        self.website_url = URL.INILAH.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        """SRC-82 (#649): the one rolling Google-News sitemap. The index's
        `categories/<cat>/sitemap.xml?page=N` children are lastmod-only, 3-5 MB a page and
        months stale for most sections, so they are never branches; article URLs are flat
        slugs, so there is no section to derive either."""
        for loc in soup.find_all("loc"):
            if loc.get_text(" ").strip() == _NEWS_SITEMAP:
                return {"news": _NEWS_SITEMAP}
        return {}

    @staticmethod
    def _get_whole_text(soup) -> Optional[List[str]]:
        """The page's `main` holds three sections: headline, photo caption, body. The body is
        the one with the most paragraph text (the MUI class names are generated, not stable).
        Taking its direct children leaves out the ads and the WhatsApp box between them."""
        sections = soup.select("main section")
        if not sections:
            return None
        body = max(sections, key=lambda s: sum(len(p.get_text()) for p in s.find_all("p", recursive=False)))
        texts = []
        for tag in body.find_all(_BODY_TAGS, recursive=False):
            items = tag.find_all("li") if tag.name in ("ul", "ol") else [tag]
            texts.extend(preprocess_text(item.get_text()) for item in items)
        return [text for text in texts if text]

    def _get_reporter_from_text(self, soup) -> List[str]:
        """There is no byline element; the person is the NewsArticle's JSON-LD `author`."""
        reporters = []
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or "")
                for node in data.get("@graph", [data]):
                    authors = node.get("author") or []
                    for author in authors if isinstance(authors, list) else [authors]:
                        if author.get("@type") == "Person" and author.get("name"):
                            reporters.append(author["name"].strip())
            except (ValueError, AttributeError, TypeError) as e:
                logger.warning(f"Unparseable ld+json on {self.website_name}: {e}")
        return list(dict.fromkeys(reporters))
