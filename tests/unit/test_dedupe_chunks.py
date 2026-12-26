"""
DBT-09: scripts/dedupe_chunks.py must delete the losing row of each duplicate
`chunks` group without ever deleting a row entity_mentions.chunk_id references
(a hard FK), and must abort instead of guessing when a group has two
referenced rows.
"""
import importlib.util
import json
import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

_SCRIPT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "scripts", "dedupe_chunks.py",
)


def _load_module():
    spec = importlib.util.spec_from_file_location("dedupe_chunks", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    saved = sys.argv
    sys.argv = ["dedupe_chunks.py"]
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


dedupe = _load_module()


def _row(chunk_id, sitemap_id=1, chunk_level=1, chunk_index=0, embedding_id="e", referenced=False,
         text_content="same text"):
    data = dict(chunk_id=chunk_id, sitemap_id=sitemap_id, chunk_level=chunk_level,
                chunk_index=chunk_index, embedding_id=embedding_id, referenced=referenced,
                text_content=text_content, fts_vector="'same':1 'text':2", article_id=None, chunk_total=1, is_first_chunk=True,
                is_last_chunk=True, token_count=2, chunk_status="embedded", created_at="2026-09-17 15:57:14")
    row = SimpleNamespace(**data)
    row._mapping = data
    return row


class TestPickLoserIds:
    def test_no_reference_keeps_lowest_chunk_id(self):
        losers, conflict = dedupe._pick_loser_ids([_row(35353), _row(34293)])
        assert not conflict
        assert {r.chunk_id for r in losers} == {35353}

    def test_referenced_row_is_always_kept_even_if_higher_id(self):
        losers, conflict = dedupe._pick_loser_ids([_row(34293), _row(35353, referenced=True)])
        assert not conflict
        assert {r.chunk_id for r in losers} == {34293}

    def test_two_referenced_rows_is_an_unresolvable_conflict(self):
        losers, conflict = dedupe._pick_loser_ids([_row(1, referenced=True), _row(2, referenced=True)])
        assert conflict
        assert losers == []


class TestMainDryRun:
    def test_dry_run_never_touches_backup_or_db_writes(self, tmp_path):
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            _row(35353, sitemap_id=1), _row(34293, sitemap_id=1),
        ]
        client = MagicMock()
        client.get_session.return_value.__enter__.return_value = session

        with patch.object(dedupe, "SQLAlchemyClient", return_value=client), \
             patch.object(dedupe, "BACKUP_DIR", str(tmp_path)), \
             patch.object(sys, "argv", ["dedupe_chunks.py", "--dry-run"]):
            rc = dedupe.main()

        assert rc == 0
        assert session.execute.call_count == 1  # the SELECT only, no DELETE
        assert list(tmp_path.iterdir()) == []


class TestMainRealRun:
    def test_deletes_the_loser_row_and_backs_it_up(self, tmp_path):
        """SYS-304 (D5): the loser's vector is no longer deleted from FAISS here; the DELETE trigger
        queues the row and the reconciler removes its Qdrant point."""
        rows = [_row(35353, sitemap_id=1, chunk_level=1, embedding_id="uuid-loser"),
                _row(34293, sitemap_id=1, chunk_level=1, embedding_id="uuid-keeper")]
        rc, session = _run(rows, tmp_path)

        assert rc == 0
        delete_call = session.execute.call_args_list[1]
        assert delete_call.args[0] is dedupe._DELETE_SQL
        assert delete_call.args[1] == {"ids": [35353]}
        session.commit.assert_called_once()

        backup_files = list(tmp_path.iterdir())
        assert len(backup_files) == 1
        backed_up = json.loads(backup_files[0].read_text())
        assert {r["chunk_id"] for r in backed_up} == {35353}

    def test_the_script_holds_no_faiss_datasource(self):
        for name in ("ChunkFAISSDatasource", "VECTOR_DB_NAME_L1", "VECTOR_DB_NAME_L2"):
            assert not hasattr(dedupe, name), name

    def test_conflict_aborts_without_deleting_anything(self, tmp_path):
        rows = [_row(1, sitemap_id=1, referenced=True), _row(2, sitemap_id=1, referenced=True)]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        client = MagicMock()
        client.get_session.return_value.__enter__.return_value = session

        with patch.object(dedupe, "SQLAlchemyClient", return_value=client), \
             patch.object(dedupe, "BACKUP_DIR", str(tmp_path)), \
             patch.object(sys, "argv", ["dedupe_chunks.py"]):
            rc = dedupe.main()

        assert rc == 1
        assert session.execute.call_count == 1  # no DELETE issued
        assert list(tmp_path.iterdir()) == []


