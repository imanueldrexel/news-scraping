"""SYS-247 (#532): acceptance tests for per-workload model/effort config, GLM flat pricing, and peak-guard isolation."""
import inspect
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import openai
import pytest

import newscrawler.core.constants as constants
import newscrawler.core.extraction_provider as ep
import newscrawler.core.knowledge_extractor as ke
import newscrawler.core.link_extractor as lx_mod
import newscrawler.core.peak_hours as peak_hours
import newscrawler.core.summarizer as sm
from newscrawler.core.entity_normalizer import EntityNormalizer
from newscrawler.core.extraction_provider import Completion
from newscrawler.core.knowledge_extractor import KnowledgeExtractor
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
    ApiUsage,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MONDAY_0700_UTC = datetime(2026, 10, 5, 7, 0, tzinfo=timezone.utc)


def _fake_chat_client(content="{}"):
    client = MagicMock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason="stop")],
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50),
    )
    return client


def test_ac1_build_provider_uses_knowledge_model_and_effort_while_summarizer_stays_on_openai_model(monkeypatch):
    assert hasattr(constants, "KNOWLEDGE_LLM_MODEL"), "SYS-247 AC1: constants.KNOWLEDGE_LLM_MODEL must exist"
    assert hasattr(constants, "KNOWLEDGE_REASONING_EFFORT"), (
        "SYS-247 AC1: constants.KNOWLEDGE_REASONING_EFFORT must exist"
    )
    assert hasattr(ep, "KNOWLEDGE_LLM_MODEL"), "SYS-247 AC1: extraction_provider must import KNOWLEDGE_LLM_MODEL"
    assert hasattr(ep, "KNOWLEDGE_REASONING_EFFORT"), (
        "SYS-247 AC1: extraction_provider must import KNOWLEDGE_REASONING_EFFORT"
    )

    monkeypatch.setattr(openai, "OpenAI", lambda **kwargs: _fake_chat_client())
    monkeypatch.setattr(ep, "KNOWLEDGE_LLM_PROVIDER", "openai")
    monkeypatch.setattr(ep, "KNOWLEDGE_LLM_MODEL", "glm-5.3-flash")
    monkeypatch.setattr(ep, "KNOWLEDGE_REASONING_EFFORT", "low")
    monkeypatch.setattr(ep, "OPENAI_MODEL", "deepseek-v4-flash")
    monkeypatch.setattr(ep, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(ep, "OPENAI_BASE_URL", "https://example.test/v1")

    prov = ep.build_provider()
    assert isinstance(prov, ep.OpenAICompatProvider)
    assert prov.name == "glm-5.3-flash"
    assert prov._reasoning_effort == "low"

    fake_prov_client = _fake_chat_client('{"persons": []}')
    prov._client = fake_prov_client
    prov.complete("extract entities")
    prov_kwargs = fake_prov_client.chat.completions.create.call_args.kwargs
    assert prov_kwargs["model"] == "glm-5.3-flash"
    assert prov_kwargs["reasoning_effort"] == "low"

    # Empty KNOWLEDGE_LLM_MODEL falls back to OPENAI_MODEL with KNOWLEDGE_REASONING_EFFORT
    monkeypatch.setattr(ep, "KNOWLEDGE_LLM_MODEL", "")
    monkeypatch.setattr(ep, "KNOWLEDGE_REASONING_EFFORT", "none")
    fallback_prov = ep.build_provider()
    assert isinstance(fallback_prov, ep.OpenAICompatProvider)
    assert fallback_prov.name == "deepseek-v4-flash"
    assert fallback_prov._reasoning_effort == "none"

    # Newsletter and RAG summarizers remain on OPENAI_MODEL with reasoning_effort="none"
    monkeypatch.setattr(ep, "KNOWLEDGE_LLM_MODEL", "glm-5.3-flash")
    monkeypatch.setattr(ep, "KNOWLEDGE_REASONING_EFFORT", "low")
    monkeypatch.setattr(sm, "OPENAI_MODEL", "deepseek-v4-flash")
    monkeypatch.setattr(sm, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(sm, "OPENAI_BASE_URL", "https://example.test/v1")

    for setting in ("NEWSLETTER_LLM_PROVIDER", "RAG_LLM_PROVIDER"):
        summ = sm.build_summarizer(provider="openai", setting=setting)
        assert isinstance(summ, sm.OpenAICompatSummarizer)
        assert summ.name == "deepseek-v4-flash"
        fake_summ_client = _fake_chat_client("ringkasan")
        summ._client = fake_summ_client
        summ.complete("summarize")
        summ_kwargs = fake_summ_client.chat.completions.create.call_args.kwargs
        assert summ_kwargs["model"] == "deepseek-v4-flash"
        assert summ_kwargs["reasoning_effort"] == "none"

    # Out of scope isolation: LinkExtractor keeps OPENAI_MODEL and reasoning_effort="none"
    if hasattr(lx_mod, "OPENAI_MODEL"):
        monkeypatch.setattr(lx_mod, "OPENAI_MODEL", "deepseek-v4-flash")
    lx = lx_mod.LinkExtractor(MagicMock())
    assert lx._provider is not None
    assert lx._provider.name == "deepseek-v4-flash"
    assert lx._provider._reasoning_effort == "none"
    assert lx.api_name == "links:deepseek-v4-flash"


def _mock_ds():
    ds = MagicMock()
    ds.load_alias_map.return_value = {}
    ds.load_listed_anchors.return_value = {}
    ds.load_ticker_entities.return_value = {}
    ds.load_organization_names.return_value = []
    batches = [[{"article_id": 1, "sitemap_id": 1, "posted_at": 20261122, "source": "S", "extracted_text": "Budi Santoso."}], []]
    ds.get_articles_pending_extraction.side_effect = lambda limit: batches.pop(0)[:limit]
    ds.get_today_api_usage.return_value = ApiUsage(0, 0, 0, 0.0)
    ds.upsert_entity.return_value = 10
    ds.get_l1_chunk_id_for_article.return_value = None
    return ds


def _fake_extractor(ds, model_name: str, allow_peak: bool) -> KnowledgeExtractor:
    reply = json.dumps({"persons": [{"name": "Budi Santoso"}], "event_type": "other"})
    provider = SimpleNamespace(
        name=model_name,
        priced=True,
        complete=lambda prompt: Completion(reply, 1000, 400),
    )
    kx = KnowledgeExtractor.__new__(KnowledgeExtractor)
    kx.ds = ds
    kx._provider = provider
    kx.model_name = model_name
    kx.daily_limit = 20
    kx.batch_size = 50
    kx.allow_peak = allow_peak
    kx._now = lambda: MONDAY_0700_UTC
    kx.normalizer = EntityNormalizer()
    kx.alias_map = {}
    return kx


def test_ac2_glm_flat_pricing_usage_key_and_no_peak_pause_while_deepseek_keeps_peak(monkeypatch):
    assert hasattr(constants, "GLM_PRICE_INPUT"), "SYS-247 AC2: constants.GLM_PRICE_INPUT must exist"
    assert hasattr(constants, "GLM_PRICE_OUTPUT"), "SYS-247 AC2: constants.GLM_PRICE_OUTPUT must exist"
    assert "model" in inspect.signature(peak_hours.cost_usd).parameters, (
        "SYS-247 AC2: peak_hours.cost_usd() must accept model"
    )

    # GLM flat rates ($0.015 in / $0.25 out per 1M), identical peak and off-peak
    assert peak_hours.cost_usd(1_000_000, 0, peak=False, model="glm-5.3-flash") == pytest.approx(0.015)
    assert peak_hours.cost_usd(1_000_000, 0, peak=True, model="glm-5.3-flash") == pytest.approx(0.015)
    assert peak_hours.cost_usd(0, 1_000_000, peak=False, model="glm-5.3-flash") == pytest.approx(0.25)
    assert peak_hours.cost_usd(0, 1_000_000, peak=True, model="glm-5.3-flash") == pytest.approx(0.25)

    # Env-overridable GLM rates
    monkeypatch.setattr(peak_hours, "GLM_PRICE_INPUT", 0.02)
    monkeypatch.setattr(peak_hours, "GLM_PRICE_OUTPUT", 0.30)
    assert peak_hours.cost_usd(1_000_000, 1_000_000, peak=True, model="glm-5.3-flash") == pytest.approx(0.32)

    env = os.environ.copy()
    env["GLM_PRICE_INPUT"] = "0.05"
    env["GLM_PRICE_OUTPUT"] = "0.50"
    out = subprocess.check_output(
        [
            sys.executable,
            "-c",
            "from newscrawler.core.peak_hours import cost_usd; "
            "print(cost_usd(1_000_000, 1_000_000, peak=True, model='glm-5.3-flash'))",
        ],
        cwd=REPO_ROOT,
        env=env,
        text=True,
    )
    assert float(out.strip()) == pytest.approx(0.55)

    # Restore default GLM rates on peak_hours for extractor tests below
    monkeypatch.setattr(peak_hours, "GLM_PRICE_INPUT", 0.015)
    monkeypatch.setattr(peak_hours, "GLM_PRICE_OUTPUT", 0.25)

    # DeepSeek preserves off-peak vs peak rates
    assert peak_hours.cost_usd(1_000_000, 1_000_000, peak=False, model="deepseek-v4-flash") == pytest.approx(0.75)
    assert peak_hours.cost_usd(1_000_000, 1_000_000, peak=True, model="deepseek-v4-flash") == pytest.approx(1.50)

    # KnowledgeExtractor with glm-5.3-flash runs during DeepSeek peak and logs under glm-5.3-flash
    monkeypatch.setattr(ke, "KNOWLEDGE_DAILY_COST_LIMIT_USD", 5.0)
    glm_ds = _mock_ds()
    glm_kx = _fake_extractor(glm_ds, "glm-5.3-flash", allow_peak=False)
    assert glm_kx._stop_reason() is None
    glm_res = glm_kx.extract_all()
    expected_glm_cost = (1000 * 0.015 + 400 * 0.25) / 1_000_000
    assert glm_res.processed == 1
    assert glm_res.stopped is None
    assert glm_res.cost_usd == pytest.approx(expected_glm_cost)
    call_args = glm_ds.increment_api_call_count.call_args
    assert call_args.args[0] == "glm-5.3-flash"
    assert call_args.kwargs["cost_usd"] == pytest.approx(expected_glm_cost)

    # KnowledgeExtractor with deepseek-v4-flash still pauses in DeepSeek peak when allow_peak=False
    ds_paused = _mock_ds()
    ds_kx_paused = _fake_extractor(ds_paused, "deepseek-v4-flash", allow_peak=False)
    assert "peak hours" in (ds_kx_paused._stop_reason() or "")
    paused_res = ds_kx_paused.extract_all()
    assert paused_res.attempted == 0

    # And when allow_peak=True, DeepSeek bills peak rates ($0.30 in / $1.20 out)
    ds_peak = _mock_ds()
    ds_kx_peak = _fake_extractor(ds_peak, "deepseek-v4-flash", allow_peak=True)
    peak_res = ds_kx_peak.extract_all()
    expected_ds_peak_cost = (1000 * 0.30 + 400 * 1.20) / 1_000_000
    assert peak_res.processed == 1
    assert ds_peak.increment_api_call_count.call_args.args[0] == "deepseek-v4-flash"
    assert ds_peak.increment_api_call_count.call_args.kwargs["cost_usd"] == pytest.approx(expected_ds_peak_cost)
