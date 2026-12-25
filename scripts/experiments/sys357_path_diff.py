"""SYS-357 (#731) AC2: `find_strict_path` before and after the change answers the same on random A-Z pairs.

    python scripts/experiments/sys357_path_diff.py <data/general_network copy> 1m 12m all [--base d0e4a69]

`--base` is a commit whose `general_network.py` is the reference (default: the SYS-357 red commit). 320 pairs per window:
200 pairs 3-5 hops apart, 120 uniform pairs, 70 of them touching KSEI entities. Reads only; exit 1 on a difference.
"""
import argparse
import importlib.util
import os
import random
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_jaringan_p95 as chk  # noqa: E402
from newscrawler.core import general_network as new  # noqa: E402


def load_base(commit: str):
    source = subprocess.check_output(["git", "show", commit + ":newscrawler/core/general_network.py"], cwd=ROOT)
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "gn_base.py")
        with open(path, "wb") as fh:
            fh.write(source)
        spec = importlib.util.spec_from_file_location("gn_base", path)
        module = sys.modules["gn_base"] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


def answer(r):
    return (r.status, list(r.nodes), [(h.kind, list(h.proofs), h.own_row) for h in r.hops], r.tried, round(r.cost, 9))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("directory")
    ap.add_argument("windows", nargs="+")
    ap.add_argument("--base", default="d0e4a69")
    args = ap.parse_args()
    old = load_base(args.base)
    total = bad = 0
    for window in args.windows:
        nets = [m.load_window(args.directory, window) for m in (old, new)]
        owns = [m.load_ownership(os.path.join(args.directory, "ksei.npz")) for m in (old, new)]
        rng = random.Random(357)
        ids, held = [int(x) for x in nets[1].entity_id], [int(x) for x in owns[1].ent_id]
        pairs = chk.random_pairs(nets[1], 200, seed=357)
        pairs += [(rng.choice(ids), rng.choice(ids)) for _ in range(50)]
        pairs += [(rng.choice(held), rng.choice(held)) for _ in range(50)]
        pairs += [(rng.choice(held), rng.choice(ids)) for _ in range(20)]
        seconds, worst, statuses, diffs = [0.0, 0.0], [0.0, 0.0], {}, 0
        for a, z in pairs:
            got = []
            for k, module in enumerate((old, new)):
                start = time.perf_counter()
                got.append(answer(module.find_strict_path(nets[k], a, z, owns[k])))
                spent = time.perf_counter() - start
                seconds[k] += spent
                worst[k] = max(worst[k], spent)
            key = "%s/tried=%d" % (got[0][0], got[0][3])
            statuses[key] = statuses.get(key, 0) + 1
            if got[0] != got[1]:
                diffs += 1
                print("DIFF", window, a, z, got[0], got[1])
        total, bad = total + len(pairs), bad + diffs
        print("%-4s pairs=%d diffs=%d old mean/max %.0f/%.0f ms new %.0f/%.0f ms %s" % (
            window, len(pairs), diffs, seconds[0] * 1000 / len(pairs), worst[0] * 1000,
            seconds[1] * 1000 / len(pairs), worst[1] * 1000, dict(sorted(statuses.items()))), flush=True)
    print("TOTAL pairs=%d differences=%d" % (total, bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
