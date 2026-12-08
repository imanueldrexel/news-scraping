"""SYS-264 (#554): a content-filter HTTP 400 is the article's fault, not an outage. It counts against the article's
`knowledge_extract_attempts` (SYS-19) and never toward the run's consecutive-failure stop; connection errors still
stop the run (OPS-09).

The provider is the real OpenAICompatProvider over a fake OpenAI client that raises what SumoPod raised in run 8530."""
import json
from concurrent.futures import Future
from datetime import datetime, timezone
from unittest.mock import MagicMock

import httpx
import openai
import pytest

from newscrawler.core import knowledge_extractor as kx_module
from newscrawler.core.extraction_provider import OpenAICompatProvider
from newscrawler.core.knowledge_extractor import KnowledgeExtractor, _RunState

CONTENT_FILTER_MSG = ("Error code: 400 - litellm.BadRequestError: OpenAIException - System detected potentially unsafe "
                      "or sensitive content in input or generation. Please try again later.")
GOOD = json.dumps({"persons": [{"name": "Ahmad Luthfi", "role": "gubernur"}], "organizations": [], "locations": [],
                   "event_type": "politics"})
_REQUEST = httpx.Request("POST", "https://ai.sumopod.com/v1/chat/completions")


def _content_filter_400():
    return openai.BadRequestError(CONTENT_FILTER_MSG, response=httpx.Response(400, request=_REQUEST), body=None)


def _reply(text):
    choice = MagicMock(finish_reason="stop")
    choice.message.content = text
    return MagicMock(choices=[choice], usage=MagicMock(prompt_tokens=100, completion_tokens=20))


def _client(behaviour):
    """A fake OpenAI client: `behaviour(prompt)` raises or returns the reply text."""
    client = MagicMock()

    def create(**kwargs):
        return _reply(behaviour(kwargs["messages"][0]["content"]))
    client.chat.completions.create.side_effect = create
    return client


def _ds(articles):
    ds = MagicMock()
    ds.get_today_api_usage.return_value.cost_usd = 0.0
    ds.load_alias_map.return_value = {}
    ds.load_listed_anchors.return_value = []
    ds.load_ticker_entities.return_value = []
    ds.load_organization_names.return_value = []
    ds.get_l1_chunk_id_for_article.return_value = None
    ds.upsert_entity.return_value = 500
    ds.get_articles_pending_extraction.side_effect = [articles, []]
    return ds


def _article(article_id, text):
    return {"article_id": article_id, "sitemap_id": article_id + 1000, "posted_at": 20261129, "source": "KOMPAS",
            "extracted_text": text}


def _extractor(ds, client):
    provider = OpenAICompatProvider("deepseek-v4-flash", "test-key", client=client, sleep=lambda _s: None)
    return KnowledgeExtractor(ds, provider=provider, allow_peak=True, workers=1, batch_size=50,
                              now=lambda: datetime(2026, 11, 29, 14, 0, tzinfo=timezone.utc))


@pytest.fixture(autouse=True)
def _five_in_a_row(monkeypatch):
    monkeypatch.setattr(kx_module, "KNOWLEDGE_MAX_CONSECUTIVE_ERRORS", 5)


def _filter_on_bad(prompt):
    if "KONTEN-DITOLAK" in prompt:
        raise _content_filter_400()
    return GOOD


# ── AC1 ──────────────────────────────────────────────────────────────────────

def test_ac1_content_filter_400_counts_an_attempt_and_not_a_consecutive_failure():
    ds = _ds([])
    kx = _extractor(ds, _client(_filter_on_bad))
    article = _article(7, "Isi artikel KONTEN-DITOLAK.")
    future = Future()
    try:
        future.set_result(kx._complete(article["extracted_text"]))
    except Exception as e:  # noqa: BLE001 -- whatever the provider raised is what _consume gets
        future.set_exception(e)
    run = _RunState()
    run.consecutive_failures = 2

    kx._consume(article, False, future, run)

    ds.record_extraction_failure.assert_called_once()
    assert ds.record_extraction_failure.call_args.args[0] == 7
    assert run.consecutive_failures <= 2
    assert run.stopped is None


# ── AC2 ──────────────────────────────────────────────────────────────────────

def test_ac2_five_content_filter_400s_then_a_good_article_run_does_not_stop():
    articles = [_article(i, f"Artikel {i} KONTEN-DITOLAK.") for i in range(1, 6)] + [_article(6, "Ahmad Luthfi.")]
    ds = _ds(articles)
    kx = _extractor(ds, _client(_filter_on_bad))

    result = kx.extract_all()

    assert not (result.stopped and "failed calls in a row" in result.stopped), result.stopped
    assert result.processed == 1
    ds.mark_article_extracted.assert_called_once()
    assert ds.mark_article_extracted.call_args.args[0] == 6
    assert sorted(c.args[0] for c in ds.record_extraction_failure.call_args_list) == [1, 2, 3, 4, 5]


# ── AC3 ──────────────────────────────────────────────────────────────────────

def test_ac3_five_connection_errors_still_stop_the_run_with_the_ops09_reason():
    def down(_prompt):
        raise openai.APIConnectionError(request=_REQUEST)
    articles = [_article(i, f"Artikel {i}.") for i in range(1, 8)]
    ds = _ds(articles)
    kx = _extractor(ds, _client(down))

    result = kx.extract_all()

    assert result.stopped and result.stopped.startswith("5 failed calls in a row"), result.stopped
    assert result.attempted == 5
    ds.record_extraction_failure.assert_not_called()
