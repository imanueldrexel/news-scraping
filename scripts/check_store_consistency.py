#!/usr/bin/env python3
"""
OPS-04: the stores that must agree per sitemap_id -- the `chunks` table and the `articles`
table -- have no invariant check. Every divergence below was silent before this script existed:
the newsletter silently drops chunks-less articles, and none of it showed in check_crawlers.py,
/api/health, or the runbook SQL.

SYS-304 (ADR-040 P2-c): the FAISS stores no longer exist, so this default mode reads Postgres
only (six cheap SQL queries, seconds). The vector index is checked against Postgres by `--qdrant`.

Status per check: OK (0), KNOWN (at or below its BASELINE), GROWING (above it).
Since the 2026-09-26 repairs (OPS-04, OPS-25, SRC-54) every baseline is 0: a
stale baseline hid growth up to its size.

l1_not_in_l2 counts sitemaps with chunk rows at level 1 and none at level 2 (the SYS-25 partial write
and the state `drop_oversized_queued_chunks.py` exists to leave nothing in); both levels come from the
same Postgres `chunks` table, so it needs no index.

l2_over_max_tokens (SYS-137) counts L2 chunk rows longer than CHUNK_MAX_TOKENS words:
a window MiniLM cannot see whole (ADR-008). The chunker never writes one; a row
the crawl adopted from an older chunker (VIVA's June backlog) or a lowered
CHUNK_MAX_TOKENS does. `rechunk_stale_chunks.py` repairs article rows.

chunks_pending_embedding counts rows left `pending_embedding` by an older writer; the crawl
saves its rows `embedded` (SYS-304) and the reconciler embeds them from `chunk_index_queue`.

--qdrant (OPS-77, ADR-040) runs only the Qdrant check instead: per level, live chunks in
Postgres against Qdrant's points (`count`, a streamed `scroll`, the payload fields
sitemap_id/posted_at/topic/source), plus chunk_index_queue's size and oldest age. A
difference whose chunk is still queued is reported as queued_diffs, not counted. Read-only.

Usage:
    python scripts/check_store_consistency.py
    python scripts/check_store_consistency.py --json
    python scripts/check_store_consistency.py --quiet
    python scripts/check_store_consistency.py --report-dir crawler_health
    python scripts/check_store_consistency.py --qdrant [--json]

Exit code: 0 = every check is zero, 1 = at least one is nonzero (or, with --qdrant,
the check could not run).

Daily/weekly cron: same slot as check_crawlers.py (OPS-01) -- see OPERATIONS.md.
"""
import argparse
import json
import logging
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
except Exception:
    pass

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("check_store_consistency")

from newscrawler.core.constants import CHUNK_MAX_TOKENS

# Known, ticketed debris a check may carry without being GROWING. Empty since
# 2026-09-26: every check measured 0 after the repairs (the transient
# PIKIRANRAKYAT crash rows aside, which heal on its next run), and a baseline
# above the real count hides exactly that much new damage. Add an entry only
# with the ticket that owns the debris.
BASELINE = {}


def compute_divergence(articles_ids, chunks_l1_ids, chunks_l2_ids,
                        pending_embedding_count, url_category_rows=0, oversized_l2_rows=0) -> dict:
    """Pure: every count from plain Python sets/ints, no I/O. Kept separate from
    gather_counts() so the arithmetic itself has a fast, DB-free unit test.
    `url_category_rows`: sitemaps rows whose category is a URL (SRC-53).
    `oversized_l2_rows`: L2 chunk rows longer than CHUNK_MAX_TOKENS words (SYS-137)."""
    chunks_any = set(chunks_l1_ids) | set(chunks_l2_ids)
    return {
        "articles_no_chunks":       len(articles_ids - chunks_any),
        "l1_not_in_l2":             len(set(chunks_l1_ids) - set(chunks_l2_ids)),
        "chunks_pending_embedding": pending_embedding_count,
        "sitemaps_url_category":    url_category_rows,
        "l2_over_max_tokens":       oversized_l2_rows,
    }


LABELS = {
    "articles_no_chunks":       "articles rows with no chunks row",
    "l1_not_in_l2":             "chunks sitemap_ids at L1 but not at L2",
    "chunks_pending_embedding": "chunks rows with status pending_embedding",
    # SRC-53 (#173): a URL where a section name belongs blinds the category
    # gate, SYS-34's first-save warning and every per-category count. The live
    # checks (probe_branch_scope.py --fail-on-url-keys, the offline fleet test)
    # see only what crawlers list today, never rows already stored.
    "sitemaps_url_category":    "sitemaps rows with a URL as category",
    # SYS-137 (#316): the crawl adopts a queued sitemap's stored chunks as they are.
    "l2_over_max_tokens":       "L2 chunk rows over CHUNK_MAX_TOKENS words",
}
# Order matters for display.
CHECK_KEYS = list(LABELS.keys())


def growing_checks(counts: dict) -> list:
    """The checks above their baseline, in display order."""
    return [k for k in CHECK_KEYS if counts[k] > BASELINE.get(k, 0)]


