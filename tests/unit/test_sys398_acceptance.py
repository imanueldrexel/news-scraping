"""SYS-398 (#806): a name spelled like a grammar word is kept without an archive-rooted "di-" verb.

AC1  "Will Smith tewas", "Do Kwon buron" and "Will Smith diadili" are not translated.
AC2  The SYS-373 questions still pass (`test_sys373_acceptance.py`, run by Verify).

Frozen at the Red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
import pytest

from newscrawler.web import glossary


@pytest.mark.parametrize("question", ["Will Smith tewas", "Do Kwon buron", "Will Smith diadili"])
def test_ac1_a_name_opening_an_indonesian_question_stays_as_typed(question):
    assert glossary.translate(question) is None
    assert glossary.with_indonesian(question) == question
