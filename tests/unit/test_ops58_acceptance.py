"""OPS-58 (#523, D6): constructed wrong-merge anchors for the judge panel's `merge` task. A pair is wrong by a key --
different tickers, different accepted QIDs, or two multi-word person names sharing a token but no first token --
so no one has to label it. Entities and verdicts are built by hand; no DB, no panel call."""
import re

import pytest

from newscrawler.core import judge_panel as jp
from newscrawler.core.entity_merge_rules import Entity

try:
    from newscrawler.core import merge_anchors as _built
except ImportError:
    _built = None


class _Module:
    """newscrawler.core.merge_anchors, read when a test runs, so a red run fails on an assert, not at import."""

    def __getattr__(self, name):
        assert _built is not None, "newscrawler.core.merge_anchors is not built"
        return getattr(_built, name)


ma = _Module()


def _e(entity_id, name, kind, mentions, ticker=None):
    return Entity(entity_id, name, name.lower(), kind, ticker, mentions)


ENTITIES = [
    _e(1, "Bank Mandiri", "ORGANIZATION", 50, "BMRI"),
    _e(2, "Bank Rakyat Indonesia", "ORGANIZATION", 50, "BBRI"),
    _e(3, "Bank Mandiri Taspen", "ORGANIZATION", 30, "BMRI"),       # shares BMRI with 1: never paired with it
    _e(4, "Bank Dunia", "ORGANIZATION", 40),                        # no key
    _e(5, "Prabowo Center", "ORGANIZATION", 30),                    # shares "prabowo" with persons, other type
    _e(10, "Prabowo Subianto", "PERSON", 100),
    _e(11, "Listyo Sigit Prabowo", "PERSON", 60),
    _e(12, "Prabowo Subianto Djojohadikusumo", "PERSON", 30),       # shares 10's QID: never paired with it
    _e(20, "Joko Widodo", "PERSON", 80),
    _e(21, "Budi Widodo", "PERSON", 40),
    _e(22, "Widodo", "PERSON", 50),                                 # single word
    _e(23, "Agus Harimurti Yudhoyono", "PERSON", 40),
    _e(24, "Harimurti Yudhoyono", "PERSON", 25),                    # contained in 23
    _e(25, "Sri Mulyani", "PERSON", 40),
    _e(26, "Sri Wahyuni", "PERSON", 30),                            # shares 25's first token
    _e(27, "Andi Widodo", "PERSON", 19),                            # under 20 mentions
]
QIDS = {10: "Q2107268", 11: "Q30603010", 12: "Q2107268"}


def _pairs(constructed):
    return {(c.anchor.rule, frozenset((c.a.entity_id, c.b.entity_id))) for c in constructed}


def test_ac1_only_key_wrong_pairs_are_emitted_labelled_wrong_constructed_with_their_rule():
    constructed = ma.construct_wrong_merges(ENTITIES, QIDS, seed=20261124)
    assert _pairs(constructed) == {
        ("ticker", frozenset((1, 2))), ("ticker", frozenset((3, 2))),
        ("qid", frozenset((10, 11))), ("qid", frozenset((12, 11))),
        ("person", frozenset((20, 21))),
    }
    for c in constructed:
        assert (c.anchor.label, c.anchor.labeller) == ("wrong", "constructed")
        assert c.a.entity_type == c.b.entity_type
        assert c.anchor.item_id == f"{c.a.entity_id}<-{c.b.entity_id}"


def test_ac1_pairs_sharing_a_ticker_or_qid_are_never_emitted():
    pairs = {p for _, p in _pairs(ma.construct_wrong_merges(ENTITIES, QIDS, seed=1))}
    assert frozenset((1, 3)) not in pairs, "Bank Mandiri and Bank Mandiri Taspen share BMRI"
    assert frozenset((10, 12)) not in pairs, "the two Prabowo rows share a QID"


def _crowd(n):
    """n persons sharing "Sama" with distinct first names, plus n tickered banks: thousands of candidate pairs."""
    people = [_e(1000 + i, f"Nama{i} Sama", "PERSON", 20 + i % 5) for i in range(n)]
    banks = [_e(2000 + i, f"Bank Nomor{i}", "ORGANIZATION", 25, f"T{i:03d}") for i in range(n)]
    quiet = [_e(3000 + i, f"Sepi{i} Sama", "PERSON", 19) for i in range(n)]
    return people + banks + quiet


def test_ac2_a_seed_gives_the_same_set_twice_capped_at_40_per_rule_from_entities_with_20_mentions():
    entities = _crowd(100)
    first = ma.construct_wrong_merges(entities, {}, seed=20261124)
    again = ma.construct_wrong_merges(list(reversed(entities)), {}, seed=20261124)
    assert [c.anchor for c in first] == [c.anchor for c in again]
    by_rule = {}
    for c in first:
        by_rule[c.anchor.rule] = by_rule.get(c.anchor.rule, 0) + 1
        assert c.a.mentions >= 20 and c.b.mentions >= 20
    assert by_rule == {"person": 40, "ticker": 40}


def _anchor(i, label, labeller, rule=""):
    assert "rule" in jp.Anchor.__dataclass_fields__, "jp.Anchor carries no rule"
    assert hasattr(jp, "report_calibration"), "jp.report_calibration is not built"
    return jp.Anchor(f"{labeller}{rule}{i}", label, labeller, rule)


def test_ac3_the_report_prints_the_combined_gate_and_recall_per_delegate_and_constructed_rule(capsys):
    anchors, verdicts = [], {}

    def add(n, found, label, labeller, rule=""):
        for i in range(n):
            a = _anchor(i, label, labeller, rule)
            anchors.append(a)
            hit = i < found
            verdicts[a.item_id] = jp.Verdict(("wrong" if hit else "correct") if label == "wrong"
                                             else ("correct" if hit else "wrong"), "")

    add(167, 167, "correct", "delegate")
    add(13, 9, "wrong", "delegate")
    add(40, 38, "wrong", "constructed", "ticker")
    add(20, 20, "wrong", "constructed", "qid")
    add(40, 30, "wrong", "constructed", "person")

    calibration = jp.report_calibration(jp.MERGE, verdicts, anchors)
    out = capsys.readouterr().out
    assert calibration.n == 280 and calibration.failing_n == 113 and calibration.failing_found == 97
    assert jp.calibration_text(jp.MERGE, calibration) in out
    assert ("uncalibrated" if not jp.calibrated(calibration) else "calibrated") in out
    assert "delegate wrong found 9 of 13, recall 0.692" in out, out
    assert "constructed ticker wrong found 38 of 40, recall 0.950" in out, out
    assert "constructed qid wrong found 20 of 20, recall 1.000" in out, out
    assert "constructed person wrong found 30 of 40, recall 0.750" in out, out


@pytest.mark.parametrize("found, verdict", [(4, "uncalibrated"), (13, "calibrated")])
def test_ac3_the_report_says_calibrated_or_uncalibrated_by_opsfiftyfive(capsys, found, verdict):
    anchors = [_anchor(i, "correct", "delegate") for i in range(30)]
    anchors += [_anchor(i, "wrong", "constructed", "ticker") for i in range(13)]
    verdicts = {a.item_id: jp.Verdict(a.label, "") for a in anchors}
    for a in [a for a in anchors if a.label == "wrong"][found:]:
        verdicts[a.item_id] = jp.Verdict("correct", "")
    jp.report_calibration(jp.MERGE, verdicts, anchors)
    words = re.findall(r"\b(uncalibrated|calibrated)\b", capsys.readouterr().out)
    assert words and set(words) == {verdict}, words
