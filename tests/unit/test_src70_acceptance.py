"""SRC-70 (#568): MERDEKA's index lists one mixed /sitemap-news.xml plus <section>/sitemap-archive.xml files;
the old `/uang/sitemap.xml` branch is gone, so 0 branches parsed."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import category_gate

ARCHIVES = ["peristiwa", "uang", "politik", "gaya", "artis", "teknologi", "cek-fakta", "trending"]
INDEX = (
    '<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    "<sitemap><loc>https://www.merdeka.com/sitemap-news.xml</loc></sitemap>"
    + "".join(f"<sitemap><loc>https://www.merdeka.com/{s}/sitemap-archive.xml</loc></sitemap>" for s in ARCHIVES)
    + "</sitemapindex>"
)
NEWS = "https://www.merdeka.com/sitemap-news.xml"


def _entry(section, n):
    return (f"<url><loc>https://www.merdeka.com/{section}/read/{n}/judul-{n}</loc>"
            f"<news:news><news:publication_date>2026-12-02T05:41:17+07:00</news:publication_date>"
            f"<news:title>Judul {n}</news:title></news:news></url>")


def test_ac1_the_news_sitemap_is_a_branch_and_no_archive_is():
    branches = CRAWLER_DICT["MERDEKA"]._get_branches(BeautifulSoup(INDEX, "xml"))
    assert NEWS in branches.values()
    assert not [link for link in branches.values() if "sitemap-archive" in link]


def test_ac2_rows_carry_their_section_and_the_soft_one_is_not_stored(monkeypatch):
    crawler = CRAWLER_DICT["MERDEKA"]
    sitemap = BeautifulSoup(
        "<urlset>" + _entry("uang", 1) + _entry("peristiwa", 2) + _entry("gaya", 3) + "</urlset>", "html.parser")
    monkeypatch.setattr(crawler, "list_branches", lambda: {"news": NEWS})
    monkeypatch.setattr(crawler, "_load_page", lambda url: (sitemap, None))
    listing = crawler.get_news_in_bulk()
    assert {e["link"].split("/")[3]: e["category"] for e in listing} == {"uang": "uang", "peristiwa": "peristiwa"}
    assert not [e for e in listing if str(e["category"]).startswith("http")]


def test_ac2_gaya_is_denied_for_merdeka_only():
    assert category_gate("gaya", "MERDEKA") == "deny"
    assert category_gate("gaya", "DETIK") is None
