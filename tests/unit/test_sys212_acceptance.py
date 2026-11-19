"""SYS-212 (#478, ADR-009): owner groups -- a union-find over KSEI holders (link_graph.build_groups)."""


def _edge(holder, issuer, stake, kind="holder"):
    from newscrawler.core.link_graph import Edge
    return Edge(holder, issuer, stake, kind)


def _groups(edges):
    from newscrawler.core.link_graph import build_groups
    return build_groups(edges)


def _group_of(result, node):
    return next((g for g in result.groups if node in g), frozenset())


def test_ac1_a_custodian_joins_nothing():
    result = _groups([_edge("A", "B", 51.0), _edge("A", "C", 25.0),
                      _edge("K", "C", 30.0, "custodian"), _edge("K", "D", 30.0, "custodian")])
    assert _group_of(result, "B") == frozenset({"A", "B", "C"})
    assert "D" not in _group_of(result, "B")


def test_ac2_the_stake_edge_starts_at_twenty_percent():
    result = _groups([_edge("H1", "X", 19.99), _edge("H2", "Y", 20.00)])
    assert result.groups == [frozenset({"H2", "Y"})]


def test_ac3_a_component_above_sixty_listed_is_split_and_the_removed_edges_reported():
    edges = [_edge("STATE", "I%02d" % k, 20.0 + k * 0.5) for k in range(70)]
    result = _groups(edges)
    issuers = {e.issuer for e in edges}
    assert all(len(g & issuers) <= 60 for g in result.groups)
    assert sorted(result.removed) == sorted(edges[:10])            # the ten lowest stakes
    assert _group_of(result, "I69") == frozenset({"STATE"} | {"I%02d" % k for k in range(10, 70)})


def test_ac5_a_flagged_affiliate_joins_and_a_flagged_custodian_does_not():
    result = _groups([_edge("H", "E", 3.0, "affiliate"), _edge("H", "F", 25.0),
                      _edge("K", "G", 40.0, "custodian"), _edge("K", "E", 2.0, "custodian")])
    group = _group_of(result, "E")
    assert {"E", "F"} <= group and "G" not in group
