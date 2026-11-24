"""SYS-236 (#516, ADR-036 stage 2): syndicated copies collapse into one group before any clustering. Body MinHash
Jaccard >= 0.8 within +-24 h by default, or cosine >= 0.95 with title-word Jaccard >= 0.6 by parameter. The earliest
copy is canonical (ties: lowest sitemap_id); copies count toward volume, not toward outlets."""
import os
from datetime import datetime, timedelta, timezone

import pytest

import newscrawler.core as core

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
T0 = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)
BODY = ("Komisi Pemberantasan Korupsi menahan dua pejabat dinas pekerjaan umum kabupaten setelah pemeriksaan "
        "selama sembilan jam di gedung merah putih pada Kamis malam terkait dugaan suap proyek jalan senilai "
        "dua belas miliar rupiah yang dianggarkan pada tahun lalu dan dikerjakan oleh tiga perusahaan kontraktor "
        "lokal yang kini juga diperiksa penyidik untuk menelusuri aliran dana kepada sejumlah pihak termasuk "
        "anggota dewan setempat yang diduga ikut menerima bagian dari komisi proyek tersebut menurut juru bicara")
OTHER = ("Bank Indonesia mempertahankan suku bunga acuan pada rapat dewan gubernur bulan ini dengan alasan "
         "menjaga stabilitas nilai tukar rupiah di tengah ketidakpastian global dan arus modal keluar dari pasar "
         "negara berkembang sementara inflasi inti tetap terkendali dalam kisaran sasaran yang ditetapkan")


def _syn():
    try:
        from newscrawler.core import syndication
    except ImportError:
        syndication = None
    assert syndication is not None, f"SYS-236: {core.__name__}.syndication does not exist"
    return syndication


def _article(sitemap_id, source, hours, body=BODY, title="KPK tahan dua pejabat PU", embedding=None):
    return _syn().Article(sitemap_id=sitemap_id, source=source, published_at=T0 + timedelta(hours=hours),
                          title=title, body=body, embedding=embedding)


def _ids(groups):
    return sorted(sorted(a.sitemap_id for a in g.members) for g in groups)


def test_ac1_copies_within_24h_form_one_group_and_the_earliest_is_canonical_ties_by_lowest_sitemap_id():
    near_copy = BODY.replace("sembilan jam", "delapan jam")
    articles = [_article(9, "KOMPAS", 2), _article(5, "DETIK", 0), _article(3, "CNN", 0),
                _article(7, "ANTARA", 23, body=near_copy)]
    groups = _syn().collapse(articles)
    assert _ids(groups) == [[3, 5, 7, 9]]
    assert groups[0].canonical.sitemap_id == 3, "the earliest published_at, the lowest sitemap_id on a tie"


def test_ac2_the_same_text_25h_apart_or_a_pair_below_the_threshold_stays_apart():
    syn = _syn()
    assert _ids(syn.collapse([_article(1, "KOMPAS", 0), _article(2, "DETIK", 25)])) == [[1], [2]]
    assert _ids(syn.collapse([_article(1, "KOMPAS", 0), _article(2, "DETIK", 1, body=OTHER)])) == [[1], [2]]
    half = " ".join(BODY.split()[:40] + OTHER.split()[:40])
    assert _ids(syn.collapse([_article(1, "KOMPAS", 0), _article(2, "DETIK", 1, body=half)])) == [[1], [2]]


def test_ac3_the_cosine_title_rule_groups_by_itself_and_each_group_reports_its_counts():
    syn = _syn()
    close, far = [1.0, 0.0, 0.0], [0.97, 0.243, 0.0]           # cosine ~0.97
    apart = [0.0, 1.0, 0.0]
    articles = [
        _article(1, "KOMPAS", 0, body=BODY, title="KPK tahan dua pejabat PU kabupaten", embedding=close),
        _article(2, "DETIK", 3, body=OTHER, title="KPK tahan dua pejabat PU kabupaten hari ini", embedding=far),
        _article(3, "DETIK", 5, body=OTHER, title="KPK tahan dua pejabat PU kabupaten", embedding=close),
        # the same body as 1, but far in meaning and title: the cosine rule alone must keep it apart
        _article(4, "ANTARA", 1, body=BODY, title="Bank sentral tahan suku bunga", embedding=apart),
    ]
    groups = syn.collapse(articles, rule="cosine")
    assert _ids(groups) == [[1, 2, 3], [4]]
    big = next(g for g in groups if len(g.members) == 3)
    assert (big.n_articles, big.n_canonical, big.n_outlets) == (3, 1, 2)
    assert big.canonical.sitemap_id == 1


def test_ac4_datasketch_2_0_0_is_pinned_and_imports_on_python_3_9():
    with open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8") as f:
        pins = [line.strip() for line in f]
    assert "datasketch==2.0.0" in pins
    try:
        from importlib.metadata import version
        installed = version("datasketch")
    except Exception as e:  # noqa: BLE001 -- not installed is the failure this test reports
        installed = repr(e)
    assert installed == "2.0.0"

