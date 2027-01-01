"""SYS-340 (#706): Contract regression tests for make_live_borderline_judge() against
the real OpenAICompatProvider implementation.

Instantiates the real OpenAICompatProvider (mocking only the underlying OpenAI HTTP
client transport, never mocking provider.call() or provider.complete()) to guarantee:
- max_tokens=BORDERLINE_MAX_OUTPUT_TOKENS is passed into OpenAICompatProvider.__init__
- provider.complete(prompt) is invoked (not non-existent provider.call())
- JSON verdicts ('same_arc' | 'different' | 'unsure' | malformed) are parsed safely
- token usage and USD spend are tracked accurately via peak_hours.cost_usd
- --dry-run in main() never invokes the live borderline judge ($0.0000 spend)
"""
from datetime import date, datetime, timedelta, timezone
import json
from unittest.mock import MagicMock

import numpy as np
import openai
import pytest

from newscrawler.core.extraction_provider import OpenAICompatProvider
from newscrawler.core.peak_hours import cost_usd, is_peak
from newscrawler.core.story_arc_dag import EventNode, build_story_arc_dags
from scripts import build_story_arc_dags as builder


def _fake_completion(content: str, prompt_tokens: int = 320, completion_tokens: int = 24):
    choice = MagicMock(finish_reason="stop")
    choice.message.content = content
    usage = MagicMock(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)
    return MagicMock(choices=[choice], usage=usage)


def _install_fake_openai(monkeypatch, content: str, prompt_tokens: int = 320, completion_tokens: int = 24):
    captured_init = []
    captured_create = []

    fake_client = MagicMock()

    def _create(**kwargs):
        captured_create.append(kwargs)
        return _fake_completion(content, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)

    fake_client.chat.completions.create.side_effect = _create

    def _fake_openai_ctor(**kwargs):
        captured_init.append(kwargs)
        return fake_client

    monkeypatch.setattr(openai, "OpenAI", _fake_openai_ctor)
    monkeypatch.setattr(builder, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(builder, "OPENAI_MODEL", "deepseek-v4-flash")
    monkeypatch.setattr(builder, "OPENAI_BASE_URL", "https://example.test/v1")
    return captured_init, captured_create


def _sample_pair():
    v0 = np.zeros(16, dtype=np.float32)
    v0[0] = 1.0
    v1 = np.zeros(16, dtype=np.float32)
    v1[0] = 0.88
    v1[1] = float(np.sqrt(1.0 - 0.88 ** 2))
    names = {10: "Danantara", 11: "Rosan Roeslani"}
    parent = EventNode(
        event_id=101,
        event_date=date(2026, 11, 10),
        title="Danantara resmi dibentuk pemerintah untuk konsolidasi BUMN",
        vector=v0,
        entity_ids=(10, 11),
        entity_names=names,
        canonical_outlet_count=4,
        lead="Pemerintah meluncurkan badan pengelola investasi Danantara untuk konsolidasi aset BUMN strategis.",
    )
    child = EventNode(
        event_id=102,
        event_date=date(2026, 11, 18),
        title="Danantara tunjuk jajaran direksi baru untuk konsolidasi BUMN",
        vector=v1,
        entity_ids=(10, 11),
        entity_names=names,
        canonical_outlet_count=5,
        lead="Rosan Roeslani mengumumkan susunan direksi baru Danantara dalam tahap awal konsolidasi BUMN.",
    )
    return parent, child


def test_real_provider_complete_called_with_borderline_max_tokens_and_tracks_spend(monkeypatch):
    """Real OpenAICompatProvider receives max_tokens=BORDERLINE_MAX_OUTPUT_TOKENS in __init__,
    executes provider.complete(prompt), parses verdict, and returns accurate USD spend."""
    reply_json = json.dumps({"label": "same_arc", "why": "Direct follow-up on Danantara launch"})
    captured_init, captured_create = _install_fake_openai(
        monkeypatch, reply_json, prompt_tokens=400, completion_tokens=30
    )

    # Fix clock to off-peak UTC so expected cost is deterministic
    fixed_now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)  # Sunday = off-peak

    class _FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now if tz is not None else fixed_now.replace(tzinfo=None)

    monkeypatch.setattr(builder, "datetime", _FixedDateTime)

    judge = builder.make_live_borderline_judge()
    assert callable(judge)
    assert len(captured_init) == 1
    assert captured_init[0]["api_key"] == "test-key"
    assert captured_init[0]["base_url"] == "https://example.test/v1"

    # Confirm the closure holds a real OpenAICompatProvider instance with max_tokens wired
    providers = [
        cell.cell_contents
        for cell in (judge.__closure__ or ())
        if isinstance(cell.cell_contents, OpenAICompatProvider)
    ]
    assert len(providers) == 1
    assert providers[0]._max_tokens == builder.BORDERLINE_MAX_OUTPUT_TOKENS

    parent, child = _sample_pair()
    verdict, spend = judge(parent, child, 0.88, 0.75)

    assert verdict == "same_arc"
    expected_spend = cost_usd(400, 30, peak=is_peak(fixed_now), model="deepseek-v4-flash")
    assert spend == pytest.approx(expected_spend)
    assert spend > 0.0

    assert len(captured_create) == 1
    req = captured_create[0]
    assert req["model"] == "deepseek-v4-flash"
    assert req["max_tokens"] == builder.BORDERLINE_MAX_OUTPUT_TOKENS
    assert req["response_format"] == {"type": "json_object"}
    assert "Danantara" in req["messages"][0]["content"]


