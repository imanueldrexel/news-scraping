"""SRC-67 (#555): after SRC-66's repair moves DETIK sitemaps.posted_at back a day, scripts/repair_detik_mention_dates.py
sets each DETIK entity_mentions.posted_at to its sitemap's posted_at; other sources' mentions are not touched."""
import importlib.util
import os
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "repair_detik_mention_dates.py")


def _script():
    assert os.path.exists(SCRIPT), "SRC-67: scripts/repair_detik_mention_dates.py does not exist"
    spec = importlib.util.spec_from_file_location("repair_detik_mention_dates", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _row(mention_id, source, posted_at, sitemap_posted_at):
    return SimpleNamespace(mention_id=mention_id, sources=source, posted_at=posted_at,
                           sitemap_posted_at=sitemap_posted_at)


# ── AC2 ──────────────────────────────────────────────────────────────────────

def test_ac2_detik_mention_takes_its_sitemaps_day_and_another_source_is_unchanged():
    repair = _script()
    stored = {1: date(2026, 12, 1), 2: date(2026, 12, 1)}
    rows = [_row(1, "DETIK", date(2026, 12, 1), 20261130),
            _row(2, "KOMPAS", date(2026, 12, 1), 20261130)]
    session = MagicMock()

    def execute(sql, params=None):
        if str(sql).lstrip().upper().startswith("UPDATE"):
            for mention_id, day in zip(params["ids"], params["days"]):
                stored[mention_id] = day
            return MagicMock(rowcount=len(params["ids"]))
        return MagicMock(fetchall=MagicMock(return_value=rows))
    session.execute.side_effect = execute

    repair.repair(session, apply=True)

    assert stored[1] == date(2026, 11, 30)
    assert stored[2] == date(2026, 12, 1)
