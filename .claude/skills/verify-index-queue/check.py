#!/usr/bin/env python3
r"""OPS-69 (#615): model-check the chunk_index_queue outbox + Qdrant reconciler (ADR-040 P1-c).

    venv\Scripts\python.exe .claude\skills\verify-index-queue\check.py             # facts + HEAD + fixed
    venv\Scripts\python.exe .claude\skills\verify-index-queue\check.py --mutants   # ... + every mutant
    venv\Scripts\python.exe .claude\skills\verify-index-queue\check.py --facts     # only print the code facts

1. Reads the facts the model depends on from the code: the triggers the migrations leave in
   place, the enqueue SQL, the ack SQL, the order of the reconciler's reads, and which
   processes call reconcile() while holding .scheduled_crawl.lock.
2. HEAD: runs TLC once per invariant with those facts, and compares each result with
   expected.json (a failure there must name the ticket that tracks it).
3. Fixed: runs HEAD's facts plus expected.json's "fixed_overrides" (the fixes of those
   tickets); every invariant must pass.
4. Backfill (SYS-294): the fixed model with IndexReconciler.backfill taking part must pass (SYS-304 deleted its
   script, scripts/backfill_qdrant.py; the method stays as the full re-embed seam, and no caller is a fact).
5. --mutants: flips one guard the code has, on the fixed model (the backfill guards on the
   backfill model); each mutant must violate an invariant.

Exit 0 when all of that holds, 1 otherwise, 2 when a fact cannot be read (the code moved:
update the reader in this file and the coverage record). TLC output, the generated .cfg
and a plain-words trace of every counterexample are kept in .runs/<timestamp>/.
"""
import argparse
import ast
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

SKILL = Path(__file__).resolve().parent
REPO = SKILL.parents[2]
MODEL = SKILL / "model" / "IndexQueue.tla"
EXPECTED = SKILL / "expected.json"
RUNS = SKILL / ".runs"

TLC_VERSION = "1.7.4"
JAR = SKILL / ".tools" / f"tla2tools-{TLC_VERSION}.jar"
JAR_URL = f"https://github.com/tlaplus/tlaplus/releases/download/v{TLC_VERSION}/tla2tools.jar"
JAR_SHA256 = "936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88"

INVARIANTS = ("NoGhostPoints", "NoMissingPoints", "PayloadMatches")
SCOPE = {"Chunks": '{"c1", "c2"}', "Topics": '{"T1", "T2"}', "Dates": '{"D1", "D2"}', "MaxClock": "5"}
# The backfill's read-then-write races one chunk's own writers; with two chunks TLC ran past 11 minutes.
BACKFILL_SCOPE = dict(SCOPE, Chunks='{"c1"}')
BOOL_FACTS = ("ChunkInsertEnqueues", "ChunkDeleteEnqueues", "ArticleInsertEnqueues", "ArticleDeleteEnqueues",
              "TopicUpdateEnqueues",
              "PostedUpdateEnqueues", "TerminalChangeEnqueues", "ReenqueueAdvancesTs", "AckMatchesEnqueuedAt",
              "FetchBeforeLoad", "BackfillLocked", "BackfillLeavesQueue")
# Guards whose loss must be caught (flipped one at a time on the fixed model).
MUTANTS = ("AckMatchesEnqueuedAt", "FetchBeforeLoad", "ReenqueueAdvancesTs", "ChunkInsertEnqueues",
           "ChunkDeleteEnqueues", "ArticleInsertEnqueues", "TopicUpdateEnqueues", "PostedUpdateEnqueues", "SingleReconciler")
# The backfill's guards (SYS-294), flipped on the model with the backfill taking part.
BACKFILL_MUTANTS = ("BackfillLocked", "BackfillLeavesQueue")
QUEUE_CALLS = ("_fetch_queue_batch", "_delete_queue_rows", "get_session", "execute")

