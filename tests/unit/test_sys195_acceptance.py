"""SYS-195 (#397) acceptance: a question's names decide which cards lead (ADR-013 extended to the cards)."""
from datetime import date
from types import SimpleNamespace

from newscrawler.web.filters import Filters
from newscrawler.web.query_processor import QueryProcessor
from tests.unit.test_query_processor_ranking import _hit, _qp, PARA

TODAY = date(2026, 10, 19)
NAMED = SimpleNamespace(names=["danantara"], subject=["danantara"])
QUESTION = "Apa itu Danantara dan siapa pemimpin?"


def _tagged(sid, **kw):
    return _hit(sid, text_content=f"{PARA} #{sid}", posted_at="20261019", **kw)


def _holds(*ids):
    return lambda kq, texts: [any(t.endswith(f"#{i}") for i in ids) for t in texts]


def _processor(semantic, fts, holds, similarity=0.45):
    qp = _qp(semantic=semantic, fts=fts, subject=_holds(*holds),
             similarity=lambda q, texts, ids=None: [similarity] * len(texts),
             coverage=lambda kq, texts: [0.5] * len(texts))
    qp._keyword_query.return_value = NAMED
    return qp


def test_ac1_cards_holding_the_name_lead_a_closer_hit_without_it():
    """The ticket's shape: three leadership paragraphs (semantic 0.75, coverage 0.5, no Danantara)
    outscore three Danantara keyword hits (semantic 0.45, coverage 1.0) in the weighted sum."""
    off = [_tagged(i, semantic=0.75) for i in (1, 2, 3)]
    on = [_tagged(i, keyword=1.0) for i in (4, 5, 6)]
    qp = _processor(off, on, holds=(4, 5, 6))
    hits = qp.retrieve(QUESTION, Filters(), TODAY)
    assert sorted(h["sitemap_id"] for h in hits[:3]) == [4, 5, 6]


def test_ac3_a_hit_without_the_name_still_shows_after_those_that_hold_it():
    """Known names keep their cards: the demoted hits are not dropped."""
    off = [_tagged(1, semantic=0.75)]
    on = [_tagged(4, keyword=1.0)]
    qp = _processor(off, on, holds=(4,))
    assert [h["sitemap_id"] for h in qp.retrieve(QUESTION, Filters(), TODAY)] == [4, 1]


def test_ac3_a_semantic_hit_that_holds_the_name_keeps_its_rank():
    sem_on = _tagged(1, semantic=0.80)
    kw_on = _tagged(4, keyword=1.0)
    qp = _processor([sem_on], [kw_on], holds=(1, 4))
    assert [h["sitemap_id"] for h in qp.retrieve(QUESTION, Filters(), TODAY)][0] == 1


def test_ac3_a_failing_name_test_leaves_the_ranking_as_it_was():
    off = [_tagged(1, semantic=0.75)]
    on = [_tagged(4, keyword=1.0)]
    qp = _processor(off, on, holds=())

    def boom(kq, texts):
        raise RuntimeError("db down")
    qp._holds_subject.side_effect = boom
    assert [h["sitemap_id"] for h in qp.retrieve(QUESTION, Filters(), TODAY)] == [1, 4]


def test_ac2_a_question_without_names_runs_no_name_test():
    qp = _processor([_tagged(1, semantic=0.75)], [], holds=())
    qp._keyword_query.return_value = SimpleNamespace(names=[], subject=["pemimpin"])
    qp.retrieve("Siapa pemimpin?", Filters(), TODAY)
    qp._holds_subject.assert_not_called()
