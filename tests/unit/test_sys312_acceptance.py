"""SYS-312 (#667): Web edition reader (/edisi) acceptance tests (AC1-AC3).

Offline unit acceptance tests via FastAPI TestClient. Never loads MiniLM/Qdrant,
never touches Postgres or 127.0.0.1:8000.
"""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod

CSS_PATH = Path(app_mod.__file__).parent / "static" / "style.css"

SAMPLE_EDITION = {
    "date": "2026-12-11",
    "title": "Ringkasan Berita 5 Menit",
    "dateline": "Jumat, 11 Desember 2026",
    "hook": "Pasar domestik menanti sinyal suku bunga Bank Indonesia di tengah penguatan dolar AS.",
    "sixty_seconds": [
        "IHSG ditutup menguat tipis ke 7.340 ditopang saham perbankan besar.",
        "Bank Indonesia menjaga stabilitas nilai tukar rupiah di kisaran Rp15.890.",
    ],
    "market_strip": [
        {
            "symbol": "IHSG",
            "label": "IHSG",
            "value": "7.340,25",
            "change": "+0,42%",
            "change_pct": 0.42,
            "direction": "up",
            "source_url": "https://www.kontan.co.id/news/ihsg-menguat",
            "source_name": "Kontan",
            "verified_by_lake": True,
            "as_of": "16:00 WIB",
        },
        {
            "symbol": "USDIDR",
            "label": "USD/IDR",
            "value": "Rp15.890",
            "change": "-0,18%",
            "change_pct": -0.18,
            "direction": "down",
            "source_url": "https://www.bisnis.com/news/rupiah",
            "source_name": "Bisnis.com",
            "verified_by_lake": True,
            "as_of": "16:00 WIB",
        },
    ],
    "lead_stories": [
        {
            "id": 1,
            "topic": "markets",
            "section_name": "Pasar",
            "judul": "Saham Perbankan Besar Menopang Kenaikan IHSG",
            "inti": "Aliran dana asing kembali masuk ke saham perbankan berkapitalisasi besar.",
            "poin": [
                "BBCA dan BMRI mencatat transaksi bersih asing tertinggi hari ini.",
                "Volume perdagangan naik 12% dibanding rata-rata sepekan.",
            ],
            "mengapa_penting": "Kinerja sektor keuangan menjadi indikator utama minat investor global.",
            "portals": 4,
            "sources": [
                {
                    "outlet": "Kontan",
                    "url": "https://www.kontan.co.id/news/bbca-bmri-asing",
                    "headline": "Asing Borong BBCA dan BMRI",
                    "sitemap_id": 1001,
                },
                {
                    "outlet": "Bisnis.com",
                    "url": "https://www.bisnis.com/news/ihsg-bank-besar",
                    "headline": "Bank Besar Dorong IHSG",
                    "sitemap_id": 1002,
                },
            ],
            "terkait_tickers": ["BBCA", "BMRI"],
            "is_arc": False,
        },
        {
            "id": 2,
            "topic": "macro_policy",
            "section_name": "Kebijakan & Makroekonomi",
            "judul": "BI Siapkan Strategi Stabilisasi Jelang Akhir Tahun",
            "inti": "Bank Indonesia memantau likuiditas pasar valas menjelang libur akhir tahun.",
            "poin": [
                "Intervensi triple intervention tetap disiagakan.",
            ],
            "mengapa_penting": "Stabilitas rupiah menjaga biaya impor pangan dan energi tetap terkendali.",
            "portals": 3,
            "sources": [
                {
                    "outlet": "CNBC Indonesia",
                    "url": "https://www.cnbcindonesia.com/market/bi-rupiah",
                    "headline": "BI Kawal Rupiah Akhir Tahun",
                    "sitemap_id": 1003,
                },
            ],
            "terkait_tickers": [],
            "is_arc": False,
        },
    ],
    "quick_hits": [
        {
            "id": 10,
            "topic": "commodities_energy",
            "section_short": "Komoditas",
            "text": "Harga batu bara acuan bertahan di kisaran US$130 per ton.",
            "source_url": "https://www.kontan.co.id/news/batubara",
            "source_name": "Kontan",
        },
    ],
    "stat_of_day": {
        "value": "Rp1,4 triliun",
        "label": "Net buy asing di pasar reguler pekan ini",
        "context": "Masuk terbesar sejak kuartal ketiga tahun berjalan.",
    },
    "watch_next": [
        "Rapat Dewan Gubernur Bank Indonesia pekan depan.",
        "Rilis data neraca perdagangan BPS awal bulan.",
    ],
    "poll": {
        "question": "Ke mana arah BI Rate pada rapat bulan ini?",
        "options": [
            {"key": "tahan", "label": "Tahan di level sekarang"},
            {"key": "turun", "label": "Turun 25 bps"},
            {"key": "naik", "label": "Naik 25 bps"},
        ],
    },
    "sponsor_slot": {
        "label": "Mitra Edisi",
        "title": "Laporan Riset Pasar 2027",
        "body": "Unduh ringkasan proyeksi sektor perbankan dan energi Indonesia.",
        "cta_text": "Pelajari selengkapnya",
        "cta_url": "https://example.com/riset-2027",
    },
    "article_count": 420,
    "outlet_count": 24,
    "digest_stories": 2,
    "footer": "Disusun dari 420 artikel lintas 24 portal berita Indonesia.",
    "format": "v2",
    "schema_version": "2.0",
}

