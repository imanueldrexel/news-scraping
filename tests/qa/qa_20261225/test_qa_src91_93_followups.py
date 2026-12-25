"""QA of SRC-91..93 round 1, follow-ups (non-blocking; no AC names these). No network."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT

NAME = "BLOOMBERGTECHNOZ"
ROOT = "https://www.bloombergtechnoz.com"
MENU = "".join(f"<p>Jadwal Lengkap RDG Bank Indonesia Sepanjang 2027, berita pasar nomor {n} hari ini.</p>"
               for n in range(8))
ARTICLE_TEXT = "".join(f"<p>Pemerintah menyiapkan kebijakan energi nomor {n} untuk dibahas bersama parlemen.</p>"
                       for n in range(8))


class _Loader:
    def __init__(self, html):
        self.html = html

    def get_soup(self, url):
        return BeautifulSoup(self.html, "html.parser")


def _details(monkeypatch, canonical, body):
    """One longform URL answered with `body` (HTTP 200) and the given canonical link."""
    crawler = CRAWLER_DICT[NAME]
    html = (f'<html><head><title>Bloomberg Technoz</title><link rel="canonical" href="{canonical}"></head>'
            f"<body><main>{body}</main></body></html>")
    monkeypatch.setattr(crawler, "page_loader", _Loader(html))
    monkeypatch.setattr(crawler, "parallelize", False)
    monkeypatch.setattr(crawler, "_newspaper_fallback", lambda url: None)
    listed = [{"link": f"{ROOT}/longform/konsolidasi/?page=all", "headline": "Konsolidasi BUMN Karya",
               "timestamp": crawler.default_time, "category": "longform", "sources": NAME}]
    dto = list(crawler.batch_crawling_sitemap(listed, NAME))[0]
    object.__setattr__(dto, "sitemap_id", 1)
    return list(crawler.batch_crawling_details([dto], NAME))


def test_control_a_longform_page_is_stored(monkeypatch):
    article = f'<article class="detail-artikel">{ARTICLE_TEXT}</article>'
    result = _details(monkeypatch, f"{ROOT}/longform/konsolidasi/", article)
    assert result[0].meta_data["extractor"] == "site" and result[0].extracted_text


def test_the_home_page_served_for_a_dead_longform_url_is_not_an_article(monkeypatch):
    result = _details(monkeypatch, ROOT, f'<div class="home">{MENU}</div>')
    assert not any(d.extracted_text for d in result), [d.extracted_text for d in result]


def _timeline():
    soup = BeautifulSoup('<article class="detail-artikel"><div><ul class="list-timeline">'
                         "<li><h3>1982-1983</h3><p>PLTP Kamojang Unit 1 resmi beroperasi.</p></li>"
                         "</ul></div></article>", "html.parser")
    return "\n".join(CRAWLER_DICT[NAME]._get_whole_text(soup))


def test_control_a_timeline_description_is_returned():
    assert "PLTP Kamojang Unit 1 resmi beroperasi." in _timeline()


def test_a_timeline_entry_keeps_its_year():
    assert "1982-1983" in _timeline()
