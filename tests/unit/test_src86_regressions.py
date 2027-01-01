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
        " Editor: Galih Pratama. Editor: M. Rifqi",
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


SUMMARY = "<ul><li>Ringkasan artikel.</li></ul>"


class TestSummaryBox:
    """Interrogate F1: the box is matched however the heading is typed, and only where it opens the body."""

    @pytest.mark.parametrize("box", [
        f"<p><strong>Poin&nbsp;Penting</strong></p>{SUMMARY}",
        f"<p><strong>Poin Penting&nbsp;:</strong></p>{SUMMARY}",
        f"<p><strong>Poin </strong><strong>Penting</strong></p>{SUMMARY}",
        f"<p><strong>Poin Penting</strong></p><p>&nbsp;</p>\n{SUMMARY}",
        "<h4>Poin Penting</h4><ol><li>Ringkasan artikel.</li></ol>",
        f"<figure><figcaption>Foto: Istimewa</figcaption></figure><h3>Poin  Penting</h3>{SUMMARY}",
    ])
    def test_the_opening_box_is_dropped(self, box):
        assert _body(f"{box}<p>{FIRST}</p><p>{LAST}</p>") == [FIRST, LAST]

    def test_a_section_of_that_name_further_down_stays(self):
        assert _body(f"<p>{FIRST}</p><h2>Poin Penting</h2><ul><li>Satu</li></ul><p>{LAST}</p>") == \
            [FIRST, "Poin Penting", "Satu", LAST]

    def test_the_box_is_removed_from_the_soup_for_a_fallback_extractor(self):
        soup = BeautifulSoup(
            f'<div class="article-content"><p>Poin&nbsp;Penting</p>{SUMMARY}<p>{FIRST}</p></div>',
            "html.parser")
        InfobanknewsCrawler._get_whole_text(soup)
        assert soup.find("ul") is None
        assert soup.find("div").get_text(strip=True) == FIRST


class TestTailAndLineBreaks:
    """Interrogate F2: a <br> is a line boundary for the tail, and prose keeps its "(*)" and "Editor:"."""

    @pytest.mark.parametrize("ending", [
        "<br>Editor: Galih Pratama<br>Editor: M. Rifqi",
        "<br/>Editor: Galih Pratama<br/><br/>",
        " (*) <strong>Alfi Salima Puteri</strong><br>Editor: Galih Pratama",
    ])
    def test_tail_lines_after_a_br_are_cut(self, ending):
        assert _body(f"<p>{FIRST}</p><p>{LAST}{ending}</p>") == [FIRST, LAST]

    @pytest.mark.parametrize("label", ["Editor", "editor", "EDITOR"])
    def test_unpunctuated_prose_before_the_editor_line_keeps_only_the_prose(self, label):
        prose = "Perseroan menargetkan pertumbuhan dua digit"
        assert _body(f"<p>{FIRST}</p><p>{prose}<br>{label}: Galih Pratama</p>") == [FIRST, prose]

    @pytest.mark.parametrize("ending", [
        "Angka bertanda (*) merupakan data sementara.",
        "BBCA (*) saham pilihan hari ini",
        "Catatan (*) berlaku untuk seluruh angka yang belum diaudit oleh kantor akuntan publik perseroan.",
        "Ia resmi dilantik. Editor: Majalah Infobank ikut hadir.",
    ])
    def test_prose_in_the_last_paragraph_is_not_truncated(self, ending):
        assert _body(f"<p>{FIRST}</p><p>{ending}</p>") == [FIRST, ending]

    def test_a_newline_in_the_page_source_is_not_a_br(self):
        assert _body(f"<p>{FIRST}</p><p>Ia menjabat sebagai\nEditor: majalah sejak 2020</p>") == \
            [FIRST, "Ia menjabat sebagai Editor: majalah sejak 2020"]

    def test_a_br_between_two_words_becomes_one_space(self):
        assert _body("<p>First<br>Second</p>") == ["First Second"]

    def test_inline_markup_adds_no_space(self):
        prose = "Kasus itu diduga penipuan (fraud) besar."
        assert _body("<p>Kasus itu diduga penipuan (<em>fraud</em>) besar.</p>") == [prose]

    def test_subheadings_stay_in_the_body(self):
        assert _body(f"<p>{FIRST}</p><h2>Kinerja</h2><p>Satu.</p><h3>Target</h3><p>{LAST}</p>") == \
            [FIRST, "Kinerja", "Satu.", "Target", LAST]


def _article(name: str, extra: str = "") -> str:
    return f'{{"@type":"NewsArticle"{extra},"author":[{{"@type":"Person","name":"{name}"}}]}}'


class TestJsonLdShapes:
    """Interrogate F3: the shapes a WordPress SEO plugin emits."""

    @pytest.mark.parametrize("block", [
        '{"@context":"https://schema.org","@graph":[' + _article("Irawati") + "]}",
        "[" + _article("Irawati") + "]",
        "<!--" + _article("Irawati") + "-->",
        "<!-- schema -->\n" + _article("Irawati"),
        _article("Irawati") + "\n<!-- /schema -->",
        '{"@type":["NewsArticle"],"author":{"@type":["Person"],"name":"Irawati"}}',
    ])
    def test_the_author_is_found(self, block):
        assert _reporters(block) == ["Irawati"]

    def test_a_comment_marker_inside_a_json_string_is_left_alone(self):
        block = ('{"@type":"NewsArticle","headline":"<!--",'
                 '"author":{"@type":"Person","name":"Irawati"},"description":"-->"}')
        assert _reporters(block) == ["Irawati"]

    def test_a_single_author_object_adds_its_name(self):
        assert _reporters(
            _article("Irawati"),
            '{"@type":"NewsArticle","author":{"@type":"Person","name":"Galih Pratama"}}',
        ) == ["Irawati", "Galih Pratama"]

    def test_every_script_is_read(self):
        assert _reporters(_article("Irawati"), _article("Steven Widjaja"), _article("Irawati")) == \
            ["Irawati", "Steven Widjaja"]

    def test_a_reader_comment_in_the_graph_is_not_an_author(self):
        comment = '{"@type":"Comment","author":{"@type":"Person","name":"Pembaca"}}'
        assert _reporters('{"@graph":[' + comment + "," + _article("Irawati") + "]}") == ["Irawati"]

    def test_an_organization_in_the_graph_is_not_an_author(self):
        assert _reporters(
            '{"@graph":[{"@type":"NewsArticle","author":{"@type":["Organization"],"name":"Infobanknews"}}]}'
        ) == []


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