PRE_V2_MARKDOWN = """# Ringkasan Berita 5 Menit

*Selasa, 10 November 2026*

## Dalam 60 Detik

- Rupiah menguat ke Rp15.700 per dolar AS.
- OJK menerbitkan aturan baru pembiayaan hijau.

## Pasar

### Rupiah Menguat di Awal Pekan

Nilai tukar rupiah menguat seiring meredanya imbal hasil obligasi AS.

- Aliran modal masuk ke SBN meningkat.

[Baca di Kontan](https://www.kontan.co.id/news/rupiah-nov)

<script>alert("xss")</script>
"""


def _make_store(digests_dir: Path, ticker_map=None):
    from newscrawler.web.newsletter_pages import NewsletterStore

    store = NewsletterStore(db_client=None, digests_dir=digests_dir)
    if ticker_map is not None:
        store.resolve_entity_links = lambda tickers: {
            t.upper(): ticker_map[t.upper()]
            for t in tickers
            if t.upper() in ticker_map
        }
    return store


@pytest.fixture
def edisi_client(tmp_path, monkeypatch):
    (tmp_path / "2026-12-11-edition.json").write_text(
        json.dumps(SAMPLE_EDITION, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    edition_no_sponsor = dict(SAMPLE_EDITION)
    edition_no_sponsor["date"] = "2026-12-12"
    edition_no_sponsor["dateline"] = "Sabtu, 12 Desember 2026"
    edition_no_sponsor.pop("sponsor_slot", None)
    (tmp_path / "2026-12-12-edition.json").write_text(
        json.dumps(edition_no_sponsor, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (tmp_path / "2026-11-10-ringkas.md").write_text(
        PRE_V2_MARKDOWN,
        encoding="utf-8",
    )

    store = _make_store(tmp_path, ticker_map={"BBCA": 42, "BMRI": 99})
    monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: store)

    # Guardrail: /edisi* must NEVER touch MiniLM, Qdrant, or QueryProcessor.
    def _forbidden(*args, **kwargs):
        raise AssertionError("MiniLM/Qdrant/QueryProcessor must never be loaded on /edisi routes")

    monkeypatch.setattr(app_mod, "_get_processor", _forbidden)
    monkeypatch.setattr(app_mod, "_get_dense_repo", _forbidden)
    monkeypatch.setattr(app_mod.dense_backend, "load_encoder", _forbidden)

    return TestClient(app_mod.app, cookies={"ns2_lang": "id"})


class TestAC1EditionReaderAndPalette:
    def test_get_edisi_renders_full_v2_edition_without_rag(self, edisi_client):
        resp = edisi_client.get("/edisi/2026-12-11")
        assert resp.status_code == 200
        html = resp.text

        # Navigation link in shared header
        assert 'href="/edisi"' in html
        assert "Edisi Harian" in html

        # Papan Pasar strip
        assert "Papan Pasar" in html
        assert "7.340,25" in html
        assert "Rp15.890" in html

        # Hook
        assert "Pasar domestik menanti sinyal suku bunga Bank Indonesia" in html

        # All lead_stories with multi-source links and Terkait /entitas/{id} links
        assert "Saham Perbankan Besar Menopang Kenaikan IHSG" in html
        assert "BI Siapkan Strategi Stabilisasi Jelang Akhir Tahun" in html
        assert 'href="https://www.kontan.co.id/news/bbca-bmri-asing"' in html
        assert 'href="https://www.bisnis.com/news/ihsg-bank-besar"' in html
        assert 'href="/entitas/42"' in html
        assert 'href="/entitas/99"' in html
        assert "BBCA" in html and "BMRI" in html

        # Quick hits, stat_of_day, watch_next, confident footer
        assert "Harga batu bara acuan bertahan di kisaran US$130 per ton." in html
        assert "Rp1,4 triliun" in html
        assert "Net buy asing di pasar reguler pekan ini" in html
        assert "Rapat Dewan Gubernur Bank Indonesia pekan depan." in html
        assert "Disusun dari 420 artikel lintas 24 portal berita Indonesia." in html

    def test_get_edisi_archive_lists_editions(self, edisi_client):
        resp = edisi_client.get("/edisi")
        assert resp.status_code == 200
        assert 'href="/edisi/2026-12-11"' in resp.text
        assert 'href="/edisi/2026-11-10"' in resp.text

    def test_coastal_sky_palette_tokens_and_dark_mode_rules(self):
        css = CSS_PATH.read_text(encoding="utf-8")
        css_upper = css.upper()
        for hex_code in ("#E5F2FB", "#FCFDFE", "#162A3D", "#D97736", "#FFF9EA", "#E8F7F2"):
            assert hex_code in css_upper, f"Missing Coastal Sky token {hex_code} in style.css"

        # Both dark-mode blocks must define --edisi-* overrides
        dark_attr = re.search(r':root\[data-theme="dark"\]\s*\{(.*?)\}', css, re.S)
        dark_media = re.search(r':root:not\(\[data-theme="light"\]\)\s*\{(.*?)\}', css, re.S)
        assert dark_attr and "--edisi-" in dark_attr.group(1)
        assert dark_media and "--edisi-" in dark_media.group(1)


class TestAC2MissingMalformedAndPreV2Fallback:
    def test_missing_date_returns_404(self, edisi_client):
        resp = edisi_client.get("/edisi/2099-01-01")
        assert resp.status_code == 404

    @pytest.mark.parametrize("bad_date", ["not-a-date", "2026-13-45", "20261211"])
    def test_malformed_date_returns_400(self, edisi_client, bad_date):
        resp = edisi_client.get(f"/edisi/{bad_date}")
        assert resp.status_code == 400

    def test_pre_v2_ringkas_markdown_fallback_returns_200(self, edisi_client):
        resp = edisi_client.get("/edisi/2026-11-10")
        assert resp.status_code == 200
        html = resp.text
        assert "Rupiah Menguat di Awal Pekan" in html
        assert "OJK menerbitkan aturan baru pembiayaan hijau." in html
        assert '<script>alert("xss")</script>' not in html


class TestAC3PollAndSponsorSlot:
    def test_poll_post_returns_htmx_partial_with_counts_and_bars(self, edisi_client):
        # Sponsor is shown when configured
        page_with_sponsor = edisi_client.get("/edisi/2026-12-11")
        assert page_with_sponsor.status_code == 200
        assert "Laporan Riset Pasar 2027" in page_with_sponsor.text
        assert "edisi-sponsor" in page_with_sponsor.text

        # First vote on 'tahan' -> 1 vote, 100%
        r1 = edisi_client.post(
            "/api/edisi/2026-12-11/poll",
            data={"option_key": "tahan"},
            headers={"HX-Request": "true"},
        )
        assert r1.status_code == 200
        assert "<!DOCTYPE html>" not in r1.text
        assert "100%" in r1.text
        assert "Tahan di level sekarang" in r1.text
        assert "edisi-poll-bar" in r1.text

        # Second vote on 'turun' -> 1 vs 1, 50% each
        r2 = edisi_client.post(
            "/api/edisi/2026-12-11/poll",
            data={"option_key": "turun"},
            headers={"HX-Request": "true"},
        )
        assert r2.status_code == 200
        assert "50%" in r2.text

        # Invalid option_key returns 400
        bad = edisi_client.post(
            "/api/edisi/2026-12-11/poll",
            data={"option_key": "nonexistent"},
            headers={"HX-Request": "true"},
        )
        assert bad.status_code == 400

    def test_sponsor_slot_hidden_when_unconfigured(self, edisi_client):
        resp = edisi_client.get("/edisi/2026-12-12")
        assert resp.status_code == 200
        assert "edisi-sponsor" not in resp.text
        assert "Laporan Riset Pasar 2027" not in resp.text
