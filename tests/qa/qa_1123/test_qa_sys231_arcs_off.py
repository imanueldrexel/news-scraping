"""QA 2026-11-23 of SYS-231 AC3: an edition built with a Terkait line while story arcs are off
(NEWSLETTER_ARCS=0, the code default) -- are the line's tickers stored with the edition's stories?"""
from datetime import timedelta

import newscrawler.core.newsletter_edition as ne
from tests.unit.test_sys231_acceptance import D, FakeDs, LINE, _edition, _lines


def test_arcs_off_edition_with_a_terkait_line_stores_its_tickers():
    yesterday = D - timedelta(days=1)
    ds = FakeDs({yesterday: {"aadi": 5, "mdka": 2}, D: {"aadi": 5, "mdka": 2}})
    edition = _edition(ds, yesterday)                     # arcs=None: what NEWSLETTER_ARCS=0 builds
    assert _lines(edition) == [f"{LINE} AADI, MDKA"]      # the line is shown
    stories = edition.stats().get("stories")
    assert stories, f"no stories stored with the edition: {stories!r}"


def test_control_arcs_on_stores_them():
    yesterday = D - timedelta(days=1)
    ds = FakeDs({yesterday: {"aadi": 5, "mdka": 2}, D: {"aadi": 5, "mdka": 2}})
    edition = _edition(ds, yesterday, ne.ArcInputs(search=lambda v, k: [], lookup=lambda ids: {},
                                                   centroid=lambda a: [0.0]))
    assert _lines(edition) == [f"{LINE} AADI, MDKA"]
    assert any(s.get("terkait_tickers") == ["AADI", "MDKA"] for s in edition.stats()["stories"])
