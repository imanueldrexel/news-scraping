import json
import logging
import re
from typing import List, Dict
from urllib.parse import urljoin, urlparse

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
# "Sidhartha Shukla-Bloomberg News" / "Bloomberg News" above a wire story's lede. A longer
# line (several authors) counts only with the dash before the agency.
_WIRE_BYLINE_RE = re.compile(r"^(.{0,60}|.{0,200}[-\u2013\u2014]\s*)\bBloomberg( News)?$")
# A names-only author line with its "Bloomberg, " dateline in the next paragraph (SRC-108): a short
# line that does not end a sentence.
_AUTHOR_LINE_RE = re.compile(r"^.{0,100}(?<![.!?\"\u201d])$")
_DATELINE_RE = re.compile(r"^(Bloomberg Technoz,[^-–—]{0,40}[-–—]|Bloomberg,)\s*")
# "(lav)", the editor's initials closing a page, and the wire story's "-Dengan asistensi ..." credit.
_CREDIT_RE = re.compile(r"^(\([a-z]{2,5}\)$|[-\u2013\u2014]+\s*Dengan asistensi\b)")
_MAX_PAGES = 20
# The article's text containers, by layout: news/referensi/green, longform chapters, 2023-24 longform.
_BODIES = (("div", "detail-in"), ("article", "detail-artikel"), ("article", "details"))
# Inside them: related headlines, the repeated headline, page numbers.
_NOT_BODY = ["box-baca", "title-box", "pagging"]
# Lists a longform chapter wraps in a div: a timeline, a project list.
_DIV_LISTS = ["list-timeline", "list-bullet"]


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
        """An article is cut into pages (news `<url>/2`, static longform `page02.php`, 2023-24
        longform `?page=2`) and the site ignores `?page=all`, so every page's text is appended to
        the first. Every page or nothing: a cut article is not stored."""
        soup, reason = super()._load_page(url)
        if not soup:
            return soup, reason
        # SRC-99 (#735): a dead longform address answers 200 with the home page, without redirecting.
        canonical = soup.find("link", rel="canonical")
        key = self._page_key(canonical.get("href") if canonical else None)  # None: unparseable (SRC-105)
        if key and not key[0] and urlparse(url).path not in ("", "/"):
            return None, "soft-404: served the home page"
        article = url.split("?")[0].rstrip("/") + "/"
        next_url = self._next_page(soup, article, 2)
        if not next_url:
            return soup, None  # a sitemap, or an article on one page
        for tag, css in _BODIES:
            blocks = soup.find_all(tag, class_=css)
            if blocks:
                break
        else:
            return None, "paginated page of an unknown layout"
        # chapters are siblings; the other two layouts have one container to fill
        target = blocks[-1].parent if css == "detail-artikel" else blocks[0]
        number, seen = 2, {article}
        while next_url and next_url not in seen:
            if number > _MAX_PAGES:
                return None, f"more than {_MAX_PAGES} pages"
            seen.add(next_url)
            page, reason = super()._load_page(next_url)
            if page is None:
                return None, f"page {number}: {reason}"
            number += 1
            next_url = self._next_page(page, article, number)  # read first: a chapter's nav moves with it
            blocks = page.find_all(tag, class_=css)
            if not blocks:
                return None, f"page {number - 1}: no article body"
            for block in blocks:
                target.append(block)
        return soup, None

    @staticmethod
    def _next_page(soup, article: str, number: int) -> str:
        """The URL of page `number` of this article, or "" when this page is the last."""
        pager = soup.find("a", class_="pager__next", href=True)
        hrefs = [pager["href"]] if pager else [
            link["href"] for nav in soup.find_all("ul", class_="pagging") for link in nav.find_all("a", href=True)
            if link.get_text(" ", strip=True).startswith("Selanjutnya") or link["href"].endswith(f"?page={number}")]
        for href in hrefs:
            url = urljoin(article, href)
            if url.startswith(article):
                return url
        return ""

    def _get_whole_text(self, soup) -> List[str]:
        body = soup.find("div", class_="detail-in")
        if body is None:
            body = soup.find("article", class_="details")
        if body is not None:
            # every descendant: referensi pages nest their text in extra divs, 2023-24 longforms in tables
            blocks = [b for b in body.find_all(["p", "li"]) if not b.find_parent(class_=_NOT_BODY)]
        else:
            # longform: one <article> per chapter; pull quotes, charts and the staff box are divs,
            # and so is the wrapper of a timeline or a bullet list
            blocks = []
            for chapter in soup.find_all("article", class_="detail-artikel"):
                for child in chapter.find_all(["p", "ul", "ol", "div"], recursive=False):
                    if child.name == "div":
                        if child.find("ul", class_=_DIV_LISTS):
                            # a timeline <li> holds its year in <h3> and its description in <p>
                            blocks.extend(b for b in child.find_all(["h3", "p", "li"])
                                          if not (b.name == "li" and b.find("p"))
                                          # a timeline's year, where its <li> is skipped
                                          and (b.name != "h3" or (b.parent.name == "li" and b.parent.find("p")
                                                               and b.find_parent(class_="list-timeline")))
                                          and not b.find_parent(class_=_NOT_BODY))
                    elif "pagging" not in child.get("class", []):
                        blocks.extend([child] if child.name == "p" else child.find_all("li"))
        # split/join, not preprocess_text: hand-wrapped longform lines must not glue words
        texts = [" ".join(block.get_text("").split()) for block in blocks]
        texts = [t for t in texts if t and not _CREDIT_RE.match(t)]
        if texts and (_WIRE_BYLINE_RE.match(texts[0]) or
                      len(texts) > 1 and texts[1].startswith("Bloomberg,") and _AUTHOR_LINE_RE.match(texts[0])):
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
