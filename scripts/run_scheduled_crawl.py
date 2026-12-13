#!/usr/bin/env python3
r"""
OPS-19 (#132): the scheduled crawl entry point.

Until now only the health check was scheduled (OPS-01). The crawl itself was a set
of manual runs, which is why six HEALTHY sources had never produced a single
`sitemaps` row and nine had not been crawled since 2026-06-02 -- and why
`MAX_WORKER`, the 1,000-row queue, the cooldown, OPS-15/OPS-16's source-wide guard
and SYS-09's fetch-failure cap were all designed for a recurring run that never
started. SRC-34 (#124), SYS-39 (#125) and SYS-41 (#127) each say "measure after a
week of real volume"; there is no real volume without this.

What it does, in this order (OPS-19 proposal 2):

  Phase 1  task=sitemap for every scheduled source
  Phase 2  task=full_text for SCHEDULE_FULL_TEXT_WEBSITES

Listing first, for every source, so a slow source's fetch phase cannot delay
another source's listing -- the listing is cheap and is what keeps the queue fed.

One model load in the normal case. `init_crawler()` builds the sentence-transformers
models and both FAISS indexes (~2 min, ~4 GB RSS). It runs once, in a child
process (`newscrawler/tools/source_worker.py`), and the sources run one after
another inside it. This process only dispatches, counts and reports.

Per-source timeout (OPS-22, #161): a source that exceeds SCHEDULE_SOURCE_TIMEOUT
has its child process **killed**, and the kill finishes before the next source
starts. That source's `crawl_log` row is closed as `failed`, and the next source
gets a fresh child (one more model load). This used to be a worker thread, which
Python cannot kill. Its timeout never freed the caller (the executor's context
exit waited for it), and freeing it would have left the abandoned source writing
the same service state and FAISS stores as the next one. `check_crawlers.py` can
make the thread trade only because it writes nothing. Why a kill is safe for the
stores is in source_worker's docstring.

Run budget: no source is started once the elapsed time plus one per-source
timeout would pass SCHEDULE_RUN_BUDGET (default 3 h 30 min). The remaining
sources are reported as skipped, so the summary always goes out before Task
Scheduler's 4 h `ExecutionTimeLimit` kills the process. A killed process sends
nothing.

Windows Task Scheduler registration (see OPERATIONS.md; mirrors OPS-01's, and the
two battery settings matter for the same reason they do there -- this machine is a
laptop, and Task Scheduler's defaults silently skip a battery run without marking
it "missed", so -StartWhenAvailable never queues a catch-up):

    schtasks /Create /TN "NewsAggregator Scheduled Crawl (morning)" /SC DAILY /ST 07:00 ^
        /TR "<repo>\venv\Scripts\python.exe <repo>\scripts\run_scheduled_crawl.py" /RU "<user>"
    $s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
            -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 4)
    Set-ScheduledTask -TaskName "NewsAggregator Scheduled Crawl (morning)" -Settings $s

07:00 and 19:00 WIB, chosen to stay clear of the 05:30 health check.

Order (OPS-28, #179): the full_text phase starts with the source whose last
completed full_text is oldest (never-crawled first). The budget does not fit a
full fleet at 1,000 rows per source, and a fixed alphabetical order starved the
same tail source (WARTAEKONOMI) every run. A source the budget skips is now first
next time. The projected phase time, from each source's last completed run, is
logged before the phase and put in the summary when it does not fit.

Run lock (OPS-26, #175): held from before the worker starts until it is closed.
The worker keeps FAISS in memory for the whole run, so a FAISS-writing script
must not run in that window, including the model load and the gaps between
sources, when no crawl_log row is 'started'. Those scripts check the lock.

Log file (OPS-27, #176): logs/scheduled_crawl_<YYYY-MM-DD_HHMM>.log, written by
this process and the worker, which also sends a native crash's Python stack there
(faulthandler, SYS-52). Under Task Scheduler stderr is a console that closes with
the process. The newest LOG_KEEP files are kept.

Store check (OPS-29, #180): after the worker is closed, check_store_consistency
runs and writes crawler_health/store-consistency-<date>.json. The summary names
every source with chunk rows still waiting for vectors (a crashed or killed
source; they are re-embedded on its next full_text) and any check that grew for
another reason.

Alerts (OPS-79): after the summary, one more message names Qdrant down (the drain's "Qdrant
reconcile failed (<n> queued)") and disk full (the sources whose detail says so), when either is so.

Exit code: 0 when every scheduled source completed, 1 when any failed or timed
out -- so Task Scheduler's own "Last Run Result" reflects it independently of the
Telegram notification.

    python scripts/run_scheduled_crawl.py                 # both phases
    python scripts/run_scheduled_crawl.py --dry-run       # print the plan, crawl nothing
    python scripts/run_scheduled_crawl.py --phase sitemap
    python scripts/run_scheduled_crawl.py --website KOMPAS,CNBC
"""
import argparse
import glob
import logging
import math
import os
import re
import sys
import time
from datetime import datetime, timezone

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
from dotenv import load_dotenv

