"""SRC-111 (#800): the byline repair skips a source that has no crawler. No network, no DB."""
import importlib.util
import sys
import types
from contextlib import nullcontext
from pathlib import Path

from newscrawler.core.crawler_dict_list import CRAWLER_DICT

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "repair_numeric_bylines.py"


def _run(monkeypatch, source):
    spec = importlib.util.spec_from_file_location("rnb_src111", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    row = types.SimpleNamespace(articles_id=1, sitemap_id=1, sources=source,
                                link="https://example.invalid/a", writer=["12345"])
    client = types.ModuleType("sqlalchemy_client")
    client.SQLAlchemyClient = lambda: types.SimpleNamespace(get_session=lambda: nullcontext(None))
    monkeypatch.setitem(sys.modules, "newscrawler.infrastructure.network.clients.sqlalchemy_client", client)
    monkeypatch.setattr(mod, "find_candidates", lambda session, website=None: [row])
    calls = []
    monkeypatch.setattr(mod, "refetch_byline", lambda crawler, link: calls.append(crawler) or [])
    return mod.main(["--dry-run", "--interval", "0"]), calls


def test_ac1_a_stored_article_of_an_unregistered_source_is_left_alone(monkeypatch):
    assert "TIRTO" not in CRAWLER_DICT
    assert _run(monkeypatch, "TIRTO") == (0, [])


def test_ac2_a_registered_source_is_refetched_with_its_crawler(monkeypatch):
    source = sorted(CRAWLER_DICT)[0]
    assert _run(monkeypatch, source) == (0, [CRAWLER_DICT[source]])
