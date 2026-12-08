"""SYS-278 (#586): acceptance tests for E1b event badges and the `badge` judge-panel task."""
from dataclasses import dataclass
import importlib.util
from pathlib import Path
import sys

from newscrawler.core import judge_panel as jp
from newscrawler.core.extraction_provider import Completion


ROOT = Path(__file__).resolve().parents[2]
E1B_PATH = ROOT / "scripts" / "experiments" / "ticker_badges_e1b.py"
BADGE_ANCHORS_PATH = ROOT / "newscrawler" / "core" / "badge_anchors.py"


def _load_e1b():
    assert E1B_PATH.exists(), f"{E1B_PATH} is not built"
    spec = importlib.util.spec_from_file_location("ticker_badges_e1b", E1B_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_badge_anchors():
    assert BADGE_ANCHORS_PATH.exists(), f"{BADGE_ANCHORS_PATH} is not built"
    from newscrawler.core import badge_anchors

    return badge_anchors


class _FakeJudge:
    def __init__(self, name, text):
        self.name, self.text, self.priced = name, text, True

    def complete(self, prompt):
        return Completion(self.text, 100, 10)


@dataclass(frozen=True)
class _FakePoolItem:
    sitemap_id: int
    ticker: str = "BBCA"


def test_ac1_five_badges_paywall_and_no_insider():
    mod = _load_e1b()

    assert "[DIVIDEN]" in mod.badges("Saham BBCA Bagi Dividen Tunai Rp 270 per Saham")
    assert "[LABA/LK]" in mod.badges("Laba Bersih Saham BBRI Naik 12% pada Kuartal III")
    assert "[RIGHTS ISSUE/PP]" in mod.badges("Emiten EXCL Siap Gelar Rights Issue HMETD Rp 5 Triliun")
    assert "[RIGHTS ISSUE/PP]" in mod.badges("Saham BBHI Private Placement PMTHMETD")
    assert "[SUSPENSI/UMA]" in mod.badges("BEI Suspensi Saham WIKA Gegara Utang")
    assert "[SUSPENSI/UMA]" in mod.badges("BEI Cabut Suspensi Saham BBCA Mulai Sesi I")
    assert "[SUSPENSI/UMA]" in mod.badges("Saham ANTM Masuk Radar UMA BEI")
    assert "[M&A]" in mod.badges("Saham ASII Akuisisi Perusahaan Logistik Rp 1 Triliun")
    assert "[M&A]" in mod.badges("Emiten DSSA Caplok Tambang Batubara")

    assert mod.badges("Saham BBCA Buka Cabang Baru di Surabaya") == []
    assert mod.badges("BGN Cabut Suspend SPPG") == []
    assert mod.badges("BGN Cabut Suspend SPPG di Gowa") == []
    assert mod.badges("Haji Uma Sebut 3 Keuntungan Strategis Jika Prabowo Pilih Pimpinan DPD Pengganti Gibran") == []
    assert mod.badges("Instalasi Seni Anak UMA Diluncurkan di Museum MACAN") == []
    assert mod.badges("Rekomendasi Saham BBCA: Prospek Laba 2026 Menarik") == []

    assert "[Paywall]" in mod.badges(
        "Prospek Bisnis Perbankan 2026",
        url="https://insight.kontan.co.id/news/prospek-saham-bbca",
    )
    kontan_div = mod.badges(
        "Saham BBCA Bagi Dividen Interim",
        url="https://kontan.co.id/insight/prospek-bbca",
    )
    assert "[DIVIDEN]" in kontan_div
    assert "[Paywall]" in kontan_div
    assert "[Paywall]" in mod.badges(
        "Ulasan Pasar Modal Hari Ini",
        url="https://premium.bisnis.com/read/20260602/656/1977706/ulasan",
    )
    assert "[Paywall]" not in mod.badges(
        "Saham BBCA Bagi Dividen Tunai Rp 270 per Saham",
        url="https://investasi.kontan.co.id/news/bbca-dividen",
    )

    for head in (
        "Direktur BBCA Borong 1 Juta Saham Perseroan",
        "Komisaris TLKM Lepas Saham Rp 2 Miliar",
        "Insider Trading Saham BBRI Disorot BEI",
        "Pengendali Emiten BUMI Tambah Kepemilikan Saham",
    ):
        res = mod.badges(head)
        assert not any("INSIDER" in b.upper() for b in res)


def test_ac2_supply_threshold_and_frozen_arm_b_prime():
    mod = _load_e1b()

    assert mod.supply_verdict(72) == "DROPPED (supply)"
    assert mod.supply_verdict(0) == "DROPPED (supply)"
    assert mod.supply_verdict(73) is None
    assert mod.supply_verdict(150) is None

    frozen = mod.load_frozen_arm_b_prime()
    assert frozen["arm"] == "B'"
    assert frozen["verifier_model"] == "qwen3.8-flash"


def test_ac3_badge_panel_task_and_constructed_anchors():
    assert "badge" in jp.TASKS, "judge_panel has no 'badge' task"
    task = jp.TASKS["badge"]
    assert task.labels == ("correct", "wrong")
    assert task.failing == "wrong"
    assert task.guide == "data/ticker_eval/badge_guide.md"
    assert task.min_each >= 20
    assert (ROOT / task.guide).exists(), f"{ROOT / task.guide} does not exist"

    for a, b in (
        ("correct", "wrong"),
        ("wrong", "correct"),
        ("correct", "unsure"),
        ("unsure", "correct"),
        ("correct", None),
        (None, None),
    ):
        assert jp.combine(task, {"deepseek": a, "glm": b}).label == "wrong"
    assert jp.combine(task, {"deepseek": "correct", "glm": "correct"}).label == "correct"

    panel_fail = jp.Panel(
        task,
        [_FakeJudge("deepseek", '{"label": "correct", "why": "ok"}'), _FakeJudge("glm", "not json")],
        log_usage=lambda *a: None,
    )
    sample_item = {
        "badge": "DIVIDEN",
        "badge_definition": jp.BADGE_DEFINITIONS["DIVIDEN"],
        "ticker": "BBCA",
        "company": "Bank Central Asia Tbk.",
        "date": "2026-10-15",
        "source": "KONTAN",
        "headline": "Saham BBCA Bagi Dividen Tunai Rp 270 per Saham",
        "lead": "PT Bank Central Asia Tbk (BBCA) menyetujui pembagian dividen tunai.",
    }
    assert panel_fail.judge(sample_item, key="k").label == "wrong"

    for badge, defn in jp.BADGE_DEFINITIONS.items():
        prompt = task.prompt(
            "GUIDE",
            {
                "badge": badge,
                "badge_definition": defn,
                "ticker": "BBCA",
                "company": "Bank Central Asia Tbk.",
                "date": "2026-10-15",
                "source": "KONTAN",
                "headline": "Headline contoh",
                "lead": "Lead contoh.",
            },
        )
        assert "GUIDE" in prompt
        assert badge in prompt
        assert defn in prompt

    ba = _load_badge_anchors()
    templates = {
        "DIVIDEN": ("Saham BBCA Bagi Dividen Tunai", "PT Bank Central Asia Tbk (BBCA) membagikan dividen final."),
        "LABA/LK": ("Laba Bersih Saham BBRI Naik 15 Persen", "PT Bank Rakyat Indonesia Tbk (BBRI) mencatat pertumbuhan laba."),
        "RIGHTS ISSUE/PP": ("Emiten FREN Gelar Rights Issue HMETD", "PT Smartfren Telecom Tbk (FREN) menerbitkan saham baru."),
        "SUSPENSI/UMA": ("BEI Suspensi Saham WIKA Sejak Sesi I", "Bursa menghentikan sementara perdagangan saham WIKA."),
        "M&A": ("Saham ASII Akuisisi Perusahaan Logistik", "PT Astra International Tbk (ASII) menuntaskan akuisisi."),
    }
    cands = []
    idx = 0
    for badge, (head, lead) in templates.items():
        for j in range(6):
            idx += 1
            cands.append(
                ba.BadgeCandidate(
                    sitemap_id=1000 + idx,
                    date="2026-10-15",
                    source="KONTAN",
                    ticker="BBCA",
                    company="Bank Central Asia Tbk.",
                    headline=f"{head} #{j}",
                    lead=f"{lead} Kasus {j}.",
                    matched_badges=(badge,),
                )
            )

    built1 = ba.construct_badge_anchors(cands, seed=20261204)
    built2 = ba.construct_badge_anchors(cands, seed=20261204)
    assert [c.anchor for c in built1] == [c.anchor for c in built2]
    assert sum(c.anchor.label == "correct" for c in built1) >= 20
    assert sum(c.anchor.label == "wrong" for c in built1) >= 20
    assert all(c.anchor.labeller == "constructed" for c in built1)
    assert all(c.anchor.rule == "true_positive" for c in built1 if c.anchor.label == "correct")
    assert all(c.anchor.rule == "swapped_badge" for c in built1 if c.anchor.label == "wrong")

    correct_by_head = {
        c.item["headline"]: (c.anchor.item_id.split("|")[0], c.item["badge"])
        for c in built1
        if c.anchor.label == "correct"
    }
    for c in built1:
        if c.anchor.label == "wrong":
            sid_wrong = c.anchor.item_id.split("|")[0]
            assert c.item["headline"] in correct_by_head
            sid_corr, true_badge = correct_by_head[c.item["headline"]]
            assert sid_wrong == sid_corr
            wrong_badge = c.item["badge"]
            assert wrong_badge != true_badge
            assert not ba.BADGE_PATTERNS[wrong_badge].search(c.item["headline"] + " " + c.item["lead"])


def test_ac4_wilson_lb_keep_drop_and_deterministic_draw():
    mod = _load_e1b()

    assert mod.wilson_lb(0, 73) >= 0.95
    assert mod.wilson_lb(0, 72) < 0.95
    assert mod.badge_verdict(0, 73) == "KEEP"
    assert mod.badge_verdict(0, 72) == "DROP"
    assert mod.badge_verdict(2, 150) == "KEEP"
    assert mod.wilson_lb(2, 150) >= 0.95
    assert mod.badge_verdict(3, 150) == "DROP"
    assert mod.wilson_lb(3, 150) < 0.95

    pool_200 = [_FakePoolItem(sitemap_id=i) for i in range(200)]
    draw_a = mod.draw_badge_sample(pool_200, seed=20261204, badge="DIVIDEN", cap=150)
    draw_b = mod.draw_badge_sample(list(reversed(pool_200)), seed=20261204, badge="DIVIDEN", cap=150)
    assert len(draw_a) == 150
    assert draw_a == draw_b

    pool_90 = [_FakePoolItem(sitemap_id=i) for i in range(90)]
    draw_90 = mod.draw_badge_sample(pool_90, seed=20261204, badge="SUSPENSI/UMA", cap=150)
    assert len(draw_90) == 90