load_dotenv(os.path.join(REPO_ROOT, ".env"))

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"
logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
logger = logging.getLogger("run_scheduled_crawl")
# OPS-27: INFO regardless of how the root logger was configured -- the per-source
# lines and the SUMMARY are what the run log is for.
logger.setLevel(logging.INFO)

# The sources the schedule drives, and the ones it must not.
#
# A source goes here only against an open ticket, with the ticket in the reason,
# and comes out when that ticket lands. VIVA was here until SRC-33 (#119) landed
# on 2026-09-26 (URL-keyed branches fixed, soft leaves denied, backlog settled).
DEFAULT_EXCLUDED = {
    # Owner decision 2026-10-03: paused, not retired (a key politics source).
    # The 05:30 health check still samples TEMPO and reports RECOVERED if the
    # block lifts.
    "TEMPO": "SRC-56 (#205): Cloudflare blocks automated clients by fingerprint since 2026-09-30 "
             "(real browsers on this network get in); paused until Tempo grants access",
}

# OPS-28 (2026-09-28): the timeout catches a hung source; it must not trim a
# healthy one. The five sources that hit the 1,000-row cap every run
# (MEDIAINDONESIA, DETIK, JPNN, VIVA, WARTAEKONOMI) take 580-950 s, and one
# four-minute connection burst adds ~300 s of retries: DETIK ran 885 of 900 s on
# 2026-09-28 07:00 against 583-624 s before. 1,200 s covers a capped source plus
# one burst; the run's projected total (~6,200 s of 12,600) is not the limit.
SOURCE_TIMEOUT = int(os.getenv("SCHEDULE_SOURCE_TIMEOUT", "1200"))


def _parse_timeouts(raw):
    """'MEDIAINDONESIA=1200,JPNN=1000' -> {'MEDIAINDONESIA': 1200, 'JPNN': 1000}."""
    out = {}
    for part in (raw or "").split(","):
        if "=" in part:
            name, secs = part.split("=", 1)
            out[name.strip().upper()] = int(secs)
    return out


# OPS-28: per-source timeouts above SOURCE_TIMEOUT. MEDIAINDONESIA is crawled
# serially and takes 880-947 s on a normal run (queue 11,460), so it keeps the
# same burst allowance above that. A row cap instead would make its backlog
# permanent. The budget check uses the source's own timeout.
# SYS-70 (#218): KUMPARAN is paced at ~1 request/s (HOST_MIN_INTERVAL_S), so a
# full 1,000-row queue takes ~1,000-1,300 s of fetching where SRC-55's breaker
# used to stop it after ~120. 1,800 s keeps that plus a burst under the kill.
SOURCE_TIMEOUTS = _parse_timeouts(os.getenv("SCHEDULE_SOURCE_TIMEOUTS", "MEDIAINDONESIA=1500,KUMPARAN=1800"))
# OPS-19 proposal 5: a source that lists rows but saves nothing for this many
# consecutive full_text runs is the new "needs attention".
ZERO_SAVE_RUNS_BEFORE_ALERT = int(os.getenv("SCHEDULE_ZERO_SAVE_RUNS", "3"))
# ... and only counting runs from the last this-many days. Without the window the
# check fires on history: WARTAEKONOMI's last three full_text runs were 2026-06-01,
# all zero, while it actually holds 2,695 articles -- an alert that says "needs
# attention now" must not be answerable from four-month-old rows.
ZERO_SAVE_WITHIN_DAYS = int(os.getenv("SCHEDULE_ZERO_SAVE_WITHIN_DAYS", "7"))
# Hours since the last crawl before the run says so. OPS-01 was reopened twice
# because "a missed window produces no alert, no exit code, no crawl_log row --
# indistinguishable from a healthy run"; this is the crawl's version of its 36 h
# gap check. It only helps when a later run DOES fire, which is its limit.
GAP_ALERT_HOURS = int(os.getenv("SCHEDULE_GAP_ALERT_HOURS", "36"))
# OPS-22: seconds the whole run may take. It must stay below the Task Scheduler
# ExecutionTimeLimit (4 h) by at least one SOURCE_TIMEOUT plus the reporting time.
RUN_BUDGET = int(os.getenv("SCHEDULE_RUN_BUDGET", str(3 * 3600 + 1800)))
DEFAULT_INDEX_DRAIN_MAX_MINUTES = 15.0
INDEX_DRAIN_MAX_MINUTES = float(os.getenv("INDEX_DRAIN_MAX_MINUTES", str(DEFAULT_INDEX_DRAIN_MAX_MINUTES)))
# SYS-139 (ADR-011): a source's soft deadline falls this long before its kill. It covers the
# end of a full-text run after its last batch: SYS-09's failure records, SYS-54's discard and the
# one FAISS flush (VIVA 24 s on 2026-10-11), plus a batch slower than the slowest one so far.
SOFT_DEADLINE_MARGIN_S = int(os.getenv("SCHEDULE_SOFT_DEADLINE_MARGIN_S", "180"))
# How long the child may take to build the crawler before the start counts as failed.
INIT_TIMEOUT = int(os.getenv("SCHEDULE_INIT_TIMEOUT", "1200"))
# OPS-32 (#193): a crawler that cannot be built is not one source's problem. On
# 2026-09-27 every respawn after one timeout kill failed on the network, ~3.5 min
# each, and 27 sources failed one by one. After this many failed starts in a row
# the run stops and says why once.
FAILED_STARTS_BEFORE_STOP = int(os.getenv("SCHEDULE_FAILED_STARTS_BEFORE_STOP", "2"))
# OPS-27: where the run log goes, and how many run logs are kept (two runs a day).
LOG_DIR = os.getenv("SCHEDULE_LOG_DIR", os.path.join(REPO_ROOT, "logs"))
LOG_KEEP = int(os.getenv("SCHEDULE_LOG_KEEP", "28"))
# OPS-29: where the store check writes its dated report (the health check's folder).
STORE_REPORT_DIR = os.path.join(REPO_ROOT, "crawler_health")
# OPS-26: None = run_lock.LOCK_PATH; the tests point it elsewhere.
RUN_LOCK_PATH = None


