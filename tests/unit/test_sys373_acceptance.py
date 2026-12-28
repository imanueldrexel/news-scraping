"""SYS-373 (#773): an English question with one grammar word and an archive-listed word is translated.

AC1  "delayed" and "profitable" sit in `common_words.txt`; they do not make the question Indonesian.
AC2  An Indonesian question naming an English title ("Lagu What Is Love") is not translated.
AC3  The SYS-369 QA questions are still searched exactly as typed.
"""
import pytest

from newscrawler.web import glossary, keywords
from tests.unit.test_sys369_acceptance import DAY, _retriever


def _words(question):
    found = glossary.translate(question)
    assert found, question
    return [w.lower() for w in found.lstrip("- ").split()]


@pytest.mark.parametrize("question,wanted", [
    ("Will the VAT increase be delayed?", "ppn"),
    ("Is nickel downstreaming profitable?", "nikel"),
])
def test_ac1_the_named_questions_are_translated(question, wanted):
    words = _words(question)
    assert wanted in words
    assert not {"will", "be", "is"} & set(words), words


@pytest.mark.parametrize("question,wanted", [
    ("Is Telkom profitable?", "telkom"),
    ("Is the IKN delayed?", "ikn"),
    ("The outlook for IHSG", "ihsg"),
])
def test_ac1_the_other_symptom_questions_are_translated(question, wanted):
    words = _words(question)
    assert wanted in words
    assert not {"will", "be", "is", "the", "for"} & set(words), words
    assert glossary.with_indonesian(question) != question


def test_ac2_an_indonesian_question_naming_an_english_title_is_not_translated():
    assert glossary.translate("Lagu What Is Love") is None
    assert glossary.with_indonesian("Lagu What Is Love") == "Lagu What Is Love"


@pytest.mark.parametrize("question", [
    "Apa dampak kebijakan The Fed?",
    "Dampak kebijakan The Fed",
    "Keputusan suku bunga The Fed terbaru",
    "Harga saham Bank of America naik",
    "Nasib Bank of China",
    "Profil CEO The Boring Company",
])
def test_ac3_the_sys369_qa_questions_are_searched_as_typed(question):
    qp, reader, _, _ = _retriever()
    qp.retrieve(question, today=DAY)
    terms = keywords.terms(question)
    assert [c.args[0] for c in reader.search_l2.call_args_list] == [question]
    assert qp._fts_search.call_args.args[0] == keywords.KeywordQuery.build(terms, {t.word: 0.001 for t in terms})
