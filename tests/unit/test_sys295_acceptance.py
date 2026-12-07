"""SYS-295 (#608) acceptance tests -- ticker-news E4: story-grouping merge precision and duplicate-collapse
recall on the Nov 2026 dev window.

Frozen at the red commit; never edited afterwards.
"""
import importlib
import importlib.util
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(REPO, "scripts", "experiments", "ticker_e4_stories.py")
ANCHORS_MOD = "newscrawler.core.ticker_story_anchors"
WIB = timezone(timedelta(hours=7))


def _script():
    assert os.path.exists(SCRIPT), "scripts/experiments/ticker_e4_stories.py does not exist"
    exp_dir = os.path.dirname(SCRIPT)
    if exp_dir not in sys.path:
        sys.path.insert(0, exp_dir)
    spec = importlib.util.spec_from_file_location("ticker_e4_stories", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _anchors():
    try:
        found = importlib.util.find_spec(ANCHORS_MOD) is not None
    except ModuleNotFoundError:
        found = False
    assert found, f"{ANCHORS_MOD} does not exist"
    return importlib.import_module(ANCHORS_MOD)


BODY_A = ("PT Bank Central Asia Tbk membukukan laba bersih Rp 41 triliun hingga kuartal ketiga tahun ini, "
          "naik dari periode yang sama tahun lalu, didorong penyaluran kredit korporasi dan dana murah. "
          "Presiden direktur perseroan menyebut rasio kredit bermasalah tetap terjaga di bawah dua persen, "
          "sementara margin bunga bersih stabil meski suku bunga acuan bertahan tinggi sepanjang tahun.")
BODY_B = ("Saham emiten telekomunikasi bergerak di zona merah pada perdagangan sesi pertama setelah investor "
          "asing mencatatkan aksi jual bersih di pasar reguler. Analis menilai tekanan berasal dari rencana "
          "belanja modal menara yang membengkak serta kompetisi tarif data seluler di luar Jawa yang ketat.")


# ── AC1: title stripping and the merge rule ───────────────────────────────────

def test_ac1_strip_title_tokens_and_should_merge():
    e4 = _script()
    toks = e4.strip_title_tokens("Laba BBCA Naik 12% Jadi Rp 41 Triliun pada Kuartal III 2026",
                                 "BBCA", ["Bank Central Asia"])
    assert "laba" in toks and "naik" in toks, toks
    for gone in ("bbca", "jadi", "pada", "rp", "triliun", "kuartal", "iii", "2026", "12", "%"):
        assert gone not in toks, (gone, toks)
    toks = e4.strip_title_tokens("Bank Central Asia (BBCA) Bagikan Dividen Interim Rp 50 per Saham", "BBCA",
                                 ["Bank Central Asia"])
    for gone in ("bank", "central", "asia", "bbca", "rp", "50", "per"):
        assert gone not in toks, (gone, toks)
    assert {"bagikan", "dividen", "interim"} <= toks, toks
    # any 4-letter ticker code is stripped, not only the item's own
    assert "tlkm" not in e4.strip_title_tokens("TLKM dan BBCA Kompak Menguat", "BBCA", [])

    t0 = datetime(2026, 11, 10, 9, 0, tzinfo=WIB)

    def item(sid, hours, head, body, src="KONTAN"):
        return e4.StoryItem(sid, src, "BBCA", t0 + timedelta(hours=hours), head, body, ("Bank Central Asia",))

    copy_a, copy_b = item(1, 0, "Laba BCA Melonjak", BODY_A), item(2, 3, "Bank Central Asia Cetak Rekor", BODY_A, "CNBC")
    assert e4.should_merge(copy_a, copy_b, 0.55), "a syndicated body copy within 24 h must merge"
    assert e4.should_merge(copy_a, copy_b, None), "MinHash-only must merge a body copy"
    far = item(3, 24.5, "Laba BCA Melonjak", BODY_A)
    assert not e4.should_merge(copy_a, far, 0.30), "a pair > 24 h apart must never merge"
    assert not e4.should_merge(far, copy_a, 0.30), "the 24 h rule is symmetric"

    same_title = item(4, 2, "BBCA: Laba Melonjak Rp 41 Triliun pada Kuartal III", BODY_B)
    a = item(5, 0, "Laba BCA Melonjak di Kuartal III 2026", BODY_A)
    j = e4.title_jaccard(e4.strip_title_tokens(a.headline, "BBCA", a.aliases),
                         e4.strip_title_tokens(same_title.headline, "BBCA", same_title.aliases))
    assert j > 0
    assert e4.should_merge(a, same_title, j), "title Jaccard == tau merges"
    assert not e4.should_merge(a, same_title, j + 0.01), "title Jaccard < tau and a different body must not merge"
    assert not e4.should_merge(a, same_title, None), "MinHash-only ignores titles"

    from newscrawler.core import syndication
    assert e4.MERGE_JACCARD == syndication.JACCARD == 0.8


# ── AC2: constructed same/different story anchors (pure) ──────────────────────

def test_ac2_construct_ticker_story_anchors_deterministic_and_disjoint():
    mod = _anchors()
    t0 = datetime(2026, 10, 1, 8, 0, tzinfo=WIB)
    def body_for(base, ticker, day, src):
        if day == 3:  # three unrelated stories on one day: no copies
            return " ".join(f"{src.lower()}{ticker.lower()}kata{i}" for i in range(60))
        return base if day == 0 else " ".join(reversed(base.split()))  # day 0 / day 20: three copies each

    cands = []
    sid = 100
    for ticker, company, base in (("BBCA", "Bank Central Asia", BODY_A), ("TLKM", "Telkom Indonesia", BODY_B)):
        for day in (0, 3, 20):
            for k, src in enumerate(("KONTAN", "CNBC", "IDXCHANNEL")):
                sid += 1
                cands.append(mod.StoryCandidate(sid, src, ticker, company, t0 + timedelta(days=day, hours=k),
                                                f"{ticker} berita hari {day} sumber {src}",
                                                body_for(base, ticker, day, src)))
    out1 = mod.construct_ticker_story_anchors(cands, seed=20261207, n_same=6, n_different=6)
    out2 = mod.construct_ticker_story_anchors(list(reversed(cands)), seed=20261207, n_same=6, n_different=6)
    assert [(p.anchor, p.a.sitemap_id, p.b.sitemap_id) for p in out1] == \
           [(p.anchor, p.a.sitemap_id, p.b.sitemap_id) for p in out2], "not deterministic"

    same = [p for p in out1 if p.anchor.label == "same"]
    diff = [p for p in out1 if p.anchor.label == "different"]
    assert same and diff, (len(same), len(diff))
    assert all(p.anchor.labeller == "constructed" for p in out1)
    for p in same:
        assert p.a.ticker == p.b.ticker and p.a.sitemap_id != p.b.sitemap_id
        assert abs(p.a.published_at - p.b.published_at) <= timedelta(hours=24)
        assert p.a.body == p.b.body, "a same-story anchor must be a syndicated copy"
    for p in diff:
        assert p.a.ticker == p.b.ticker
        assert abs(p.a.published_at - p.b.published_at) >= timedelta(days=14)
    key = lambda p: (p.a.ticker, frozenset((p.a.sitemap_id, p.b.sitemap_id)))  # noqa: E731
    assert not {key(p) for p in same} & {key(p) for p in diff}, "a pair is both same and different"
    assert len({key(p) for p in out1}) == len(out1), "a pair appears twice"
    assert len({p.anchor.item_id for p in out1}) == len(out1)


# ── AC3: Nov draw, overwrite guards, sweep and selection ──────────────────────

def test_ac3_draw_window_guards_sweep_and_selection(tmp_path, capsys):
    e4 = _script()
    assert (e4.DEV_START, e4.DEV_END) == (20261101, 20261130)
    assert e4.in_dev_window(20261101) and e4.in_dev_window(20261130)
    assert not e4.in_dev_window(20261031) and not e4.in_dev_window(20261201)
    assert tuple(e4.TITLE_TAUS) == (0.30, 0.35, 0.40, 0.45, 0.50, 0.55)
    assert tuple(e4.CONFIGS) == (0.30, 0.35, 0.40, 0.45, 0.50, 0.55, None), "the sweep needs MinHash-only (None)"
    assert str(e4.DRAW_PATH).replace("\\", "/").endswith("data/ticker_eval/e4_dev_20261207.json")
    assert str(e4.T4_FROZEN_PATH).replace("\\", "/").endswith("data/ticker_eval/e4_t4_frozen.json")

    merged = [("BBCA", i, i + 1) for i in range(0, 600, 2)]
    unmerged = [("TLKM", i, i + 1) for i in range(1000, 1600, 2)]
    path = tmp_path / "e4_dev.json"
    d1 = e4.freeze_e4_draw(path, merged, unmerged, seed=7, max_sitemap_id=10_000)
    assert path.exists() and json.loads(path.read_text())["precision"]["keys"] == d1["precision"]["keys"]
    assert d1["precision"]["n"] == 200
    with pytest.raises(SystemExit) as ex:
        e4.freeze_e4_draw(path, merged, unmerged, seed=7, max_sitemap_id=10_000)
    assert ex.value.code == 2, "overwriting the frozen draw must exit 2"
    other = tmp_path / "other.json"
    d2 = e4.freeze_e4_draw(path, merged, unmerged, seed=7, max_sitemap_id=10_000, out=other)
    assert other.exists() and d2["precision"]["keys"] == d1["precision"]["keys"], "same seed, same draw"

    # scoring: weights 1 (population == draw): precision on the config's merged subset, recall = caught / same
    p_keys = [("BBCA", 1, 2), ("BBCA", 3, 4), ("BBCA", 5, 6), ("BBCA", 7, 8)]
    r_keys = [("TLKM", 1, 2), ("TLKM", 3, 4)]
    verdicts = {p_keys[0]: "same", p_keys[1]: "same", p_keys[2]: "different", p_keys[3]: "same",
                r_keys[0]: "same", r_keys[1]: "different"}
    res = e4.score_config(p_keys, r_keys, merged={p_keys[0], p_keys[1], p_keys[2]}, verdicts=verdicts,
                          pop_merged=4, pop_unmerged=2)
    assert res["n"] == 3 and res["failures"] == 1 and abs(res["precision"] - 2 / 3) < 1e-9
    assert res["wilson_lb"] < res["precision"]
    assert abs(res["recall"] - 2 / 4) < 1e-9, res  # caught {p0, p1} of same {p0, p1, p3, r0}
    lo, hi = res["recall_ci"]
    assert lo < res["recall"] < hi

    results = [
        {"tau": 0.30, "wilson_lb": 0.85, "recall": 0.95},   # fails precision
        {"tau": 0.40, "wilson_lb": 0.91, "recall": 0.80},   # passes
        {"tau": 0.45, "wilson_lb": 0.93, "recall": 0.78},   # passes, lower recall
        {"tau": None, "wilson_lb": 0.99, "recall": 0.40},   # fails recall
    ]
    assert e4.select_threshold(results)["tau"] == 0.40
    assert e4.select_threshold([r for r in results if r["tau"] in (0.30, None)]) is None

    frozen = tmp_path / "e4_t4_frozen.json"
    e4.write_t4_frozen(frozen, results[1], {"seed": 7})
    assert json.loads(frozen.read_text())["title_tau"] == 0.40
    with pytest.raises(SystemExit) as ex:
        e4.write_t4_frozen(frozen, results[2], {"seed": 7})
    assert ex.value.code == 2, "overwriting e4_t4_frozen.json must exit 2"
    assert json.loads(frozen.read_text())["title_tau"] == 0.40
