"""Unit tests for newsletter_relevance (SYS-308)."""
import newscrawler.core.newsletter_edition as ne
import newscrawler.core.newsletter_relevance as rel
from newscrawler.core.newsletter_generator import Story
from newscrawler.core.story_summary import StorySummary


def _cand(topic, judul, portals, *, inti="", sekilas="", guaranteed=False):
    summary = StorySummary(judul, inti or judul, [], "", sekilas or judul, [0], [])
    cluster = Story(summary=summary, outlets=[f"S{i}" for i in range(portals)], headline=judul)
    return ne.Candidate(1, topic, cluster, guaranteed=guaranteed)


def test_topic_sets_and_defaults():
    assert "markets" in rel.EDITION_TOPICS_CORE
    assert "tech_science" in rel.EDITION_TOPICS_CORE
    assert rel.EDITION_TOPICS_SECONDARY == frozenset({"law_crime", "disaster_accident", "health_education", "other_news"})
    assert rel.EDITION_TOPICS_CORE.isdisjoint(rel.EDITION_TOPICS_SECONDARY)
    assert rel.SECONDARY_MIN_PORTALS >= 3
    assert rel.SEKILAS_MIN_PORTALS == 2


def test_pr_fluff_detects_surveys_awards_and_csr_only_without_material_business():
    assert rel.is_pr_fluff("PSL raih CSI 4,42 kategori Sangat Puas pada Survei Kepuasan Pelanggan 2026")
    assert rel.is_pr_fluff("Bank X borong penghargaan Best Bank Award 2026")
    assert rel.is_pr_fluff("PT ABC gelar bakti sosial CSR donor darah di Surabaya")
    assert not rel.is_pr_fluff("Bank Mandiri raih penghargaan dan catat laba bersih Rp12 triliun")
    assert not rel.is_pr_fluff("PSL garap kawasan berikat 25 hektare dengan investasi Rp500 miliar")


def test_secondary_topic_requires_national_anchor_or_high_portal_threshold():
    local_crime = _cand("law_crime", "Empat ABH kasus kematian Silva dilimpahkan ke Kejari Malang", 6)
    national_crime = _cand("law_crime", "KPK tetapkan tersangka kasus suap kementerian", 5)
    massive_disaster = _cand("disaster_accident", "Banjir besar merendam tiga kabupaten", 8)
    low_health = _cand("health_education", "Tunggakan SPP siswa SMK Pelita 1 Depok", 1)

    assert not rel.edition_eligible(local_crime)
    assert rel.edition_eligible(national_crime)
    assert rel.edition_eligible(massive_disaster)
    assert not rel.edition_eligible(low_health)


def test_core_sekilas_portal_floor_respects_guaranteed():
    one_portal = _cand("corporate", "Emiten X buka cabang baru", 1, guaranteed=False)
    one_portal_guaranteed = _cand("corporate", "Emiten X buka cabang baru", 1, guaranteed=True)
    two_portals = _cand("corporate", "Emiten X buka cabang baru", 2, guaranteed=False)

    assert rel.edition_eligible(one_portal, for_sekilas=False)
    assert not rel.edition_eligible(one_portal, for_sekilas=True)
    assert rel.edition_eligible(one_portal_guaranteed, for_sekilas=True)
    assert rel.edition_eligible(two_portals, for_sekilas=True)
