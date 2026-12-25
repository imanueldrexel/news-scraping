"""SYS-357 (#731): `/api/jaringan/path` cold p95 < 200 ms. The time went into Yen's spur searches: on a pair with no
provable route, up to 35 bidirectional Dijkstras, each over a large part of the window.

AC1 is live (`scripts/check_jaringan_p95.py`). These guard its cause without a clock (the number of nodes a strict search
reads) and AC2: `find_strict_path` answers exactly what it answered before the change (938593f), ties included. Every
expected answer below is that commit's.
"""
import random

import pytest

from newscrawler.core import general_network as gn

def _pool(k):
    return [(10 * k + 1, 1), (10 * k + 2, 2)]


def _net(n, pairs, pools, seed, npmis=(0.3,)):
    rng = random.Random(seed)
    edges = [(a, b, rng.choice(npmis), 2, 2) for a, b in pairs]
    return gn.GeneralNetwork.from_edges(range(1, n + 1), {i: "PERSON" for i in range(1, n + 1)}, edges, evidence=pools)


def test_an_unprovable_pair_does_not_read_the_whole_window_for_every_spur(monkeypatch):
    # an 80 x 80 grid (long routes, as in a real window) whose proof articles are all one article pair: every route of
    # 2+ hops is unprovable, so Yen runs all its spur searches
    side = 80
    pairs = [(r * side + c + 1, r * side + c + 2) for r in range(side) for c in range(side - 1)]
    pairs += [(r * side + c + 1, (r + 1) * side + c + 1) for r in range(side - 1) for c in range(side)]
    net = _net(side * side, pairs, {p: _pool(0) for p in pairs}, seed=2, npmis=(0.2, 0.3, 0.45, 0.6))
    reads = []
    plain = gn._StrictGraph.neighbors
    monkeypatch.setattr(gn._StrictGraph, "neighbors", lambda self, u: reads.append(u) or plain(self, u))
    rng = random.Random(1)
    worst = 0
    for _ in range(5):
        a = rng.randrange(10) * side + rng.randrange(10) + 1                        # one corner region ...
        z = (side - 1 - rng.randrange(10)) * side + side - rng.randrange(10)        # ... to the opposite one
        del reads[:]
        res = gn.find_strict_path(net, a, z)
        assert (res.status, res.tried) == ("no_clean_path", gn.YEN_K)
        worst = max(worst, len(reads))
    assert worst < 40 * side * side, "one path request read %d neighbour lists of a %d-node window" % (worst, side * side)


# QA #737: 19-17-2 (npmi 1.0 then .05) and 19-9-2 (.05 then 1.0) cost the same, with mirrored degrees
QA_EDGES = [(1, 8, 1.0), (1, 13, 1.0), (1, 15, .05), (2, 9, 1.0), (2, 11, 1.0), (2, 17, .05), (3, 12, .05),
            (3, 18, 1.0), (5, 7, .05), (5, 16, 1.0), (6, 16, .05), (7, 14, .05), (8, 12, 1.0), (9, 19, .05),
            (10, 12, 1.0), (10, 18, 1.0), (11, 16, 1.0), (13, 19, 1.0), (17, 19, 1.0)]
QA_SHARED = {(5, 16): 0, (10, 18): 0, (3, 12): 1, (9, 19): 1}      # hops citing the same two articles prove neither


def test_a_path_found_before_the_change_is_still_found():
    evidence = {}
    for k, (a, b, _) in enumerate(QA_EDGES):
        first = 10 * QA_SHARED[(a, b)] + 1 if (a, b) in QA_SHARED else 1001 + 10 * k
        evidence[(a, b)] = [(first, 1), (first + 1, 2)]
    net = gn.GeneralNetwork.from_edges(range(1, 20), {i: "PERSON" for i in range(1, 20)},
                                       [(a, b, npmi, 2, 2) for a, b, npmi in QA_EDGES], evidence=evidence)
    res = gn.find_strict_path(net, 18, 7)
    assert (res.status, res.nodes, res.tried) == ("path", [18, 3, 12, 8, 1, 13, 19, 17, 2, 11, 16, 5, 7], 3)


