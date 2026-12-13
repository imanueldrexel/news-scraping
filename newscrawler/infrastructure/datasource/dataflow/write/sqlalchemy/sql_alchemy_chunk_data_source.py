import logging
from datetime import datetime
from typing import List, Sequence, Set, Tuple

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from newscrawler.infrastructure.datasource.dataflow.model.chunk_model import ChunkModel
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.table import ChunksTable

logger = logging.getLogger(__name__)


QUEUE_MISSING = "chunk_index_queue does not exist (scripts/migrate_chunk_index_queue.sql not applied)"
_warned_queue_missing = False


def queue_table_missing(session) -> bool:
    return session.execute(text("SELECT to_regclass('chunk_index_queue') IS NULL")).scalar() is True


def enqueue_chunks(session, chunk_rows: Sequence[Tuple[int, int]]) -> int:
    """SYS-293 (ADR-040): enqueue (chunk_id, chunk_level) inside the caller's open transaction."""
    global _warned_queue_missing
    if not chunk_rows:
        return 0
    # A failed INSERT would abort the caller's chunk transaction: on a DB before the
    # migration the chunk save must still commit (SYS-293 B1 #611).
    if queue_table_missing(session):
        if not _warned_queue_missing:
            logger.warning("%s: chunks saved without enqueueing them for Qdrant", QUEUE_MISSING)
            _warned_queue_missing = True
        return 0
    payload = [{"chunk_id": int(cid), "chunk_level": int(lvl)} for cid, lvl in chunk_rows]
    session.execute(
        text(
            "INSERT INTO chunk_index_queue (chunk_id, chunk_level, enqueued_at) "
            "VALUES (:chunk_id, :chunk_level, clock_timestamp()) "
            "ON CONFLICT (chunk_id) DO UPDATE "
            "SET chunk_level = EXCLUDED.chunk_level, "
            "    enqueued_at = GREATEST(clock_timestamp(), chunk_index_queue.enqueued_at + interval '1 microsecond')"
        ),
        payload,
    )
    return len(payload)


class SQLAlchemyChunkDataSource:
    def __init__(self, sql_alchemy_client):
        self.sql_alchemy_client = sql_alchemy_client

    def get_existing_sitemap_level_pairs(self, sitemap_ids) -> Set[Tuple[int, int]]:
        """SYS-17: the source of truth for "has this sitemap's chunks already been
        saved" is this table, not any vector store.

        SYS-25: keyed on (sitemap_id, chunk_level), not sitemap_id alone -- a
        sitemap can have one level's chunks saved and the other missing (a partial
        prior write), and sitemap-level dedup treated any existing row as "fully
        saved," permanently dropping the missing level from every future call.

        SYS-304 (ADR-040 P2-c, retires DBT-23's HAVING): a level counts as saved when
        any of its rows exists. The rows no longer carry an embedding_id (the reconciler
        embeds from the queue), so NULL says nothing about whether a chunk is embedded."""
        if not sitemap_ids:
            return set()
        with self.sql_alchemy_client.get_session() as session:
            rows = session.execute(
                text(f"SELECT DISTINCT {ChunksTable.sitemap_id.name}, {ChunksTable.chunk_level.name} "
                     f"FROM {ChunksTable.__tablename__} "
                     f"WHERE {ChunksTable.sitemap_id.name} = ANY(:ids)"),
                {"ids": list(sitemap_ids)},
            ).fetchall()
        return {(row[0], row[1]) for row in rows}

    def delete_for_sitemaps(self, sitemap_ids) -> int:
        """SYS-54: every chunk row of these sitemaps. Returns rows deleted."""
        return len(self.delete_chunks_for_sitemaps(sitemap_ids))

    def delete_chunks_for_sitemaps(self, sitemap_ids) -> List[int]:
        """SYS-54: every chunk row of these sitemaps. Returns the deleted chunk ids (SYS-298)."""
        if not sitemap_ids:
            return []
        with self.sql_alchemy_client.get_session() as session:
            res = session.execute(
                text(
                    f"DELETE FROM {ChunksTable.__tablename__} "
                    f"WHERE {ChunksTable.sitemap_id.name} = ANY(:ids) "
                    f"RETURNING {ChunksTable.chunk_id.name}, {ChunksTable.chunk_level.name}"
                ),
                {"ids": list(sitemap_ids)},
            )
            rows = [(int(r[0]), int(r[1])) for r in res.fetchall()]
            enqueue_chunks(session, rows)
            session.commit()
        return [cid for cid, _ in rows]

    def save_chunks(self, chunks: List[ChunkModel]) -> List[int]:
        """Insert the chunk rows and queue them for Qdrant in the same transaction (SYS-293). A row whose
        DBT-09 key (sitemap_id, chunk_level, chunk_index) exists is left as it is, inserts nothing and is
        not queued (SYS-304, ADR-040 Decision 2: DO NOTHING; the retired DBT-23 upsert rewrote
        embedding_id and chunk_status). Returns the new rows' chunk ids."""
        if not chunks:
            return []
        now = datetime.utcnow()
        values = [
            {
                "sitemap_id": c.sitemap_id, "chunk_level": c.chunk_level, "chunk_index": c.chunk_index,
                "chunk_total": c.chunk_total, "is_first_chunk": bool(c.is_first_chunk),
                "is_last_chunk": bool(c.is_last_chunk), "text_content": c.text_content,
                "token_count": c.token_count, "embedding_id": c.embedding_id, "chunk_status": c.chunk_status,
                "created_at": now,
            }
            for c in chunks
        ]
        stmt = pg_insert(ChunksTable).values(values)
        stmt = stmt.on_conflict_do_nothing(
            # scripts/migrate_chunks_unique.sql creates a unique INDEX (not a named
            # constraint), so the conflict target is the column list.
            index_elements=["sitemap_id", "chunk_level", "chunk_index"],
        ).returning(ChunksTable.chunk_id, ChunksTable.chunk_level)
        saved_ids: List[int] = []
        with self.sql_alchemy_client.get_session() as session:
            res = session.execute(stmt)
            rows = res.fetchall()
            if isinstance(rows, (list, tuple)) and rows:
                enqueue_chunks(session, [(int(r[0]), int(r[1])) for r in rows])
                saved_ids = [int(r[0]) for r in rows]
            session.commit()
        logger.info(f"Saved {len(saved_ids)} of {len(chunks)} chunk records to PostgreSQL")
        return saved_ids
