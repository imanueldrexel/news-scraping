#!/usr/bin/env python3
"""SYS-358 (#733) AC3 and AC4: read-only live checks of the Aguan seed group.

    python scripts/experiments/sys358_aguan.py ac3
    python scripts/experiments/sys358_aguan.py ac4 --dir <private folder> [--build]

ac3 builds the alias map twice from one read-only snapshot, without and with the last seed group. ac4 (with --build)
writes canon.npz and the windows into <private folder>, then asks JaringanService on that folder. Postgres sessions are
read-only; a folder that is, or is inside, a `general_network` directory is refused. --env-file names the .env to read
when this tree has none (a worktree). Exit 0 = the criterion holds.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

PLAIN, ALIASES = 40013, (40134, 4390)


def ac3() -> bool:
    import build_entity_canon as cli
    from newscrawler.core import entity_canon as ec
    from newscrawler.core import general_network as gn

    conn = gn.open_readonly(cli._connect())
    entities, aliases, ksei = cli.load_entities(conn), cli.load_aliases(conn), cli.load_ksei_issuers(conn)
    conn.close()
    groups = ec.SEED_GROUPS
    after = ec.build_canon(entities, aliases, ksei)
    try:
        ec.SEED_GROUPS = groups[:-1]
        before = ec.build_canon(entities, aliases, ksei)
    finally:
        ec.SEED_GROUPS = groups
    report = cli.compare_canons(before, after, {h for h, v in ksei.items() if v})
    changed = {i: (before.get(i, i), after.get(i, i)) for i in set(before) | set(after)
               if before.get(i, i) != after.get(i, i)}
    names = {e.entity_id: e.name for e in entities}
    print("entities %d, seed groups %d -> %d" % (len(entities), len(groups) - 1, len(groups)))
    print("lost merges: %d" % report["lost_count"])
    print("folded: %d -> %d (%+d)" % (report["folded_old"], report["folded_new"], report["folded_delta"]))
    for i, (was, now) in sorted(changed.items()):
        print("changed %d %r: %d -> %d" % (i, names.get(i), was, now))
    return report["lost_count"] == 0 and {i: now for i, (_, now) in changed.items()} == {a: PLAIN for a in ALIASES}


def _private(path: Path) -> Path:
    path = path.resolve()
    if any(p.name.lower() == "general_network" for p in (path, *path.parents)):
        raise SystemExit("refused: %s is a general_network folder; give a private one" % path)
    return path


def ac4(directory: Path, build: bool) -> bool:
    out = _private(directory)
    if build:
        out.mkdir(parents=True, exist_ok=True)
        for script, extra in (("build_entity_canon.py", []), ("build_general_network.py", ["--report"])):
            subprocess.run([sys.executable, str(ROOT / "scripts" / script), "--output", str(out), *extra],
                           check=True, cwd=ROOT)
    from newscrawler.core import general_network as gn
    from newscrawler.web import jaringan

    svc = jaringan.JaringanService(directory=out, db=jaringan.postgres_db())
    ok, mapped = True, 0
    for window, _ in gn.WINDOWS:
        want = svc.ego(a=PLAIN, window=window)
        nodes, links = want["stats"]["nodes"], want["stats"]["links"]
        same = []
        for alias in ALIASES:
            got = svc.ego(a=alias, window=window)
            same.append(got["seed"] == PLAIN and got["nodes"] == want["nodes"] and got["links"] == want["links"])
        mapped += nodes > 1
        ok = ok and all(same) and (nodes > 1 or window != "12m")
        print("%-4s ego %d: %d nodes %d links; %s same: %s"
              % (window, PLAIN, nodes, links, "/".join(map(str, ALIASES)), "/".join(map(str, same))))
    rows = svc.entities("Aguan")
    print("search 'Aguan': %s" % [(r["id"], r["name"], r.get("matched")) for r in rows])
    print("windows with a map for %d: %d" % (PLAIN, mapped))
    return ok and any(r["id"] == PLAIN for r in rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("check", choices=("ac3", "ac4"))
    ap.add_argument("--dir", type=Path, help="private folder for ac4")
    ap.add_argument("--build", action="store_true", help="ac4: build canon.npz and the windows into --dir first")
    ap.add_argument("--env-file", type=Path, default=ROOT / ".env")
    args = ap.parse_args(argv)
    if args.check == "ac4" and args.dir is None:
        ap.error("ac4 needs --dir")
    from dotenv import load_dotenv
    load_dotenv(args.env_file)
    ok = ac3() if args.check == "ac3" else ac4(args.dir, args.build)
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
