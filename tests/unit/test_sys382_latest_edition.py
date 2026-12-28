"""SYS-382 (#783) AC5: the page shell's latest edition date comes from file names, and equals what
`list_editions(limit=1)` answers."""
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace

import pytest

from newscrawler.web.newsletter_pages import NewsletterStore


class _Db:
    def __init__(self, rows):
        self.rows = rows

    @contextmanager
    def get_session(self):
        yield SimpleNamespace(execute=lambda stmt, params: SimpleNamespace(
            fetchall=lambda: self.rows[:params["limit"]]))


@pytest.mark.parametrize("public_safe", ["1", "0"])
@pytest.mark.parametrize("files,db_day", [
    ([], None),
    (["2026-12-01-edition.json", "2026-12-03-edition.json", "notes.txt", "2026-13-40-edition.json"], None),
    (["2026-12-01-edition.json", "2026-12-05-ringkas.md"], None),
    (["2026-12-01-edition.json"], date(2026, 12, 9)),
    ([], date(2026, 12, 9)),
])
def test_latest_date_matches_the_edition_list(tmp_path, monkeypatch, public_safe, files, db_day):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", public_safe)
    for name in files:
        (tmp_path / name).write_text("{}", encoding="utf-8")
    rows = []
    if db_day:
        stored = tmp_path / "stored.md"
        stored.write_text("x", encoding="utf-8")
        rows = [(db_day, str(stored), 3, [])]
    store = NewsletterStore(db_client=_Db(rows), digests_dir=tmp_path)
    editions = store.list_editions(limit=1)
    assert store.latest_edition_date() == (editions[0].iso_date if editions else None)