def _tie_case(seed):
    """A small graph with two costs only, hops sharing articles, LOCATIONs and ownership rows: ties everywhere."""
    rng = random.Random(seed)
    n = rng.randint(8, 24)
    pairs = set((rng.randrange(1, i), i) for i in range(2, n + 1))
    for _ in range(rng.randint(2, n)):
        a, b = rng.sample(range(1, n + 1), 2)
        pairs.add((min(a, b), max(a, b)))
    pairs = sorted(pairs)
    shared = rng.random() * 0.5
    evidence = {}
    for k, p in enumerate(pairs):
        first = 10 * rng.randrange(3) + 1 if rng.random() < shared else 1001 + 10 * k
        evidence[p] = [(first, 1), (first + 1, 2)]
    types = {i: "PERSON" if rng.random() > 0.05 else "LOCATION" for i in range(1, n + 1)}
    edges = [(a, b, rng.choice((1.0, 0.05)), 2, 2) for a, b in pairs]
    net = gn.GeneralNetwork.from_edges(range(1, n + 1), types, edges, evidence=evidence)
    rows = [rng.sample(range(1, n + 3), 2) for _ in range(rng.choice((0, 0, rng.randint(1, 6))))]
    ents = sorted({x for r in rows for x in r})
    own = gn.Ownership([h for h, _ in rows], [i for _, i in rows], [10.0] * len(rows), [1] * len(rows),
                       [20261130] * len(rows), ents, [0] * len(ents))
    return net, own


@pytest.mark.parametrize("seed, a, z, expected", [
    (19582, 18, 3, ("path", [18, 14, 10, 9, 23, 3], 1)),
    (22528, 2, 8, ("path", [2, 10, 6, 21, 8], 2)),
    (25565, 9, 12, ("path", [9, 7, 3, 2, 12], 1)),
    (45240, 8, 4, ("no_clean_path", [], 3)),
    (49211, 9, 2, ("path", [9, 19, 10, 2], 1)),
])
def test_routes_of_equal_cost_are_chosen_as_before(seed, a, z, expected):
    net, own = _tie_case(seed)
    res = gn.find_strict_path(net, a, z, own)
    assert (res.status, res.nodes, res.tried) == expected


def _every_route(g, src, dst):
    """(cost, nodes) of every loop-free route the search may take, by brute force."""
    out, stack = [], [(0.0, [src])]
    while stack:
        cost, route = stack.pop()
        if route[-1] == dst:
            out.append((cost, route))
            continue
        vs, cs, _rs = g.neighbors(route[-1])
        stack += [(cost + c, route + [v]) for v, c in zip(vs, cs) if v not in route and (v == dst or g.ix.mid[v])]
    return sorted(out)


def test_no_route_is_claimed_only_when_none_within_the_kth_cost_is_provable():
    claimed = 0
    for seed in range(1500):
        net, own = _tie_case(seed)
        g = gn._StrictGraph(net, own)
        ids = random.Random(seed).sample(range(1, len(net.entity_id) + 1), 4)
        for a, z in (ids[:2], ids[2:]):
            routes = _every_route(g, g.index(a), g.index(z))
            for k in (1, 2, 3):
                if not gn._no_route_can_be_proven(g, g.index(a), g.index(z), k):
                    continue
                claimed += 1
                assert len(routes) >= k, (seed, a, z, k)
                reach = routes[k - 1][0] + 1e-12             # equal costs differ by their rounding only
                assert not [r for cost, r in routes
                            if cost <= reach and len(r) > 2 and gn._strict_hops(g, r) is not None], (seed, a, z, k)
    assert claimed > 500


@pytest.mark.parametrize("limit", [5000, 12, 2])                     # the walk as shipped, and giving up part way
def test_the_shortcut_never_changes_an_answer(monkeypatch, limit):
    shortcut = gn._no_route_can_be_proven
    monkeypatch.setattr(gn, "_ROUTE_LIMIT", limit)
    for seed in range(1200):
        net, own = _tie_case(seed)
        ids = random.Random(seed).sample(range(1, len(net.entity_id) + 1), 6)
        for a, z in (ids[:2], ids[2:4], ids[4:]):
            monkeypatch.setattr(gn, "_no_route_can_be_proven", shortcut)
            got = gn.find_strict_path(net, a, z, own)
            monkeypatch.setattr(gn, "_no_route_can_be_proven", lambda *_: False)   # the search as it was at 938593f
            assert got == gn.find_strict_path(net, a, z, own), (seed, a, z)
