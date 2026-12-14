import json
import logging
import re
from typing import List, Dict
from urllib.parse import urljoin

from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_CHILD_RE = re.compile(r"/sitemap-([a-z0-9_]+)\.xml$")
# `web` mirrors `news` without titles or dates; `images` and `tag` list no articles.
_NOT_BRANCHES = frozenset({"web", "images", "tag"})
# Desk accounts the JSON-LD names as author: the newsroom (Redaksi), the Bloomberg wire
# desk (News) and the referensi channel (Kilas, Referensi).
_DESK_AUTHORS = frozenset({"redaksi", "news", "kilas", "referensi"})
# "Sidhartha Shukla-Bloomberg News" / "Bloomberg News" above a wire story's lede.
_WIRE_BYLINE_RE = re.compile(r"^.{0,60}\bBloomberg( News)?$")
_DATELINE_RE = re.compile(r"^(Bloomberg Technoz,[^-–—]{0,40}[-–—]|Bloomberg,)\s*")
# "(lav)", the editor's initials closing a page, and the wire story's "-Dengan asistensi ..." credit.
_CREDIT_RE = re.compile(r"^(\([a-z]{2,5}\)$|[-\u2013\u2014]+\s*Dengan asistensi\b)")
_MAX_PAGES = 20


class BloombergTechnozCrawler(Crawler):
    # z_zone (readers' opinion column) and infografis (caption pages), SRC-85.
    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["BLOOMBERGTECHNOZ"]

    def __init__(self):
        super(BloombergTechnozCrawler, self).__init__()
        self.website_name = WebsiteName.BLOOMBERGTECHNOZ.value
        self.website_url = URL.BLOOMBERGTECHNOZ.value

    @staticmethod
    def _get_branches(soup) -> Dict[str, str]:
        branches = {}
        for sitemap in soup.find_all("sitemap"):
            loc = sitemap.find("loc")
            if not loc:
                continue
            link = loc.get_text(" ").strip()
            child = _CHILD_RE.search(link)
            if child and child.group(1) not in _NOT_BRANCHES:
                branches[child.group(1)] = link
        return branches

    def _load_page(self, url):
        """An article is cut into pages (news: `<url>/2`; longform: `<url>/page02.php`) and the
        site ignores `?page=all`, so every page's text blocks are appended to the first. A page
        that does not load fails the whole fetch: a cut article is not stored."""
        soup, reason = super()._load_page(url)
        if not soup:
            return soup, reason
        news = soup.find("div", class_="detail-in")
        chapters = soup.find_all("article", class_="detail-artikel")
        if news is None and not chapters:
            return soup, reason  # a sitemap, or a layout this crawler does not know
        body, tag, css = (news, "div", "detail-in") if news is not None else \
            (chapters[-1].parent, "article", "detail-artikel")
        article = url.split("?")[0].rstrip("/") + "/"
        next_href, seen = self._next_page(soup), {article}
        for number in range(2, _MAX_PAGES + 1):
            next_url = urljoin(article, next_href)
            if not next_url.startswith(article) or next_url in seen:
                break
            seen.add(next_url)
            page, reason = super()._load_page(next_url)
            if page is None:
                return None, f"page {number}: {reason}"
            next_href = self._next_page(page)  # read first: a longform's nav moves with its chapter
            for block in page.find_all(tag, class_=css):
                body.append(block)
        return soup, None

    @staticmethod
    def _next_page(soup) -> str:
        """The next page's href, or "" on the last page."""
        pager = soup.find("a", class_="pager__next", href=True)
        if pager:
            return pager["href"]
        for nav in soup.find_all("ul", class_="pagging"):
            for link in nav.find_all("a", href=True):
                if link.get_text(" ", strip=True).startswith("Selanjutnya"):
                    return link["href"]
        return ""

    def _get_whole_text(self, soup) -> List[str]:
        body = soup.find("div", class_="detail-in")
        if body is not None:
            # every descendant: referensi pages nest most of the body in extra divs
            blocks = [b for b in body.find_all(["p", "li"]) if not b.find_parent(class_="box-baca")]
        else:
            # longform: one <article> per chapter; pull quotes, charts and the staff box are divs
            blocks = []
            for chapter in soup.find_all("article", class_="detail-artikel"):
                for child in chapter.find_all(["p", "ul", "ol"], recursive=False):
                    if "pagging" not in child.get("class", []):
                        blocks.extend([child] if child.name == "p" else child.find_all("li"))
        # split/join, not preprocess_text: hand-wrapped longform lines must not glue words
        texts = [" ".join(block.get_text("").split()) for block in blocks]
        texts = [t for t in texts if t and not _CREDIT_RE.match(t)]
        if texts and _WIRE_BYLINE_RE.match(texts[0]):
            texts = texts[1:]
        if texts:
            texts[0] = _DATELINE_RE.sub("", texts[0])
        return texts

    def _get_reporter_from_text(self, soup) -> List[str]:
        for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
            try:
                data = json.loads(script.string or "", strict=False)
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict) and data.get("@type") == "NewsArticle":
                name = ((data.get("author") or {}).get("name") or "").strip()
                return [name] if name and name.lower() not in _DESK_AUTHORS else []
        return []