RECONCILER = "newscrawler/tools/index_reconciler.py"
CHUNK_DS = "newscrawler/infrastructure/datasource/dataflow/write/sqlalchemy/sql_alchemy_chunk_data_source.py"
ARTICLE_DS = "newscrawler/infrastructure/datasource/dataflow/write/sqlalchemy/sql_alchemy_articles_data_source.py"
# A library module that calls reconcile() runs in the process of whichever entry point reached it.
LIBRARY_CALLERS = {
    "newscrawler/infrastructure/repositories/dataflow/data_flow_repository_impl.py": (
        "scripts/run_scheduled_crawl.py",                                   # the scheduled crawl (worker = child)
        "newscrawler/application/api/lambda_function/lambda_handler.py",    # __main__.py, manual task=all/full_text
    ),
}
ENQUEUE_SQL = "INSERT INTO chunk_index_queue"
ADVANCES_RE = re.compile(r"GREATEST\(\s*clock_timestamp\(\)\s*,\s*chunk_index_queue\.enqueued_at\s*\+\s*interval",
                         re.I)


class FactError(Exception):
    pass


# ── code facts ───────────────────────────────────────────────────────────────

def _read(rel: str) -> str:
    path = REPO / rel
    if not path.is_file():
        raise FactError(f"{rel} is gone")
    return path.read_text(encoding="utf-8")


def _func(tree: ast.AST, name: str, cls: str = None) -> ast.FunctionDef:
    scope = tree
    if cls:
        scope = next((n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == cls), None)
        if scope is None:
            raise FactError(f"class {cls} not found")
    fn = next((n for n in ast.walk(scope) if isinstance(n, ast.FunctionDef) and n.name == name), None)
    if fn is None:
        raise FactError(f"function {cls + '.' if cls else ''}{name} not found")
    return fn


def _calls(node: ast.AST, name: str) -> list:
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            if (isinstance(f, ast.Name) and f.id == name) or (isinstance(f, ast.Attribute) and f.attr == name):
                out.append(n)
    return out


def _strings(node: ast.AST) -> str:
    """Every string constant under node, joined (implicit concatenation is already joined by ast)."""
    return "\n".join(n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str))


def _migrations() -> list:
    tree = ast.parse(_read("scripts/migrate.py"))
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "MIGRATIONS" for t in n.targets):
            return [ast.literal_eval(e) for e in n.value.elts]
    raise FactError("scripts/migrate.py has no MIGRATIONS list")


def _triggers():
    """The triggers and functions the migrations leave in place, applied in MIGRATIONS order."""
    funcs, trigs = {}, {}
    pat = re.compile(
        r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(?P<fn>\w+)\s*\(\s*\).*?AS\s+\$\$(?P<body>.*?)\$\$"
        r"|DROP\s+TRIGGER\s+(?:IF\s+EXISTS\s+)?(?P<drop>\w+)\s+ON\s+(?P<dtab>\w+)"
        r"|CREATE\s+(?:OR\s+REPLACE\s+)?TRIGGER\s+(?P<tg>\w+)\s+(?:AFTER|BEFORE)\s+(?P<ev>.+?)\s+ON\s+(?P<tab>\w+)"
        r".*?EXECUTE\s+(?:FUNCTION|PROCEDURE)\s+(?P<call>\w+)",
        re.I | re.S)
    for name in _migrations():
        sql = re.sub(r"--[^\n]*", "", _read(f"scripts/{name}"))
        for m in pat.finditer(sql):
            if m.group("fn"):
                funcs[m.group("fn").lower()] = m.group("body")
            elif m.group("drop"):
                trigs.pop((m.group("drop").lower(), m.group("dtab").lower()), None)
            else:
                events = []
                for ev in re.split(r"\s+OR\s+", m.group("ev").strip(), flags=re.I):
                    parts = ev.split(None, 2)
                    cols = None
                    if parts[0].upper() == "UPDATE" and len(parts) == 3 and parts[1].upper() == "OF":
                        cols = {c.strip().lower() for c in parts[2].split(",")}
                    events.append((parts[0].upper(), cols))
                trigs[(m.group("tg").lower(), m.group("tab").lower())] = (events, m.group("call").lower())
    return funcs, trigs


