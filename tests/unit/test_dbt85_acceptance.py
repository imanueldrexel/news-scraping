"""DBT-85 (#468): the number guard's corpus is the `terkait` articles only."""
import importlib.util
import json
from pathlib import Path

import pytest

from newscrawler.core import story_summary

SRC = Path(story_summary.__file__)
TEXTS = ["BBCA mencatat laba bersih kuartal III dan membagikan dividen kepada pemegang saham.",
         "Analis BBCA memperkirakan laba bersih naik 17 persen pada kuartal berikutnya."]


def _answer(terkait, tidak):
    return json.dumps({"judul": "Laba BBCA naik", "inti": "BBCA mencatat laba bersih naik 17 persen.",
                       "sekilas": "Laba BBCA naik.", "mengapa_penting": "", "poin": [],
                       "terkait": terkait, "tidak_terkait": tidak})


def _refused_for_number(module):
    try:
        module.parse(_answer([0], [1]), 2, TEXTS)
    except module.Rejected as e:
        return e.reason == "number"
    return False


def test_ac1_a_number_only_in_a_tidak_terkait_article_is_refused():
    assert _refused_for_number(story_summary)


def test_ac2_the_same_number_in_a_terkait_article_is_accepted():
    result = story_summary.parse(_answer([0, 1], []), 2, TEXTS)
    assert isinstance(result, story_summary.StorySummary)


def test_ac3_the_mutant_joining_every_article_fails_ac1():
    old = r'source = "\n\n".join(texts[i] for i in terkait)'
    text = SRC.read_text(encoding="utf-8")
    assert text.count(old) == 1
    mutant = importlib.util.module_from_spec(importlib.util.spec_from_loader("story_summary_mutant", loader=None))
    exec(compile(text.replace(old, r'source = "\n\n".join(texts)'), str(SRC), "exec"), mutant.__dict__)
    assert not _refused_for_number(mutant)  # AC1's assertion fails on the mutant
