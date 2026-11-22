"""SYS-226 (#498, ADR-034 §4): the LLM breaks ties of batch 1's tie queue. Only a `same` answer that carries every
required field becomes a merge candidate; anything else goes to the owner review file with its reason. Calls are
counted under `kb:<model>` and stop at the day's cap, after which the rest of the queue goes to the owner."""
import json

import pytest

import newscrawler.core as core
from newscrawler.core.extraction_provider import Completion

MODEL = "deepseek-v4-flash"


def _tb():
    try:
        from newscrawler.core import entity_tiebreak
    except ImportError:
        entity_tiebreak = None
    assert entity_tiebreak is not None, f"SYS-226: {core.__name__}.entity_tiebreak does not exist"
    return entity_tiebreak


class _Usage:
    def __init__(self, cost_usd):
        self.call_count, self.input_tokens, self.output_tokens, self.cost_usd = 0, 0, 0, cost_usd


class _Store:
    """api_usage_log for one day: what `get_today_api_usage` reads and `increment_api_call_count` adds to."""

    def __init__(self, spent=0.0):
        self.spent = {f"kb:{MODEL}": spent}
        self.asked = []

    def get_today_api_usage(self, api_name):
        self.asked.append(api_name)
        return _Usage(self.spent.get(api_name, 0.0))

    def increment_api_call_count(self, api_name, input_tokens=0, output_tokens=0, cost_usd=0.0):
        self.spent[api_name] = self.spent.get(api_name, 0.0) + cost_usd


class _Provider:
    name, priced = MODEL, True

    def __init__(self, answers):
        self.answers = list(answers)
        self.prompts = []

    def complete(self, prompt):
        if not self.answers:
            raise AssertionError("a model call was made")
        self.prompts.append(prompt)
        return Completion(self.answers.pop(0), 400, 60)


def _pair(a=1, b=2):
    tb = _tb()
    return tb.Pair(tb.PairEntity(a, "Gerindra", "ORGANIZATION", 900, ["Gerindra usung kader"]),
                   tb.PairEntity(b, "Partai Gerindra", "ORGANIZATION", 1900, ["Partai Gerindra gelar kongres"]),
                   "single_word")


def _run(tmp_path, pairs, provider, store):
    _tb().TieBreaker(store, provider).run(pairs, str(tmp_path))
    read = lambda f: [json.loads(line) for line in (tmp_path / f).read_text(encoding="utf-8").splitlines()]
    return read("candidates.jsonl"), read("review.jsonl")


def _answer(**fields):
    return json.dumps(fields)


@pytest.mark.parametrize("answer, reason", [
    (_answer(a=1, b=2, verdict="different", reason="dua partai"), "different"),
    (_answer(a=1, b=2, verdict="unsure", reason="tidak jelas"), "unsure"),
    (_answer(a=1, b=2, verdict="same"), "missing field"),
    (_answer(a=1, verdict="same", reason="nama pendek partai"), "missing field"),
    ("Keduanya sama, yaitu partai Gerindra.", "unparseable"),
])
def test_ac1_only_a_complete_same_answer_is_a_candidate(tmp_path, answer, reason):
    candidates, review = _run(tmp_path, [_pair()], _Provider([answer]), _Store())
    assert candidates == []
    assert len(review) == 1 and (review[0]["a"]["entity_id"], review[0]["b"]["entity_id"]) == (1, 2)
    assert reason in review[0]["reason"], review[0]


def test_ac1_a_complete_same_answer_is_a_merge_candidate(tmp_path):
    answer = "```json\n" + _answer(a=1, b=2, verdict="same", reason="Gerindra adalah Partai Gerindra") + "\n```"
    candidates, review = _run(tmp_path, [_pair()], _Provider([answer]), _Store())
    assert review == []
    assert [(c["a"]["entity_id"], c["b"]["entity_id"]) for c in candidates] == [(1, 2)]


def test_ac2_at_the_cap_no_call_is_made_and_the_queue_goes_to_the_owner(tmp_path):
    store = _Store(spent=_tb().TIEBREAK_DAILY_COST_LIMIT_USD)
    pairs = [_pair(1, 2), _pair(3, 4), _pair(5, 6)]
    candidates, review = _run(tmp_path, pairs, _Provider([]), store)
    assert candidates == []
    assert [r["a"]["entity_id"] for r in review] == [1, 3, 5]
    assert all("daily cost limit" in r["reason"] for r in review), review
    assert f"kb:{MODEL}" in store.asked
