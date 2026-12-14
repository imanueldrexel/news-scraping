"""BloombergTechnozCrawler behaviour beyond the SRC-85 ACs: the longform page chain,
desk accounts and the lines that are not article text. Markup copied from the live pages."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.infrastructure.datasource.scrapers.bloomberg_technoz import bloombergtechnoz_crawler as module

BASE = "https://www.bloombergtechnoz.com/longform/panas-bumi/"


def _chapter(text, *nav):
    links = "".join(f'<li><a href="{href}">{label}<i></i></a></li>' for href, label in nav)
    return f'<article class="detail-artikel"><p>{text}</p><ul class="pagging">{links}</ul></article>'


class _Loader:
    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def get_soup(self, url):
        self.asked.append(url)
        html = self.pages.get(url)
        return None if html is None else BeautifulSoup(html, "html.parser")


def _load(monkeypatch, pages, url):
    crawler = CRAWLER_DICT["BLOOMBERGTECHNOZ"]
    loader = _Loader(pages)
    monkeypatch.setattr(crawler, "page_loader", loader)
    soup, reason = crawler._load_page(url)
    return crawler, loader, soup, reason


def _longform():
    return {
        f"{BASE}?page=all": _chapter("Bab satu.", ("page02.php", "Selanjutnya")),
        f"{BASE}page02.php": _chapter("Bab dua.", ("index.php", "Sebelumnya"), ("page03.php", "Selanjutnya")),
        f"{BASE}page03.php": _chapter("Bab tiga.", ("page02.php", "Sebelumnya")),
    }


def test_longform_chapters_on_later_pages_are_kept_in_order(monkeypatch):
    crawler, loader, soup, _ = _load(monkeypatch, _longform(), f"{BASE}?page=all")
    assert crawler._get_whole_text(soup) == ["Bab satu.", "Bab dua.", "Bab tiga."]
    assert loader.asked == [f"{BASE}?page=all", f"{BASE}page02.php", f"{BASE}page03.php"]


def test_a_longform_page_that_does_not_load_fails_the_fetch(monkeypatch):
    pages = _longform()
    del pages[f"{BASE}page03.php"]
    _, _, soup, reason = _load(monkeypatch, pages, f"{BASE}?page=all")
    assert soup is None and reason.startswith("page 3:")


def test_a_pager_that_leaves_the_article_is_not_followed(monkeypatch):
    pages = {f"{BASE}?page=all": _chapter("Bab satu.", ("/longform/lain/page02.php", "Selanjutnya"))}
    _, loader, soup, _ = _load(monkeypatch, pages, f"{BASE}?page=all")
    assert soup is not None and loader.asked == [f"{BASE}?page=all"]


def test_a_hand_wrapped_paragraph_keeps_its_word_breaks():
    soup = BeautifulSoup('<div class="detail-in"><p>Harga\nminyak\xa0 naik.</p></div>', "html.parser")
    assert CRAWLER_DICT["BLOOMBERGTECHNOZ"]._get_whole_text(soup) == ["Harga minyak naik."]


def test_desk_accounts_are_not_reporters():
    crawler = CRAWLER_DICT["BLOOMBERGTECHNOZ"]
    for name in ("Redaksi", "News", "Kilas", "Referensi"):
        soup = BeautifulSoup(f'<script type="application/ld+json">{{"@type": "NewsArticle", '
                             f'"author": {{"name": "{name}"}}}}</script>', "html.parser")
        assert crawler._get_reporter_from_text(soup) == [], name


def test_wire_credit_and_initials_are_not_body_text():
    soup = BeautifulSoup('<div class="detail-in"><p>Isi berita.</p><p>Dengan asistensi pemerintah, ekspor naik.</p>'
                         '<p>-Dengan asistensi Harry Suhartono.</p><p><strong>(ain)</strong></p></div>',
                         "html.parser")
    assert CRAWLER_DICT["BLOOMBERGTECHNOZ"]._get_whole_text(soup) == [
        "Isi berita.", "Dengan asistensi pemerintah, ekspor naik."]


# -- #658: the 2023-24 longform layout, cut into numbered `?page=N` pages ----

OLD = "https://www.bloombergtechnoz.com/longform/anggaran-janji-kampanye/"


def _old_page(body, pages=3):
    links = "".join(f'<li><a href="{OLD}{"?page=" + str(n) if n > 1 else ""}">{n}</a></li>' for n in range(1, pages + 1))
    return ('<main class="cd-main-content"><article class="details">'
            '<div class="title-box"><div class="title-details"><h1 class="title">Judul</h1><p class="desc">Judul lagi</p></div></div>'
            f'<div class="container smaller padding-top-lg">{body}</div></article>'
            f'<ul class="pagging centerpos">{links}</ul></main>')


def _old_longform():
    return {
        f"{OLD}?page=all": _old_page('<p>Bloomberg Technoz, Jakarta - Halaman satu.</p>'
                                     '<div class="box-quote"><h3 class="title-quote">Kutipan</h3></div>'),
        f"{OLD}?page=2": _old_page('<p>Halaman dua.</p><div><table><tr><td><p>Sel tabel.</p></td></tr></table></div>'),
        f"{OLD}?page=3": _old_page('<p>Halaman tiga.</p><ul><li>Butir program.</li></ul>'),
    }


def test_every_numbered_page_of_an_old_layout_longform_is_kept(monkeypatch):
    crawler, loader, soup, _ = _load(monkeypatch, _old_longform(), f"{OLD}?page=all")
    assert crawler._get_whole_text(soup) == ["Halaman satu.", "Halaman dua.", "Sel tabel.", "Halaman tiga.",
                                             "Butir program."]
    assert loader.asked == [f"{OLD}?page=all", f"{OLD}?page=2", f"{OLD}?page=3"]


def test_a_numbered_page_that_does_not_load_fails_the_fetch(monkeypatch):
    pages = _old_longform()
    del pages[f"{OLD}?page=3"]
    _, _, soup, reason = _load(monkeypatch, pages, f"{OLD}?page=all")
    assert soup is None and reason.startswith("page 3:")


def test_a_later_page_without_the_article_body_fails_the_fetch(monkeypatch):
    pages = _old_longform()
    pages[f"{OLD}?page=2"] = "<html><body><p>Halaman tidak ditemukan.</p></body></html>"
    _, _, soup, reason = _load(monkeypatch, pages, f"{OLD}?page=all")
    assert soup is None and reason == "page 2: no article body"


def test_a_paginated_page_of_an_unknown_layout_fails_the_fetch(monkeypatch):
    pages = {f"{OLD}?page=all": f'<div class="baru"><p>Halaman satu.</p></div>'
                                f'<ul class="pagging"><li><a href="{OLD}?page=2">2</a></li></ul>'}
    _, _, soup, reason = _load(monkeypatch, pages, f"{OLD}?page=all")
    assert soup is None and "unknown layout" in reason


def test_an_article_over_the_page_cap_is_not_stored_cut(monkeypatch):
    monkeypatch.setattr(module, "_MAX_PAGES", 2)
    _, _, soup, reason = _load(monkeypatch, _old_longform(), f"{OLD}?page=all")
    assert soup is None and reason == "more than 2 pages"

