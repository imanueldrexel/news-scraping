"""SYS-211 (#477): a `repeat` refusal names the latar sentences that retell the previous edition, so the
retry knows which ones to replace. AC3 is the SYS-151 suite in this ticket's Verify command."""
import json

import pytest

import newscrawler.core.story_arc as sa
from newscrawler.core.llm_json import Rejected
from tests.unit.test_story_arc import DAY, TEXTS, TIMELINE, _answer

S1 = "Persoalan karhutla sudah di meja Presiden sejak September."
S2 = ("Pada 23/9 Seskab melaporkan 209 hektare lahan masih terbakar, dan pada 24 September Prabowo menggelar "
      "rapat pertama.")
NEW = "Asap kebakaran hutan dan lahan kini mengganggu penerbangan domestik."


def _refusal(latar, previous_latar):
    answer = json.loads(_answer())
    answer["latar"] = latar
    with pytest.raises(Rejected) as e:
        sa.parse(json.dumps(answer), TEXTS, TIMELINE, DAY, previous_latar=previous_latar)
    return e.value.reason, e.value.detail


def test_ac1_the_refusal_names_the_repeated_sentence():
    reason, detail = _refusal(f"{S1} {S2}", previous_latar=S1)
    assert reason == "repeat"
    assert S1[:60] in detail, detail


def test_ac2_both_repeated_sentences_are_named_and_the_new_one_is_not():
    reason, detail = _refusal(f"{S1} {S2} {NEW}", previous_latar=f"{S1} {S2}")
    assert reason == "repeat"
    assert S1[:60] in detail and S2[:60] in detail, detail
    assert NEW[:60] not in detail, detail
