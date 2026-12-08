"""SYS-122 (#299) AC1: `validate_links` keeps a link only when its type is on the closed list, both
entity numbers are on the article's numbered list, subject differs from object, the state is one of
three, and the evidence is a substring of the article after whitespace normalisation. Each drop is
counted by its reason."""

ARTICLE = ("PT Wijaya Karya Tbk menandatangani kontrak senilai Rp2 triliun dengan PT Pertamina.\n\n"
           "Kontrak  itu   mencakup pembangunan terminal BBM di Kalimantan Timur.")
ENTITIES = 3   # 1 = Wijaya Karya, 2 = Pertamina, 3 = Kementerian BUMN
EVIDENCE = "Kontrak itu mencakup pembangunan terminal BBM"   # spacing differs from the article


def _link(**over):
    link = {"subject": 1, "relation": "contract_with", "object": 2, "state": "berjalan", "evidence": EVIDENCE}
    link.update(over)
    return link


def test_ac1_only_the_valid_link_is_kept_and_drops_are_counted_by_reason():
    from newscrawler.core.link_extractor import validate_links
    reply = [
        _link(),                                   # valid
        _link(relation="merges_with"),             # type outside the list
        _link(relation="director_of"),             # board types are not extracted in v1
        _link(object=4),                           # entity number outside the list
        _link(object=1),                           # subject = object
        _link(state="selesai"),                    # state outside the three
        _link(evidence="Wijaya Karya membeli Pertamina"),   # not in the article
    ]
    kept, drops = validate_links(reply, ENTITIES, ARTICLE)
    assert kept == [_link()]
    assert dict(drops) == {"type": 2, "entity": 1, "self": 1, "state": 1, "evidence": 1}
