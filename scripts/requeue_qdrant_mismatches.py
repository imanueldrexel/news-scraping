#!/usr/bin/env python3
"""OPS-83 (#647, ADR-040): queue every mismatch `check_store_consistency.py --qdrant` reports.

The check lists only 20 sample ids per kind; this script takes all of them (missing, extra, payload
mismatch; a difference whose chunk is already queued is left alone) and, with --apply, inserts each
(chunk_id, chunk_level) into chunk_index_queue. It never writes to Qdrant: the operator then runs
`scripts/reconcile_index.py`, the only Qdrant writer, which repairs or removes each point.

    venv\\Scripts\\python.exe scripts\\requeue_qdrant_mismatches.py            # dry run: report only
    venv\\Scripts\\python.exe scripts\\requeue_qdrant_mismatches.py --apply    # queue them

Exit code: 0 on success (a dry run exits 0 whatever it finds), 1 when the check could not run.
"""
import argparse
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(REPO_ROOT, ".env"))
except Exception:
    pass

ENQUEUE_BATCH = 1000


def _sources():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    from newscrawler.tools.index_reconciler import build_qdrant_repository
    return SQLAlchemyClient(), build_qdrant_repository()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Queue every Postgres-against-Qdrant mismatch for the reconciler.")
    ap.add_argument("--apply", action="store_true", help="Insert the mismatches into chunk_index_queue (default: report only)")
    args = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

    from newscrawler.tools.index_consistency import collect_unqueued_mismatches
    try:
        sql_client, chunk_search = _sources()
        found = collect_unqueued_mismatches(sql_client, chunk_search)
    except Exception as e:
        print("ERROR: could not run the Qdrant consistency check: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 1

    pairs = []
    for level, kinds in found.items():
        ids = sorted({cid for v in kinds.values() for cid in v})
        print("L%d unqueued=%d missing=%d extra=%d payload_mismatch=%d"
              % (level, len(ids), len(kinds["missing"]), len(kinds["extra"]), len(kinds["payload_mismatch"])))
        for kind, v in kinds.items():
            if v:
                print("  %s: %s" % (kind, v))
        pairs.extend((cid, level) for cid in ids)

    if not args.apply:
        print("dry run: %d (chunk_id, chunk_level) pairs would be queued; pass --apply to queue them" % len(pairs))
        return 0

    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import enqueue_chunks
    queued = 0
    try:
        with sql_client.get_session() as session:
            for i in range(0, len(pairs), ENQUEUE_BATCH):
                queued += enqueue_chunks(session, pairs[i:i + ENQUEUE_BATCH])
            session.commit()
    except Exception as e:
        print("ERROR: could not queue the mismatches: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 1
    if queued != len(pairs):
        print("ERROR: queued %d of %d pairs (is chunk_index_queue migrated?)" % (queued, len(pairs)), file=sys.stderr)
        return 1
    print("queued %d pairs; now run scripts/reconcile_index.py" % queued)
    return 0


if __name__ == "__main__":
    sys.exit(main())
