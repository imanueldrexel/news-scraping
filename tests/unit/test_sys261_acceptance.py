"""SYS-261 (#551, ADR-036 build lane 3/5): moment labels with a by-value pre-check, salience and display selection."""
import random
import threading
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from newscrawler.core.extraction_provider import Completion

WIB = timezone(timedelta(hours=7))
T0 = datetime(2026, 11, 28, 8, 0, tzinfo=WIB)


def _label_module():
    try:
        from newscrawler.core import moment_label
    except ImportError:
        moment_label = None
    assert moment_label is not None, "SYS-261: newscrawler.core.moment_label does not exist"
    return moment_label


def _salience_module():
    try:
        from newscrawler.core import moment_salience
    except ImportError:
        moment_salience = None
    assert moment_salience is not None, "SYS-261: newscrawler.core.moment_salience does not exist"
    return moment_salience


class _FakeLabelProvider:
    name = "glm-5.3-flash"
    priced = True

    def __init__(self, reply_text: str):
        self.reply_text = reply_text
        self.calls = 0
        self._lock = threading.Lock()

    def complete(self, prompt: str):
        with self._lock:
            self.calls += 1
        return Completion(self.reply_text, 240, 18)


# ── AC1: pre-check & medoid fallback ──────────────────────────────────────────

def test_ac1_precheck_refuses_absent_person_or_number_with_named_reason_and_stores_medoid_headline():
    ml = _label_module()
    member = (
        "Presiden meresmikan jalan tol baru di Jawa Timur dan proyeksi biaya pembangunan "
        "diproyeksikan mencapai 50.000 miliar rupiah dengan panjang 52 kilometer."
    )
    assert ml.precheck("Peresmian tol baru oleh Jokowi", [member]) == "unsupported_name:jokowi"
    assert ml.precheck("Presiden resmikan jalan tol 60 kilometer", [member]) == "unsupported_number:60"
    assert ml.precheck("", [member]) == "empty_label"
    assert ml.precheck("Proyeksi biaya jalan tol Jawa Timur 50,000 miliar", [member]) is None

    articles = [
        ml.LabelArticle(101, T0, "KOMPAS", "Presiden Resmikan Tol Baru", member),
        ml.LabelArticle(102, T0 + timedelta(hours=1), "DETIK", "Tol Jawa Timur Diresmikan",
                        "Jalan tol baru sepanjang 52 kilometer resmi beroperasi."),
    ]
    medoid_headline = articles[0].headline

    usage_bad_name = MagicMock(name="log_usage")
    bad_name = ml.MomentLabeller(_FakeLabelProvider('{"label": "Jokowi resmikan tol baru"}'), usage_bad_name)
    r_name = bad_name.label_moment(articles, medoid_headline)
    assert r_name.refused is True
    assert r_name.reason and r_name.reason.startswith("unsupported_name:")
    assert r_name.label == medoid_headline

    usage_bad_num = MagicMock(name="log_usage")
    bad_num = ml.MomentLabeller(_FakeLabelProvider('{"label": "Presiden resmikan tol 99 kilometer"}'), usage_bad_num)
    r_num = bad_num.label_moment(articles, medoid_headline)
    assert r_num.refused is True
    assert r_num.reason and r_num.reason.startswith("unsupported_number:")
    assert r_num.label == medoid_headline

    usage_ok = MagicMock(name="log_usage")
    ok_provider = _FakeLabelProvider('{"label": "Presiden resmikan jalan tol 52 kilometer di Jawa Timur"}')
    good = ml.MomentLabeller(ok_provider, usage_ok)
    r_ok = good.label_moment(articles, medoid_headline)
    assert r_ok.refused is False
    assert r_ok.reason is None
    assert r_ok.label == "Presiden resmikan jalan tol 52 kilometer di Jawa Timur"
    assert ok_provider.calls == 1
    assert usage_ok.call_count == 1
    assert usage_ok.call_args.args[0] == "timeline:glm-5.3-flash"

    # Singleton moments store the medoid headline with 0 model calls
    usage_single = MagicMock(name="log_usage")
    single_provider = _FakeLabelProvider('{"label": "Should never be called"}')
    single = ml.MomentLabeller(single_provider, usage_single)
    r_single = single.label_moment(articles[:1], medoid_headline)
    assert r_single.called is False and r_single.refused is False and r_single.label == medoid_headline
    assert single_provider.calls == 0 and usage_single.call_count == 0


# ── AC1: salience & deterministic display selection ───────────────────────────

def test_ac1_salience_and_display_selection_are_deterministic():
    ms = _salience_module()

    assert ms.volume({"KOMPAS": 5}) == 3
    assert ms.diversity_factor({"KOMPAS": 1}) == pytest.approx(0.5)
    assert ms.diversity_factor({"KOMPAS": 1, "DETIK": 1, "CNBC": 1}) == pytest.approx(0.75)

    s_ab = ms.score({"KOMPAS": 2, "DETIK": 1})
    s_ba = ms.score({"DETIK": 1, "KOMPAS": 2})
    assert s_ab == s_ba

    s_burst_hi = ms.score({"KOMPAS": 2, "DETIK": 1}, cluster_days=[(8, 100)],
                          baseline_r=10, baseline_d=1000, p_global=0.01)
    s_burst_lo = ms.score({"KOMPAS": 2, "DETIK": 1}, cluster_days=[(1, 100)],
                          baseline_r=10, baseline_d=1000, p_global=0.01)
    assert s_burst_hi > s_burst_lo

    s_ret_hi = ms.score({"KOMPAS": 2, "DETIK": 1}, refer_back_outlets=3)
    s_ret_lo = ms.score({"KOMPAS": 2, "DETIK": 1}, refer_back_outlets=0)
    assert s_ret_hi > s_ret_lo

    # Build 31 candidates across 28 days in 2026-11: two same-day collisions + one exact salience tie
    candidates = [ms.Candidate(i, date(2026, 11, i), float(i)) for i in range(1, 29)]
    candidates.append(ms.Candidate(101, date(2026, 11, 5), 25.0))   # beats event_id=5 on 11-05
    candidates.append(ms.Candidate(102, date(2026, 11, 10), 2.0))   # loses to event_id=10 on 11-10
    candidates.append(ms.Candidate(103, date(2026, 11, 15), 15.0))  # ties event_id=15 on 11-15 -> 15 wins

    baseline = ms.select_shown(candidates)
    for seed in range(5):
        shuffled = list(candidates)
        random.Random(seed).shuffle(shuffled)
        assert ms.select_shown(shuffled) == baseline

    assert 101 in baseline and 5 not in baseline
    assert 102 not in baseline
    assert 15 in baseline and 103 not in baseline
    assert 1 not in baseline, "12/month cap trims weakest week winner"
    shown_dates = [c.event_date for c in candidates if c.event_id in baseline]
    assert len(shown_dates) == len(set(shown_dates)), "at most 1 moment per entity per day"
    assert len(baseline) == 12, "at most 12 moments per entity per month"
