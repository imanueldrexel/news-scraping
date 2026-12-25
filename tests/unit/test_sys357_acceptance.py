"""SYS-357 (#731): `/api/jaringan/path` cold p95 < 200 ms. The time went into Yen's spur searches: on a pair with no
provable route, up to 35 bidirectional Dijkstras, each over a large part of the window.

AC1 is live (`scripts/check_jaringan_p95.py`). These guard its cause without a clock (the number of nodes a strict search
reads) and AC2: a spur search answers exactly what the plain Dijkstra answers, ties included.
"""
import random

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


def _random_case(seed):
    """A small graph full of equal costs (one npmi, ownership rows that all cost OWN_COST) with LOCATIONs and hubs."""
    rng = random.Random(seed)
    n = rng.randint(6, 40)
    pairs = set()
    for _ in range(rng.randint(n, 4 * n)):
        a, b = rng.sample(range(1, n + 1), 2)
        pairs.add((min(a, b), max(a, b)))
    types = {i: rng.choice(["PERSON"] * 8 + ["LOCATION"]) for i in range(1, n + 1)}
    mega = rng.sample(range(1, n + 1), rng.randint(0, 2))
    edges = [(a, b, rng.choice((0.3, 0.3, 0.6)), 2, 2) for a, b in sorted(pairs)]
    net = gn.GeneralNetwork.from_edges(range(1, n + 1), types, edges, mega=mega,
                                       evidence={p: _pool(k) for k, p in enumerate(sorted(pairs))})
    rows = [rng.sample(range(1, n + 4), 2) for _ in range(rng.randint(0, n))]
    own = gn.Ownership([h for h, _ in rows], [i for _, i in rows], [10.0] * len(rows), [1] * len(rows),
                       [20261130] * len(rows), sorted({x for r in rows for x in r}),
                       [0] * len({x for r in rows for x in r}))
    return rng, net, own


def test_every_spur_search_answers_as_the_plain_dijkstra_does():
    spur = getattr(gn, "_strict_spur", gn._strict_shortest)
    compared = found = 0
    for seed in range(600):
        rng, net, own = _random_case(seed)
        g = gn._StrictGraph(net, own)
        size = len(g.ix.ids)
        for _ in range(12):
            src, dst = rng.sample(range(size), 2)
            others = [u for u in range(size) if u not in (src, dst)]
            banned_nodes = frozenset(rng.sample(others, rng.randint(0, 3)))
            banned_edges = frozenset((src, v) for v in g.neighbors(src)[0] if rng.random() < 0.4)
            want = gn._strict_shortest(g, src, dst, banned_nodes, banned_edges)
            got = spur(g, src, dst, banned_nodes, banned_edges)
            compared += 1
            found += want is not None
            assert (got and got[1]) == (want and want[1]), (seed, src, dst, sorted(banned_nodes), sorted(banned_edges))
            assert want is None or abs(got[0] - want[0]) < 1e-9
    assert compared > 7000 and found > 3000
