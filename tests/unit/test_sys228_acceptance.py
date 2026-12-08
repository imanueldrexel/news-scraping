"""SYS-228 (#500, ADR-034 §8): the nightly co-mention pairs. A pair needs >= 3 shared articles and >= 2 outlets and
is ranked by NPMI over the window's articles; a LOCATION in >= 5% of them is in no pair, and a person or an
organisation is never excluded for being frequent."""
import math

import pytest

import newscrawler.core as core


def _cm():
    try:
        from newscrawler.core import comentions
    except ImportError:
        comentions = None
    assert comentions is not None, f"SYS-228: {core.__name__}.comentions does not exist"
    return comentions


def _articles(rows):
    return [_cm().Article(sitemap_id, source, entity_ids) for sitemap_id, source, entity_ids in rows]


def _npmi(n_xy, n_x, n_y, n):
    p_xy, p_x, p_y = n_xy / n, n_x / n, n_y / n
    return math.log(p_xy / (p_x * p_y)) / -math.log(p_xy)


def test_ac1_floors_and_npmi():
    rows = [
        (1, "A", [1, 2]), (2, "B", [1, 2]), (3, "A", [1, 2, 3]),      # 1-2: 3 articles, 2 outlets: kept
        (4, "A", [3, 4]), (5, "A", [3, 4]), (6, "A", [3, 4]),         # 3-4: 3 articles, 1 outlet: absent
        (7, "C", [1, 5]), (8, "D", [1, 5]),                           # 1-5: 2 articles: absent
        (9, "C", [6, 7]), (10, "D", [6, 7]), (11, "C", [6, 7, 1]),    # 6-7: 3 articles, 2 outlets: kept
        (12, "D", [8]),
    ]
    types = {i: "PERSON" if i % 2 else "ORGANIZATION" for i in range(1, 9)}
    pairs = {(p.entity_a, p.entity_b): p for p in _cm().build_pairs(_articles(rows), types)}
    assert set(pairs) == {(1, 2), (6, 7)}
    n = len(rows)
    # entity 1 is in articles 1, 2, 3, 7, 8, 11; entity 2 in 1-3; entities 6 and 7 in 9-11
    assert pairs[(1, 2)].npmi == pytest.approx(_npmi(3, 6, 3, n), abs=1e-6)
    assert pairs[(6, 7)].npmi == pytest.approx(_npmi(3, 3, 3, n), abs=1e-6)
    assert (pairs[(1, 2)].n_articles, pairs[(1, 2)].n_outlets) == (3, 2)


def test_ac2_a_hub_location_is_in_no_pair_and_a_frequent_person_keeps_its_pairs():
    location, person, org = 100, 200, 300
    rows = [(1, "A", [location, person, org]), (2, "B", [location, person, org]), (3, "A", [location, person, org])]
    rows += [(i, "C", [1000 + i]) for i in range(4, 31)]           # 30 articles: the location and the person 10%
    types = {location: "LOCATION", person: "PERSON", org: "ORGANIZATION"}
    types.update({1000 + i: "ORGANIZATION" for i in range(4, 31)})
    pairs = [(p.entity_a, p.entity_b) for p in _cm().build_pairs(_articles(rows), types)]
    assert all(location not in pair for pair in pairs), pairs
    assert (person, org) in pairs
