"""SYS-357 (#731, #737): `find_strict_path` answers the same as before the change, on tie graphs and on real windows.

    python scripts/experiments/sys357_path_diff.py ties --graphs 250000 --first-seed 7000000
    python scripts/experiments/sys357_path_diff.py real <data/general_network copy> 1m 12m all

`--base` is the commit whose `general_network.py` is the reference (default 938593f). Real: 320 pairs per window, 200 of
them 3-5 hops apart and 120 uniform, 70 touching KSEI entities. Reads only; exit 1 on a difference.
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
sys.path.insert(0, os.path.join(ROOT, "tests", "unit"))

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
    return (r.status, list(r.nodes), [(h.kind, list(h.proofs), h.own_row) for h in r.hops], r.tried, r.cost)


def compare(old, old_net, new_net, own_old, own_new, pairs, label, tally):
    for a, z in pairs:
        got = []
        for k, (module, net, own) in enumerate(((old, old_net, own_old), (new, new_net, own_new))):
            start = time.perf_counter()
            got.append(answer(module.find_strict_path(net, a, z, own)))
            spent = time.perf_counter() - start
            tally["seconds"][k] += spent
            tally["worst"][k] = max(tally["worst"][k], spent)
        key = "%s/tried=%d" % (got[0][0], got[0][3])
        tally["statuses"][key] = tally["statuses"].get(key, 0) + 1
        tally["pairs"] += 1
        if got[0] != got[1]:
            tally["diffs"] += 1
            print("DIFF", label, a, z, got[0], got[1], flush=True)


def fresh():
    return {"pairs": 0, "diffs": 0, "seconds": [0.0, 0.0], "worst": [0.0, 0.0], "statuses": {}}


def report(label, t):
    n = max(t["pairs"], 1)
    print("%s pairs=%d diffs=%d old mean/max %.1f/%.0f ms new %.1f/%.0f ms %s" % (
        label, t["pairs"], t["diffs"], t["seconds"][0] * 1000 / n, t["worst"][0] * 1000,
        t["seconds"][1] * 1000 / n, t["worst"][1] * 1000, dict(sorted(t["statuses"].items()))), flush=True)


def ties(old, graphs: int, first_seed: int) -> int:
    from test_sys357_acceptance import _tie_case      # the tie-heavy generator the tests use
    t = fresh()
    for seed in range(first_seed, first_seed + graphs):
        net, own = _tie_case(seed)
        old_net = old.GeneralNetwork(**{k: getattr(net, k) for k in old._ARRAYS + old._EVIDENCE})
        rng = random.Random(-seed)
        pairs = [tuple(rng.sample(range(1, len(net.entity_id) + 1), 2)) for _ in range(2)]
        compare(old, old_net, net, own, own, pairs, "seed %d" % seed, t)
        if (seed - first_seed + 1) % 50000 == 0:
            report("graphs=%d" % (seed - first_seed + 1), t)
    report("TIES graphs=%d first_seed=%d" % (graphs, first_seed), t)
    return t["diffs"]


def real(old, directory: str, windows) -> int:
    import check_jaringan_p95 as chk
    bad = total = 0
    for window in windows:
        nets = [m.load_window(directory, window) for m in (old, new)]
        owns = [m.load_ownership(os.path.join(directory, "ksei.npz")) for m in (old, new)]
        rng = random.Random(7357)
        ids, held = [int(x) for x in nets[1].entity_id], [int(x) for x in owns[1].ent_id]
        pairs = chk.random_pairs(nets[1], 200, seed=7357)
        pairs += [(rng.choice(ids), rng.choice(ids)) for _ in range(50)]
        pairs += [(rng.choice(held), rng.choice(held)) for _ in range(50)]
        pairs += [(rng.choice(held), rng.choice(ids)) for _ in range(20)]
        t = fresh()
        compare(old, nets[0], nets[1], owns[0], owns[1], pairs, window, t)
        report("%-4s" % window, t)
        total, bad = total + t["pairs"], bad + t["diffs"]
    print("TOTAL pairs=%d differences=%d" % (total, bad))
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="938593f")
    sub = ap.add_subparsers(dest="mode", required=True)
    t = sub.add_parser("ties")
    t.add_argument("--graphs", type=int, default=250000)
    t.add_argument("--first-seed", type=int, default=7000000)
    r = sub.add_parser("real")
    r.add_argument("directory")
    r.add_argument("windows", nargs="+")
    args = ap.parse_args()
    old = load_base(args.base)
    bad = ties(old, args.graphs, args.first_seed) if args.mode == "ties" else real(old, args.directory, args.windows)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
