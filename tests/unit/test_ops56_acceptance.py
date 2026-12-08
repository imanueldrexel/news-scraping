"""OPS-56 (#514): a judge reply cut at max_tokens (finish reason `length`) leaves the item unjudged with a reason
naming the judge and the cap, and is not cached, so a rerun asks again. Fake SDK clients only; nothing is sent."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from newscrawler.core import judge_panel as jp
from newscrawler.core.extraction_provider import OpenAICompatProvider

ITEM = {"anchor": "Bank Negara Indonesia", "other": "Grha BNI", "evidence": "1. x"}
KEY = "ho3|Bank Negara Indonesia|Grha BNI"


def _chat(content, finish_reason, completion_tokens=10):
    client = MagicMock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish_reason)],
        usage=SimpleNamespace(prompt_tokens=900, completion_tokens=completion_tokens))
    return client


def _judges(glm_client):
    return [OpenAICompatProvider("deepseek-v4-flash", "k", client=_chat('{"label": "ok"}', "stop")),
            OpenAICompatProvider("glm-5.3-flash", "k", client=glm_client, max_tokens=3000)]


def test_ac1_a_reply_cut_at_the_cap_is_unjudged_naming_the_judge_and_the_cap_not_the_failing_label():
    remembered = []
    panel = jp.Panel(jp.RAIL, _judges(_chat("", "length", 3000)), log_usage=lambda *a: None, cache={},
                     on_answer=lambda *a: remembered.append(a))
    with pytest.raises(jp.NoAnswer) as caught:
        panel.judge(ITEM, key=KEY)
    reason = str(caught.value)
    assert "glm-5.3-flash" in reason and "3000" in reason and "cut at max_tokens" in reason
    assert ("glm-5.3-flash", KEY) not in panel.cache, "a cut reply must not be cached"
    assert all(judge != "glm-5.3-flash" for judge, _, _ in remembered), "a cut reply must not reach the cache file"


def test_ac1_a_rerun_asks_the_cut_judge_again_and_judges_the_item():
    glm = _chat("", "length", 3000)
    cache = {}
    panel = jp.Panel(jp.RAIL, _judges(glm), log_usage=lambda *a: None, cache=cache)
    with pytest.raises(jp.NoAnswer):
        panel.judge(ITEM, key=KEY)
    glm.chat.completions.create.return_value = _chat('{"label": "ok"}', "stop").chat.completions.create.return_value
    verdict = jp.Panel(jp.RAIL, _judges(glm), log_usage=lambda *a: None, cache=cache).judge(ITEM, key=KEY)
    assert glm.chat.completions.create.call_count == 2, "the rerun must ask the cut judge again"
    assert verdict.label == "ok"


def test_ac1_the_cut_calls_spend_is_still_logged():
    logged = []
    panel = jp.Panel(jp.RAIL, _judges(_chat("", "length", 3000)), log_usage=lambda *a: logged.append(a), cache={})
    with pytest.raises(jp.NoAnswer):
        panel.judge(ITEM, key=KEY)
    assert ("eval:glm-5.3-flash", 900, 3000) in [row[:3] for row in logged]


def _script():
    import importlib.util
    import os
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    spec = importlib.util.spec_from_file_location("judge_panel_script", os.path.join(root, "scripts", "judge_panel.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_b1_the_glm_judge_asks_for_low_reasoning_effort_and_deepseek_keeps_none(monkeypatch):
    """B1 (#522): under reasoning_effort="none" glm-5.3-flash still reasons past any cap on some calls (1 of 12 at
    12000 tokens); "low" bounds it (EXPERIMENTS 2026-11-24). DeepSeek's request is unchanged (Out of scope)."""
    script = _script()
    monkeypatch.setattr(script, "OPENAI_API_KEY", "k")
    clients = {}

    def fake_openai(**kwargs):
        client = _chat('{"label": "ok"}', "stop")
        clients[len(clients)] = client
        return client

    import openai
    monkeypatch.setattr(openai, "OpenAI", fake_openai)
    deepseek, glm = script.judges()
    deepseek.complete("p")
    glm.complete("p")
    assert glm.name == script.GLM_JUDGE
    assert clients[1].chat.completions.create.call_args.kwargs["reasoning_effort"] == "low"
    assert clients[0].chat.completions.create.call_args.kwargs["reasoning_effort"] == "none"
