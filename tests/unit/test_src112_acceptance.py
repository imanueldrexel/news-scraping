"""SRC-112 (#802): TEMPO is retired from active crawling; its stored rows still render."""
import importlib.util
import json
import logging
import sys
from pathlib import Path

import pytest

from newscrawler.core import newsletter_copy
from newscrawler.core.constants import SOURCE_AUTHORITY
from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.media_reach import MEDIA_GROUPS_PATH
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
from newscrawler.tools import repo_rules
from newscrawler.web.svg_surfaces import _BLOCKED_PORTALS

ROOT = Path(__file__).resolve().parents[2]


def _script(name):
    spec = importlib.util.spec_from_file_location(f"src112_{name}", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    saved = sys.argv
    sys.argv = [f"{name}.py"]
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


def test_ac1_tempo_is_in_no_registry_and_its_scraper_is_gone():
    scheduler = _script("run_scheduled_crawl")

    assert "TEMPO" not in WebsiteName.__members__
    assert "TEMPO" not in URL.__members__
    assert "TEMPO" not in CRAWLER_DICT
    assert "TEMPO" not in scheduler._healthy_list()
    assert "TEMPO" not in scheduler.DEFAULT_EXCLUDED
    assert not (ROOT / "newscrawler/infrastructure/datasource/scrapers/tempo").exists()
    assert repo_rules.registry_violations(ROOT) == []


def test_ac2_a_run_that_asks_for_tempo_is_refused_by_name():
    scheduler = _script("run_scheduled_crawl")

    with pytest.raises(ValueError, match="TEMPO"):
        scheduler.validate_sources(["TEMPO"])
    wanted, skipped = scheduler._scheduled_sources(scheduler._healthy_list())
    assert "TEMPO" not in wanted and "TEMPO" not in skipped


def test_ac3_every_backfill_default_is_registered_and_tempo_is_not_one():
    defaults = _script("backfill_missing_articles").DEFAULT_WEBSITES

    assert defaults
    assert "TEMPO" not in defaults
    assert [w for w in defaults if w not in CRAWLER_DICT] == []


@pytest.fixture
def repair_without_io(monkeypatch):
    """The repair script with every way to a database or a page recorded and refused."""
    mod = _script("repair_placeholder_headlines")
    touched = []

    def refuse(what):
        def _refuse(*args, **kwargs):
            touched.append(what)
            raise AssertionError(f"{what} must not be reached")
        return _refuse

    monkeypatch.setattr(SQLAlchemyClient, "__init__", refuse("database"))
    monkeypatch.setattr(SQLAlchemyClient, "get_session", refuse("database session"))
    monkeypatch.setattr(mod, "fetch_title", refuse("page fetch"))
    for crawler in CRAWLER_DICT.values():
        if getattr(crawler, "page_loader", None) is not None:
            monkeypatch.setattr(crawler.page_loader, "get_soup", refuse("page fetch"))
    return mod, touched


def test_ac4_a_run_without_website_exits_2_naming_the_flag(repair_without_io, capsys):
    mod, touched = repair_without_io

    with pytest.raises(SystemExit) as exit_info:
        mod.main(["--dry-run"])

    assert exit_info.value.code == 2
    assert "--website" in capsys.readouterr().err
    assert touched == []


def test_ac4_a_run_for_tempo_is_refused_as_unregistered(repair_without_io):
    mod, touched = repair_without_io

    with pytest.raises(SystemExit) as exit_info:
        mod.main(["--dry-run", "--website", "TEMPO"])

    assert str(exit_info.value.code) == "TEMPO: not a registered crawler"
    assert touched == []


def test_ac5_stored_tempo_rows_still_render(caplog):
    with caplog.at_level(logging.WARNING):
        assert newsletter_copy.outlet("TEMPO") == "Tempo"
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []

    groups = json.loads(MEDIA_GROUPS_PATH.read_text(encoding="utf-8"))
    listed = list(groups["independent"]) + [p for members in groups["groups"].values() for p in members]
    assert "TEMPO" in listed
    assert "TEMPO" in _BLOCKED_PORTALS
    assert SOURCE_AUTHORITY["TEMPO"] == 0.75
