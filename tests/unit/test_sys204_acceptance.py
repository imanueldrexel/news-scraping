"""SYS-204 (#462): the repair's contrast list also holds kendati / kendatipun / sebaliknya / hanya saja / biarpun."""
import re
from pathlib import Path

import pytest

import newscrawler.core.story_arc as sa

from .test_story_arc import BASE_LATAR, LONG, _twice, _answer, SHOWN, TIMELINE, DAY

SRC = Path(sa.__file__)
ADDED = ["kendati", "kendatipun", "sebaliknya", "hanya saja", "biarpun"]
OPENERS = ["Kendati demikian,", "Kendatipun begitu,", "Sebaliknya,", "Hanya saja", "Akan tetapi,", "Biarpun begitu,"]


def _tail(opener):
    return f"{opener} {LONG[0].lower()}{LONG[1:]}"


def _write(module, latar):
    return module.write_arc(_twice(_answer(latar=latar)), SHOWN, TIMELINE, DAY, [])


def _mutant_without(word):
    """story_arc with `word` removed from the _CONTRAST alternation."""
    text = SRC.read_text(encoding="utf-8")
    line = re.search(r'^_CONTRAST = re\.compile\(r"\\b\(\?:(?P<alts>[^)]*)\)\\b"', text, re.MULTILINE)
    alts = line.group("alts").split("|")
    assert word in alts
    mutated = text.replace(line.group(0), line.group(0).replace(line.group("alts"), "|".join(a for a in alts if a != word)))
    module = type(sa)("story_arc_mutant")
    exec(compile(mutated, str(SRC), "exec"), module.__dict__)
    return module


@pytest.mark.parametrize("opener", OPENERS)
def test_ac1_a_trailing_sentence_opening_with_a_contrast_word_is_not_dropped(opener):
    """Falls back (None) exactly as `test_a_sentence_that_may_qualify_is_never_dropped` does for "Namun"."""
    assert _write(sa, f"{BASE_LATAR} {_tail(opener)}") is None


def test_ac1_a_neutral_trailing_sentence_is_still_dropped():
    arc = _write(sa, f"{BASE_LATAR} {LONG}")
    assert arc is not None and arc.repaired == "length" and arc.latar == BASE_LATAR


@pytest.mark.parametrize("word,opener", [("kendati", "Kendati demikian,"), ("kendatipun", "Kendatipun begitu,"),
                                         ("sebaliknya", "Sebaliknya,"), ("hanya saja", "Hanya saja"),
                                         ("biarpun", "Biarpun begitu,")])
def test_ac2_a_mutant_without_the_word_is_killed(word, opener):
    mutant = _mutant_without(word)
    assert _write(mutant, f"{BASE_LATAR} {_tail(opener)}") is not None    # AC1 fails on the mutant: it kills it
