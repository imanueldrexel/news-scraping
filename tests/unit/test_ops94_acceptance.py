"""OPS-94 (#732) acceptance tests (frozen at the red commit)."""
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path
from unittest import mock

import pytest

from newscrawler.core.fast_lane import WIB, FetchResult, InMemoryFastLaneStore, parse_sitemap_index


def _load(name):
    path = Path(__file__).resolve().parents[2] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"{name}_ops94", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


poller_mod = _load("run_fast_lane_poller")
lag_mod = _load("check_fast_lane_lag")

INDEX_URL = "https://www.kontan.co.id/sitemap.xml"


def _index(*hosts):
    # The live index wraps every loc in CDATA with padding spaces.
    body = "".join(
        f"<sitemap><loc><![CDATA[ https://{h}.kontan.co.id/news/sitemap.xml ]]></loc></sitemap>"
        for h in hosts
    )
    return f'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</sitemapindex>'


# ---------------------------------------------------------------- AC1
@pytest.mark.parametrize(
    "failure,status",
    [
        (FetchResult(status_code=0, text="", error="LocationParseError: Failed to parse: '.kontan.co.id'"), "0"),
        (FetchResult(status_code=404, text=""), "404"),
    ],
)
def test_ac1_failed_fetch_is_listed_and_printed(tmp_path, capsys, failure, status):
    def fetcher(url):
        if url == INDEX_URL:
            return FetchResult(status_code=200, text=_index("investasi", "nasional"))
        if "investasi" in url:
            return failure
        return FetchResult(status_code=200, text="<urlset/>")

    log = tmp_path / "poll.jsonl"
    now = datetime.now(WIB)
    poller = poller_mod.FastLanePoller(
        store=InMemoryFastLaneStore(), sources=["KONTAN"], fetcher=fetcher,
        clock=lambda: now, log_path=log,
    )
    summary = poller.run_once()

    logged = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    cycle = [e for e in logged if e.get("event") == "cycle_summary"][0]
    assert cycle["failed_fetches"] == {"KONTAN": 1}
    assert summary["failed_fetches"] == {"KONTAN": 1}
    assert cycle["failed_sources"] == []

    with mock.patch.object(lag_mod, "_connect_db"), mock.patch.object(lag_mod, "query_lag_items", return_value=[]):
        lag_mod.main(["--log-path", str(log)])
    assert f"KONTAN=1 (status {status}: 1)" in capsys.readouterr().out

    with mock.patch.object(lag_mod, "_connect_db"), mock.patch.object(lag_mod, "query_lag_items", return_value=[]):
        lag_mod.main(["--log-path", str(log), "--json"])
    assert json.loads(capsys.readouterr().out)["failed_fetches"] == {"KONTAN": {status: 1}}


# ---------------------------------------------------------------- AC2 (offline half)
def test_ac2_dead_kontan_branches_are_not_fetched():
    """2026-12-25 live: tv answers 404; pressrelease 302s to 'https://.kontan.co.id/news/'."""
    branches = parse_sitemap_index(_index("investasi", "tv", "pressrelease", "nasional"), "KONTAN")
    assert sorted(branches) == ["investasi", "nasional"]
