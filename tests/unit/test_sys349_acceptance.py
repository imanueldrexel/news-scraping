"""SYS-349 (#723) frozen unit acceptance tests (AC1-AC4). Never edit after the Red commit."""
from __future__ import annotations

import subprocess
from datetime import date
from pathlib import Path
from typing import List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
PREV = date(2026, 10, 30)
CURR = date(2026, 11, 30)


def _diff(pairs: List[Tuple[str, str, str, str, float]]):
    """pairs: (prev_name, prev_kind, curr_name, curr_kind, pct); one issuer per pair."""
    from newscrawler.core.ksei_ownership_deltas import SnapshotHolding, diff_snapshots

    prev, curr = [], []
    for i, (pn, pk, cn, ck, pct) in enumerate(pairs):
        target = 9000 + i
        prev.append(SnapshotHolding(PREV, 100 + i, target, pct, pk, pn))
        curr.append(SnapshotHolding(CURR, 500 + i, target, pct, ck, cn))
    return diff_snapshots(PREV, CURR, prev, curr)


def _by_target(result, i):
    return [d for d in result.deltas if d.target_entity_id == 9000 + i]


class TestAC1CustodyFlip:
    def test_each_flip_is_one_custodian_shift_on_appeared_holder(self):
        res = _diff([
            ("Bank Mandiri", "controller", "BANK MANDIRI, PT - CUSTODY", "custodian", 51.47),
            ("UOB KAY HIAN PTE LTD A/C UNITED OVERSEAS BANK A/C PT SARANA AGRO INVESTAMA",
             "custodian", "PT Sarana Agro Investama", "controller", 92.50),
            ("PT LUCASTA MURNING CEMERLANG", "controller",
             "CS AG SINGAPORE S/A PT LUCASTA MURNI CEMERLANG-2023904008", "custodian", 9.48),
        ])
        for i in range(3):
            ds = _by_target(res, i)
            assert [d.delta_kind for d in ds] == ["custodian_shift"], (i, ds)
            assert ds[0].holder_entity_id == 500 + i
        assert res.conservation_violations == 0


class TestAC2SameStatusWrappers:
    def test_wrapper_pairs_are_alias_continuities(self):
        res = _diff([
            ("JPMCB NA RE-PT CATURKARSA MEGATUNGGAL", "holder", "PT Caturkarsa Megatunggal", "holder", 5.0),
            ("PT MAYBANK SEKURITAS INDONESIA - REGISTRAR", "custodian",
             "Maybank Sekuritas Indonesia", "custodian", 12.34),
        ])
        assert res.deltas == ()
        assert len(res.alias_continuities) == 2
        assert all(c.similarity == 1.0 for c in res.alias_continuities)
        assert res.conservation_violations == 0


class TestAC3NonMatches:
    def test_different_names_stay_exit_plus_new_entry(self):
        res = _diff([
            ("PT Adrindo Intiperkasa", "holder", "ADRINDO INTISARANA, PT", "holder", 1.9),
            ("EFG Bank AG, Singapore Branch A/C Clients", "custodian", "CLIENT, PT", "custodian", 3.0),
            ("ZICO TRUST S LTD ATO STRAITS ONE FUND", "holder", "ZICO TRUST (S) LTD.", "holder", 4.0),
            ("PT ERDHIKA ELIT SEKURITAS", "holder", "ERDIKHA ELIT, PT", "holder", 6.0),
        ])
        for i in range(4):
            assert sorted(d.delta_kind for d in _by_target(res, i)) == ["exit", "new_entry"], i
        assert res.alias_continuities == ()
        assert res.conservation_violations == 0


class TestAC4FrozenSys338:
    def test_sys338_files_unchanged_since_41c19032(self):
        out = subprocess.run(
            ["git", "diff", "41c19032", "--",
             "tests/unit/test_sys338_acceptance.py", "tests/integration/test_sys338_integration.py"],
            cwd=REPO_ROOT, capture_output=True, text=True, check=True,
        ).stdout
        assert out == ""

    def test_sys338_unit_suite_passes(self):
        import sys
        out = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/unit/test_sys338_acceptance.py", "-q",
             "-p", "no:cacheprovider"],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )
        assert out.returncode == 0 and "5 passed" in out.stdout, out.stdout
