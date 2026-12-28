"""SYS-373 (#773): edges of the opening-word and title rules."""
import pytest

from newscrawler.web import glossary


@pytest.mark.parametrize("question", [
    "The Boring Company",
    "The Fed naikkan suku bunga",
    "the fed naikkan suku bunga",
    "The Bank of America",
    "Lagu What Is Love terbaru",
])
def test_an_indonesian_or_name_opening_stays_as_typed(question):
    assert glossary.translate(question) is None


@pytest.mark.parametrize("question,word", [
    ("Are candidates restricted?", "candidates"),
    ("Telkom results: what is the outlook?", "Telkom"),
    ("In 2027 what is the outlook for nickel?", "nikel"),
])
def test_an_english_question_is_still_translated(question, word):
    assert word in glossary.translate(question).split()
