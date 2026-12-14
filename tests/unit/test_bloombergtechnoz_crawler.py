"""BloombergTechnozCrawler behaviour beyond the SRC-85 ACs: the longform page chain,
desk accounts and the lines that are not article text. Markup copied from the live pages."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT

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
