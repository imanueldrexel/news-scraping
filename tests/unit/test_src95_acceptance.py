"""SRC-95 (#683) acceptance: restore article-page published_at on INVESTORID/EMITENNEWS/OKEZONE
and overwrite :00:00-rounded sitemap timestamps while preserving SYS-114 on already-exact rows."""
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("VERBOSE", "False")
os.environ.setdefault("PARALLELIZE", "False")
os.environ.setdefault("REQUEST_MAX_RETRIES", "1")

import pytest
from bs4 import BeautifulSoup
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from newscrawler.core.importance_filter import FilterDecision
from newscrawler.domain.dtos.dataflow.details.news_details_dto import NewsDetailsDTO
from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO
from newscrawler.domain.services.crawler_service_impl import CrawlerServiceImpl
from newscrawler.infrastructure.datasource.dataflow.model.news_data_model import NewsSitemapModel
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_sitemap_data_source import (
    SQLAlchemySitemapDataSource,
)
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.table import SitemapTable
from newscrawler.infrastructure.datasource.scrapers.bloomberg_technoz.bloombergtechnoz_crawler import (
    BloombergTechnozCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.detik.detik_crawler import DetikCrawler
from newscrawler.infrastructure.datasource.scrapers.emitennews.emitennews_crawler import (
    EmitennewsCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.idn_financials.idnfinancials_crawler import (
    IDNFinancialsCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.investor_id.investorid_crawler import (
    InvestorIDCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.okezone.okezone_crawler import OkezoneCrawler
from newscrawler.infrastructure.datasource.scrapers.warta_ekonomi.warta_ekonomi_crawler import (
    WartaEkonomiCrawler,
)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

WIB = timezone(timedelta(hours=7))
ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"


class _StaticLoader:
    def __init__(self, html: str):
        self._html = html

    def get_soup(self, url: str):
        return BeautifulSoup(self._html, "html.parser")


def _fetch_from_html(crawler, html: str, link: str, source: str, sitemap_id: int = 101) -> NewsDetailsDTO:
    crawler.page_loader = _StaticLoader(html)
    sitemap = SitemapDTO(
        headline="Sample Headline",
        link=link,
        sources=source,
        category="news",
        timestamp=datetime(2026, 12, 19, tzinfo=WIB),
        sitemap_id=sitemap_id,
    )
    dto, reason = crawler._fetch_news_details(sitemap)
    assert dto is not None, f"_fetch_news_details failed: {reason}"
    return dto


def _sqlite_sitemap_ds():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(
            text(
                """CREATE TABLE sitemaps (
                    sitemap_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    headline TEXT,
                    link TEXT UNIQUE,
                    sources TEXT,
                    category TEXT,
                    posted_at INTEGER,
                    keywords JSON,
                    last_crawl_attempt TIMESTAMP,
                    crawl_status TEXT NOT NULL DEFAULT 'pending',
                    fetch_failures INTEGER NOT NULL DEFAULT 0,
                    last_fetch_error TEXT,
                    cluster_id INTEGER,
                    published_at DATETIME
                )"""
            )
        )
    client = SQLAlchemyClient()
    client.engine = engine
    client.Session = sessionmaker(bind=engine)
    return SQLAlchemySitemapDataSource(client), client


def _stored_published_at(client, sitemap_id: int):
    with client.get_session() as session:
        row = session.query(SitemapTable).filter(SitemapTable.sitemap_id == sitemap_id).one()
        return row.published_at


def _as_naive_wib(dt: datetime) -> datetime:
    return dt.astimezone(WIB).replace(tzinfo=None)


# ── AC1: INVESTORID, EMITENNEWS, OKEZONE article-page published_at ───────────


class TestAC1ArticlePagePublishedAt:
    def test_investorid_fixture_extracts_wib_published_at(self):
        html = (FIXTURES / "src95" / "investorid.html").read_text(encoding="utf-8")
        dto = _fetch_from_html(
            InvestorIDCrawler(),
            html,
            "https://investor.id/macroeconomy/466520/prabowo-bawa-pulang-potensi-investasi-hampir-us-95-miliar?page=all",
            "INVESTORID",
        )
        assert dto.published_at is not None
        assert dto.published_at.utcoffset() == timedelta(hours=7)
        assert (dto.published_at.year, dto.published_at.month, dto.published_at.day,
                dto.published_at.hour, dto.published_at.minute) == (2026, 12, 19, 17, 2)

    def test_emitennews_real_fixture_extracts_wib_published_at(self):
        html = (FIXTURES / "src95" / "emitennews.html").read_text(encoding="utf-8")
        dto = _fetch_from_html(
            EmitennewsCrawler(),
            html,
            "https://www.emitennews.com/news/ekspansi-global-koka-siapkan-kantor-cabang-di-sudan?page=all",
            "EMITENNEWS",
        )
        assert dto.published_at is not None
        assert dto.published_at.utcoffset() == timedelta(hours=7)
        assert (dto.published_at.year, dto.published_at.month, dto.published_at.day,
                dto.published_at.hour, dto.published_at.minute) == (2026, 12, 19, 17, 0)

    def test_emitennews_jsonld_and_meta_timestamps_extract_wib(self):
        body = "<div class='news-page-item'><p>" + ("Emiten perbankan mencatat pertumbuhan laba bersih. " * 6) + "</p></div>"
        meta_html = (
            '<html><head><meta property="article:published_time" content="2026-12-19T08:45:00Z"/></head>'
            f"<body>{body}</body></html>"
        )
        jsonld_html = (
            '<html><head><script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"NewsArticle","datePublished":"2026-12-19T14:32:00+07:00"}'
            f"</script></head><body>{body}</body></html>"
        )
        dto_meta = _fetch_from_html(
            EmitennewsCrawler(), meta_html, "https://www.emitennews.com/news/contoh-meta", "EMITENNEWS"
        )
        dto_jsonld = _fetch_from_html(
            EmitennewsCrawler(), jsonld_html, "https://www.emitennews.com/news/contoh-jsonld", "EMITENNEWS"
        )
        assert dto_meta.published_at == datetime(2026, 12, 19, 15, 45, tzinfo=WIB)
        assert dto_meta.published_at.utcoffset() == timedelta(hours=7)
        assert dto_jsonld.published_at == datetime(2026, 12, 19, 14, 32, tzinfo=WIB)
        assert dto_jsonld.published_at.utcoffset() == timedelta(hours=7)

    def test_okezone_fixture_extracts_wib_published_at(self):
        html = (FIXTURES / "src95" / "okezone.html").read_text(encoding="utf-8")
        dto = _fetch_from_html(
            OkezoneCrawler(),
            html,
            "https://news.okezone.com/read/2026/12/19/337/3260857/kejagung-ajukan-red-notice-buru-arif-kurniawan?page=all",
            "OKEZONE",
        )
        assert dto.published_at is not None
        assert dto.published_at.utcoffset() == timedelta(hours=7)
        assert (dto.published_at.year, dto.published_at.month, dto.published_at.day,
                dto.published_at.hour, dto.published_at.minute) == (2026, 12, 19, 11, 55)

    def test_bare_date_without_time_returns_none(self):
        html = (
            '<html><head><script type="application/ld+json">'
            '{"@type":"NewsArticle","datePublished":"2026-12-19"}'
            '</script></head><body><div class="body-content"><p>'
            + ("Bank Indonesia menahan suku bunga acuan. " * 6)
            + "</p></div></body></html>"
        )
        dto = _fetch_from_html(
            InvestorIDCrawler(), html, "https://investor.id/market/1/bare-date?page=all", "INVESTORID"
        )
        assert dto.published_at is None


# ── AC2: Controlled overwrite for DETIK, BLOOMBERGTECHNOZ, IDNFINANCIALS, WARTAEKONOMI ─


_AC2_CASES = [
    (
        "DETIK",
        DetikCrawler,
        FIXTURES / "src95" / "detik.html",
        "https://news.detik.com/suara-pembaca/d-8692969/topup-dana-saldo-tak-bertambah?page=all",
        datetime(2026, 10, 5, 14, 2, 14, tzinfo=WIB),
        datetime(2026, 10, 5, 14, 0, 0, tzinfo=WIB),
        datetime(2026, 10, 5, 13, 17, 45, tzinfo=WIB),
    ),
    (
        "BLOOMBERGTECHNOZ",
        BloombergTechnozCrawler,
        FIXTURES / "src85_bloombergtechnoz" / "longform.html",
        "https://www.bloombergtechnoz.com/detail-news/130001/longform-sample",
        datetime(2026, 12, 11, 23, 41, 26, tzinfo=WIB),
        datetime(2026, 12, 11, 23, 0, 0, tzinfo=WIB),
        datetime(2026, 12, 11, 22, 15, 10, tzinfo=WIB),
    ),
    (
        "IDNFINANCIALS",
        IDNFinancialsCrawler,
        FIXTURES / "idnfinancials" / "73160.html",
        "https://www.idnfinancials.com/id/news/73160/blokade-amerika-pangkas-ekspor-minyak",
        datetime(2026, 12, 14, 20, 40, 0, tzinfo=WIB),
        datetime(2026, 12, 14, 20, 0, 0, tzinfo=WIB),
        datetime(2026, 12, 14, 19, 25, 30, tzinfo=WIB),
    ),
    (
        "WARTAEKONOMI",
        WartaEkonomiCrawler,
        FIXTURES / "src95" / "wartaekonomi.html",
        "https://wartaekonomi.co.id/read655572/gubenur-jabar-dedi-mulyadi?page=all",
        datetime(2026, 12, 18, 0, 20, 0, tzinfo=WIB),
        datetime(2026, 12, 18, 0, 0, 0, tzinfo=WIB),
        datetime(2026, 12, 18, 0, 11, 5, tzinfo=WIB),
    ),
]


class TestAC2ControlledOverwrite:
    @pytest.mark.parametrize(
        "source,crawler_cls,fixture_path,link,expected_exact,rounded_ts,existing_exact",
        _AC2_CASES,
        ids=[c[0] for c in _AC2_CASES],
    )
    def test_exact_article_timestamp_overwrites_hour_rounded_and_preserves_exact(
        self, source, crawler_cls, fixture_path, link, expected_exact, rounded_ts, existing_exact
    ):
        html = fixture_path.read_text(encoding="utf-8")
        dto = _fetch_from_html(crawler_cls(), html, link, source)
        assert dto.published_at == expected_exact
        assert dto.published_at.utcoffset() == timedelta(hours=7)

        ds, client = _sqlite_sitemap_ds()

        # 1) Existing row with :00:00-rounded timestamp -> overwritten by exact article timestamp
        rounded_link = link + "&case=rounded"
        saved_rounded = ds.save_sitemaps([
            NewsSitemapModel(
                headline="h", link=rounded_link, sources=source, category="news",
                posted_at=rounded_ts, keywords=None, published_at=rounded_ts,
            )
        ])
        rounded_id = saved_rounded[0].sitemap_id
        changed = ds.update_published_at({rounded_id: dto.published_at})
        assert changed == 1
        assert _stored_published_at(client, rounded_id) == _as_naive_wib(expected_exact)

        # Also verify save_sitemaps controlled overwrite path for :00:00-rounded rows
        rounded_link_2 = link + "&case=rounded2"
        saved_rounded_2 = ds.save_sitemaps([
            NewsSitemapModel(
                headline="h", link=rounded_link_2, sources=source, category="news",
                posted_at=rounded_ts, keywords=None, published_at=rounded_ts,
            )
        ])
        ds.save_sitemaps([
            NewsSitemapModel(
                headline="h", link=rounded_link_2, sources=source, category="news",
                posted_at=rounded_ts, keywords=None, published_at=dto.published_at,
            )
        ])
        assert _stored_published_at(client, saved_rounded_2[0].sitemap_id) == _as_naive_wib(expected_exact)

        # 2) Existing row with already-exact timestamp -> untouched (SYS-114)
        exact_link = link + "&case=exact"
        saved_exact = ds.save_sitemaps([
            NewsSitemapModel(
                headline="h", link=exact_link, sources=source, category="news",
                posted_at=existing_exact, keywords=None, published_at=existing_exact,
            )
        ])
        exact_id = saved_exact[0].sitemap_id
        assert ds.update_published_at({exact_id: dto.published_at}) == 0
        assert _stored_published_at(client, exact_id) == _as_naive_wib(existing_exact)

        ds.save_sitemaps([
            NewsSitemapModel(
                headline="h", link=exact_link, sources=source, category="news",
                posted_at=existing_exact, keywords=None, published_at=dto.published_at,
            )
        ])
        assert _stored_published_at(client, exact_id) == _as_naive_wib(existing_exact)

    def test_null_published_at_is_populated_even_for_exact_hour_article(self):
        ds, client = _sqlite_sitemap_ds()
        saved = ds.save_sitemaps([
            NewsSitemapModel(
                headline="h", link="https://www.emitennews.com/news/top-of-hour",
                sources="EMITENNEWS", category="news",
                posted_at=datetime(2026, 12, 19, tzinfo=WIB), keywords=None, published_at=None,
            )
        ])
        sid = saved[0].sitemap_id
        top_of_hour = datetime(2026, 12, 19, 17, 0, 0, tzinfo=WIB)
        assert ds.update_published_at({sid: top_of_hour}) == 1
        assert _stored_published_at(client, sid) == _as_naive_wib(top_of_hour)

    def test_hour_rounded_incoming_does_not_churn_existing_hour_rounded(self):
        ds, client = _sqlite_sitemap_ds()
        first = datetime(2026, 12, 19, 14, 0, 0, tzinfo=WIB)
        second = datetime(2026, 12, 19, 15, 0, 0, tzinfo=WIB)
        saved = ds.save_sitemaps([
            NewsSitemapModel(
                headline="h", link="https://news.detik.com/berita/d-1/rounded",
                sources="DETIK", category="berita",
                posted_at=first, keywords=None, published_at=first,
            )
        ])
        sid = saved[0].sitemap_id
        assert ds.update_published_at({sid: second}) == 0
        assert _stored_published_at(client, sid) == _as_naive_wib(first)

    def test_crawler_service_writes_back_page_published_at_and_survives_db_error(self):
        with patch("newscrawler.domain.services.crawler_service_impl.SemanticImportanceFilter"):
            svc = CrawlerServiceImpl(data_flow_repo=MagicMock())
        svc.crawler_dict = {"INVESTORID": MagicMock()}
        svc.data_flow_repo.get_saved_category_pairs.return_value = None
        svc.data_flow_repo.save_newsdetails_data.side_effect = lambda dtos: [d.sitemap_id for d in dtos]
        svc.semantic_filter.classify.return_value = FilterDecision(False, "score", False)

        ts = datetime(2026, 12, 19, 17, 2, 11, tzinfo=WIB)
        svc.data_flow_repo.load_sitemap_data.return_value = [
            SitemapDTO(headline="H", link="https://investor.id/market/1/a", sources="INVESTORID", sitemap_id=7)
        ]
        svc.crawler_dict["INVESTORID"].batch_crawling_details.return_value = [
            NewsDetailsDTO(
                sitemap_id=7, extracted_text=["body text"], reporter=[],
                meta_data={"title": "H"}, published_at=ts,
            )
        ]

        svc.crawl_newsdetails("INVESTORID")
        svc.data_flow_repo.update_sitemap_published_at.assert_called_once_with({7: ts})

        # Failure in write-back must not lose the batch
        svc.data_flow_repo.update_sitemap_published_at.reset_mock()
        svc.data_flow_repo.update_sitemap_published_at.side_effect = RuntimeError("db hiccup")
        svc.semantic_filter.classify.return_value = FilterDecision(True, "allow", False)
        svc.data_flow_repo.save_chunk_data.return_value = [7]

        svc.crawl_newsdetails("INVESTORID")
        svc.data_flow_repo.mark_sitemaps_status.assert_any_call([7], "saved")
