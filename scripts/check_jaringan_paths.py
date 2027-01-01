#!/usr/bin/env python3
"""SYS-351 AC4 (#725, ADR-056): the strict hop proof on the real, rebuilt 12m network, read-only.

    venv\\Scripts\\python.exe scripts/check_jaringan_paths.py --pairs 150 --seed 7 [--dir data/general_network]

Runs the same service /api/jaringan/path uses (no HTTP, no ML) over
  * N random person / organisation pairs of degree 40-400 in the window, and checks that
      - 100% of news hops show exactly 2 headlines from 2 different outlets, each naming both ends (whole words, any
        alias of the canonical entity, in the headline or the shown snippet);
      - 0 hops use a custodian, 0 paths repeat an entity, 0 paths use a LOCATION as a middle node;
      - >= MIN_PATHS pairs return a path or a direct link;
  * N sampled ownership-only issuer pairs (two issuers that share a KSEI holder allowed as a middle node and are not a
    provable news edge), of which >= MIN_OWNERSHIP must return a path or a direct link;
and that manifest.json says peak_mb <= PEAK_MB_MAX.
The database session is read-only with jit off (`gn.open_readonly`, asserted with SHOW transaction_read_only); nothing
is written. Needs the directory built by scripts/build_general_network.py (windows with evidence + ksei.npz).
"""
import argparse
import os
import random
import sys
import time
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))

# The check verifies that each shown proof names both ends, so it needs the naming sentence itself. Public-safe mode
# (ADR-037) withholds a snippet that is a price wrap from the page, never from the proof; read it in the private view.
os.environ["NUSARADAR_PUBLIC_SAFE"] = "0"

from newscrawler.core import entity_canon as ec  # noqa: E402
from newscrawler.core import general_network as gn  # noqa: E402
from newscrawler.web import jaringan  # noqa: E402

NETWORK_DIR = os.path.join(ROOT, "data", "general_network")
DEGREE_MIN, DEGREE_MAX = 40, 400
MIN_PATHS = 85
MIN_OWNERSHIP = 140
PEAK_MB_MAX = 400.0
PERSON_ORG = (gn.TYPE_CODES["PERSON"], gn.TYPE_CODES["ORGANIZATION"])
LOCATION = gn.TYPE_CODES["LOCATION"]


def sample_pairs(net: gn.GeneralNetwork, n: int, seed: int) -> List[Tuple[int, int]]:
    """n distinct (a, z) entity pairs among the non-mega person / organisation nodes of degree 40-400."""
    ok = np.isin(net.type, PERSON_ORG) & (net.mega == 0) & (net.degree >= DEGREE_MIN) & (net.degree <= DEGREE_MAX)
    pool = [int(e) for e in net.entity_id[ok]]
    rng = random.Random(seed)
    pairs, seen = [], set()
    while len(pairs) < n and len(seen) < len(pool) * (len(pool) - 1) // 2:
        a, z = rng.sample(pool, 2)
        key = (min(a, z), max(a, z))
        if key not in seen:
            seen.add(key)
            pairs.append((a, z))
    return pairs


def ownership_only_pairs(net: gn.GeneralNetwork, own: gn.Ownership, n: int, seed: int) -> List[Tuple[int, int]]:
    """n sampled issuer pairs that share a KSEI holder allowed as a middle node and have no provable news edge."""
    by_holder: Dict[int, List[int]] = defaultdict(list)
    for h, i, k in zip(own.holder.tolist(), own.issuer.tolist(), own.kind.tolist()):
        if k in gn.OWN_KIND_NAMES and h != i:
            by_holder[h].append(i)
    prov = net.provable()
    pairs = set()
    for h, issuers in by_holder.items():
        if len(issuers) > gn.OWN_MAX_ISSUERS or len(issuers) < 2:
            continue
        for x in range(len(issuers)):
            for y in range(x + 1, len(issuers)):
                a, z = sorted((issuers[x], issuers[y]))
                if a == z:
                    continue
                ia, iz = net.index_of(a), net.index_of(z)
                if ia is not None and iz is not None:
                    p = net.position(ia, iz)
                    if p is not None and prov[p]:
                        continue                          # a news edge too: not ownership-only
                pairs.add((a, z))
    pairs = sorted(pairs)
    random.Random(seed).shuffle(pairs)
    return pairs[:n]