def timeout_for(website, default):
    """The source's timeout: its SOURCE_TIMEOUTS entry, never below `default`."""
    return max(default, SOURCE_TIMEOUTS.get(website, 0))


def scheduled_sources(website_override=None, excluded=None):
    """(sources to crawl, {source: why it was skipped}) -- pure, for the tests."""
    from __main__ import HEALTHY  # noqa: F401  -- not importable under the scheduler
    return _scheduled_sources(HEALTHY, website_override, excluded)


def _scheduled_sources(healthy, website_override=None, excluded=None):
    excluded = DEFAULT_EXCLUDED if excluded is None else excluded
    if website_override:
        wanted = [w.strip().upper() for w in website_override.split(",") if w.strip()]
    else:
        wanted = list(healthy)
    skipped = {w: excluded[w] for w in wanted if w in excluded}
    return [w for w in wanted if w not in excluded], skipped


def validate_sources(sources):
    """OPS-24 (#167): every name must be a known source, checked before anything
    else runs -- the DB, the ~2 min crawler build, and even --dry-run's plan.

    DBT-12 put this check in `process_event`, and this wrapper calls
    `CrawlerAPI.crawl_website` below that boundary, so a typo in --website or
    in __main__.py's HEALTHY reached `crawl_sitemaps` and failed there as
    `'NoneType' object has no attribute 'get_news_in_bulk'`, after the model
    load and with a crawl_log row that read like a real source failure. A bad
    name is a config error: the whole run fails, by name, and main() sends the
    Telegram message."""
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_sitemap_data_source import (
        validate_website_name,
    )
    bad = []
    for name in sources:
        try:
            validate_website_name(name)
        except ValueError:
            bad.append(name)
    if bad:
        raise ValueError("unknown website name(s): %s -- fix --website or HEALTHY in __main__.py"
                         % ", ".join(bad))


def full_text_sources(sources):
    """OPS-19 proposal 3: `SCHEDULE_FULL_TEXT_WEBSITES` limits which sources get
    their articles fetched. It existed as the gate for "no full_text until SYS-37"
    -- SYS-37 landed 2026-09-22, so unset now means *all* scheduled sources, and
    the variable remains the way to stage a source in listing-only for a while."""
    override = os.getenv("SCHEDULE_FULL_TEXT_WEBSITES")
    if not override:
        return list(sources)
    wanted = {w.strip().upper() for w in override.split(",") if w.strip()}
    return [s for s in sources if s in wanted]


def _counts(session):
    from sqlalchemy import text
    rows = session.execute(text(
        "SELECT s.sources, COUNT(*) AS sitemaps, COUNT(a.sitemap_id) AS articles "
        "FROM sitemaps s LEFT JOIN articles a USING (sitemap_id) GROUP BY 1"
    )).fetchall()
    return {r.sources: {"sitemaps": r.sitemaps, "articles": r.articles} for r in rows}


def zero_save_sources(session, runs=ZERO_SAVE_RUNS_BEFORE_ALERT, within_days=ZERO_SAVE_WITHIN_DAYS):
    """Sources whose last `runs` full_text crawl_log rows *within `within_days`*
    all saved 0 articles.

    `crawl_log` is the only place this is answerable, which is why OPS-11 (#67)
    and OPS-16 (#87) had to make it truthful first: before them a source-wide
    fetch failure and "fetched everything, filtered it all out" were the same row.

    The time window is not decoration. Without it the first live run of this
    wrapper flagged EMITENNEWS and WARTAEKONOMI on `full_text` rows from
    2026-06-02 -- and WARTAEKONOMI holds 2,695 articles. A daily alert has to
    describe the last few days, not the last few rows.
    """
    from sqlalchemy import text
    rows = session.execute(text(
        """
        SELECT website, article_count FROM (
          SELECT website, article_count,
                 ROW_NUMBER() OVER (PARTITION BY website ORDER BY started_at DESC) AS rn,
                 COUNT(*) OVER (PARTITION BY website) AS total
          FROM crawl_log
          WHERE task = 'full_text' AND status = 'completed'
            AND started_at >= NOW() - make_interval(days => :within_days)
        ) t WHERE rn <= :runs AND total >= :runs
        """), {"runs": runs, "within_days": within_days}).fetchall()
    by_site = {}
    for r in rows:
        by_site.setdefault(r.website, []).append(r.article_count or 0)
    return sorted(w for w, counts in by_site.items() if len(counts) >= runs and not any(counts))


