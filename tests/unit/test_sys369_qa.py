"""QA reproductions for SYS-369 (#768), round 1.

AC3: "an Indonesian question gives the same keyword and dense queries as before."
"""
import pytest

from newscrawler.web import keywords
from tests.unit.test_sys369_acceptance import DAY, _retriever


@pytest.mark.parametrize("question", [
    "Apa dampak kebijakan The Fed?",            # control: has "apa", passes
    "Dampak kebijakan The Fed",
    "Keputusan suku bunga The Fed terbaru",
    "Harga saham Bank of America naik",
    "Nasib Bank of China",
    "Profil CEO The Boring Company",
])
def test_ac3_indonesian_question_naming_an_english_name_is_searched_as_before(question):
    qp, reader, _, _ = _retriever()
    qp.retrieve(question, today=DAY)
    terms = keywords.terms(question)
    assert [c.args[0] for c in reader.search_l2.call_args_list] == [question]
    assert qp._fts_search.call_args.args[0] == keywords.KeywordQuery.build(terms, {t.word: 0.001 for t in terms})
