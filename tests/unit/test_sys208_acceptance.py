"""SYS-208 (#472) acceptance: an article about the question's subject outranks a passing mention."""
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from newscrawler.web.filters import Filters
from newscrawler.web.keywords import KeywordQuery
from newscrawler.web.query_processor import QueryProcessor

TODAY = date(2026, 11, 27)
MENTION_PARA = (
    "Pasar keuangan domestik mencermati keputusan suku bunga Bank Indonesia pada rapat dewan gubernur bulan ini."
)
ABOUT_PARA = (
    "Rapat Dewan Gubernur Bank Indonesia memutuskan menaikkan suku bunga acuan BI Rate sebesar 25 bps menjadi 6 persen."
)


def _client_with_title_scores(scores):
    class _Session:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=None):
            texts = (params or {}).get("texts") or []
            rows = [SimpleNamespace(value=scores(t)) for t in texts]
            return MagicMock(fetchall=MagicMock(return_value=rows))

    client = MagicMock()
    client.get_session.side_effect = lambda: _Session()
    return client


def _build_qp(semantic_hits, fts_hits, kq, opening_scores, title_scores):
    qp = QueryProcessor.__new__(QueryProcessor)
    qp.faiss_ds = MagicMock()
    qp.faiss_ds.search_l2.return_value = [dict(h) for h in semantic_hits]
    qp.faiss_ds.similarity.side_effect = lambda q, texts, ids=None: [0.30] * len(texts)
    qp.faiss_ds.opening_similarity.side_effect = (
        lambda queries, titles, l1_texts, l1_ids=None: [opening_scores(t) for t in titles]
    )
    qp.client = _client_with_title_scores(title_scores)
    qp.summarizer = None
    qp.usage = MagicMock()
    qp._keyword_query = MagicMock(return_value=kq)
    qp._fts_search = MagicMock(side_effect=lambda *a, **kw: [dict(h) for h in fts_hits])
    qp._coverage = MagicMock(side_effect=lambda _kq, texts: [1.0] * len(texts))
    qp._holds_subject = MagicMock(side_effect=lambda _kq, texts: [True] * len(texts))
    qp._attach_metadata = lambda hits: hits
    return qp


@pytest.mark.parametrize(
    "question",
    [
        "Apa keputusan Bank Indonesia soal suku bunga terbaru?",
        "Apa keputusan Bank Indonesia soal suku bunga sekarang?",
    ],
)
@pytest.mark.parametrize(
    "a_kw, b_kw, b_days_old",
    [
        (1.0, 0.5, 30),
        (1.0, 0.0, 60),
        (0.8, 0.5, 14),
    ],
)
def test_ac1_about_article_outranks_passing_mention_regardless_of_recency_and_coverage(
    question, a_kw, b_kw, b_days_old
):
    article_a = {
        "sitemap_id": 1,
        "title": "IHSG Dibuka Menguat 0,35% ke Level 5.323",
        "l1_text": "Indeks Harga Saham Gabungan mengawali perdagangan di zona hijau pagi ini bersama saham perbankan.",
        "l1_embedding_id": "l1-a",
        "text_content": MENTION_PARA,
        "posted_at": TODAY.strftime("%Y%m%d"),
        "posted_date": TODAY,
        "semantic_score": 0.80,
        "keyword_score": a_kw,
    }
    b_day = TODAY - timedelta(days=b_days_old)
    article_b = {
        "sitemap_id": 2,
        "title": "BI Rate Naik 25 BPS Menjadi 6 Persen",
        "l1_text": ABOUT_PARA,
        "l1_embedding_id": "l1-b",
        "text_content": ABOUT_PARA,
        "posted_at": b_day.strftime("%Y%m%d"),
        "posted_date": b_day,
        "semantic_score": 0.70,
        "keyword_score": b_kw,
    }
    kq = KeywordQuery(
        words=["keputusan", "bank", "indonesia", "suku", "bunga"],
        weights={"keputusan": 0.2, "bank": 0.2, "indonesia": 0.2, "suku": 0.2, "bunga": 0.2},
        anchors=["bank", "suku", "bunga"],
        names=["bank"],
        need=2,
    )
    qp = _build_qp(
        [article_a, article_b],
        [],
        kq,
        opening_scores=lambda title: 0.72 if "BI Rate" in title else 0.38,
        title_scores=lambda title: 0.50 if "BI Rate" in title else 0.0,
    )
    hits = qp.retrieve(question, Filters(), TODAY)
    assert [h["sitemap_id"] for h in hits] == [2, 1]


def test_ac1_unknown_name_about_article_outranks_passing_mention_via_headline_coverage():
    article_a = {
        "sitemap_id": 1,
        "title": "Berita Pasar Hari Ini",
        "l1_text": "Pasar saham bergerak fluktuatif pada sesi pagi di bursa domestik.",
        "l1_embedding_id": "l1-a",
        "text_content": (
            "Dalam sesi diskusi juga disinggung sekilas soal Danantara oleh analis pasar modal "
            "pada perdagangan saham pagi ini di Jakarta."
        ),
        "posted_at": TODAY.strftime("%Y%m%d"),
        "posted_date": TODAY,
        "semantic_score": 0.58,
        "keyword_score": 1.0,
    }
    b_day = TODAY - timedelta(days=20)
    article_b = {
        "sitemap_id": 2,
        "title": "Danantara Kelola Dividen BUMN",
        "l1_text": "Danantara akan mengelola dividen seluruh BUMN strategis mulai tahun depan.",
        "l1_embedding_id": "l1-b",
        "text_content": (
            "Pengelolaan dana Danantara menjadi sorotan utama pelaku pasar dalam laporan resmi "
            "pemerintah yang dirilis pada bulan ini."
        ),
        "posted_at": b_day.strftime("%Y%m%d"),
        "posted_date": b_day,
        "semantic_score": 0.0,
        "keyword_score": 1.0,
    }
    kq = KeywordQuery(
        words=["danantara"],
        weights={"danantara": 1.0},
        anchors=["danantara"],
        names=["danantara"],
        need=1,
    )
    qp = _build_qp(
        [article_a],
        [article_b],
        kq,
        opening_scores=lambda title: 0.20 if "Danantara" in title else 0.30,
        title_scores=lambda title: 1.0 if "Danantara" in title else 0.0,
    )
    hits = qp.retrieve("Apa itu Danantara?", Filters(), TODAY)
    assert [h["sitemap_id"] for h in hits] == [2, 1]
