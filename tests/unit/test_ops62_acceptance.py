"""OPS-62 (#538): sys135_terkait_lines --check recomputes a stored edition's Terkait line from the mentions that
existed when the edition was built (newsletter_digests.generated_at), not from mentions extracted later.

The 2026-11-27 case: the edition (built 2026-11-28 05:08 UTC) printed `BCAP, BABP, IPTV` with BABP and IPTV tied
at one mention each; IPTV's second in-week mention was created at 14:12 UTC and flipped the recomputed order."""
import importlib.util
import os
from datetime import date, datetime
from unittest.mock import MagicMock

import newscrawler.core.newsletter_edition as ne
from newscrawler.core.newsletter_generator import NewsletterGenerator, Story

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location(
    "sys135_terkait_lines", os.path.join(ROOT, "scripts", "experiments", "sys135_terkait_lines.py"))
lines = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lines)

DAY = date(2026, 11, 27)
BUILT = datetime(2026, 11, 28, 5, 8, 6)
HOLDER, BBCA, BABP, IPTV = 1, 10, 11, 12
EDGES = [(HOLDER, BBCA, 50.0, "holder", "Holder"), (HOLDER, BABP, 50.0, "holder", "Holder"),
         (HOLDER, IPTV, 50.0, "holder", "Holder")]
TICKERS = {BBCA: "BBCA", BABP: "BABP", IPTV: "IPTV"}
STORY = 900        # the top story's article: names BBCA


def _gen(created):
    """A generator over a fake store. `created`: {(sitemap_id, entity_id): first mention's created_at}."""
    ds = MagicMock()
    ds.get_group_news_rows.return_value = {"edges": EDGES, "tickers": TICKERS, "mentions": list(created)}
    ds.get_recent_editions.return_value = []
    gen = NewsletterGenerator.__new__(NewsletterGenerator)
    gen.ds = ds
    return gen


def _fake_read(created):
    def read(client, sql, params):
        if "generated_at" in sql:
            return [(BUILT,)] if params["d"] == DAY else []
        if "created_at" in sql:
            return [(s, e, c) for (s, e), c in created.items()]
        raise AssertionError(f"unexpected query: {sql}")
    return read


def _line(news):
    return ne.group_members(ne.Candidate(1, "markets", Story(articles=[{"sitemap_id": STORY}])), news)


def _recompute(monkeypatch, created):
    monkeypatch.setattr(lines, "_read", _fake_read(created))
    assert hasattr(lines, "_group_news"), "OPS-62: the check has no as-built recompute (_group_news)"
    return _line(lines._group_news(_gen(created), MagicMock(name="client"), DAY, "stored"))


# ── AC1 ──────────────────────────────────────────────────────────────────────

def test_ac1_mention_created_after_the_build_is_not_counted(monkeypatch):
    created = {(STORY, BBCA): datetime(2026, 11, 27, 14, 0),
               (901, BABP): datetime(2026, 11, 26, 14, 0),
               (902, IPTV): datetime(2026, 11, 26, 14, 5),
               (906, IPTV): datetime(2026, 11, 28, 14, 12, 57)}       # after BUILT
    assert _line(_gen(created)._group_news(DAY)) == ["IPTV", "BABP"]     # as of now: the false mismatch
    assert _recompute(monkeypatch, created) == ["BABP", "IPTV"]          # as printed at build time


# ── AC2 ──────────────────────────────────────────────────────────────────────

def test_ac2_mention_created_before_the_build_is_counted(monkeypatch):
    created = {(STORY, BBCA): datetime(2026, 11, 27, 14, 0),
               (901, BABP): datetime(2026, 11, 26, 14, 0),
               (902, IPTV): datetime(2026, 11, 26, 14, 5),
               (906, IPTV): datetime(2026, 11, 28, 5, 0)}            # before BUILT
    assert _recompute(monkeypatch, created) == ["IPTV", "BABP"] == _line(_gen(created)._group_news(DAY))
