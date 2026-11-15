"""SYS-207 (#471): a well-known abbreviation is expanded before the question is embedded; the keyword query stays
on the original words."""
from datetime import date

import pytest

from .test_query_processor_ranking import _qp

TODAY = date(2026, 11, 15)
LONG_FORMS = {"BI": "Bank Indonesia", "OJK": "Otoritas Jasa Keuangan", "KPK": "Komisi Pemberantasan Korupsi",
              "IHSG": "Indeks Harga Saham Gabungan"}


def _embedded(question):
    """The text `faiss_ds.search_l2` was asked to embed."""
    qp = _qp()
    qp.retrieve(question, today=TODAY)
    return qp.faiss_ds.search_l2.call_args[0][0], qp


@pytest.mark.parametrize("abbreviation", LONG_FORMS)
def test_ac1_a_listed_abbreviation_is_followed_or_replaced_by_its_long_form(abbreviation):
    text, _ = _embedded(f"Apa kabar terbaru soal {abbreviation} hari ini?")
    assert LONG_FORMS[abbreviation] in text


@pytest.mark.parametrize("question", ["Berapa BIAYA bisnis kecil?", "Kenapa bisnis dan biaya naik?",
                                      "Apa kabar OJKX dan XKPK hari ini?"])
def test_ac1_a_word_that_merely_contains_it_is_unchanged(question):
    assert _embedded(question)[0] == question


def test_ac2_the_embedding_gets_the_expanded_text_and_the_keyword_query_the_original():
    question = "Apa keputusan BI terbaru soal suku bunga?"
    text, qp = _embedded(question)
    assert "Bank Indonesia" in text
    qp._keyword_query.assert_called_with(question)
