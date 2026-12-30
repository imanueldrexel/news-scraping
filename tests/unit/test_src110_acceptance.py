"""SRC-110 (#798): TIRTO is retired from active crawling; its stored rows still render."""
import importlib.util
import json
import logging
import sys
from pathlib import Path

import pytest

from newscrawler.core import newsletter_copy
from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.media_reach import MEDIA_GROUPS_PATH
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.tools import repo_rules
from newscrawler.web.svg_surfaces import _BLOCKED_PORTALS

ROOT = Path(__file__).resolve().parents[2]


def _script(name):
    spec = importlib.util.spec_from_file_location(f"src110_{name}", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    saved = sys.argv
    sys.argv = [f"{name}.py"]
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


def test_ac1_tirto_is_in_no_registry_and_its_scraper_is_gone():
    scheduler = _script("run_scheduled_crawl")

    assert "TIRTO" not in WebsiteName.__members__
    assert "TIRTO" not in URL.__members__
    assert "TIRTO" not in CRAWLER_DICT
    assert "TIRTO" not in scheduler._healthy_list()
    assert not (ROOT / "newscrawler/infrastructure/datasource/scrapers/tirto").exists()
    assert repo_rules.registry_violations(ROOT) == []


def test_ac2_a_run_that_asks_for_tirto_is_refused_by_name():
    scheduler = _script("run_scheduled_crawl")

    with pytest.raises(ValueError, match="TIRTO"):
        scheduler.validate_sources(["TIRTO"])
    wanted, skipped = scheduler._scheduled_sources(scheduler._healthy_list())
    assert "TIRTO" not in wanted and "TIRTO" not in skipped


@pytest.mark.parametrize("script", ["backfill_missing_articles", "repair_placeholder_headlines"])
def test_ac3_every_default_source_is_registered(script):
    defaults = _script(script).DEFAULT_WEBSITES

    assert defaults
    # Implied by AC1 + AC3, and the only part that is red before the retirement.
    assert "TIRTO" not in defaults
    assert [w for w in defaults if w not in CRAWLER_DICT] == []


def test_ac4_stored_tirto_rows_still_render(caplog):
    with caplog.at_level(logging.WARNING):
        assert newsletter_copy.outlet("TIRTO") == "Tirto"
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []

    groups = json.loads(MEDIA_GROUPS_PATH.read_text(encoding="utf-8"))
    listed = list(groups["independent"]) + [p for members in groups["groups"].values() for p in members]
    assert "TIRTO" in listed
    assert "TIRTO" in _BLOCKED_PORTALS