def _trigger_enqueues(funcs, trigs, table: str, op: str, col: str = None) -> list:
    hits = []
    for (tg, tab), (events, fn) in trigs.items():
        if tab != table or ENQUEUE_SQL.lower() not in funcs.get(fn, "").lower():
            continue
        for ev, cols in events:
            if ev == op and (col is None or cols is None or col in cols):
                hits.append(f"trigger {tg} ON {tab} ({op}{' OF ' + col if col else ''}) -> {fn}()")
    return hits


LOCK_CONTEXTS = ("RunLock", "reconcile_lock")  # reconcile_lock: the holder's own process/child, else RunLock


def _lock_withs(tree: ast.AST) -> list:
    return [n for n in ast.walk(tree) if isinstance(n, ast.With)
            and any(isinstance(i.context_expr, ast.Call)
                    and getattr(i.context_expr.func, "id", getattr(i.context_expr.func, "attr", None)) in LOCK_CONTEXTS
                    for i in n.items)]


def _holds_run_lock(rel: str) -> bool:
    return bool(_lock_withs(ast.parse(_read(rel))))


def _reconciles_under_lock(tree: ast.AST) -> bool:
    """Every .reconcile( call in the module runs inside a `with RunLock(..)` / `with reconcile_lock(..)`."""
    calls = {id(c) for c in _calls(tree, "reconcile") if isinstance(c.func, ast.Attribute)}
    locked = {id(c) for w in _lock_withs(tree) for c in _calls(w, "reconcile")}
    return bool(calls) and calls <= locked


