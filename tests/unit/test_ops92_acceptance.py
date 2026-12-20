"""OPS-92 (#716): OpenAICompatLabeller sends reasoning_effort="none" and explains empty answers."""
import json
import logging
import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "scripts"))

from label_filter_gold import OpenAICompatLabeller, parse_labels  # noqa: E402


def _labeller(response):
    lab = OpenAICompatLabeller.__new__(OpenAICompatLabeller)
    lab.ds = MagicMock()
    lab.model_name = "deepseek-v4-flash"
    lab.daily_limit = 10
    lab.client = MagicMock()
    lab.client.chat.completions.create.return_value = response
    return lab


def _response(content, finish="stop", usage="default"):
    choice = SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish)
    if usage == "default":
        usage = SimpleNamespace(prompt_tokens=100, completion_tokens=4000, total_tokens=4100,
                                completion_tokens_details=SimpleNamespace(reasoning_tokens=3990))
    return SimpleNamespace(choices=[choice], usage=usage)


def test_ac1_request_carries_reasoning_effort_and_thinking_switch():
    lab = _labeller(_response("[]"))
    assert lab.call("p") == "[]"
    kw = lab.client.chat.completions.create.call_args.kwargs
    assert kw["reasoning_effort"] == "none"
    assert kw["extra_body"] == {"thinking": {"type": "disabled"}}


def test_ac1_empty_content_logs_finish_reason_and_tokens(caplog):
    lab = _labeller(_response("", finish="length"))
    with caplog.at_level(logging.INFO):
        assert lab.call("p") == ""
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "finish_reason=length" in text
    assert "completion_tokens=4000" in text and "reasoning_tokens=3990" in text and "prompt_tokens=100" in text


def test_ac1_empty_content_without_usage_or_choices_does_not_crash(caplog):
    lab = _labeller(_response(None, finish=None, usage=None))
    with caplog.at_level(logging.INFO):
        assert not lab.call("p")
    lab = _labeller(SimpleNamespace(choices=[], usage=None))
    with caplog.at_level(logging.INFO):
        assert lab.call("p") is None


def test_ac2_twenty_labels_parse_offline():
    batch = [{"sitemap_id": i} for i in range(1, 21)]
    raw = json.dumps([{"id": i, "is_news": True, "topic": "markets"} for i in range(1, 21)])
    labels, problems = parse_labels(raw, batch)
    assert len(labels) == 20 and problems == []
