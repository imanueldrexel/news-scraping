"""SYS-250 (#535, owner decision 5): timeline research keeps only articles where the entity is central -- named in
the headline or the lead, by /entitas's own rule (`entity_pages._names_pattern`). A fake session, no DB."""
import importlib.util
import os
from collections import namedtuple
from datetime import datetime, timedelta, timezone

import pytest

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "experiments", "timeline_eval.py")
T0 = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)
Article = namedtuple("Article", "sitemap_id sources published_at headline extracted_text")


def _te():
    spec = importlib.util.spec_from_file_location("timeline_eval", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Result:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchall(self):
        return list(self._rows)

    def __iter__(self):
        return iter(self._rows)


class FakeSession:
    """Answers the names query (entities + entity_aliases), the article query and the per-article entities query."""

    def __init__(self, names, articles):
        self.names, self.articles, self.sql = names, articles, []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.sql.append(sql)
        if "entity_aliases" in sql:
            return _Result([(n,) for n in self.names])
        if "extracted_text" in sql:
            return _Result(self.articles)
        return _Result([(a.sitemap_id, 7, "Vladimir Putin") for a in self.articles])


def _a(sid, hours, headline, body):
    return Article(sid, "KOMPAS", T0 + timedelta(hours=hours), headline, body)


ARTICLES = [
    _a(1, 0, "Putin bertemu Xi di Beijing", "Paragraf satu.\nParagraf dua."),                      # title
    _a(2, 1, "Pertemuan puncak di Beijing", "Presiden RUSIA VLADIMIR PUTIN tiba.\nParagraf dua."),  # lead, case
    _a(3, 2, "Paus Leo XIV dioperasi", "Paragraf satu.\nParagraf dua.\nPutin mengirim ucapan."),    # 3rd paragraph
    _a(4, 3, "Putinisme dan politik Rusia", "Paragraf satu.\nParagraf dua."),                       # not whole word
    _a(5, 4, "Harga minyak naik", "Kremlin menyatakan sikap.\nParagraf dua."),                       # alias, lead
    _a(6, 5, "Harga emas turun", "Tidak ada nama.\nSama sekali."),                                   # never named
]


def test_ac1_keeps_exactly_the_rows_that_name_the_entity_in_title_or_lead():
    te = _te()
    from newscrawler.web.entity_pages import _names_pattern
    names = ["Vladimir Putin", "Putin", "Kremlin"]
    rows = te.load_rows(FakeSession(names, ARTICLES), 7)
    pattern = _names_pattern(names)
    expected = [a.sitemap_id for a in ARTICLES
                if pattern.search(a.headline.casefold()) or pattern.search(te.lead_of(a.extracted_text).casefold())]
    assert expected == [1, 2, 5]
    assert [r.sitemap_id for r in rows] == expected


def test_ac2_entity_without_names_raises_naming_the_id():
    te = _te()
    with pytest.raises(ValueError, match="4242"):
        te.load_rows(FakeSession([], ARTICLES), 4242)
    with pytest.raises(ValueError, match="4242"):
        te.load_rows(FakeSession(["", "  "], ARTICLES), 4242)


def test_ac3_only_reads_and_keeps_earliest_first_order():
    te = _te()
    session = FakeSession(["Putin", "Kremlin"], list(reversed(ARTICLES)))
    rows = te.load_rows(session, 7)
    assert [r.sitemap_id for r in rows] == [1, 2, 5]
    assert [r.published_at for r in rows] == sorted(r.published_at for r in rows)
    assert any("entity_aliases" in s for s in session.sql)
    for sql in session.sql:
        assert not any(w in sql.upper() for w in ("INSERT", "UPDATE", "DELETE")), sql
