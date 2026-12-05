"""SYS-284 (#593, ADR-040 Phase 0): nightly L2 lexeme document frequencies from ts_stat."""
import logging
from typing import Optional

from sqlalchemy import text

logger = logging.getLogger(__name__)

TASK = "fts_lexeme_df"


def _analyze_table(client) -> None:
    session_factory = getattr(client, "Session", None)
    engine = session_factory.kw.get("bind") if session_factory is not None and hasattr(session_factory, "kw") else None
    if engine is None:
        return
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("ANALYZE fts_lexeme_df"))


def rebuild(client) -> int:
    """Replace `fts_lexeme_df` with exact `ts_stat` document counts over L2 chunks in one transaction."""
    with client.get_session() as session:
        session.execute(text("DELETE FROM fts_lexeme_df"))
        result = session.execute(text(
            "INSERT INTO fts_lexeme_df (word, ndoc) "
            "SELECT word, ndoc FROM ts_stat($$SELECT fts_vector FROM chunks WHERE chunk_level = 2$$)"
        ))
        count = int(result.rowcount or 0)
        session.commit()
    _analyze_table(client)
    logger.info("fts_lexeme_df: %d lexemes", count)
    return count


def run(client) -> int:
    """`rebuild` bracketed by its `crawl_log` row (task `fts_lexeme_df`); a failure is recorded and re-raised."""
    with client.get_session() as session:
        log_id = session.execute(
            text(
                "INSERT INTO crawl_log (website, task, status, started_at) "
                "VALUES ('ALL', :t, 'started', NOW()) RETURNING log_id"
            ),
            {"t": TASK},
        ).scalar()
        session.commit()
    try:
        count = rebuild(client)
    except Exception as e:
        _finish(client, log_id, "failed", None, f"{type(e).__name__}: {e}"[:500])
        raise
    _finish(client, log_id, "completed", count, f"{count} lexemes")
    return count


def _finish(client, log_id: int, status: str, count: Optional[int], error: Optional[str]) -> None:
    with client.get_session() as session:
        session.execute(
            text(
                "UPDATE crawl_log SET status = :s, article_count = :c, error_msg = :e, "
                "finished_at = NOW() WHERE log_id = :i"
            ),
            {"s": status, "c": count, "e": error, "i": log_id},
        )
        session.commit()
