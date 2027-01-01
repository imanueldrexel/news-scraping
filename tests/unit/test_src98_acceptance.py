"""SRC-98 (#712) frozen acceptance tests for KompasCrawler._get_reporter_from_text.

Verifies AC1:
- Given saved KOMPAS HTML fixtures containing div.read__credit__item blocks with
  reporter (Penulis), editor (Editor), and external source (Sumber: e.g. The Verge,
  Live Science, Disdik Bandung, Mothership) links, KompasCrawler._get_reporter_from_text(soup)
  returns only reporter names and excludes external source and editor attributions.
- Also verifies real live KOMPAS DOM shapes (div.read__credit__item id="editor",
  div.read__credit__item Sumber, and modern div.credit-title Penulis vs Tim Redaksi).
"""
from bs4 import BeautifulSoup
import pytest

from newscrawler.infrastructure.datasource.scrapers.kompas.kompas_crawler import KompasCrawler


@pytest.fixture
def crawler():
    return KompasCrawler()


class TestSrc98KompasWriterRoleFiltering:
    def test_keeps_penulis_and_drops_editor_and_sumber_links(self, crawler):
        html = """
        <html><body>
          <div class="read__credit clearfix">
            <div class="read__credit__item" id="penulis">
              <span>Penulis</span>
              <a href="https://indeks.kompas.com/profile/101/Rina.Wijaya">Rina Wijaya</a>
            </div>
            <div class="read__credit__item" id="editor">
              <span>Editor</span>
              <a href="https://indeks.kompas.com/profile/324/Ferril.Dennys">Ferril Dennys</a>
            </div>
            <div class="read__credit__item">
              <span>Sumber</span>
              <a href="https://www.theverge.com" rel="nofollow" target="_blank">The Verge</a>
            </div>
          </div>
        </body></html>
        """
        soup = BeautifulSoup(html, "html.parser")
        assert crawler._get_reporter_from_text(soup) == ["Rina Wijaya"]

    @pytest.mark.parametrize(
        "source_name,href",
        [
            ("The Verge", "https://www.theverge.com"),
            ("Live Science", "https://www.livescience.com"),
            ("Disdik Bandung", "http://"),
            ("Mothership", "http://www.mothership.sg"),
        ],
    )
    def test_sumber_only_block_returns_empty(self, crawler, source_name, href):
        html = f"""
        <html><body>
          <div class="read__credit top clearfix">
            <div class="read__credit__item">
              <span>Sumber</span>
              <a href="{href}" rel="nofollow" target="_blank">{source_name}</a>
            </div>
          </div>
        </body></html>
        """
        soup = BeautifulSoup(html, "html.parser")
        assert crawler._get_reporter_from_text(soup) == []

    def test_editor_only_block_returns_empty(self, crawler):
        html = """
        <html><body>
          <div class="read__credit clearfix">
            <div class="read__credit__item" id="editor">
              <span>Editor</span>
              <a href="http://indeks.kompas.com/profile/324/Ferril.Dennys">Ferril Dennys</a>
            </div>
          </div>
        </body></html>
        """
        soup = BeautifulSoup(html, "html.parser")
        assert crawler._get_reporter_from_text(soup) == []

    def test_multiple_penulis_links_kept_while_editor_and_sumber_excluded(self, crawler):
        html = """
        <html><body>
          <div class="read__credit clearfix">
            <div class="read__credit__item">
              <span>Penulis</span>
              <a href="https://indeks.kompas.com/profile/1/Agus.Santoso">Agus Santoso,</a>
              <a href="https://indeks.kompas.com/profile/2/Dewi.Lestari">Dewi Lestari</a>
            </div>
            <div class="read__credit__item">
              <span>Editor</span>
              <a href="https://indeks.kompas.com/profile/3/Sandro.Gatra">Sandro Gatra</a>
            </div>
            <div class="read__credit__item">
              <span>Sumber</span>
              <a href="https://www.livescience.com">Live Science</a>
            </div>
          </div>
        </body></html>
        """
        soup = BeautifulSoup(html, "html.parser")
        assert crawler._get_reporter_from_text(soup) == ["Agus Santoso", "Dewi Lestari"]

    def test_inline_text_label_without_span_filters_by_role(self, crawler):
        html = """
        <html><body>
          <div class="read__credit clearfix">
            <div class="read__credit__item">
              Penulis: <a href="https://indeks.kompas.com/profile/10/Budi.Hartono">Budi Hartono</a>
            </div>
            <div class="read__credit__item">
              Editor: <a href="https://indeks.kompas.com/profile/11/Sandro.Gatra">Sandro Gatra</a>
            </div>
            <div class="read__credit__item">
              Sumber: <a href="https://www.theverge.com">The Verge</a>
            </div>
          </div>
        </body></html>
        """
        soup = BeautifulSoup(html, "html.parser")
        assert crawler._get_reporter_from_text(soup) == ["Budi Hartono"]

    def test_unlabeled_credit_item_is_excluded_fail_closed(self, crawler):
        html = """
        <html><body>
          <div class="read__credit clearfix">
            <div class="read__credit__item">
              <a href="https://example.com">Unknown External</a>
            </div>
          </div>
        </body></html>
        """
        soup = BeautifulSoup(html, "html.parser")
        assert crawler._get_reporter_from_text(soup) == []

    def test_modern_credit_title_penulis_kept_and_sumber_dropped(self, crawler):
        # Mirrors live bandung.kompas.com DOM: modern credit-title Penulis + read__credit__item Sumber
        html = """
        <html><body>
          <div class="credit-title">
            <div class="credit-title-name">
              <div class="credit-title-nameEditor">Albertus Adit</div>
            </div>
            <p>Penulis</p>
          </div>
          <div class="read__credit top clearfix">
            <div class="read__credit__item">
              <span>Sumber</span>
              <a href="http://" rel="nofollow" target="_blank">Disdik Bandung</a>
            </div>
          </div>
        </body></html>
        """
        soup = BeautifulSoup(html, "html.parser")
        assert crawler._get_reporter_from_text(soup) == ["Albertus Adit"]

    def test_modern_credit_title_tim_redaksi_and_sumber_both_excluded(self, crawler):
        # Mirrors live www.kompas.com/tren DOM: Tim Redaksi + Sumber Mothership
        html = """
        <html><body>
          <div class="credit-title">
            <div class="credit-title-name">
              <div class="credit-title-nameEditor">Afif Khoirul Muttaqin,</div>
              <div class="credit-title-nameEditor">Danur Lambang Pristiandaru</div>
            </div>
            <p>Tim Redaksi</p>
          </div>
          <div class="read__credit top clearfix">
            <div class="read__credit__item">
              <span>Sumber</span>
              <a href="http://www.mothership.sg" rel="nofollow" target="_blank">Mothership</a>
            </div>
          </div>
        </body></html>
        """
        soup = BeautifulSoup(html, "html.parser")
        assert crawler._get_reporter_from_text(soup) == []

    def test_deduplicates_same_reporter_across_legacy_and_modern_blocks(self, crawler):
        html = """
        <html><body>
          <div class="credit-title">
            <div class="credit-title-name">
              <div class="credit-title-nameEditor">Sakina Rakhma Diah Setiawan</div>
            </div>
            <p>Penulis</p>
          </div>
          <div class="read__credit clearfix">
            <div class="read__credit__item" id="penulis">
              <span>Penulis</span>
              <a href="https://indeks.kompas.com/profile/99/Sakina">Sakina Rakhma Diah Setiawan</a>
            </div>
          </div>
        </body></html>
        """
        soup = BeautifulSoup(html, "html.parser")
        assert crawler._get_reporter_from_text(soup) == ["Sakina Rakhma Diah Setiawan"]
