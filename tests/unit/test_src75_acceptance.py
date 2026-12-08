"""SRC-75 (#573): INEWS lists every hard-news www section, and keeps one copy of an
article its sitemaps list under several hosts (SRC-29: each `/read/<id>/` article is
listed on ~112 regional hosts, only its home host serves it)."""
from bs4 import BeautifulSoup

from newscrawler.core.page_loader import requests_page_loader
from newscrawler.core.page_loader.page_loader import PageLoader
from newscrawler.infrastructure.datasource.scrapers.inews.inews_crawler import INewsCrawler

WWW = "https://www.inews.id"
INDEX_URL = f"{WWW}/sitemap.xml"
HARD = ["finance/bisnis", "finance/makro", "news/nasional", "news/internasional", "daerah"]
PARENTS = ["finance", "news"]
SOFT = ["sport/soccer", "lifestyle/seleb", "lifestyle/film", "travel/kuliner"]
REGIONAL = ["https://bogor.inews.id/sitemap.xml", "https://ambon.inews.id/sitemap.xml"]


def _index(sections, extra=()):
    locs = [f"{WWW}/{s}/sitemap.xml" for s in sections] + list(extra)
    return (
        '<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<sitemap><loc>{loc}</loc></sitemap>" for loc in locs)
        + "</sitemapindex>"
    )


def test_ac1_key_set_is_the_finance_hard_news_and_daerah_leaves():
    soup = BeautifulSoup(_index(PARENTS + HARD + SOFT, REGIONAL), "xml")
    branches = INewsCrawler._get_branches(soup)
    assert branches == {s: f"{WWW}/{s}/sitemap.xml" for s in HARD}
    assert not [k for k in branches if INewsCrawler.is_soft_branch(k)]
    assert not [k for k in branches if k.lower().startswith("http") or "://" in k]


def _urlset(links):
    return (
        '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">'
        + "".join(
            f"<url><loc>{link}</loc><news:news><news:title>Judul {i}</news:title>"
            f"<news:publication_date>2026-12-04T07:00:00+07:00</news:publication_date></news:news></url>"
            for i, link in enumerate(links)
        )
        + "</urlset>"
    )


class _Site(PageLoader):
    """Serves the index, one branch sitemap, and per-article answers: 'live', or a reason."""

    def __init__(self, listed, answers):
        self.pages = {INDEX_URL: _index(["news/nasional"]), f"{WWW}/news/nasional/sitemap.xml": _urlset(listed)}
        self.answers = answers
        self.fetched = []

    def get_soup(self, url):
        return self.get_soup_with_reason(url)[0]

    def get_soup_with_reason(self, url):
        self.fetched.append(url)
        if url in self.pages:
            return BeautifulSoup(self.pages[url], "xml"), None
        answer = self.answers[url.split("?")[0]]
        return (BeautifulSoup("<html><body>ok</body></html>", "html.parser"), None) if answer == "live" else (None, answer)


def _scraped_links(monkeypatch, listed, answers):
    monkeypatch.setattr(requests_page_loader, "host_resolves", lambda host: None)
    crawler = INewsCrawler()
    crawler.page_loader = _Site(listed, answers)
    dtos = crawler.batch_crawling_sitemap(crawler.get_news_in_bulk(), crawler.website_name)
    return [d.link.split("?")[0] for d in dtos]


def test_ac2_one_dto_per_article_id_the_live_hosts_and_a_timeout_never_drops_a_host(monkeypatch):
    gowa = "https://gowa.inews.id/read/716996/kebakaran-gudang-di-tenjo-bogor"
    bogor = "https://bogor.inews.id/read/716996/kebakaran-gudang-di-tenjo-bogor"
    www = f"{WWW}/news/nasional/rupiah-ditutup-melemah"
    # a 404 drops the dead copy; the live host's copy is the one DTO
    assert _scraped_links(monkeypatch, [gowa, bogor, www], {gowa: "HTTP 404", bogor: "live"}) == [bogor, www]
    # a timeout is no evidence: with the other copy a 404, the timed-out host's copy is kept
    assert _scraped_links(
        monkeypatch, [gowa, bogor], {gowa: "ReadTimeout after 3 retries", bogor: "HTTP 404"}
    ) == [gowa]
    # a timeout before the live copy does not cost the article
    assert _scraped_links(
        monkeypatch, [gowa, bogor], {gowa: "ConnectTimeout after 3 retries", bogor: "live"}
    ) == [bogor]
