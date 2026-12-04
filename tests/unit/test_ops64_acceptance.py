"""OPS-64 (#583): sample_branch_titles.py must read an RSS-fed branch's <item>s.

ANTARANEWS's branches are RSS feeds; the script read only sitemap <url> entries
and printed '(empty sitemap)' for every kept feed.
"""
import importlib.util
import os

from bs4 import BeautifulSoup

from newscrawler.infrastructure.datasource.scrapers.antara_news.antara_news_crawler import AntaraNewsCrawler
from newscrawler.infrastructure.datasource.scrapers.kompas.kompas_crawler import KompasCrawler

_SCRIPT = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "experiments", "sample_branch_titles.py")
_spec = importlib.util.spec_from_file_location("sample_branch_titles_ops64", _SCRIPT)
sbt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sbt)


class _StubLoader:
    """Serves one document for every URL, parsed as RequestsPageLoader does."""

    def __init__(self, xml):
        self.xml = xml

    def get_soup(self, url):
        return BeautifulSoup(self.xml, "html.parser")


RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>ANTARA News - Terkini</title>
<item><title>Presiden lantik menteri baru</title>
<guid>https://www.antaranews.com/berita/1/presiden-lantik</guid>
<pubDate>Thu, 04 Dec 2026 10:00:00 +0700</pubDate></item>
<item><title>BI tahan suku bunga</title>
<guid>https://www.antaranews.com/berita/2/bi-tahan</guid>
<pubDate>Thu, 04 Dec 2026 09:00:00 +0700</pubDate></item>
<item><title>Banjir rendam Jakarta Utara</title>
<guid>https://www.antaranews.com/berita/3/banjir</guid>
<pubDate>Thu, 04 Dec 2026 08:00:00 +0700</pubDate></item>
</channel></rss>"""

SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
<url><loc>https://money.kompas.com/read/2026/12/04/1/a</loc>
<news:news><news:title>IHSG ditutup menguat</news:title></news:news></url>
<url><loc>https://money.kompas.com/read/2026/12/04/2/b</loc>
<news:news><news:title>Rupiah melemah tipis</news:title></news:news></url>
<url><loc>https://money.kompas.com/read/2026/12/04/3/c</loc>
<news:news><news:title>Harga beras naik</news:title></news:news></url>
</urlset>"""


def test_ac1_rss_branch_prints_its_item_titles():
    crawler = AntaraNewsCrawler()
    crawler.page_loader = _StubLoader(RSS)
    branches = {"terkini": "https://www.antaranews.com/rss/terkini.xml"}

    titles = sbt.from_live(crawler, "terkini", 3, branches)

    assert titles == ["Presiden lantik menteri baru", "BI tahan suku bunga", "Banjir rendam Jakarta Utara"]
    assert "(empty sitemap)" not in titles


def test_ac2_google_news_sitemap_branch_unchanged():
    crawler = KompasCrawler()
    crawler.page_loader = _StubLoader(SITEMAP)
    branches = {"money": "https://money.kompas.com/sitemap-news.xml"}

    titles = sbt.from_live(crawler, "money", 3, branches)

    assert titles == ["IHSG ditutup menguat", "Rupiah melemah tipis", "Harga beras naik"]