def gather_counts() -> dict:
    """The only I/O in this module: cheap SQL COUNTs.
    Raises on a real infrastructure failure (DB down) -- main() decides how to report that; this
    function does not swallow it, the same rule check_crawlers.py's own DB calls follow."""
    from sqlalchemy import text
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    client = SQLAlchemyClient()
    with client.get_session() as session:
        articles_ids = {r[0] for r in session.execute(text("SELECT DISTINCT sitemap_id FROM articles"))}
        chunks_l1_ids = {r[0] for r in session.execute(
            text("SELECT DISTINCT sitemap_id FROM chunks WHERE chunk_level = 1"))}
        chunks_l2_ids = {r[0] for r in session.execute(
            text("SELECT DISTINCT sitemap_id FROM chunks WHERE chunk_level = 2"))}
        pending = session.execute(
            text("SELECT COUNT(*) FROM chunks WHERE chunk_status = 'pending_embedding'")).scalar()
        url_categories = session.execute(
            text("SELECT COUNT(*) FROM sitemaps WHERE category LIKE 'http%'")).scalar()
        oversized = session.execute(
            text("SELECT COUNT(*) FROM chunks WHERE chunk_level = 2 AND token_count > :m"),
            {"m": CHUNK_MAX_TOKENS}).scalar()

    return compute_divergence(articles_ids, chunks_l1_ids, chunks_l2_ids, pending,
                              url_category_rows=url_categories, oversized_l2_rows=oversized)


def render_table(counts: dict) -> str:
    rows = ["%-46s %10s %10s %8s" % ("CHECK", "COUNT", "BASELINE", "STATUS"), "-" * 78]
    for key in CHECK_KEYS:
        count = counts[key]
        baseline = BASELINE.get(key, 0)
        status = "OK" if count == 0 else ("KNOWN" if count <= baseline else "GROWING")
        rows.append("%-46s %10d %10d %8s" % (LABELS[key], count, baseline, status))
    return "\n".join(rows)


def summary_line(counts: dict) -> str:
    nonzero = [k for k in CHECK_KEYS if counts[k] > 0]
    growing = growing_checks(counts)
    if not nonzero:
        return "Store consistency: OK -- all %d checks are zero" % len(CHECK_KEYS)
    line = "Store consistency: %d/%d checks nonzero" % (len(nonzero), len(CHECK_KEYS))
    if growing:
        line += " | GROWING (new, not just known debris): " + ", ".join(growing)
    return line


def write_report(counts: dict, report_dir: str) -> str:
    os.makedirs(report_dir, exist_ok=True)
    path = os.path.join(report_dir, "store-consistency-" + datetime.now().strftime("%Y-%m-%d") + ".json")
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "counts": counts,
        "baseline": BASELINE,
        "growing": growing_checks(counts),
        "summary": summary_line(counts),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return path


def _qdrant_sources():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    from newscrawler.tools.index_reconciler import build_qdrant_repository
    return SQLAlchemyClient(), build_qdrant_repository()


def render_qdrant(diffs, queued: int, oldest) -> str:
    from newscrawler.tools.index_consistency import PAYLOAD_FIELDS, age_hours
    lines = []
    for d in diffs:
        pm = d.payload_mismatch
        line = ("L%d live_chunks=%d qdrant_count=%d missing=%d extra=%d payload_mismatch=%d (%s)"
                % (d.level, d.live_chunks, d.qdrant_count, d.missing, d.extra, sum(pm.values()),
                   " ".join("%s=%d" % (f, pm[f]) for f in PAYLOAD_FIELDS)))
        if d.queued_diffs:
            line += " queued_diffs=%d (still queued, not counted)" % d.queued_diffs
        lines.append(line)
    lines.append("queue=%d oldest_age=%s" % (queued, "%.1fh" % age_hours(oldest) if oldest is not None else "none"))
    return "\n".join(lines)


def write_qdrant_report(diffs, queued: int, oldest, report_dir: str) -> str:
    from dataclasses import asdict
    os.makedirs(report_dir, exist_ok=True)
    path = os.path.join(report_dir, "qdrant-consistency-" + datetime.now().strftime("%Y-%m-%d") + ".json")
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "levels": [asdict(d) for d in diffs],
        "queue": queued,
        "oldest_enqueued_at": oldest.isoformat() if oldest is not None else None,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return path


def main_qdrant(args) -> int:
    from newscrawler.tools.index_consistency import gather_qdrant_counts
    try:
        diffs, queued, oldest = gather_qdrant_counts(*_qdrant_sources())
    except Exception as e:
        print("ERROR: could not run the Qdrant consistency check: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 1
    print(render_qdrant(diffs, queued, oldest))
    if args.json:
        print("Report written to %s" % write_qdrant_report(diffs, queued, oldest, args.report_dir))
    return 1 if any(d.drift for d in diffs) else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="chunks / articles consistency checker (and, with --qdrant, Postgres against Qdrant)")
    parser.add_argument("--json", action="store_true",
                        help="Print machine-readable JSON to stdout; with --qdrant, write its dated JSON report")
    parser.add_argument("--quiet", action="store_true", help="Print only the one-line summary")
    parser.add_argument("--report-dir", default="crawler_health", help="Where to write the dated JSON report")
    parser.add_argument("--qdrant", action="store_true",
                        help="Run only the Postgres-against-Qdrant check (OPS-77) instead of the Postgres checks")
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

    if args.qdrant:
        return main_qdrant(args)

    try:
        counts = gather_counts()
    except Exception as e:
        print("ERROR: could not gather store-consistency counts: %s" % e, file=sys.stderr)
        return 1

    report_path = write_report(counts, args.report_dir)

    if args.json:
        print(json.dumps({"counts": counts, "baseline": BASELINE,
                          "growing": growing_checks(counts),
                          "summary": summary_line(counts)}, ensure_ascii=False, indent=2))
    elif args.quiet:
        print(summary_line(counts))
    else:
        print(render_table(counts))
        print()
        print(summary_line(counts))
        print("Report written to %s" % report_path)

    return 1 if any(counts[k] > 0 for k in CHECK_KEYS) else 0


if __name__ == "__main__":
    sys.exit(main())
