"""QA of SYS-357 (#731), round 1: between routes of equal cost the aimed search picks another one than the plain search,
so Yen's third candidate differs and a path found at base 938593f becomes "no_clean_path". Expected values are base's.

Two routes are equal here: 19-17-2 (npmi 1.0 then 0.05) and 19-9-2 (0.05 then 1.0), with mirrored degrees.
"""
from newscrawler.core import general_network as gn

EDGES = [(1, 8, 1.0), (1, 13, 1.0), (1, 15, .05), (2, 9, 1.0), (2, 11, 1.0), (2, 17, .05), (3, 12, .05),
         (3, 18, 1.0), (5, 7, .05), (5, 16, 1.0), (6, 16, .05), (7, 14, .05), (8, 12, 1.0), (9, 19, .05),
         (10, 12, 1.0), (10, 18, 1.0), (11, 16, 1.0), (13, 19, 1.0), (17, 19, 1.0)]
SHARED = {(5, 16): 0, (10, 18): 0, (3, 12): 1, (9, 19): 1}      # hops citing the same two articles prove neither


def _net():
    evidence = {}
    for k, (a, b, _) in enumerate(EDGES):
        first = 10 * SHARED[(a, b)] + 1 if (a, b) in SHARED else 1001 + 10 * k
        evidence[(a, b)] = [(first, 1), (first + 1, 2)]
    return gn.GeneralNetwork.from_edges(range(1, 20), {i: "PERSON" for i in range(1, 20)},
                                        [(a, b, npmi, 2, 2) for a, b, npmi in EDGES], evidence=evidence)


def test_the_provable_third_route_is_still_found():
    res = gn.find_strict_path(_net(), 18, 7)
    assert (res.status, res.nodes, res.tried) == ("path", [18, 3, 12, 8, 1, 13, 19, 17, 2, 11, 16, 5, 7], 3)
