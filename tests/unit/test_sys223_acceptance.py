"""SYS-223 (#495): a transiently failed article stays pending at the head of the queue (OPS-09), so a query of
`batch_size` rows can come back holding only articles this run already tried. The run must fetch past them,
not end while unseen articles wait. A stateful fake queue; no network, no database."""
import json
import re
from collections import Counter
from datetime import datetime, timezone
from unittest.mock import MagicMock

import newscrawler.core.knowledge_extractor as ke
from newscrawler.core.entity_normalizer import EntityNormalizer
from newscrawler.core.extraction_provider import Completion, ProviderTransientError
from newscrawler.core.knowledge_extractor import KnowledgeExtractor
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
    ApiUsage,
)

SATURDAY_NOON = datetime(2026, 10, 3, 12, 0, tzinfo=timezone.utc)      # off-peak
REPLY = json.dumps({"persons": [{"name": "Prabowo"}], "event_type": "x"})
MARK = re.compile(r"ARTIKEL#(\d+)#")


class FailingProvider:
    """Raises ProviderTransientError for the article ids in `fail`, answers the rest; records every call."""
    name = "deepseek-test"
    priced = True

    def __init__(self, fail):
        self.fail = set(fail)
        self.calls = []

    def complete(self, prompt):
        article_id = int(MARK.search(prompt).group(1))
        self.calls.append(article_id)
        if article_id in self.fail:
            raise ProviderTransientError("HTTP 503 after 3 retries")
        return Completion(REPLY, 700, 300)


def _queue_ds(n):
    """Articles 1..n pending in that fixed order; an extracted one leaves the queue, a transient failure stays."""
    pending = [{"article_id": i, "sitemap_id": i, "posted_at": 20260101, "source": "S",
                "extracted_text": "ARTIKEL#%d# isi berita." % i} for i in range(1, n + 1)]
    ds = MagicMock()
    ds.queries = 0

    def get_pending(limit):
        ds.queries += 1
        assert ds.queries < 50, "the run keeps querying"
        return [dict(a) for a in pending[:limit]]

    def mark_extracted(article_id, session=None):
        pending[:] = [a for a in pending if a["article_id"] != article_id]

    ds.get_articles_pending_extraction.side_effect = get_pending
    ds.mark_article_extracted.side_effect = mark_extracted
    ds.load_alias_map.return_value = {}
    ds.load_listed_anchors.return_value = {}
    ds.load_ticker_entities.return_value = {}
    ds.load_organization_names.return_value = []
    ds.get_today_api_usage.return_value = ApiUsage(0, 0, 0, 0.0)
    ds.get_today_api_call_count.return_value = 0
    ds.upsert_entity.return_value = 1
    ds.get_l1_chunk_id_for_article.return_value = None
    return ds


def _kx(ds, provider, batch_size=2):
    kx = KnowledgeExtractor.__new__(KnowledgeExtractor)
    kx.ds = ds
    kx._provider = provider
    kx.model_name = provider.name
    kx.daily_limit = 20
    kx.batch_size = batch_size
    kx.allow_peak = False
    kx._now = lambda: SATURDAY_NOON
    kx.normalizer = EntityNormalizer()
    kx.alias_map = {}
    return kx


def test_ac1_transient_failures_at_the_head_do_not_end_the_run():
    provider = FailingProvider(fail={1, 3})
    result = _kx(_queue_ds(6), provider).extract_all()
    assert sorted(provider.calls) == [1, 2, 3, 4, 5, 6]
    assert result.attempted == 6
    assert result == 4


def test_ac2_every_article_failing_once_is_attempted_once_and_the_run_ends(monkeypatch):
    monkeypatch.setattr(ke, "KNOWLEDGE_MAX_CONSECUTIVE_ERRORS", 100)
    provider = FailingProvider(fail=range(1, 7))
    result = _kx(_queue_ds(6), provider).extract_all()
    assert Counter(provider.calls) == {i: 1 for i in range(1, 7)}
    assert result.attempted == 6 and result == 0
