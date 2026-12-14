"""SRC-86 (#653): edges the captured pages do not cover -- odd JSON-LD authors, a body
without the Poin Penting box, several or no "Editor:" tails, a broken sitemap."""
import pytest
from bs4 import BeautifulSoup

from newscrawler.infrastructure.datasource.scrapers.infobanknews.infobanknews_crawler import (
    InfobanknewsCrawler,
)

FIRST = "Jakarta – Bank membukukan laba Rp1 triliun."
LAST = "Perseroan menargetkan pertumbuhan dua digit."


def _body(inner: str):
    return InfobanknewsCrawler._get_whole_text(
        BeautifulSoup(f'<div class="article-content">{inner}</div>', "html.parser"))


def _reporters(*ld_blocks: str):
    scripts = "".join(f'<script type="application/ld+json">{block}</script>' for block in ld_blocks)
    return InfobanknewsCrawler()._get_reporter_from_text(BeautifulSoup(scripts, "html.parser"))


class TestJsonLdAuthor:
    @pytest.mark.parametrize("block", [
        '{"@type":"NewsArticle"}',
        '{"@type":"NewsArticle","author":null}',
        '{"@type":"NewsArticle","author":[]}',
        '{"@type":"NewsArticle","author":"Redaksi"}',
        '{"@type":"NewsArticle","author":[{"@type":"Organization","name":"Infobanknews"}]}',
        '{"@type":"NewsArticle","author":[{"@type":"Person"},{"@type":"Person","name":"  "},{"@type":"Person","name":7}]}',
        '[{"@type":"NewsArticle"}]',
        '{"@type":"NewsArticle","author":[',
        '',
    ])
    def test_no_person_name_means_no_reporter(self, block):
        assert _reporters(block) == []

    def test_no_script_at_all(self):
        assert _reporters() == []

    def test_every_person_once_across_blocks_skipping_the_broken_one(self):
        assert _reporters(
            "{not json",
            '{"@type":"NewsArticle","author":[{"@type":"Person","name":"Irawati"},'
            '{"@type":"Organization","name":"Infobanknews"},{"@type":"Person","name":" Galih Pratama "}]}',
            '{"@type":"WebPage","author":{"@type":"Person","name":"Irawati"}}',
        ) == ["Irawati", "Galih Pratama"]


class TestBody:
    def test_without_a_summary_box_the_first_list_stays(self):
        assert _body(f"<p>{FIRST}</p><ul><li>BBCA</li><li>BMRI</li></ul><p>{LAST} (*)</p>") == \
            [FIRST, "BBCA", "BMRI", LAST]

    def test_the_heading_without_a_list_drops_only_the_heading(self):
        assert _body(f"<p><strong>Poin Penting:</strong></p><p>{FIRST}</p><ul><li>BBCA</li></ul>") == \
            [FIRST, "BBCA"]

    def test_the_words_poin_penting_in_prose_stay(self):
        prose = "Poin penting dari rapat itu adalah penurunan suku bunga."
        assert _body(f"<p>{prose}</p><p>{LAST}</p>") == [prose, LAST]

    @pytest.mark.parametrize("tail", [
        "",
        "<p>Editor: Galih Pratama </p>",
        "<p>Editor : Galih Pratama</p><p>Editor: M. Rifqi</p>",
        "<p>(*)</p><p>Editor: Galih Pratama</p>",
        "<p>Editor: Galih Pratama</p><p>Baca juga: Judul Lain</p>",
    ])
    def test_editor_lines_after_the_body_are_dropped(self, tail):
        assert _body(f"<p>{FIRST}</p><p>{LAST} (*)</p>{tail}") == [FIRST, LAST]

    @pytest.mark.parametrize("ending", [
        " (*)",
        " (*) <strong>Steven Widjaja</strong>",
        " Editor: Galih Pratama",
        " (*)<br>Editor: Galih Pratama",
    ])
    def test_a_tail_inside_the_last_paragraph_is_cut(self, ending):
        assert _body(f"<p>{FIRST}</p><p>{LAST}{ending}</p>") == [FIRST, LAST]

    def test_the_marker_and_the_word_editor_inside_the_body_stay(self):
        middle = "Tanda (*) menandai data sementara. Ia menjabat sebagai Editor: majalah itu sejak 2020."
        assert _body(f"<p>{FIRST}</p><p>{middle}</p><p>{LAST}</p>") == [FIRST, middle, LAST]

    def test_a_list_item_holding_a_paragraph_is_read_once(self):
        assert _body(f"<p>{FIRST}</p><ol><li><p>Satu</p></li></ol>") == [FIRST, "Satu"]

    def test_a_body_that_is_only_tail_is_empty(self):
        assert _body("<p>(*)</p><p>Editor: Galih Pratama</p>") == []

    def test_a_page_without_the_container_yields_none(self):
        assert InfobanknewsCrawler._get_whole_text(
            BeautifulSoup("<article><p>Halaman lain.</p></article>", "html.parser")) is None


class TestBrokenSitemap:
    def _entries(self, xml: str):
        crawler = InfobanknewsCrawler()

        class _Loader:
            def get_soup(self, url):
                return BeautifulSoup(xml, "html.parser")

        crawler.page_loader = _Loader()
        return crawler, crawler._scrape(branch_link=crawler.website_url, branch_name="news")

    def test_a_truncated_file_keeps_the_complete_entries(self):
        crawler, entries = self._entries(
            "<urlset><url><loc>https://infobanknews.com/a</loc><news:news>"
            "<news:publication_date>2026-12-14T09:00:00+07:00</news:publication_date>"
            "<news:title>A</news:title></news:news></url>"
            "<url><loc>https://infobanknews.com/b</loc><news:news><news:publica"
        )
        saved = crawler.batch_crawling_sitemap(entries, crawler.website_name)
        assert [s.headline for s in saved] == ["A"]

    def test_entries_without_a_link_or_a_date_are_dropped(self):
        crawler, entries = self._entries(
            "<urlset><url><news:publication_date>2026-12-14T09:00:00+07:00</news:publication_date></url>"
            "<url><loc>https://infobanknews.com/c</loc></url></urlset>"
        )
        assert len(crawler.batch_crawling_sitemap(entries, crawler.website_name)) == 0

    def test_an_html_error_page_lists_nothing(self):
        _, entries = self._entries("<html><body><h1>502 Bad Gateway</h1></body></html>")
        assert entries == []
