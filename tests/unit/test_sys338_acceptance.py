"""SYS-338 (#702, ADR-051) frozen unit acceptance tests (AC1 + CLI/schema contract)."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


class TestAC1KseiOwnershipDeltasUnit:
    """AC1: 7 delta classes + 0.01% conservation guard for alias-renamed holders."""

    def _build_two_snapshot_fixture(self):
        from newscrawler.core.ksei_ownership_deltas import SnapshotHolding

        prev_d = date(2026, 10, 30)
        curr_d = date(2026, 11, 30)

        # Targets (issuers): 1001..1007
        # 1) new_entry on issuer 1001: holder 2001 enters at 5.25%
        # 2) exit on issuer 1002: holder 2002 exits from 4.50%
        # 3) accumulation (>= 1%) on issuer 1003: holder 2003 goes 10.00% -> 12.40% (+2.40%)
        # 4) reduction (>= 1%) on issuer 1003: holder 2004 goes 15.00% -> 11.75% (-3.25%)
        #    plus sub-threshold noise on issuer 1003: holder 2005 goes 8.00% -> 8.50% (+0.50%, ignored)
        # 5) custodian_shift on issuer 1004: DBS Bank S/A Client (2006, 7.25%) -> Citibank N.A. Nominees (2007, 7.25%)
        # 6) group_rewire (controller change) on issuer 1005: PT Induk Lama Tbk (2008, controller, 51.00%)
        #    -> PT Induk Baru Nusantara (2009, controller, 51.00%)
        # 7) seized_stake on issuer 1006: PT Tersangka Utama (2010, 18.00%)
        #    -> Jaksa Agung Muda Bidang Tindak Pidana Khusus (2011, custodian, 18.00%)
        # 8) alias-renamed holder with unchanged total issuer stake on issuer 1007:
        #    entity 2012 ("PT Sinar Makmur Tbk", 22.500%) -> entity 2013 ("PT Sinar Makmur (Persero) Tbk", 22.505%)
        #    |sum(delta_pct)| = 0.005% <= 0.01% -> 0 false new_entry/exit deltas!

        prev_rows = [
            SnapshotHolding(
                as_of=prev_d, holder_entity_id=2002, target_entity_id=1002,
                stake_pct=4.50, holder_kind="holder", holder_name="PT Lama Capital",
            ),
            SnapshotHolding(
                as_of=prev_d, holder_entity_id=2003, target_entity_id=1003,
                stake_pct=10.00, holder_kind="holder", holder_name="PT Maju Holdings",
            ),
            SnapshotHolding(
                as_of=prev_d, holder_entity_id=2004, target_entity_id=1003,
                stake_pct=15.00, holder_kind="holder", holder_name="PT Mundur Holdings",
            ),
            SnapshotHolding(
                as_of=prev_d, holder_entity_id=2005, target_entity_id=1003,
                stake_pct=8.00, holder_kind="holder", holder_name="PT Stabil Investama",
            ),
            SnapshotHolding(
                as_of=prev_d, holder_entity_id=2006, target_entity_id=1004,
                stake_pct=7.25, holder_kind="custodian", holder_name="DBS Bank Ltd S/A Client",
            ),
            SnapshotHolding(
                as_of=prev_d, holder_entity_id=2008, target_entity_id=1005,
                stake_pct=51.00, holder_kind="controller", holder_name="PT Induk Lama Tbk",
            ),
            SnapshotHolding(
                as_of=prev_d, holder_entity_id=2010, target_entity_id=1006,
                stake_pct=18.00, holder_kind="holder", holder_name="PT Tersangka Utama",
            ),
            SnapshotHolding(
                as_of=prev_d, holder_entity_id=2012, target_entity_id=1007,
                stake_pct=22.500, holder_kind="controller", holder_name="PT Sinar Makmur Tbk",
            ),
        ]

        curr_rows = [
            SnapshotHolding(
                as_of=curr_d, holder_entity_id=2001, target_entity_id=1001,
                stake_pct=5.25, holder_kind="holder", holder_name="PT Baru Investama",
            ),
            SnapshotHolding(
                as_of=curr_d, holder_entity_id=2003, target_entity_id=1003,
                stake_pct=12.40, holder_kind="holder", holder_name="PT Maju Holdings",
            ),
            SnapshotHolding(
                as_of=curr_d, holder_entity_id=2004, target_entity_id=1003,
                stake_pct=11.75, holder_kind="holder", holder_name="PT Mundur Holdings",
            ),
            SnapshotHolding(
                as_of=curr_d, holder_entity_id=2005, target_entity_id=1003,
                stake_pct=8.50, holder_kind="holder", holder_name="PT Stabil Investama",
            ),
            SnapshotHolding(
                as_of=curr_d, holder_entity_id=2007, target_entity_id=1004,
                stake_pct=7.25, holder_kind="custodian", holder_name="Citibank N.A. Nominees",
            ),
            SnapshotHolding(
                as_of=curr_d, holder_entity_id=2009, target_entity_id=1005,
                stake_pct=51.00, holder_kind="controller", holder_name="PT Induk Baru Nusantara",
            ),
            SnapshotHolding(
                as_of=curr_d, holder_entity_id=2011, target_entity_id=1006,
                stake_pct=18.00, holder_kind="custodian",
                holder_name="Jaksa Agung Muda Bidang Tindak Pidana Khusus",
            ),
            SnapshotHolding(
                as_of=curr_d, holder_entity_id=2013, target_entity_id=1007,
                stake_pct=22.505, holder_kind="controller", holder_name="PT Sinar Makmur (Persero) Tbk",
            ),
        ]

        return prev_d, curr_d, prev_rows, curr_rows

    def test_all_seven_delta_classes_and_conservation_guard(self):
        from newscrawler.core.ksei_ownership_deltas import VALID_DELTA_KINDS, diff_snapshots

        prev_d, curr_d, prev_rows, curr_rows = self._build_two_snapshot_fixture()
        news_counts = {
            (2001, 1001): 0,
            (2002, 1002): 3,
            (2003, 1003): 0,
            (2004, 1003): 2,
            (2007, 1004): 0,
            (2009, 1005): 5,
            (2011, 1006): 1,
        }

        result = diff_snapshots(
            prev_as_of=prev_d,
            curr_as_of=curr_d,
            prev_holdings=prev_rows,
            curr_holdings=curr_rows,
            news_30d_counts=news_counts,
        )

        assert result.prev_as_of == prev_d
        assert result.curr_as_of == curr_d
        assert result.conservation_violations == 0

        # Alias-renamed holder (2012 -> 2013 on 1007) must be captured by conservation guard with 0 false deltas
        assert len(result.alias_continuities) == 1
        ac = result.alias_continuities[0]
        assert ac.target_entity_id == 1007
        assert ac.prev_holder_entity_id == 2012
        assert ac.curr_holder_entity_id == 2013
        assert abs(ac.net_delta_pct) <= 0.01

        by_pair = {(d.holder_entity_id, d.target_entity_id): d for d in result.deltas}

        # No false new_entry/exit for the alias-renamed pair or sub-threshold noise
        assert (2012, 1007) not in by_pair
        assert (2013, 1007) not in by_pair
        assert (2005, 1003) not in by_pair

        # Exactly all 7 delta classes emitted
        emitted_kinds = {d.delta_kind for d in result.deltas}
        assert emitted_kinds == VALID_DELTA_KINDS
        assert len(result.deltas) == 7

        # 1. new_entry
        d_new = by_pair[(2001, 1001)]
        assert d_new.delta_kind == "new_entry"
        assert d_new.prev_pct == pytest.approx(0.0)
        assert d_new.curr_pct == pytest.approx(5.25)
        assert d_new.delta_pct == pytest.approx(5.25)
        assert d_new.news_30d_count == 0
        assert d_new.is_unreported is True

        # 2. exit
        d_exit = by_pair[(2002, 1002)]
        assert d_exit.delta_kind == "exit"
        assert d_exit.prev_pct == pytest.approx(4.50)
        assert d_exit.curr_pct == pytest.approx(0.0)
        assert d_exit.delta_pct == pytest.approx(-4.50)
        assert d_exit.news_30d_count == 3
        assert d_exit.is_unreported is False

        # 3. accumulation
        d_acc = by_pair[(2003, 1003)]
        assert d_acc.delta_kind == "accumulation"
        assert d_acc.delta_pct == pytest.approx(2.40)
        assert d_acc.is_unreported is True

        # 4. reduction
        d_red = by_pair[(2004, 1003)]
        assert d_red.delta_kind == "reduction"
        assert d_red.delta_pct == pytest.approx(-3.25)
        assert d_red.is_unreported is False

        # 5. custodian_shift
        d_cust = by_pair[(2007, 1004)]
        assert d_cust.delta_kind == "custodian_shift"
        assert d_cust.delta_pct == pytest.approx(7.25)

        # 6. group_rewire
        d_grp = by_pair[(2009, 1005)]
        assert d_grp.delta_kind == "group_rewire"
        assert d_grp.delta_pct == pytest.approx(51.00)

        # 7. seized_stake
        d_seized = by_pair[(2011, 1006)]
        assert d_seized.delta_kind == "seized_stake"
        assert d_seized.delta_pct == pytest.approx(18.00)

    def test_conservation_guard_does_not_swallow_unrelated_holders_with_equal_stakes(self):
        from newscrawler.core.ksei_ownership_deltas import SnapshotHolding, diff_snapshots

        prev_d, curr_d = date(2026, 10, 30), date(2026, 11, 30)
        prev_rows = [
            SnapshotHolding(
                as_of=prev_d, holder_entity_id=3001, target_entity_id=1010,
                stake_pct=5.00, holder_kind="holder", holder_name="PT Alpha Ventura",
            ),
        ]
        curr_rows = [
            SnapshotHolding(
                as_of=curr_d, holder_entity_id=3002, target_entity_id=1010,
                stake_pct=5.00, holder_kind="holder", holder_name="PT Omega Nusantara",
            ),
        ]

        result = diff_snapshots(prev_d, curr_d, prev_rows, curr_rows)
        assert len(result.alias_continuities) == 0
        kinds = {(d.holder_entity_id, d.delta_kind) for d in result.deltas}
        assert kinds == {(3001, "exit"), (3002, "new_entry")}

    def test_in_place_controller_promotion_classifies_as_group_rewire(self):
        from newscrawler.core.ksei_ownership_deltas import SnapshotHolding, diff_snapshots

        prev_d, curr_d = date(2026, 10, 30), date(2026, 11, 30)
        prev_rows = [
            SnapshotHolding(
                as_of=prev_d, holder_entity_id=4001, target_entity_id=1020,
                stake_pct=35.00, holder_kind="holder", holder_name="PT Holding Baru",
            ),
        ]
        curr_rows = [
            SnapshotHolding(
                as_of=curr_d, holder_entity_id=4001, target_entity_id=1020,
                stake_pct=52.00, holder_kind="controller", holder_name="PT Holding Baru",
            ),
        ]

        result = diff_snapshots(prev_d, curr_d, prev_rows, curr_rows)
        assert len(result.deltas) == 1
        assert result.deltas[0].delta_kind == "group_rewire"
        assert result.deltas[0].delta_pct == pytest.approx(17.00)


class TestSys338DryRunAndSchemaContract:
    """Contract checks for --dry-run --require-min-snapshots and SQL/migration registration."""

    def test_dry_run_refuses_vacuous_pass_on_single_snapshot(self, monkeypatch, capsys):
        import scripts.build_ksei_ownership_deltas as mod

        class _FakeCursor:
            def __init__(self):
                self._res: List[Tuple[Any, ...]] = []

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql, params=None):
                s = " ".join(sql.split()).upper()
                if s.startswith("SHOW TRANSACTION_READ_ONLY"):
                    self._res = [("on",)]
                elif "SELECT DISTINCT AS_OF" in s:
                    self._res = [(date(2026, 10, 30),)]
                else:
                    self._res = []

            def fetchone(self):
                return self._res[0] if self._res else None

            def fetchall(self):
                return list(self._res)

        class _FakeConn:
            def __init__(self):
                self.readonly = True
                self.autocommit = True
                self.closed = False

            def cursor(self):
                return _FakeCursor()

            def close(self):
                self.closed = True

        monkeypatch.setattr(mod, "_connect_readonly", lambda: _FakeConn())
        rc = mod.main(["--dry-run", "--require-min-snapshots", "2"])
        out = capsys.readouterr().out
        assert rc != 0
        assert "1" in out
        assert "2026-10-30" in out

    def test_migration_sql_and_registry_present(self):
        sql_path = REPO_ROOT / "scripts" / "migrate_ksei_ownership_deltas.sql"
        assert sql_path.exists(), "scripts/migrate_ksei_ownership_deltas.sql missing"
        sql = sql_path.read_text(encoding="utf-8")
        assert "CREATE TABLE IF NOT EXISTS ksei_ownership_deltas" in sql
        for kind in (
            "new_entry",
            "exit",
            "accumulation",
            "reduction",
            "custodian_shift",
            "group_rewire",
            "seized_stake",
        ):
            assert f"'{kind}'" in sql
        assert "UNIQUE (prev_as_of, curr_as_of, holder_entity_id, target_entity_id)" in sql

        import scripts.migrate as migrate_mod
        assert "migrate_ksei_ownership_deltas.sql" in migrate_mod.MIGRATIONS
