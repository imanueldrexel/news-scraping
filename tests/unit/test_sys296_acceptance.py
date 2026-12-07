"""SYS-296 (#609) acceptance tests -- ticker-news E5: trading-day coverage of outlet top-gainer/loser recap
headlines by 17:30 WIB.

Frozen at the red commit; never edited afterwards.
"""
import importlib.util
import os
import sys
from datetime import date, datetime, timedelta, timezone

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(REPO, "scripts", "experiments", "ticker_e5_recap.py")
WIB = timezone(timedelta(hours=7))


def _script():
    assert os.path.exists(SCRIPT), "scripts/experiments/ticker_e5_recap.py does not exist"
    exp_dir = os.path.dirname(SCRIPT)
    if exp_dir not in sys.path:
        sys.path.insert(0, exp_dir)
    spec = importlib.util.spec_from_file_location("ticker_e5_recap", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


RECAPS = [
    ("10 Saham Top Gainer Perdagangan Senin 2 November 2026, DFAM-MKNT Posisi Teratas", "IDXCHANNEL"),
    ("IHSG Anjlok 3,78% ke 4.904 pada Selasa (3/11/2026), ANTM, EMTK, HRTA Top Losers LQ45", "KONTAN"),
    ("IHSG Ditutup Menguat 0,46% ke 5.073, Top Gainers LQ45: WIFI, HRTA, GOTO, Senin (9/11)", "KONTAN"),
    ("Saham TOBA Melonjak 24,85 Persen, Simak Daftar Top Gainer dan Loser KOMPAS100", "KOMPAS"),
]
NOT_RECAPS = [
    ("Bank Central Asia (BBCA) Bagikan Dividen Interim Rp 50 per Saham", "KONTAN"),               # corporate news
    ("Saham RANS Melonjak, Raffi Ahmad Buka Suara soal Proyek Influencer", "IDXCHANNEL"),         # one ticker
    ("IHSG Ditutup Naik 0,32% ke 4.919 pada Rabu (4/11)", "KONTAN"),                              # generic wrap
    ("Daftar Saham PER Terendah & Tertinggi LQ45 (3 November 2026), ANTM dan PGEO Melesat", "KONTAN"),
    ("10 Saham Top Gainers Sepekan: VOKS Memimpin dengan Kenaikan 72 Persen", "IDXCHANNEL"),      # weekly
    ("20 Saham Top Gainer Perdagangan Oktober 2026, MKNT Catatkan Kenaikan Harga 1.000 Persen", "IDXCHANNEL"),
    ("IHSG Naik 0,97% ke 5.390 Sesi I, Senin (30/11), Top Gainers LQ45:INCO, EXCL, MDKA", "KONTAN"),  # midday
    ("IHSG Hari Ini Ditutup Menguat ke 4.919, BOBA-MKNT Pimpin Top Gainers", "INEWS"),            # not fast lane
]


def test_ac1_is_recap_headline_matches_movers_recaps_only():
    e5 = _script()
    for head, src in RECAPS:
        assert e5.is_recap_headline(head, src), (src, head)
    for head, src in NOT_RECAPS:
        assert not e5.is_recap_headline(head, src), (src, head)


def _row(e5, src, head, day, hhmm=None):
    published = None
    if hhmm:
        h, m = map(int, hhmm.split(":"))
        published = datetime(day.year, day.month, day.day, h, m, tzinfo=WIB)
    return e5.Article(src, head, published, int(day.strftime("%Y%m%d")))


IDX = "10 Saham Top Gainer Perdagangan {d}, AAAA-BBBB Posisi Teratas"
KONTAN = "IHSG Ditutup Naik 0,32% ke 4.919 pada {d}, PGEO, ANTM, INKP Top Gainers LQ45"


def test_ac2_compute_coverage_per_source_union_late_percentiles_and_recommendation(capsys):
    e5 = _script()
    days = e5.trading_days(date(2026, 11, 2), date(2026, 11, 8))      # Mon..Sun
    assert days == [date(2026, 11, d) for d in (2, 3, 4, 5, 6)]
    xmas = e5.trading_days(date(2026, 12, 21), date(2026, 12, 31))
    assert date(2026, 12, 25) not in xmas and date(2026, 12, 26) not in xmas and date(2026, 12, 22) in xmas

    d = days
    rows = [
        _row(e5, "IDXCHANNEL", IDX.format(d="Senin"), d[0], "16:30"),
        _row(e5, "KONTAN", KONTAN.format(d="Senin"), d[0], "16:10"),
        _row(e5, "IDXCHANNEL", IDX.format(d="Selasa"), d[1], "17:50"),       # late only
        _row(e5, "KONTAN", KONTAN.format(d="Rabu"), d[2], "16:08"),
        _row(e5, "IDXCHANNEL", IDX.format(d="Kamis"), d[3]),                 # undated only: not measurable
        _row(e5, "KONTAN", "IHSG Ditutup Naik 0,32% ke 4.919 pada Jumat (6/11)", d[4], "16:00"),  # no recap
    ]
    res = e5.compute_coverage(rows, days, cutoff_wib="17:30")
    out = capsys.readouterr().out
    assert res["trading_days"] == 5 and res["measurable_days"] == 4 and res["undated_days"] == 1
    assert abs(res["union_coverage"] - 2 / 4) < 1e-9, res
    assert abs(res["per_source"]["KONTAN"] - 2 / 4) < 1e-9 and abs(res["per_source"]["IDXCHANNEL"] - 1 / 4) < 1e-9
    assert res["late_recaps"] == 1
    assert (res["p50"], res["p90"]) == ("16:10", "17:50"), res     # each day's earliest dated recap
    assert res["recommendation"] == "OPTIONAL"
    assert "E5 RECOMMENDATION: OPTIONAL" in out

    every_day = [_row(e5, "KONTAN", KONTAN.format(d="x"), day, "16:08") for day in days]
    every_day[1] = _row(e5, "KONTAN", KONTAN.format(d="x"), days[1], "17:31")   # 4/5 = 0.80 on time
    res = e5.compute_coverage(every_day, days, cutoff_wib="17:30")
    out = capsys.readouterr().out
    assert abs(res["union_coverage"] - 0.80) < 1e-9 and res["late_recaps"] == 1
    assert res["recommendation"] == "FIXED" and "E5 RECOMMENDATION: FIXED" in out
