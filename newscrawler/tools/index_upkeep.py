"""OPS-77 (ADR-040): the nightly index upkeep's crawl_log row, written by the job and read by the 05:30 health check.

The row's note (`error_msg`) is `key=value` pairs, so the writer and the reader share one format here.
"""
import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy import text

from newscrawler.domain.repositories.chunk_search_repository import HEALTH_OK
from newscrawler.tools.index_consistency import age_hours, queue_stats

UPKEEP_TASK = "index_upkeep"
DRIFT_KINDS = ("missing", "extra", "payload")
DRIFT_KEYS = tuple(f"l{level}_{kind}" for level in (1, 2) for kind in DRIFT_KINDS)
_PAIR_RE = re.compile(r"(\w+)=(\S+)")


def _stop_reason(sweep) -> str:
    if sweep.error is not None:
        return "error"
    return "budget" if sweep.budget_exhausted else "drained"


def format_note(sweep, diffs, backup_ok: bool) -> str:
    """`sweep` is a ReconcileResult and `diffs` the LevelDiffs, or None when that step raised."""
    parts = []
    if sweep is None:
        parts.append("sweep=failed")
    else:
        parts += [f"sweep={'ok' if sweep.error is None else 'error'}", f"swept={sweep.drained}",
                  f"batches={sweep.batches}", f"remaining={sweep.remaining}",
                  f"oldest_h={age_hours(sweep.oldest_enqueued_at):.1f}",
                  f"stopped={_stop_reason(sweep)}"]
    if diffs is None:
        parts.append("check=failed")
    else:
        parts.append("check=done")
        for d in diffs:
            p = f"l{d.level}_"
            parts += [f"{p}live={d.live_chunks}", f"{p}qdrant={d.qdrant_count}", f"{p}missing={d.missing}",
                      f"{p}extra={d.extra}", f"{p}payload={sum(d.payload_mismatch.values())}",
                      f"{p}queued={d.queued_diffs}"]
    parts.append(f"backup={'ok' if backup_ok else 'failed'}")
    return " ".join(parts)


def parse_note(note: Optional[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key, value in _PAIR_RE.findall(note or ""):
        try:
            out[key] = int(value)
        except ValueError:
            try:
                out[key] = float(value)
            except ValueError:
                out[key] = value
    return out


def start_row(sql_client) -> int:
    with sql_client.get_session() as session:
        log_id = session.execute(
            text("INSERT INTO crawl_log (website, task, status, started_at) "
                 "VALUES ('ALL', :task, 'started', NOW()) RETURNING log_id"),
            {"task": UPKEEP_TASK},
        ).scalar()
        session.commit()
    return log_id


def finish_row(sql_client, log_id: int, status: str, article_count: int, note: str) -> None:
    with sql_client.get_session() as session:
        session.execute(
            text("UPDATE crawl_log SET status = :status, article_count = :count, error_msg = :note, "
                 "finished_at = NOW() WHERE log_id = :log_id"),
            {"status": status, "count": article_count, "note": note, "log_id": log_id},
        )
        session.commit()


def latest_upkeep(session) -> Optional[Dict[str, Any]]:
    row = session.execute(
        text("SELECT log_id, status, article_count, error_msg, started_at, finished_at FROM crawl_log "
             "WHERE task = :task ORDER BY started_at DESC, log_id DESC LIMIT 1"),
        {"task": UPKEEP_TASK},
    ).fetchone()
    if row is None:
        return None
    return {"log_id": row.log_id, "status": row.status, "article_count": row.article_count,
            "note": row.error_msg, "started_at": row.started_at, "finished_at": row.finished_at}


def upkeep_causes(upkeep: Optional[Dict[str, Any]]) -> List[str]:
    if upkeep is None:
        return ["index_upkeep: no nightly row in crawl_log"]
    if upkeep["status"] != "completed":
        return [f"index_upkeep: last run (started {upkeep['started_at']}) is '{upkeep['status']}': {upkeep['note']}"]
    counts = parse_note(upkeep["note"])
    if not all(isinstance(counts.get(k), int) for k in DRIFT_KEYS):
        return [f"index_upkeep: last note cannot be parsed: {str(upkeep['note'])[:120]}"]
    drift = {k: counts[k] for k in DRIFT_KEYS if counts[k]}
    if drift:
        return ["index_upkeep: nightly consistency counts not 0: " + " ".join(f"{k}={v}" for k, v in drift.items())]
    return []


def dense_line(queue_size: int, oldest_enqueued_at, now: Optional[datetime] = None) -> str:
    oldest = age_hours(oldest_enqueued_at, now) if queue_size else 0.0
    return f"dense=ok queue={queue_size} oldest={oldest:.0f}h"


def dense_status(backup_check: Callable[[], int], max_queue_age_hours: float,
                 now: Optional[datetime] = None) -> Tuple[List[str], str]:
    """(causes, line): every alarm cause of the dense index, and the `dense=ok` line when there is none."""
    causes: List[str] = []
    queue_size, oldest = 0, None
    try:
        from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
        with SQLAlchemyClient().get_session() as session:
            queue_size, oldest = queue_stats(session)
            upkeep = latest_upkeep(session)
    except Exception as e:
        causes.append(f"could not read chunk_index_queue / crawl_log: {type(e).__name__}: {e}")
    else:
        age = age_hours(oldest, now) if queue_size else 0.0
        if age > max_queue_age_hours:
            causes.append(f"chunk_index_queue stuck: oldest enqueued_at is {age:.1f}h old "
                          f"(limit {max_queue_age_hours:g}h), {queue_size} queued")
        causes += upkeep_causes(upkeep)

    try:
        from newscrawler.tools.index_reconciler import build_qdrant_repository
        health = build_qdrant_repository().health()
    except Exception as e:
        health = f"{type(e).__name__}: {e}"
    if health != HEALTH_OK:
        causes.append(f"Qdrant health() is '{health}', not '{HEALTH_OK}'")

    try:
        backup_rc = backup_check()
    except Exception as e:
        backup_rc = f"{type(e).__name__}: {e}"
    if backup_rc != 0:
        causes.append(f"backup_qdrant.py --check failed ({backup_rc}): a newest snapshot is missing or too old")

    return causes, ("" if causes else dense_line(queue_size, oldest, now))
