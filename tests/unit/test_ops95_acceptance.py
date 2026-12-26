"""OPS-95 (#734) acceptance tests (frozen at the red commit). Injected fetcher, in-memory store, log under tmp_path."""
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path
from unittest import mock

import pytest

from newscrawler.core.fast_lane import ORIGINATOR_CONFIGS, WIB, FetchResult, InMemoryFastLaneStore


def _load(name):
    path = Path(__file__).resolve().parents[2] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"{name}_ops95", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


poller_mod = _load("run_fast_lane_poller")
lag_mod = _load("check_fast_lane_lag")

INDEX_URL = ORIGINATOR_CONFIGS["KONTAN"].entry_urls[0]
INDEX = ('<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
         "<sitemap><loc>https://investasi.kontan.co.id/news/sitemap.xml</loc></sitemap>"
         "<sitemap><loc>https://nasional.kontan.co.id/news/sitemap.xml</loc></sitemap></sitemapindex>")
EMPTY = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"/>'
HTML_PAGES = {
    "html5": "<!DOCTYPE html><html><head><meta charset=utf-8></head><body>Maintenance<br></body></html>",
    "xhtml": '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>x</title></head><body>x</body></html>',
}


def _cycle(tmp_path, source, fetcher):
    log = tmp_path / "poll.jsonl"
    now = datetime.now(WIB)
    poller = poller_mod.FastLanePoller(store=InMemoryFastLaneStore(), sources=[source], fetcher=fetcher,
                                       clock=lambda: now, log_path=log)
    summary = poller.run_once()
    logged = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    cycle = [e for e in logged if e.get("event") == "cycle_summary"][0]
    assert cycle["failed_fetches"] == summary["failed_fetches"]
    return cycle, log


def _branch_answers(body):
    def fetcher(url):
        if url == INDEX_URL:
            return FetchResult(status_code=200, text=INDEX)
        return FetchResult(status_code=200, text=body if "investasi" in url else EMPTY)
    return fetcher


# ---------------------------------------------------------------- AC1
@pytest.mark.parametrize("page", sorted(HTML_PAGES))
def test_ac1_html_branch_counts_one(tmp_path, page):
    cycle, _ = _cycle(tmp_path, "KONTAN", _branch_answers(HTML_PAGES[page]))
    assert cycle["failed_fetches"] == {"KONTAN": 1}


@pytest.mark.parametrize("page", sorted(HTML_PAGES))
def test_ac1_html_index_counts_one(tmp_path, page):
    cycle, _ = _cycle(tmp_path, "KONTAN", lambda url: FetchResult(status_code=200, text=HTML_PAGES[page]))
    assert cycle["failed_fetches"] == {"KONTAN": 1}


def test_ac1_html_rss_feed_counts_one(tmp_path):
    source = next(s for s, c in ORIGINATOR_CONFIGS.items() if c.mode == "rss_list")
    first = ORIGINATOR_CONFIGS[source].entry_urls[0]

    def fetcher(url):
        body = HTML_PAGES["html5"] if url == first else '<rss version="2.0"><channel/></rss>'
        return FetchResult(status_code=200, text=body)

    cycle, _ = _cycle(tmp_path, source, fetcher)
    assert cycle["failed_fetches"] == {source: 1}


def test_ac1_lag_report_prints_it(tmp_path, capsys):
    _, log = _cycle(tmp_path, "KONTAN", _branch_answers(HTML_PAGES["html5"]))
    with mock.patch.object(lag_mod, "_connect_db"), mock.patch.object(lag_mod, "query_lag_items", return_value=[]):
        lag_mod.main(["--log-path", str(log)])
    assert "KONTAN=1 (status 200: 1)" in capsys.readouterr().out


# ---------------------------------------------------------------- AC2
@pytest.mark.parametrize("body", [EMPTY, "<urlset/>", "\ufeff" + EMPTY])
def test_ac2_valid_empty_urlset_is_not_counted(tmp_path, body):
    cycle, _ = _cycle(tmp_path, "KONTAN", _branch_answers(body))
    assert cycle["failed_fetches"] == {}