def hours_since_last_crawl(session):
    """Hours since the newest `sitemap`/`full_text` crawl_log row, or None when
    there has never been one. Pure enough to test with a stub session."""
    from sqlalchemy import text
    newest = session.execute(text(
        "SELECT MAX(started_at) FROM crawl_log WHERE task IN ('sitemap', 'full_text')"
    )).scalar()
    if newest is None:
        return None
    if newest.tzinfo is None:
        newest = newest.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - newest).total_seconds() / 3600.0


def run_one(worker, website, task, timeout=SOURCE_TIMEOUT):
    """(status, detail). Never raises -- one source must not end the run. On
    timeout the worker has already killed the source's process when this returns."""
    try:
        return worker.run(website, task, timeout)
    except Exception as e:  # noqa: BLE001 -- the next source must still run
        return "failed", "%s: %s" % (type(e).__name__, str(e)[:200])


# SYS-79 (#234): reasons that clear on their own. A source that failed with one of these is tried once more
# after the phase; a 403, a 404 or a parse error is not (it would fail the same way).
TRANSIENT_MARKERS = ("NameResolutionError", "ConnectionError", "ConnectionReset", "Connection aborted",
                     "RemoteDisconnected", "timed out", "Timeout", "HTTP 5", "HTTP 429")
RETRY_PAUSE_S = int(os.getenv("SCHEDULE_RETRY_PAUSE_S", "20"))


def is_transient_failure(status, detail) -> bool:
    """A source that FAILED (not timed out or killed: its process is gone) for a reason that clears on its own."""
    return status == "failed" and any(marker in (detail or "") for marker in TRANSIENT_MARKERS)


def retry_transient_failures(results, rerun, may_start):
    """SYS-79: retry, once each, the sources of one phase that failed transiently.

    `results`: {source: (status, detail)}, updated in place. `rerun(source)` -> (status, detail).
    `may_start(source)` -> False when the run budget no longer allows another source. A source that
    recovers counts as ok; one that fails again keeps the retry's reason. Returns {source: first reason}
    for the recovered ones, so the summary can tell a blip from a broken source."""
    recovered = {}
    for source in [s for s, (status, detail) in results.items() if is_transient_failure(status, detail)]:
        if not may_start(source):
            continue
        first_reason = results[source][1]
        status, detail = rerun(source)
        results[source] = (status, detail)
        if status == "ok":
            recovered[source] = first_reason
    return recovered


def db_now(session):
    """The database's clock. crawl_log.started_at is stamped by the DB's NOW(), so
    a window compared against it has to come from the same clock."""
    from sqlalchemy import text
    return session.execute(text("SELECT NOW()::timestamp")).scalar()


def _close_abandoned_log_rows(session, website, task, since, reason):
    """A killed or crashed source never writes its crawl_log completion, so its
    row would stay 'started' forever and read as "still running". Close every row
    the source opened (started at or after `since`) as failed, with `reason`
    verbatim (abandon_reason() words it). Returns how many were closed."""
    from sqlalchemy import text
    result = session.execute(text(
        "UPDATE crawl_log SET status = 'failed', finished_at = NOW(), error_msg = :msg "
        "WHERE website = :website AND task = :task AND status = 'started' AND started_at >= :since"
    ), {"msg": reason[:1000], "website": website, "task": task, "since": since})
    session.commit()
    return result.rowcount


def abandon_reason(status, detail, log_path=None):
    """SYS-52 (#178): the crawl_log text for a source whose process is gone.
    Only a timeout is a kill by this script. A worker that died on its own (the
    lxml access violation) used to read "killed by run_scheduled_crawl", which
    sent the reader after a timeout instead of the crash."""
    if status == "timeout":
        return "killed by run_scheduled_crawl: " + detail
    if log_path:
        return "%s; stack (faulthandler) in %s" % (detail, log_path)
    return detail


def last_full_text_runs(session):
    """OPS-28: {website: (started_at, seconds)} of each source's newest
    *completed* full_text run. A failed or killed run does not count as done."""
    from sqlalchemy import text
    rows = session.execute(text(
        "SELECT DISTINCT ON (website) website, started_at, "
        "       EXTRACT(EPOCH FROM (finished_at - started_at)) AS secs "
        "FROM crawl_log WHERE task = 'full_text' AND status = 'completed' "
        "ORDER BY website, started_at DESC")).fetchall()
    return {r.website: (r.started_at, float(r.secs) if r.secs is not None else None) for r in rows}


def starvation_order(sources, last_runs):
    """OPS-28: never-completed sources first, then the oldest last completion
    first; ties keep the given order. Pure."""
    position = {s: i for i, s in enumerate(sources)}

    def key(s):
        run = last_runs.get(s)
        if run is None or run[0] is None:
            return (0, datetime.min, position[s])
        return (1, run[0], position[s])
    return sorted(sources, key=key)