def _run(rows, tmp_path, argv=()):
    session = MagicMock()
    results = iter([MagicMock(fetchall=MagicMock(return_value=rows)), MagicMock()])
    session.execute.side_effect = lambda stmt, *args: next(results)
    client = MagicMock()
    client.get_session.return_value.__enter__.return_value = session
    with patch.object(dedupe, "SQLAlchemyClient", return_value=client), \
         patch.object(dedupe, "BACKUP_DIR", str(tmp_path)), \
         patch.object(sys, "argv", ["dedupe_chunks.py", *argv]):
        rc = dedupe.main()
    return rc, session


class TestDbt21:
    """DBT-21 (#72): a restorable backup, a refusal on divergent text, and a
    re-run that converges after an interrupted one."""

    def test_the_backup_holds_every_selected_column(self, tmp_path):
        rows = [_row(2, embedding_id="uuid-loser"), _row(1, embedding_id="uuid-keeper")]

        rc, _ = _run(rows, tmp_path)

        assert rc == 0
        (backup,) = list(tmp_path.iterdir())
        entry = json.loads(backup.read_text())[0]
        # Every column the SELECT returned (c.*: see the live test), minus the
        # computed `referenced` flag.
        assert entry == {k: v for k, v in rows[0]._mapping.items() if k not in ("referenced", "fts_vector")}
        assert "fts_vector" not in entry
        assert entry["text_content"] == "same text"

    def test_divergent_text_is_refused_without_the_flag(self, tmp_path):
        rows = [_row(2, text_content="extraction B"), _row(1, text_content="extraction A")]

        rc, session = _run(rows, tmp_path)

        assert rc == 1
        assert session.execute.call_count == 1
        assert list(tmp_path.iterdir()) == []

    def test_divergent_text_is_deleted_with_the_flag_and_kept_in_the_backup(self, tmp_path):
        rows = [_row(2, embedding_id="e2", text_content="extraction B"),
                _row(1, embedding_id="e1", text_content="extraction A")]

        rc, session = _run(rows, tmp_path, argv=["--allow-divergent"])

        assert rc == 0
        assert session.execute.call_args_list[1].args[1] == {"ids": [2]}
        (backup,) = list(tmp_path.iterdir())
        assert json.loads(backup.read_text())[0]["text_content"] == "extraction B"

    def test_dry_run_reports_divergent_groups(self, tmp_path, caplog):
        rows = [_row(2, text_content="B"), _row(1, text_content="A")]
        with caplog.at_level("WARNING"):
            rc, session = _run(rows, tmp_path, argv=["--dry-run"])
        assert rc == 0
        assert session.execute.call_count == 1
        assert any("DIFFERENT text_content" in r.getMessage() for r in caplog.records)

    def test_a_rerun_after_the_delete_finds_nothing(self, tmp_path):
        """The delete is one statement, so a run is whole or not at all: after it the SELECT returns no group
        and the next run changes nothing (SYS-304 retired the half-done FAISS state this test used to cover)."""
        rc, session = _run([], tmp_path)
        assert rc == 0
        assert session.execute.call_count == 1
        assert list(tmp_path.iterdir()) == []