def code_facts() -> dict:
    """{fact: (value, evidence)}"""
    facts = {}
    funcs, trigs = _triggers()

    chunk_tree = ast.parse(_read(CHUNK_DS))
    py_chunk_insert = bool(_calls(_func(chunk_tree, "save_chunks", "SQLAlchemyChunkDataSource"), "enqueue_chunks"))
    t = _trigger_enqueues(funcs, trigs, "chunks", "INSERT")
    facts["ChunkInsertEnqueues"] = (bool(t) or py_chunk_insert,
                                    "; ".join(t + (["save_chunks() calls enqueue_chunks()"] if py_chunk_insert else []))
                                    or "no trigger on INSERT INTO chunks and no enqueue in save_chunks()")
    t = _trigger_enqueues(funcs, trigs, "chunks", "DELETE")
    facts["ChunkDeleteEnqueues"] = (bool(t), "; ".join(t) or "no trigger on DELETE FROM chunks")

    art_fn = _func(ast.parse(_read(ARTICLE_DS)), "save_newsdetails", "SQLAlchemyArticleDataSource")
    py_art = bool(_calls(art_fn, "enqueue_chunks")) or "chunk_index_queue" in _strings(art_fn)
    t = _trigger_enqueues(funcs, trigs, "articles", "INSERT")
    facts["ArticleInsertEnqueues"] = (bool(t) or py_art,
                                      "; ".join(t + (["save_newsdetails() enqueues"] if py_art else []))
                                      or "no trigger on INSERT INTO articles and no enqueue in save_newsdetails()")
    t = _trigger_enqueues(funcs, trigs, "articles", "DELETE")
    facts["ArticleDeleteEnqueues"] = (bool(t), "; ".join(t) or "no trigger on DELETE FROM articles")
    t = _trigger_enqueues(funcs, trigs, "articles", "UPDATE", "topic")
    facts["TopicUpdateEnqueues"] = (bool(t), "; ".join(t) or "no trigger on UPDATE OF articles.topic")
    t = _trigger_enqueues(funcs, trigs, "sitemaps", "UPDATE", "posted_at")
    facts["PostedUpdateEnqueues"] = (bool(t), "; ".join(t) or "no trigger on UPDATE OF sitemaps.posted_at")
    t1 = _trigger_enqueues(funcs, trigs, "sitemaps", "UPDATE", "crawl_status")
    t2 = _trigger_enqueues(funcs, trigs, "sitemaps", "UPDATE", "fetch_failures")
    facts["TerminalChangeEnqueues"] = (bool(t1) and bool(t2), "; ".join(t1 + t2)
                                       or "no trigger on UPDATE OF sitemaps.crawl_status / fetch_failures")

    sites = {f"{fn}()": body for fn, body in funcs.items() if ENQUEUE_SQL.lower() in body.lower()
             and any(f == fn for _, f in trigs.values())}
    enq_fn = _func(chunk_tree, "enqueue_chunks")
    sites["enqueue_chunks()"] = _strings(enq_fn)
    slow = [name for name, body in sites.items() if not ADVANCES_RE.search(body)]
    facts["ReenqueueAdvancesTs"] = (not slow, "every enqueue site uses GREATEST(clock_timestamp(), enqueued_at + "
                                    f"interval): {sorted(sites)}" if not slow else f"no GREATEST(..) guard in {slow}")

    rec_tree = ast.parse(_read(RECONCILER))
    ack_sql = _strings(_func(rec_tree, "_delete_queue_rows", "IndexReconciler"))
    m = re.search(r"DELETE\s+FROM\s+chunk_index_queue\s+WHERE\s+(.*)", ack_sql, re.I | re.S)
    if not m:
        raise FactError("IndexReconciler._delete_queue_rows has no DELETE FROM chunk_index_queue")
    facts["AckMatchesEnqueuedAt"] = (bool(re.search(r"enqueued_at\s*=", m.group(1))), f"ack: WHERE {m.group(1).strip()}")

    rfn = _func(rec_tree, "reconcile", "IndexReconciler")
    fetch = [c.lineno for c in _calls(rfn, "_fetch_queue_batch")]
    load = [c.lineno for c in _calls(rfn, "_load_chunk_state")]
    if not fetch or not load:
        raise FactError("IndexReconciler.reconcile no longer calls _fetch_queue_batch and _load_chunk_state")
    facts["FetchBeforeLoad"] = (min(fetch) < min(load),
                                f"reconcile(): _fetch_queue_batch line {min(fetch)}, _load_chunk_state line {min(load)}")

    bfn = _func(rec_tree, "backfill", "IndexReconciler")
    touches = [n for n in QUEUE_CALLS if _calls(bfn, n)] + (["chunk_index_queue SQL"]
                                                             if "chunk_index_queue" in _strings(bfn) else [])
    facts["BackfillLeavesQueue"] = (not touches, "IndexReconciler.backfill() reads and deletes no queue rows"
                                    if not touches else f"IndexReconciler.backfill() touches the queue: {touches}")

    unlocked, seen = [], []
    bf_unlocked, bf_seen = [], []
    for path in sorted((REPO / "newscrawler").rglob("*.py")) + sorted((REPO / "scripts").glob("*.py")):
        rel = path.relative_to(REPO).as_posix()
        if rel == RECONCILER:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        if [c for c in _calls(tree, "backfill") if isinstance(c.func, ast.Attribute)]:
            bf_seen.append(rel)
            bf_unlocked += [entry for entry in LIBRARY_CALLERS.get(rel, (rel,)) if not _holds_run_lock(entry)]
        if not [c for c in _calls(tree, "reconcile") if isinstance(c.func, ast.Attribute)]:
            continue
        seen.append(rel)
        if _reconciles_under_lock(tree):
            continue
        entries = LIBRARY_CALLERS.get(rel, (rel,))
        for entry in entries:
            if not _holds_run_lock(entry):
                unlocked.append(f"{rel} via {entry}" if entry != rel else rel)
    facts["SingleReconciler"] = (not unlocked,
                                 f"reconcile() callers {seen}; all run holding .scheduled_crawl.lock" if not unlocked
                                 else f"reconcile() runs without holding .scheduled_crawl.lock in: {unlocked}")
    facts["BackfillLocked"] = (not bf_unlocked,
                               f"backfill() callers {bf_seen}; all run holding .scheduled_crawl.lock" if not bf_unlocked
                               else f"backfill() runs without holding .scheduled_crawl.lock in: {bf_unlocked}")
    return facts


# ── TLC ──────────────────────────────────────────────────────────────────────

