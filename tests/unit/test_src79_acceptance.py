"""SRC-79 (#587): acceptance tests for the WARTAEKONOMI homepage freshness poll (E2b)."""
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

WIB = timezone(timedelta(hours=7))
T0 = datetime(2026, 12, 7, 10, 0, tzinfo=WIB)


def _load_module():
    path = Path(__file__).resolve().parents[2] / "scripts" / "experiments" / "probe_homepage_freshness.py"
    assert path.exists(), f"{path} does not exist yet"
    spec = importlib.util.spec_from_file_location("probe_homepage_freshness", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


HOMEPAGE = """
<html><head>
<link rel="stylesheet" href="https://wartaekonomi.co.id/css/style.min.css?rand=Y9SUE1vx">
<link rel="preconnect" href="https://foto.wartaekonomi.co.id">
</head><body>
<a href="https://wartaekonomi.co.id/">Home</a>
<a href="https://wartaekonomi.co.id/kategori-4/makro">Makro</a>
<a href="https://wartaekonomi.co.id/tag/saham">saham</a>
<div class="headline">
  <a href="https://wartaekonomi.co.id/read652556/airlangga-klaim-daya-beli-masyarakat-masih-kuat-ini-buktinya">
    <img src="https://foto.wartaekonomi.co.id/files/arsip_foto_2026_12_04/airlangga.jpg"></a>
  <a href="https://wartaekonomi.co.id/read652556/airlangga-klaim-daya-beli-masyarakat-masih-kuat-ini-buktinya">
    Airlangga Klaim Daya Beli Masyarakat Masih Kuat</a>
</div>
<ul class="terbaru">
  <li><a href="https://wartaekonomi.co.id/read652647/tak-terjebak-isu-makar">Tak Terjebak Isu Makar</a></li>
  <li><a href="https://wartaekonomi.co.id/read652539/bei-tambah-3-emiten-ke-daftar-hsc">BEI Tambah 3 Emiten</a></li>
  <li><a href="https://wartaekonomi.co.id/read652647/tak-terjebak-isu-makar">Tak Terjebak Isu Makar</a></li>
</ul>
<a href="https://www.facebook.com/wartaekonomi">fb</a>
<a href="https://example.com/read123456/not-warta">elsewhere</a>
</body></html>
"""


def test_ac1_parse_homepage_returns_each_article_link_once_in_get_link_form():
    mod = _load_module()
    got = mod.parse_homepage(HOMEPAGE)
    expected = [
        "https://wartaekonomi.co.id/read652556/airlangga-klaim-daya-beli-masyarakat-masih-kuat-ini-buktinya"
        "?page=all",
        "https://wartaekonomi.co.id/read652647/tak-terjebak-isu-makar?page=all",
        "https://wartaekonomi.co.id/read652539/bei-tambah-3-emiten-ke-daftar-hsc?page=all",
    ]
    assert len(got) == len(set(got)), f"a link was returned twice: {got}"
    assert sorted(got) == sorted(expected)


def _items(lags_min, undated=0, start=0):
    """Report items [link, first_seen, pass, published]: dated ones lag by lags_min, undated have no time."""
    out = []
    for i, lag in enumerate(lags_min):
        pub = T0 + timedelta(minutes=10 * i)
        out.append([f"https://wartaekonomi.co.id/read{start + i}/x?page=all",
                    (pub + timedelta(minutes=lag)).isoformat(), 2, pub.isoformat()])
    for j in range(undated):
        out.append([f"https://wartaekonomi.co.id/read{start + 1000 + j}/y?page=all",
                    (T0 + timedelta(minutes=j)).isoformat(), 2, None])
    return out


FAST = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 30.0]       # p90 = 30.0 (boundary)


def test_ac2_pass_only_when_both_days_p90_le_30_and_coverage_ge_095():
    mod = _load_module()
    ok = mod.verdict({"2026-12-07": (_items(FAST), 0.95), "2026-12-08": (_items(FAST), 1.0)})
    assert ok.status == "PASS"
    assert ok.per_day["2026-12-07"].status == "PASS"

    slow_day2 = FAST[:-1] + [30.1]
    v = mod.verdict({"2026-12-07": (_items(FAST), 1.0), "2026-12-08": (_items(slow_day2), 1.0)})
    assert v.status == "FAIL"
    assert v.per_day["2026-12-08"].status == "FAIL"

    v = mod.verdict({"2026-12-07": (_items(FAST), 0.949), "2026-12-08": (_items(FAST), 1.0)})
    assert v.status == "FAIL"
    assert v.per_day["2026-12-07"].status == "FAIL"


def test_ac2_day_with_no_measured_lag_is_unmeasured_and_fails():
    mod = _load_module()
    v = mod.verdict({"2026-12-07": (_items(FAST), 1.0), "2026-12-08": ([], 1.0)})
    assert v.per_day["2026-12-08"].n == 0
    assert v.per_day["2026-12-08"].status == "UNMEASURED"
    assert v.status == "FAIL"

    only_undated = _items([], undated=5)
    v = mod.verdict({"2026-12-07": (_items(FAST), 1.0), "2026-12-08": (only_undated, 1.0)})
    assert v.per_day["2026-12-08"].status == "UNMEASURED"
    assert v.status == "FAIL"


def test_ac2_page_without_date_published_is_unjoined_never_lag_zero():
    mod = _load_module()
    # 3 slow dated pages + 30 undated: if undated counted as lag 0, p90 would be 0 and the day would pass.
    day2 = _items([40.0, 40.0, 40.0], undated=30)
    v = mod.verdict({"2026-12-07": (_items(FAST), 1.0), "2026-12-08": (day2, 1.0)})
    d = v.per_day["2026-12-08"]
    assert d.n == 3
    assert d.unjoined == 30
    assert d.p90 == 40.0
    assert d.status == "FAIL"
    assert v.status == "FAIL"
