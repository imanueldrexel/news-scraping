"""SYS-229 (#502): stakes held by Danantara, TASPEN and ASABRI are not group edges (link_graph.build_groups).

In production an edge's holder is an entity id and its name comes with it (`holder_name`); here the ids are
labels, and the three state holders carry the entity names they have in the store."""
DANANTARA, TASPEN, ASABRI = "Danantara Asset Management", "PT TASPEN (Persero)", "PT ASABRI (Persero)"


def _edge(holder, issuer, stake, kind="holder", name=""):
    from newscrawler.core.link_graph import Edge
    assert "holder_name" in Edge._fields, "Edge carries no holder_name"
    return Edge(holder, issuer, stake, kind, name or str(holder))


def _groups(edges):
    from newscrawler.core.link_graph import build_groups
    return build_groups(edges)


def _group_of(result, node):
    return next((g for g in result.groups if node in g), frozenset())


def test_ac1_no_edge_of_the_three_state_holders_joins_two_issuers():
    edges = []
    for holder_id, name in ((1597, DANANTARA), (22171, TASPEN), (2277, ASABRI)):
        for k, (stake, kind) in enumerate(((91.11, "affiliate"), (53.06, "controller"), (25.0, "holder"),
                                           (1.29, "affiliate"), (60.0, "custodian"))):
            edges.append(_edge(holder_id, f"{name[:3]}{k}", stake, kind, name))
    issuers = {e.issuer for e in edges}

    result = _groups(edges)

    assert all(len(g & issuers) <= 1 for g in result.groups), result.groups


def test_ac2_garuda_keeps_its_subsidiary_and_loses_bbri():
    result = _groups([_edge(1597, "GIAA", 91.11, "affiliate", DANANTARA),
                      _edge(1597, "BBRI", 53.06, "affiliate", DANANTARA),
                      _edge("GIAA", "GMFI", 27.44, "controller", "PT Garuda Indonesia (Persero) Tbk")])
    issuers = {"GIAA", "BBRI", "GMFI"}

    group = _group_of(result, "GIAA")

    assert group & issuers == {"GIAA", "GMFI"}
    assert "BBRI" not in group


def test_ac3_bsi_co_ownership_still_joins_bri_mandiri_and_bsi():
    result = _groups([_edge("BBRI", "BRIS", 15.17, "controller", "PT Bank Rakyat Indonesia (Persero) Tbk"),
                      _edge("BMRI", "BRIS", 51.47, "controller", "PT Bank Mandiri (Persero) Tbk"),
                      _edge(1597, "BBRI", 53.06, "affiliate", DANANTARA),
                      _edge(1597, "BMRI", 52.0, "affiliate", DANANTARA)])

    assert {"BBRI", "BMRI", "BRIS"} <= _group_of(result, "BRIS")