@pytest.mark.parametrize(
    "raw_reply,expected_verdict",
    [
        (json.dumps({"label": "different", "why": "Unrelated topic"}), "different"),
        (json.dumps({"label": "unsure", "why": "Insufficient context"}), "unsure"),
        (json.dumps({"label": "INVALID_LABEL"}), "unsure"),
        ("not valid json at all", "unsure"),
    ],
)
def test_real_provider_verdict_parsing_variants(monkeypatch, raw_reply, expected_verdict):
    _install_fake_openai(monkeypatch, raw_reply, prompt_tokens=200, completion_tokens=15)
    judge = builder.make_live_borderline_judge()
    parent, child = _sample_pair()

    verdict, spend = judge(parent, child, 0.88, 0.75)
    assert verdict == expected_verdict
    assert spend > 0.0


def test_real_provider_end_to_end_with_build_story_arc_dags(monkeypatch):
    """End-to-end DAG build with live judge closure over real OpenAICompatProvider."""
    reply_json = json.dumps({"label": "same_arc", "why": "Same Danantara launch saga"})
    _, captured_create = _install_fake_openai(
        monkeypatch, reply_json, prompt_tokens=500, completion_tokens=25
    )

    judge = builder.make_live_borderline_judge()
    parent, child = _sample_pair()
    cache = {}

    res = build_story_arc_dags(
        [parent, child],
        borderline_cosine_min=0.86,
        borderline_judge=judge,
        pair_cache=cache,
    )

    assert len(captured_create) == 1
    assert res.judge_calls == 1
    assert res.judge_spend_usd > 0.0
    assert len(res.edges) == 1
    assert res.edges[0].link_method == "judge_verified"
    assert cache[(parent.event_id, child.event_id, "story_arc_edge_v1")] == "same_arc"


def test_dry_run_in_main_never_constructs_live_judge(monkeypatch):
    """CLI --dry-run must never build or invoke the live borderline judge ($0.0000 spend)."""
    fake_conn = MagicMock()
    monkeypatch.setattr(builder, "_connect_db", lambda: fake_conn)

    def _forbid_judge():
        raise AssertionError("make_live_borderline_judge must not be called during --dry-run")

    monkeypatch.setattr(builder, "make_live_borderline_judge", _forbid_judge)

    captured = {}

    def _fake_build_and_persist(conn, **kwargs):
        captured.update(kwargs)
        return {"dry_run": kwargs["dry_run"], "judge_calls": 0, "judge_spend_usd": 0.0}

    monkeypatch.setattr(builder, "build_and_persist", _fake_build_and_persist)

    rc = builder.main(["--dry-run"])
    assert rc == 0
    assert captured["dry_run"] is True
    assert captured["borderline_judge"] is None