def ensure_jar() -> None:
    if not JAR.exists():
        JAR.parent.mkdir(parents=True, exist_ok=True)
        print(f"downloading TLC {TLC_VERSION} -> {JAR.relative_to(REPO)}")
        with urllib.request.urlopen(JAR_URL, timeout=120) as r, open(JAR, "wb") as f:
            shutil.copyfileobj(r, f)
    digest = hashlib.sha256(JAR.read_bytes()).hexdigest()
    if digest != JAR_SHA256:
        JAR.unlink()
        sys.exit(f"tla2tools.jar sha256 {digest} != pinned {JAR_SHA256}; deleted it, re-run to download again")


def run_tlc(run_dir: Path, label: str, facts: dict, invariants, backfill: bool = False) -> tuple:
    d = run_dir / label
    d.mkdir(parents=True)
    shutil.copy(MODEL, d / MODEL.name)
    consts = dict(BACKFILL_SCOPE if backfill else SCOPE)
    consts["Reconcilers"] = '{"r1"}' if facts["SingleReconciler"] else '{"locked", "unlocked"}'
    consts.update({k: "TRUE" if facts[k] else "FALSE" for k in BOOL_FACTS})
    consts["BackfillRuns"] = "TRUE" if backfill else "FALSE"
    cfg = ["SPECIFICATION Spec", "CONSTANTS"] + [f"  {k} = {v}" for k, v in consts.items()]
    cfg += ["CONSTRAINT ClockBound"] + [f"INVARIANT {i}" for i in invariants]
    (d / "IndexQueue.cfg").write_text("\n".join(cfg) + "\n", encoding="ascii")
    proc = subprocess.run(["java", "-XX:+UseParallelGC", "-cp", str(JAR), "tlc2.TLC", "-deadlock", "-workers", "auto",
                           "-metadir", str(d / "states"), "IndexQueue"],
                          cwd=d, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = proc.stdout + proc.stderr
    (d / "tlc.out").write_text(out, encoding="utf-8")
    shutil.rmtree(d / "states", ignore_errors=True)
    # The last count is the final one; progress lines print it with thousands separators.
    counts = re.findall(r"([\d,]+) distinct states found", out)
    n = f"{int(counts[-1].replace(',', '')):,}" if counts else "?"
    if "Model checking completed. No error has been found." in out:
        return "pass", None, n
    m = re.search(r"Error: Invariant (\w+) is violated", out)
    if m:
        (d / "trace.txt").write_text(plain_trace(out), encoding="utf-8")
        return "fail", m.group(1), n
    return "error", "\n".join(out.strip().splitlines()[-15:]), n


def plain_trace(out: str) -> str:
    """The counterexample as one line per step: the action, then what it changed."""
    trace = out.split("Error: The behavior up to this point is:", 1)[-1]
    trace = re.split(r"\n\d+ states generated", trace)[0]
    states = re.split(r"\nState \d+: ", "\n" + trace)
    lines, prev = [], {}
    for i, block in enumerate(states[1:], 1):
        head, _, body = block.partition("\n")
        action = re.match(r"<?(\w+)", head).group(1)
        # A value can span lines; an assignment runs to the next line that starts with "/\ ".
        cur = {m.group(1): " ".join(m.group(2).split())
               for m in re.finditer(r"^/\\ (\w+) = (.*?)(?=^/\\ |\Z)", body, re.M | re.S)}
        changed = [f"{k} = {v}" for k, v in cur.items()
                   if prev.get(k) != v and k not in ("clock", "snap", "batch", "todo")]
        lines.append(f"{i:2d}. {action}: " + ("; ".join(changed) if prev else "start"))
        prev = cur
    if prev:
        lines.append("    final state: " + "; ".join(f"{k} = {prev[k]}" for k in ("alive", "article", "terminal",
                                                                                "posted", "queue", "point")
                                                 if k in prev))
    return "\n".join(lines) + "\n"


# ── main ─────────────────────────────────────────────────────────────────────

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mutants", action="store_true", help="also check that every mutant is caught")
    ap.add_argument("--facts", action="store_true", help="only print the facts read from the code")
    args = ap.parse_args(argv)

    try:
        facts = code_facts()
    except FactError as e:
        print(f"FACT UNREADABLE: {e}. The covered code moved: update code_facts() in check.py and coverage.json.")
        return 2
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    print("Code facts (HEAD):")
    for k, (v, why) in facts.items():
        drift = "" if expected["facts_at_sync"].get(k) == v else "   <-- differs from facts_at_sync"
        print(f"  {k:24s} {str(v):5s}  {why}{drift}")
    if args.facts:
        return 0

    ensure_jar()
    run_dir = RUNS / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    head = {k: v for k, (v, _) in facts.items()}
    ok = True

    print(f"\nHEAD model (scope: {SCOPE}):")
    for inv in INVARIANTS:
        res, detail, n = run_tlc(run_dir, f"head-{inv}", head, [inv])
        exp = expected["head"][inv]
        match = res == exp["result"]
        ok &= match
        note = f"tracked by {exp['ticket']}" if res == "fail" and match else ""
        if not match:
            note = (f"EXPECTED {exp['result']}" + (f" ({exp.get('ticket')})" if exp.get("ticket") else "")
                    + (". A tracked finding no longer reproduces: if its fix landed, set this invariant to pass "
                       "in expected.json, move sync_commit, and tell QA." if exp["result"] == "fail" else
                       ". NEW VIOLATION: read the trace, decide bug vs. modelling error (SKILL.md), file a ticket."))
        print(f"  {inv:16s} {res:5s} {n:>8s} states  {note}")
        if res == "fail":
            print("    " + (run_dir / f"head-{inv}" / "trace.txt").read_text(encoding="utf-8").replace("\n", "\n    "))
        if res == "error":
            print("    TLC error:\n    " + detail.replace("\n", "\n    "))

    fixed = dict(head, **expected["fixed_overrides"])
    res, detail, n = run_tlc(run_dir, "fixed", fixed, INVARIANTS)
    print(f"\nFixed model (HEAD + {expected['fixed_overrides']}): {res} ({n} states)")
    if res != "pass":
        ok = False
        drifted = [k for k, v in head.items() if expected["facts_at_sync"].get(k) != v]
        print(f"  {detail} is violated with the tracked fixes applied.")
        if drifted:
            print(f"  Facts that changed since sync: {drifted}. A guard the code had is gone (a bug: see the trace "
                  f"in {(run_dir / 'fixed').relative_to(REPO)}), or the code changed on purpose (re-read the model).")
        else:
            print("  No fact changed since sync: the model or expected.json was edited; re-check them.")
        print("    " + (run_dir / "fixed" / "trace.txt").read_text(encoding="utf-8").replace("\n", "\n    ")
              if res == "fail" else f"    TLC error:\n    {detail}")

    res, detail, n = run_tlc(run_dir, "fixed-backfill", fixed, INVARIANTS, backfill=True)
    print(f"Fixed model + IndexReconciler.backfill (SYS-294, scope {BACKFILL_SCOPE}): {res} ({n} states)")
    if res != "pass":
        ok = False
        print("    " + (run_dir / "fixed-backfill" / "trace.txt").read_text(encoding="utf-8").replace("\n", "\n    ")
              if res == "fail" else f"    TLC error:\n    {detail}")

    if args.mutants:
        print("\nMutants (one guard removed from the fixed model; each must be caught):")
        for m in MUTANTS + BACKFILL_MUTANTS:
            if not fixed[m]:
                print(f"  {m:24s} skip  (the fixed model lacks this guard)")
                continue
            backfill = m in BACKFILL_MUTANTS
            res, detail, n = run_tlc(run_dir, f"mutant-{m}", dict(fixed, **{m: False}), INVARIANTS, backfill)
            caught = res == "fail"
            ok &= caught
            print(f"  {m:24s} {'caught' if caught else 'MISSED'}  {detail if caught else res} ({n} states"
                  f"{', with the backfill' if backfill else ''})")

    print(f"\nTLC output and traces: {run_dir.relative_to(REPO)}")
    print("RESULT:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