def projected_seconds(sources, last_runs, default_timeout):
    """OPS-28: the phase's expected length from each source's last completed
    run; a source with no measured run counts as its full timeout."""
    total = 0.0
    for s in sources:
        run = last_runs.get(s)
        secs = run[1] if run else None
        total += secs if secs is not None else timeout_for(s, default_timeout)
    return total


def null_embedding_by_source(session):
    """OPS-29: {source: (articles, chunk rows)} still waiting for vectors. DBT-10
    writes rows NULL until the source's flush, so after a run this is a source
    whose process died mid-run; its next full_text re-embeds them."""
    from sqlalchemy import text
    rows = session.execute(text(
        "SELECT s.sources, COUNT(DISTINCT c.sitemap_id) AS sitemaps, COUNT(*) AS n "
        "FROM chunks c JOIN sitemaps s USING (sitemap_id) WHERE c.embedding_id IS NULL "
        "GROUP BY 1 ORDER BY 1")).fetchall()
    return {r.sources: (r.sitemaps, r.n) for r in rows}


def _store_check():
    """OPS-29: run check_store_consistency (read-only, seconds). Returns
    (counts, growing keys, report path). Raises on failure; the caller reports it."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import check_store_consistency as csc
    counts = csc.gather_counts()
    path = csc.write_report(counts, STORE_REPORT_DIR)
    return counts, csc.growing_checks(counts), path


def store_note(counts, growing, pending_by_source):
    """OPS-29: the summary's store part, or "" when there is nothing to act on.

    Vectors a crashed source left pending heal on its next run; they are named
    with their counts. Any other growth is divergence (OPS-25's split), and so
    is chunks_not_in_faiss beyond the pending sitemaps: a chunk row whose vector
    is gone, not one whose vector is not written yet."""
    parts = []
    if pending_by_source:
        parts.append("vectors pending (re-embedded on the source's next full_text): " + ", ".join(
            "%s %d articles/%d chunk rows" % (src, a, n) for src, (a, n) in sorted(pending_by_source.items())))
    pending_sitemaps = sum(a for a, _ in pending_by_source.values())
    divergent = [k for k in growing if k != "chunks_pending_embedding"
                 and not (k == "chunks_not_in_faiss" and counts.get(k, 0) <= pending_sitemaps)]
    if divergent:
        parts.append("STORE DIVERGENT: " + ", ".join("%s %d" % (k, counts.get(k, 0)) for k in divergent))
    return " · ".join(parts)


def over_budget(elapsed, timeout, budget=None):
    """Whether starting one more source could run past the budget."""
    return elapsed + timeout > (RUN_BUDGET if budget is None else budget)


def drain_budget_minutes() -> float:
    """INDEX_DRAIN_MAX_MINUTES, or the default when it is not finite (nan/inf would unbound the drain)."""
    if math.isfinite(INDEX_DRAIN_MAX_MINUTES):
        return INDEX_DRAIN_MAX_MINUTES
    logger.warning("INDEX_DRAIN_MAX_MINUTES=%s is not finite; using %g", INDEX_DRAIN_MAX_MINUTES,
                   DEFAULT_INDEX_DRAIN_MAX_MINUTES)
    return DEFAULT_INDEX_DRAIN_MAX_MINUTES


def _drain_index_queue(client) -> str:
    """SYS-293 (ADR-040 P1-c): drain chunk_index_queue under the held RunLock; never fails the crawl.
    OPS-77: bounded by INDEX_DRAIN_MAX_MINUTES; what is left is named in the crawl line."""
    try:
        from sqlalchemy import text
        with client.get_session() as session:
            if not session.execute(text("SELECT to_regclass('chunk_index_queue') IS NOT NULL")).scalar():
                return ""
            queued = int(session.execute(text("SELECT COUNT(*) FROM chunk_index_queue")).scalar() or 0)
        if not queued:
            return ""
        from newscrawler.tools.index_consistency import age_hours
        from newscrawler.tools.index_reconciler import build_reconciler
        minutes = drain_budget_minutes()
        budget = minutes * 60.0 if minutes > 0 else None
        res = build_reconciler(client).reconcile(max_seconds=budget)
        logger.info(
            "reconcile_index: upserted=%d payload_updated=%d deleted=%d drained=%d batches=%d remaining=%d%s%s",
            res.upserted, res.payload_updated, res.deleted, res.drained, res.batches, res.remaining,
            " stopped=budget" if res.budget_exhausted else "", f" error={res.error}" if res.error else "",
        )
        if res.error:
            return f"Qdrant reconcile failed ({res.remaining} queued): {res.error[:120]}"
        if res.remaining:
            return (f"index queue: {res.remaining} remaining, oldest {age_hours(res.oldest_enqueued_at):.1f}h "
                    f"(budget {minutes:g}m)")
        return ""
    except Exception as exc:  # noqa: BLE001 -- Qdrant/queue issue must not fail the crawl
        logger.warning("index queue drain skipped/failed: %s: %s", type(exc).__name__, exc)
        return f"Qdrant reconcile failed: {type(exc).__name__}"


def summary_line(phase_results, deltas, zero_savers, skipped, extra=()):
    """OPS-19 proposal 5: the Telegram line. Numbers first, names only when there
    is something to act on. `extra`: further parts (budget, store, log path);
    empty ones are dropped."""
    sources = sorted({s for results in phase_results.values() for s in results})
    failed = sorted(s for results in phase_results.values() for s, (st, _) in results.items() if st != "ok")
    added_sitemaps = sum(d["sitemaps"] for d in deltas.values())
    added_articles = sum(d["articles"] for d in deltas.values())
    zero = sorted(s for s in sources if deltas.get(s, {}).get("articles", 0) == 0)
    parts = ["%d sources, +%d sitemaps, +%d articles, %d with 0 saved"
             % (len(sources), added_sitemaps, added_articles, len(zero))]
    if failed:
        parts.append("FAILED: " + ", ".join(failed))
    if zero_savers:
        parts.append("0 saved for %d runs: %s" % (ZERO_SAVE_RUNS_BEFORE_ALERT, ", ".join(zero_savers)))
    if skipped:
        parts.append("skipped: " + ", ".join("%s (%s)" % (k, v.split(" -- ")[0]) for k, v in skipped.items()))
    parts.extend(p for p in extra if p)
    return " · ".join(parts)


# OPS-79 (#642): the drain's count form only. The count-less "Qdrant reconcile failed: <ExcType>" is any
# failure of the drain, the database's included.
QDRANT_DOWN_RE = re.compile(r"^Qdrant reconcile failed \((\d+) queued\)")
# A source detail's words for a full disk; the last two are Windows' own.
DISK_FULL_MARKERS = ("Errno 28", "No space left on device", "WinError 112", "not enough space on the disk")


def alert_causes(phase_results, reconcile_note) -> list:
    """OPS-79: what must not stay a trailing clause of the summary, Qdrant first. Pure."""
    causes = []
    down = QDRANT_DOWN_RE.match(reconcile_note or "")
    if down:
        causes.append("Qdrant down: %s queued" % down.group(1))
    full = sorted({source for results in phase_results.values() for source, (_, detail) in results.items()
                   if any(marker in (detail or "") for marker in DISK_FULL_MARKERS)})
    if full:
        causes.append("disk full: " + ", ".join(full))
    return causes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--website", default=None, help="Comma-separated override of the scheduled list")
    ap.add_argument("--phase", choices=("sitemap", "full_text", "both"), default="both")
    ap.add_argument("--dry-run", action="store_true", help="Print the plan and exit; crawl nothing")
    ap.add_argument("--timeout", type=int, default=SOURCE_TIMEOUT, help="Per-source timeout in seconds")
    ap.add_argument("--log-dir", default=None, help="Where the run log goes (default: SCHEDULE_LOG_DIR or logs/)")
    args = ap.parse_args(argv)
    log_path, handler = (None, None) if args.dry_run else open_run_log(args.log_dir or LOG_DIR)
    try:
        return _run(args, log_path)
    except Exception as e:  # noqa: BLE001 -- see below
        # The most likely catastrophic failure is init_crawler(): a missing probe
        # artifact, a corrupt FAISS index, or OOM loading e5-large. That happens
        # BEFORE any source runs, so without this the operator gets no Telegram
        # message at all -- only a non-zero exit buried in Task Scheduler history,
        # which is the exact hole OPS-01 was reopened twice for. A crawl that
        # could not start has to say so.
        logger.exception("scheduled crawl failed before it could report")
        if not args.dry_run:
            _notify("FAILED to start or complete: %s: %s%s" % (type(e).__name__, str(e)[:300],
                                                                " · log %s" % log_path if log_path else ""))
        return 1
    finally:
        if handler is not None:
            logging.getLogger().removeHandler(handler)
            handler.close()


def open_run_log(log_dir, now=None, keep=None):
    """OPS-27: attach a file handler for this run and prune old run logs.
    Returns (path, handler). A log that cannot be opened must not stop the
    crawl: the run goes on with stderr only and says so."""
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H%M")
    path = os.path.join(log_dir, "scheduled_crawl_%s.log" % stamp)
    try:
        os.makedirs(log_dir, exist_ok=True)
        handler = logging.FileHandler(path, encoding="utf-8")
    except OSError as e:
        logger.warning("run log %s could not be opened (%s); logging to stderr only", path, e)
        return None, None
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logging.getLogger().addHandler(handler)
    keep = LOG_KEEP if keep is None else keep
    logs = sorted(glob.glob(os.path.join(log_dir, "scheduled_crawl_*.log")))
    for old in (logs[:-keep] if keep > 0 else []):
        if os.path.abspath(old) != os.path.abspath(path):
            try:
                os.remove(old)
            except OSError:
                pass
    logger.info("run log: %s", path)
    return path, handler


def _run(args, log_path=None) -> int:
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    healthy = _healthy_list()
    sources, skipped = _scheduled_sources(healthy, args.website)
    validate_sources(sources)
    ft_sources = full_text_sources(sources) if args.phase in ("full_text", "both") else []
    sm_sources = sources if args.phase in ("sitemap", "both") else []

    logger.info("scheduled crawl: %d source(s); sitemap=%d full_text=%d; per-source timeout %ds",
                len(sources), len(sm_sources), len(ft_sources), args.timeout)
    for name, why in skipped.items():
        logger.warning("SKIPPED %s: %s", name, why)
    if args.dry_run:
        logger.info("[dry-run] sitemap: %s", ", ".join(sm_sources) or "-")
        logger.info("[dry-run] full_text: %s", ", ".join(ft_sources) or "-")
        return 0
    if not sources:
        logger.error("no sources to crawl")
        return 1

    client = SQLAlchemyClient()
    with client.get_session() as session:
        before = _counts(session)
        gap_hours = hours_since_last_crawl(session)
        last_runs = last_full_text_runs(session)
    # OPS-28: the least recently completed source first, so a skip does not repeat.
    ft_sources = starvation_order(ft_sources, last_runs)
    if gap_hours is None:
        logger.warning("no previous sitemap/full_text crawl_log row -- this is the first recorded crawl")
    elif gap_hours > GAP_ALERT_HOURS:
        msg = ("last recorded crawl was %.1f h ago (expected ~every 12 h) -- the schedule may not be firing"
               % gap_hours)
        logger.warning(msg)
        _notify("Scheduled crawl gap: " + msg)

    budget_note = ""
    if ft_sources:
        projected = projected_seconds(ft_sources, last_runs, args.timeout)
        logger.info("full_text order (least recently completed first): %s", ", ".join(ft_sources))
        logger.info("full_text projected %.0fs from each source's last completed run; run budget %ds",
                    projected, RUN_BUDGET)
        if projected > RUN_BUDGET:
            budget_note = "full_text projected %.0fs > budget %ds" % (projected, RUN_BUDGET)
            logger.warning("%s: the sources at the end of the order will be skipped this run", budget_note)

    from newscrawler.tools.memory_monitor import (
        PeakMemorySampler,
        format_crawl_log_note,
        is_morning_crawl,
        record_crawl_memory,
    )
    from newscrawler.tools.run_lock import RunLock
    phase_results = {}
    stopped, not_run = "", []
    retry_note = ""
    mem_note = ""
    reconcile_note = ""
    run_started_local = datetime.now()
    run_started_utc = datetime.now(timezone.utc)
    sample_memory = is_morning_crawl(run_started_local) and not args.website
    mem_report = None
    # OPS-26: held until the worker, which keeps FAISS in memory, is closed.
    with RunLock(**({"path": RUN_LOCK_PATH} if RUN_LOCK_PATH else {})):
        logger.info("building the crawler in its worker process (models + FAISS; this is the slow part)...")
        worker = _make_worker(log_path)
        sampler = (
            PeakMemorySampler(crawl_pid_fn=lambda: getattr(worker, "current_pid", getattr(worker, "pid", None)))
            if sample_memory else None
        )
        try:
            if sampler is not None:
                sampler.start()
            worker.start()  # a crawler that cannot start at all is main()'s "FAILED to start"
            run_started = time.monotonic()
            failed_starts = 0
            for phase, phase_sources in (("sitemap", sm_sources), ("full_text", ft_sources)):
                if not phase_sources:
                    continue
                results = {}
                for i, website in enumerate(phase_sources, 1):
                    if stopped:
                        not_run.append("%s/%s" % (website, phase))
                        continue
                    timeout = timeout_for(website, args.timeout)
                    if over_budget(time.monotonic() - run_started, timeout):
                        skipped["%s/%s" % (website, phase)] = "run budget %ds reached -- not started" % RUN_BUDGET
                        continue
                    with client.get_session() as session:
                        since = db_now(session)
                    started = time.monotonic()
                    status, detail = run_one(worker, website, phase, timeout=timeout)
                    # A source that never started opened no crawl_log row to close.
                    if status not in ("ok", "init_failed") and not worker.alive:
                        # The source's process is gone (killed on timeout, or crashed),
                        # so its crawl_log row will never be completed by the pipeline.
                        with client.get_session() as session:
                            closed = _close_abandoned_log_rows(session, website, phase, since,
                                                               abandon_reason(status, detail, log_path))
                        logger.warning("%s/%s: closed %d abandoned crawl_log row(s)", website, phase, closed)
                    results[website] = (status, detail)
                    logger.info("[%s %d/%d] %s -> %s%s (%.0fs)", phase, i, len(phase_sources), website, status,
                                " (%s)" % detail if detail else "", time.monotonic() - started)
                    failed_starts = failed_starts + 1 if status == "init_failed" else 0
                    if failed_starts >= FAILED_STARTS_BEFORE_STOP:
                        stopped = ("STOPPED: the crawler could not start %d times in a row (%s)"
                                   % (failed_starts, detail[len("crawler could not start: "):][:200]))
                        logger.error("%s; the remaining sources are not run", stopped)
                if phase == "sitemap" and not stopped and any(is_transient_failure(*r) for r in results.values()):
                    time.sleep(RETRY_PAUSE_S)

                    def rerun(website):
                        logger.info("retrying %s/sitemap once (it failed: %s)", website, results[website][1])
                        with client.get_session() as session:
                            since = db_now(session)
                        status, detail = run_one(worker, website, "sitemap", timeout=timeout_for(website, args.timeout))
                        if status not in ("ok", "init_failed") and not worker.alive:
                            with client.get_session() as session:
                                _close_abandoned_log_rows(session, website, "sitemap", since,
                                                          abandon_reason(status, detail, log_path))
                        logger.info("[sitemap retry] %s -> %s%s", website, status, " (%s)" % detail if detail else "")
                        return status, detail
                    recovered = retry_transient_failures(
                        results, rerun,
                        lambda website: not over_budget(time.monotonic() - run_started, timeout_for(website, args.timeout)))
                    if recovered:
                        retry_note = "recovered on retry: " + ", ".join(sorted(recovered))
                        logger.warning("%s (first reasons: %s)", retry_note,
                                       "; ".join("%s: %s" % (k, v[:80]) for k, v in sorted(recovered.items())))
                phase_results[phase] = results
        finally:
            if sampler is not None:
                mem_report = sampler.stop()
            worker.close()
        reconcile_note = _drain_index_queue(client)
    if mem_report is not None:
        mem_note = format_crawl_log_note(mem_report)
        logger.info("07:00 peak memory: %s", mem_note)
        try:
            with client.get_session() as session:
                record_crawl_memory(session, mem_report, run_started_utc)
        except Exception:  # noqa: BLE001 -- memory logging must not fail the crawl
            logger.exception("crawl memory recording failed")
    if worker.spawned > 1:
        logger.warning("the crawler was rebuilt %d time(s) after a killed or dead source", worker.spawned - 1)
    if not_run:
        stopped += "; %d source run(s) not started" % len(not_run)
        logger.error("not started after the stop: %s", ", ".join(not_run))

    with client.get_session() as session:
        after = _counts(session)
        zero_savers = zero_save_sources(session)

    deltas = {
        s: {"sitemaps": after.get(s, {}).get("sitemaps", 0) - before.get(s, {}).get("sitemaps", 0),
            "articles": after.get(s, {}).get("articles", 0) - before.get(s, {}).get("articles", 0)}
        for s in sources
    }
    for s in sources:
        logger.info("  %-15s +%-6d sitemaps  +%-5d articles", s, deltas[s]["sitemaps"], deltas[s]["articles"])

    # OPS-29: the stores, read after the worker has flushed and exited.
    try:
        counts, growing, report = _store_check()
        with client.get_session() as session:
            pending = null_embedding_by_source(session)
        logger.info("store check: %s -> %s", "GROWING " + ", ".join(growing) if growing else "no growth", report)
        store = store_note(counts, growing, pending)
    except Exception as e:  # noqa: BLE001 -- the crawl's own result must still be reported
        logger.exception("store check failed")
        store = "store check FAILED: %s: %s" % (type(e).__name__, str(e)[:200])

    line = summary_line(phase_results, deltas, zero_savers, skipped,
                        extra=(stopped, budget_note, retry_note, store, reconcile_note, mem_note,
                               "log %s" % log_path if log_path else ""))
    logger.info("SUMMARY: %s", line)
    _notify(line)
    causes = alert_causes(phase_results, reconcile_note)
    if causes:
        _notify(" · ".join(causes))

    failed = [s for results in phase_results.values() for s, (st, _) in results.items() if st != "ok"]
    return 1 if failed or stopped else 0


def _make_worker(log_path=None):
    """Seam for the tests: the production worker builds the real crawler in its child."""
    from newscrawler.tools.source_worker import SourceWorker
    return SourceWorker(init_timeout=INIT_TIMEOUT, log_path=log_path, soft_margin_s=SOFT_DEADLINE_MARGIN_S)


def _healthy_list():
    """`HEALTHY` lives in __main__.py, which is not importable under its own name
    when the scheduler runs this file as __main__. Read it the same way either."""
    import importlib.util
    path = os.path.join(REPO_ROOT, "__main__.py")
    spec = importlib.util.spec_from_file_location("newsaggregator_main", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return list(mod.HEALTHY)


def _notify(message: str) -> None:
    """Telegram, via the OPS-01 notifier. A notification failure must not change
    the run's exit code -- the crawl either worked or it did not."""
    try:
        # Same import shape OPS-01's wrapper uses (scripts/ is on sys.path there).
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from notify_telegram import redact, send
    except Exception as e:  # noqa: BLE001
        logger.warning("Telegram notifier unavailable (%s); summary logged only", e)
        return
    try:
        send("Scheduled crawl %s: %s" % (datetime.now().strftime("%Y-%m-%d %H:%M"), message))
    except Exception as e:  # noqa: BLE001
        # OPS-33: an exception from the Bot API names the token in its URL.
        logger.warning("Telegram notification failed: %s: %s", type(e).__name__, redact(e))


if __name__ == "__main__":
    sys.exit(main())
