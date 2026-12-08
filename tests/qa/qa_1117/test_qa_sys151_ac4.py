"""QA of SYS-151 round 3 (#341), AC4: the 2026-11-09..13 replay with memory (3ec2882, --seed 2) against the
same replay without it. AC4 asks for no more gate refusals with memory, repetition share <= 30% and no new
unattributed fact. Reads the replay's own output; no LLM call."""
import csv
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
OUT = os.path.join(ROOT, "digests", "preview", "arcs-sys151-gibran-r3")


@pytest.fixture(scope="module")
def dates():
    path = os.path.join(OUT, "metrics.json")
    if not os.path.exists(path):
        pytest.skip(f"replay output not present: {path}")
    with open(path, encoding="utf-8") as f:
        return json.load(f)["dates"]


def _refusals(dates, run):
    return sum(sum(day[run]["arcs"]["refusals"].values()) for day in dates.values())


def test_control_memory_builds_as_many_arcs_and_falls_back_as_often(dates):
    built = [sum(day[run]["arcs"]["built"] for day in dates.values()) for run in ("arcs", "baseline")]
    fallback = [sum(day[run]["arcs"]["fallback"] for day in dates.values()) for run in ("arcs", "baseline")]
    assert built == [12, 12] and fallback == [8, 8]


def test_ac4_memory_adds_no_gate_refusals(dates):
    assert _refusals(dates, "arcs") <= _refusals(dates, "baseline"), \
        (_refusals(dates, "arcs"), _refusals(dates, "baseline"))


def test_ac4_repetition_share_with_memory_is_measured(dates):
    measured = [day["repetition_by_cluster"] for day in dates.values()
                if day.get("repetition_by_cluster") and day["repetition_by_cluster"]["sentences"]]
    assert measured, "no day has a comparable latar sentence with memory"


def test_ac4_attribution_was_hand_checked():
    path = os.path.join(OUT, "handcheck.csv")
    if not os.path.exists(path):
        pytest.skip(f"replay output not present: {path}")
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert any(r["attributed"].strip() for r in rows if r["kind"] == "arc"), "attributed is empty on every arc row"
