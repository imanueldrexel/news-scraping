"""QA 2026-11-20: one mutant per fixed behaviour, applied in a scratch copy of HEAD (never the live tree).

    venv\\Scripts\\python.exe scripts/experiments/qa_20261120/qa_mutants.py <scratch tree> [ticket ...]

Each mutant replaces one exact string in one file of the copy (or the whole file with its pre-fix version),
runs the named acceptance tests there with the main venv, records red/green and restores the file. A mutant
whose old string is not found is reported STALE, never as killed."""
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
PY = os.path.join(REPO, "venv", "Scripts", "python.exe")

I118 = "tests/integration/test_sys118_acceptance.py"
I215 = "tests/integration/test_sys215_acceptance.py"
U121 = "tests/unit/test_sys121_acceptance.py"
I121 = "tests/integration/test_sys121_acceptance.py"
U212 = "tests/unit/test_sys212_acceptance.py"
U213 = "tests/unit/test_sys213_acceptance.py"


def _prefix(rev, path):
    return subprocess.run(["git", "show", f"{rev}:{path}"], cwd=REPO, capture_output=True, text=True,
                          check=True, encoding="utf-8").stdout


MUTANTS = {
    "SYS-118": [
        ("non-unique index", "scripts/migrate_entities_ticker_uq.sql",
         "CREATE UNIQUE INDEX IF NOT EXISTS", "CREATE INDEX IF NOT EXISTS", [I118]),
        ("migration not registered", "scripts/migrate.py",
         '    "migrate_entities_ticker_uq.sql",\n', "", [I118]),
    ],
    "SYS-215": [
        ("pre-fix build_plan (listed tickers only)", "scripts/merge_entities.py", None,
         ("66811b6^", "scripts/merge_entities.py"), [I215]),
        ("undo skips ticker removals", "scripts/merge_entities.py",
         "        session.execute(text(\"UPDATE entities SET ticker = NULLIF(:t, '') WHERE entity_id = :e\"),\n"
         "                        {\"t\": r.old_ticker, \"e\": r.entity_id})",
         "        pass", [I215]),
        ("anchored rows stripped too", "scripts/merge_entities.py",
         "        elif r.ticker:      # a listed", "        if r.ticker:      # a listed", [I215]),
    ],
    "SYS-121": [
        ("no column check", "newscrawler/core/ksei_ownership.py",
         "    if missing:\n        raise KseiLayoutError", "    if False:\n        raise KseiLayoutError", [U121]),
        ("connect before the layout check", "scripts/ingest_ksei_ownership.py",
         "    holdings = read_holdings(args.file)       # the layout check, before any connection\n",
         "    SQLAlchemyClient()\n    holdings = read_holdings(args.file)\n", [U121]),
        ("MASYARAKAT not a custodian", "newscrawler/core/ksei_ownership.py",
         r'r"\bMASYARAKAT\b", ', "", [U121]),
        ("flag wins over custodian", "newscrawler/core/ksei_ownership.py",
         "    upper = name.upper()\n",
         "    upper = name.upper()\n    if flag in FLAGS:\n        return FLAGS[flag]\n", [U121]),
        ("flag ignored", "newscrawler/core/ksei_ownership.py",
         "    return FLAGS[flag]\n", '    return "holder"\n', [U121]),
        ("plain insert, no upsert", "scripts/ingest_ksei_ownership.py",
         '    "ON CONFLICT (subject_id, object_id, as_of) WHERE source = \'ksei\' "\n'
         '    "DO UPDATE SET stake_pct = EXCLUDED.stake_pct, holder_kind = EXCLUDED.holder_kind")',
         '    "")', [I121]),
        ("as_of ignored (first month only)", "scripts/ingest_ksei_ownership.py",
         "    as_of = args.as_of or dates.pop()", "    as_of = args.as_of or date(2026, 10, 30); dates.pop()", [I121]),
    ],
    "SYS-212": [
        ("custodian is an edge", "newscrawler/core/link_graph.py",
         'edge.holder_kind != "custodian" and ', "", [U212]),
        ("stake edge from above 20", "newscrawler/core/link_graph.py",
         "edge.stake_pct >= GROUP_STAKE_PCT", "edge.stake_pct > GROUP_STAKE_PCT", [U212]),
        ("no split", "newscrawler/core/link_graph.py", "MAX_LISTED = 60 ", "MAX_LISTED = 10 ** 6 ", [U212]),
        ("split cuts the highest stake", "newscrawler/core/link_graph.py",
         "lowest = min(part,", "lowest = max(part,", [U212]),
        ("flag is not an edge", "newscrawler/core/link_graph.py",
         " or edge.holder_kind in FLAGGED)", ")", [U212]),
    ],
    "SYS-213": [
        ("gate ignores ratio and p", "newscrawler/core/signal_gate.py",
         "statistic >= MIN_RATIO and n >= MIN_EVENTS and p < MAX_P", "n >= MIN_EVENTS", [U213]),
        ("every candidate is an event", "newscrawler/core/signal_gate.py",
         "        grouped.setdefault(o.event, []).append(o)", "        grouped.setdefault(id(o), []).append(o)",
         [U213]),
        ("baseline pool includes the group", "scripts/experiments/backtest_group_divergence.py",
         " for b in calm[sectors[c]] if b not in group)", " for b in calm[sectors[c]])", [U213]),
        ("candidates include reacted members", "scripts/experiments/backtest_group_divergence.py",
         "if c == mover or d not in state[c] or not not_reacted(*state[c][d]):",
         "if c == mover or d not in state[c]:", [U213]),
        ("outcome window not forward (same day)", "scripts/experiments/backtest_group_divergence.py",
         "                    ret = fwd(c, i)\n", "                    ret = fwd(c, max(i - 3, 0))\n", [U213]),
        ("outcome window after the follow", "scripts/experiments/backtest_group_divergence.py",
         "                    ret = fwd(c, i)\n", "                    ret = fwd(c, i + 3)\n", [U213]),
    ],
}


def run(tree, tickets):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    results = []
    for ticket in tickets:
        for name, rel, old, new, tests in MUTANTS[ticket]:
            path = os.path.join(tree, rel)
            with open(path, encoding="utf-8", newline="") as f:
                original = f.read()
            if old is not None and "\r\n" in original:     # git archive on Windows writes CRLF
                old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
            if old is None:
                mutated = _prefix(*new)
            elif old not in original:
                results.append((ticket, name, "STALE", ""))
                print("%-8s %-45s %-9s %s" % results[-1], flush=True)
                continue
            else:
                mutated = original.replace(old, new, 1)
            try:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(mutated)
                p = subprocess.run([PY, "-m", "pytest", *tests, "-q", "-p", "no:cacheprovider", "-x"], cwd=tree,
                                   env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
                last = (p.stdout.strip().splitlines() or [""])[-1]
                results.append((ticket, name, "KILLED" if p.returncode else "SURVIVED", last))
            finally:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(original)
            print("%-8s %-45s %-9s %s" % results[-1], flush=True)
    return results


if __name__ == "__main__":
    tree = sys.argv[1]
    run(tree, sys.argv[2:] or list(MUTANTS))
