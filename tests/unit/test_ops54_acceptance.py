"""OPS-54 (#512, ADR-035 amended): the panel's second judge is glm-5.3-flash through SumoPod, on the DeepSeek key,
priced at its own rate."""
import importlib.util
import os

import pytest

from newscrawler.core import judge_panel as jp
from newscrawler.core.extraction_provider import Completion
from newscrawler.core.peak_hours import cost_usd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE_URL, KEY = "https://sumopod.example/v1", "sk-ops54-test"


def _script():
    spec = importlib.util.spec_from_file_location("judge_panel_script", os.path.join(ROOT, "scripts", "judge_panel.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _configure(monkeypatch, script, openai_key):
    monkeypatch.setattr(script, "OPENAI_API_KEY", openai_key)
    monkeypatch.setattr(script, "OPENAI_BASE_URL", BASE_URL)
    monkeypatch.setattr(script, "GEMINI_API_KEY", None, raising=False)


def test_ac1_the_two_judges_are_deepseek_and_glm_on_the_sumopod_key_and_gemini_is_not_needed(monkeypatch):
    script = _script()
    _configure(monkeypatch, script, KEY)
    try:
        judges = script.judges()
    except SystemExit as e:
        pytest.fail(f"the panel refused to build without GEMINI_API_KEY: {e}")
    assert sorted(j.name for j in judges) == ["deepseek-v4-flash", "glm-5.3-flash"]
    for j in judges:
        client = j._client
        assert str(client.base_url).rstrip("/") == BASE_URL, j.name
        assert client.api_key == KEY, j.name


def test_ac1_without_the_openai_key_the_panel_refuses_naming_it(monkeypatch):
    script = _script()
    _configure(monkeypatch, script, None)
    with pytest.raises(SystemExit) as refused:
        script.judges()
    assert "OPENAI_API_KEY" in str(refused.value)


class _Judge:
    priced = True

    def __init__(self, name):
        self.name = name

    def complete(self, prompt):
        return Completion('{"label": "ok", "why": "x"}', 954, 231)


def test_ac2_glm_is_logged_at_its_own_price_and_deepseek_at_the_peak_hours_price():
    logged = []
    panel = jp.Panel(jp.RAIL, [_Judge("deepseek-v4-flash"), _Judge("glm-5.3-flash")],
                     log_usage=lambda *row: logged.append(row))
    panel.judge({"anchor": "A", "other": "B", "evidence": "1. x"}, key="row")
    by_model = {row[0]: row for row in logged}

    glm = by_model["eval:glm-5.3-flash"]
    assert glm[1:3] == (954, 231)
    assert glm[3] == pytest.approx(954 * 0.015 / 1e6 + 231 * 0.25 / 1e6)
    assert glm[3] == pytest.approx(0.0000721, abs=5e-8)
    assert glm[3] not in [pytest.approx(cost_usd(954, 231, True)), pytest.approx(cost_usd(954, 231, False))]

    deepseek = by_model["eval:deepseek-v4-flash"]
    assert deepseek[1:3] == (954, 231)
    assert deepseek[3] in [pytest.approx(cost_usd(954, 231, True)), pytest.approx(cost_usd(954, 231, False))]
    assert panel.spent == pytest.approx(glm[3] + deepseek[3])
