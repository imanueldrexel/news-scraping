"""DBT-86 (#469) acceptance: the deterministic fallback's per-section cap is guarded."""
import newscrawler.core.newsletter_edition as ne
from tests.unit.test_newsletter_edition import D, _Editor, _sections

# One section (Pasar) holds the 4 highest-portal stories; the rest are small, so without the cap the
# fallback would fill its six picks from Pasar after the two reserved non-finance stories.
CROWDED = [("markets", [("m1", 20), ("m2", 19), ("m3", 18), ("m4", 17)]),
           ("macro_policy", [("p1", 3)]),
           ("corporate", [("c1", 3)]),
           ("politics_government", [("g1", 3)]),
           ("law_crime", [("l1", 3)])]


def test_ac1_the_fallback_takes_at_most_max_per_section_from_one_section():
    cands = ne.candidates(_sections(CROWDED))
    choice, fallback, _ = ne.choose(_Editor("x", "y"), cands, D)
    by_id = {c.id: c for c in cands}
    assert fallback is True
    in_markets = [i for i in choice.utama if by_id[i].topic == "markets"]
    assert len(in_markets) == ne.POLICY_TODAY.max_per_section