class Checker:
    def __init__(self, svc: jaringan.JaringanService, canon: Optional[ec.Canon], window: str):
        self.svc, self.canon, self.window = svc, canon, window
        self._names: Dict[int, List[str]] = {}

    def aliases(self, entity_id: int) -> List[str]:
        if entity_id not in self._names:
            ids = jaringan.JaringanService._members(self.canon, entity_id)
            names = self.svc.db.names(ids)
            self._names[entity_id] = [gn.fold_text(n) for n in names.values()]
        return self._names[entity_id]

    def run(self, a: int, z: int) -> dict:
        return self.svc.path(a, z, self.window, "id")

    def violations(self, data: dict) -> Counter:
        bad: Counter = Counter()
        nodes = data["nodes"]
        ids = [n["id"] for n in nodes]
        if len(set(ids)) != len(ids):
            bad["repeated_entity"] += 1
        if any(n["type"] == "LOCATION" for n in nodes[1:-1]):
            bad["location_middle"] += 1
        for hop in data["hops"]:
            if hop["kind"] == "ownership":
                if hop["ownership"]["holder_kind"] not in ("controller", "affiliate", "holder"):
                    bad["custodian_hop"] += 1
                continue
            heads = hop["headlines"]
            ok = len(heads) == 2 and len({h["source"] for h in heads}) == 2
            fa, fb = self.aliases(hop["a"]), self.aliases(hop["b"])
            for h in heads:
                texts = [gn.fold_text(h["headline"])] + ([gn.fold_text(h["snippet"])] if h.get("snippet") else [])
                ok &= any(gn.names_in(t, fa) and gn.names_in(t, fb) for t in texts)
            bad["news_hop_total"] += 1
            if not ok:
                bad["news_hop_unproven"] += 1
        return bad


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="SYS-351 AC4: strict hop proof on the rebuilt network")
    ap.add_argument("--pairs", type=int, default=150)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--dir", default=NETWORK_DIR, help="network directory (default data/general_network)")
    ap.add_argument("--window", default="12m")
    args = ap.parse_args(argv)
    started = time.time()

    net = gn.load_window(args.dir, args.window)
    if net is None or not net.has_evidence:
        print("FAIL: %s has no %s.npz with evidence arrays; run scripts/build_general_network.py" % (args.dir, args.window))
        return 2
    own = gn.load_ownership(os.path.join(args.dir, "ksei.npz"))
    if own is None:
        print("FAIL: %s has no ksei.npz" % args.dir)
        return 2
    canon_path = os.path.join(args.dir, "canon.npz")
    canon = ec.load_canon(canon_path) if os.path.exists(canon_path) else None

    db = jaringan.postgres_db()
    conn = gn.open_readonly(db._connect)
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        state = cur.fetchone()[0]
    conn.close()
    print("db session: transaction_read_only=%s" % state)
    if state != "on":
        print("FAIL: the session is not read-only")
        return 2

    svc = jaringan.JaringanService(args.dir, db)
    chk = Checker(svc, canon, args.window)

    pairs = sample_pairs(net, args.pairs, args.seed)
    status: Counter = Counter()
    bad: Counter = Counter()
    for a, z in pairs:
        data = chk.run(a, z)
        status[data["status"]] += 1
        if data["status"] != "no_clean_path":
            bad.update(chk.violations(data))
    found = status["hidden_path"] + status["direct"]
    news_hops, unproven = bad["news_hop_total"], bad["news_hop_unproven"]
    print("pairs: %d of degree %d-%d on %s; statuses %s" % (len(pairs), DEGREE_MIN, DEGREE_MAX, args.window, dict(sorted(status.items()))))
    print("paths returned: %d (>= %d required)" % (found, MIN_PATHS))
    print("news hops: %d, with 2 naming proofs from 2 outlets: %d (%.1f%%)" % (
        news_hops, news_hops - unproven, 100.0 * (news_hops - unproven) / news_hops if news_hops else 100.0))
    print("custodian hops: %d; paths repeating an entity: %d; paths with a LOCATION middle node: %d" % (
        bad["custodian_hop"], bad["repeated_entity"], bad["location_middle"]))

    own_pairs = ownership_only_pairs(net, own, args.pairs, args.seed)
    own_status: Counter = Counter()
    own_bad: Counter = Counter()
    for a, z in own_pairs:
        data = chk.run(a, z)
        own_status[data["status"]] += 1
        if data["status"] != "no_clean_path":
            own_bad.update(chk.violations(data))
    own_found = own_status["hidden_path"] + own_status["direct"]
    print("ownership-only issuer pairs: %d sampled; statuses %s; path or direct: %d (>= %d required)" % (
        len(own_pairs), dict(sorted(own_status.items())), own_found, MIN_OWNERSHIP))
    print("ownership-pair violations: custodian hops %d, repeated entity %d, LOCATION middle %d, unproven news hops %d" % (
        own_bad["custodian_hop"], own_bad["repeated_entity"], own_bad["location_middle"], own_bad["news_hop_unproven"]))

    manifest = gn.read_manifest(args.dir) or {}
    peak = float(manifest.get("peak_mb", 0.0))
    print("manifest peak_mb: %.1f (<= %.0f required)" % (peak, PEAK_MB_MAX))
    ok = (found >= MIN_PATHS and unproven == 0 and not (bad["custodian_hop"] or bad["repeated_entity"] or bad["location_middle"])
          and len(own_pairs) >= min(args.pairs, MIN_OWNERSHIP) and own_found >= MIN_OWNERSHIP
          and not (own_bad["custodian_hop"] or own_bad["repeated_entity"] or own_bad["location_middle"]
                   or own_bad["news_hop_unproven"])
          and 0.0 < peak <= PEAK_MB_MAX)
    print("runtime: %.1f s" % (time.time() - started))
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
