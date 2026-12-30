"""SYS-374 (#774): an Indonesian question opening with a name spelled like a grammar word is not translated.

AC1  "Will Smith ditangkap" and "Do Kwon ditahan" keep the name word: they are not translated.
AC2  The SYS-373 questions still pass (`test_sys373_acceptance.py`, run by Verify).
"""
import pytest

from newscrawler.web import glossary


@pytest.mark.parametrize("question", ["Will Smith ditangkap", "Do Kwon ditahan"])
def test_ac1_a_name_opening_an_indonesian_question_stays_as_typed(question):
    assert glossary.translate(question) is None
    assert glossary.with_indonesian(question) == question
