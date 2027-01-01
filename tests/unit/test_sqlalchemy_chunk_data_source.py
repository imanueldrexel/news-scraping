"""
SYS-17: SQLAlchemyChunkDataSource.get_existing_sitemap_level_pairs is the SQL
source of truth save_chunk_data now dedups against, instead of FAISS membership.

SYS-25: keyed on (sitemap_id, chunk_level), not sitemap_id alone -- a sitemap
holding chunks at one level and missing the other used to be treated as fully
saved, permanently dropping the missing level from every future save_chunk_data
call.
"""
from unittest.mock import MagicMock

from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import (
    SQLAlchemyChunkDataSource,
)


def _ds_with_mock_session(rows):
    """rows: list of (sitemap_id, chunk_level) tuples the query should return."""
    client = MagicMock()
    session = MagicMock()
    session.execute.return_value.fetchall.return_value = list(rows)
    client.get_session.return_value.__enter__.return_value = session
    client.get_session.return_value.__exit__.return_value = False
    return SQLAlchemyChunkDataSource(client), session


class TestGetExistingSitemapLevelPairs:
    def test_returns_sitemap_level_pairs_present_in_chunks_table(self):
        ds, session = _ds_with_mock_session([(10, 1), (10, 2), (20, 1)])
        result = ds.get_existing_sitemap_level_pairs([10, 20, 30])
        assert result == {(10, 1), (10, 2), (20, 1)}

    def test_a_sitemap_with_only_one_level_saved_reports_only_that_level(self):
        """SYS-25: sitemap_id=10 has only its L2 chunk saved -- the pair set must
        say so, not collapse to "sitemap_id=10 is saved"."""
        ds, session = _ds_with_mock_session([(10, 2)])
        result = ds.get_existing_sitemap_level_pairs([10])
        assert result == {(10, 2)}
        assert (10, 1) not in result

    def test_empty_input_returns_empty_without_a_query(self):
        ds, session = _ds_with_mock_session([])
        result = ds.get_existing_sitemap_level_pairs([])
        assert result == set()
        session.execute.assert_not_called()

    def test_query_is_scoped_to_the_given_ids(self):
        ds, session = _ds_with_mock_session([])
        ds.get_existing_sitemap_level_pairs([1, 2, 3])
        params = session.execute.call_args[0][1]
        assert set(params["ids"]) == {1, 2, 3}


class TestAnyRowCountsAsSaved:
    """SYS-304 (ADR-040 P2-c, D8) inverts DBT-23 (#74). Rows are saved with a NULL embedding_id by design (the
    reconciler is the one embedder), so the dedup counts a level as saved while ANY row of it exists, and
    save_chunks leaves an existing DBT-09 key alone (DO NOTHING, no queue row) instead of upserting."""

    def test_existing_pairs_query_counts_any_row_not_only_embedded_ones(self):
        from unittest.mock import MagicMock
        from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import (
            SQLAlchemyChunkDataSource,
        )
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [(5, 1)]
        client = MagicMock()
        client.get_session.return_value.__enter__.return_value = session
        pairs = SQLAlchemyChunkDataSource(client).get_existing_sitemap_level_pairs([5])
        sql = " ".join(str(session.execute.call_args[0][0]).split())
        assert "SELECT DISTINCT sitemap_id, chunk_level" in sql
        assert "HAVING" not in sql and "embedding_id" not in sql
        assert pairs == {(5, 1)}

    def test_save_chunks_leaves_an_existing_key_alone_and_returns_the_new_ids(self):
        from unittest.mock import MagicMock
        from newscrawler.infrastructure.datasource.dataflow.model.chunk_model import ChunkModel
        from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import (
            SQLAlchemyChunkDataSource,
        )
        session = MagicMock()
        client = MagicMock()
        client.get_session.return_value.__enter__.return_value = session
        SQLAlchemyChunkDataSource(client).save_chunks([
            ChunkModel(sitemap_id=1, chunk_level=2, chunk_index=0, chunk_total=1, is_first_chunk=True,
                       is_last_chunk=True, text_content="t", token_count=1, embedding_id="e", chunk_status="embedded"),
        ])
        stmt = session.execute.call_args_list[0][0][0]
        from sqlalchemy.dialects import postgresql
        sql = " ".join(str(stmt.compile(dialect=postgresql.dialect())).split())
        assert "ON CONFLICT (sitemap_id, chunk_level, chunk_index) DO NOTHING" in sql
        assert "DO UPDATE" not in sql
        assert "RETURNING chunks.chunk_id, chunks.chunk_level" in sql
        session.commit.assert_called_once()

    def test_the_new_rows_are_queued_in_the_same_session_before_the_commit(self):
        from unittest.mock import MagicMock
        from newscrawler.infrastructure.datasource.dataflow.model.chunk_model import ChunkModel
        from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy import sql_alchemy_chunk_data_source as mod
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [(11, 2), (12, 2)]
        client = MagicMock()
        client.get_session.return_value.__enter__.return_value = session
        order = []
        original = mod.enqueue_chunks
        mod.enqueue_chunks = lambda sess, rows: (order.append(("enqueue", sess is session, list(rows))), 0)[1]
        session.commit.side_effect = lambda: order.append(("commit",))
        try:
            ids = mod.SQLAlchemyChunkDataSource(client).save_chunks([
                ChunkModel(sitemap_id=1, chunk_level=2, chunk_index=i, chunk_total=2, is_first_chunk=i == 0,
                           is_last_chunk=i == 1, text_content="t", token_count=1, embedding_id=None,
                           chunk_status="embedded") for i in range(2)])
        finally:
            mod.enqueue_chunks = original
        assert ids == [11, 12]
        assert order == [("enqueue", True, [(11, 2), (12, 2)]), ("commit",)]
