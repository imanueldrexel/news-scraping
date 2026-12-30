"""SYS-335 Dev Round 2 (#699 / blocker #799): `person_affiliation` precision regressions. No DB, no LLM."""
from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

from newscrawler.core.person_affiliations import ComentionInput, EntityNode, MentionInput, build_affiliations

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _script(name):
    spec = importlib.util.spec_from_file_location(f"{name}_sys335_r2", REPO_ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclass() looks the module up
    spec.loader.exec_module(mod)
    return mod


def _build(person, role, *orgs, comention=False):
    """One article: `person` with `role`, plus `orgs` as names or (name, ticker) mentioned in it."""
    ents = [EntityNode(1, person, "PERSON")]
    mentions = [] if role is None else [MentionInput(10, 1, role, 20261201)]
    cms = []
    for i, org in enumerate(orgs, start=2):
        name, ticker = org if isinstance(org, tuple) else (org, None)
        ents.append(EntityNode(i, name, "ORGANIZATION", ticker))
        mentions.append(MentionInput(10, i, None, 20261201))
        if comention:
            cms.append(ComentionInput(1, i, 12, 0.77))
    return build_affiliations(entities=ents, mentions=mentions, comentions=cms)


def _pairs(*args, **kwargs):
    return [(a.org_entity_id, a.is_former, a.role_label) for a in _build(*args, **kwargs)]


# The four QA repros of #799, verbatim in shape.

def test_comention_with_no_role_evidence_is_not_an_affiliation():
    assert _build("Syahrul Yasin Limpo", None, "Ditreskrimsus Polda Metro Jaya", comention=True) == []


def test_generic_title_is_not_attached_to_a_co_mentioned_ministry():
    assert _build("Prabowo Subianto", "Presiden", "Kementerian Kesehatan") == []


def test_role_naming_polda_metro_jaya_is_not_attached_to_metro_tv():
    assert _build("Budi Hermanto", "Kabid Humas Polda Metro Jaya", "Metro TV") == []


def test_current_office_is_not_former_because_an_older_title_is():
    got = _build("Prabowo Subianto", "Presiden / mantan Ketua Umum HKTI", "Sekretariat Presiden")
    assert [a for a in got if a.is_former] == []


# Listed-issuer forms: ticker, verified alias, English-style title.

@pytest.mark.parametrize(
    "role,org",
    [
        ("Corporate Secretary GEMS", ("PT Golden Energy Mines Tbk", "GEMS")),
        ("SEVP BTN", ("PT Bank Tabungan Negara (Persero) Tbk", "BBTN")),
        ("Digital Strategy Head BTN", ("PT Bank Tabungan Negara (Persero) Tbk", "BBTN")),
        ("Direktur Utama Telkom Indonesia", ("PT Telekomunikasi Indonesia Tbk", "TLKM")),
    ],
)
def test_listed_issuer_ticker_alias_and_english_titles_match(role, org):
    assert _pairs("Sudarmanto Wijaya", role, org) == [(2, False, role)]


def test_lower_case_ticker_word_is_not_a_ticker():
    assert _build("Sudarmanto Wijaya", "Pengamat gems industri", ("PT Golden Energy Mines Tbk", "GEMS")) == []


@pytest.mark.parametrize(
    "role,subsidiary",
    [
        ("Direktur Utama Bank Mandiri Taspen", "PT Bank Mandiri Taspen"),
        ("Direktur Utama PT Bank Syariah Nasional Sejahtera", "PT Bank Syariah Nasional Sejahtera"),
    ],
)
def test_longer_company_name_in_the_clause_is_a_subsidiary(role, subsidiary):
    parent = " ".join(subsidiary.split()[:-1])
    ents = [
        EntityNode(1, "Sudarmanto Wijaya", "PERSON"),
        EntityNode(2, parent + " Tbk", "ORGANIZATION"),
        EntityNode(3, subsidiary, "ORGANIZATION"),
    ]
    mentions = [MentionInput(10, 1, role, 20261201), MentionInput(10, 2, None, 20261201)]
    assert build_affiliations(entities=ents, mentions=mentions) == []


def test_bracketed_own_acronym_is_not_a_subsidiary():
    ents = [
        EntityNode(1, "Sudarmanto Wijaya", "PERSON"),
        EntityNode(2, "Bursa Efek Indonesia", "ORGANIZATION"),
        EntityNode(3, "PT Bursa Efek Indonesia (BEI)", "ORGANIZATION"),  # known company, not in this article
    ]
    mentions = [MentionInput(10, 1, "Direktur Bursa Efek Indonesia (BEI)", 20261201), MentionInput(10, 2, None, 20261201)]
    assert [a.org_entity_id for a in build_affiliations(entities=ents, mentions=mentions)] == [2]


# Clauses.

def test_former_marker_carries_over_dan_and_stores_the_matched_clause():
    got = _pairs("Sudarmanto Wijaya", "Mantan direksi dan komisaris Pertamina", "PT Pertamina (Persero)")
    assert got == [(2, True, "komisaris Pertamina")]


def test_current_clause_beside_a_former_one_keeps_its_own_label():
    got = _pairs(
        "Sudarmanto Wijaya",
        "Komisaris Utama Pertamina, mantan Menteri Perdagangan",
        "PT Pertamina (Persero)",
        "Kementerian Perdagangan",
    )
    assert got == [(2, False, "Komisaris Utama Pertamina"), (3, True, "mantan Menteri Perdagangan")]


def test_bekas_inside_an_organisation_name_is_not_former():
    got = _pairs("Sudarmanto Wijaya", "Ketua Asosiasi Mobil Bekas", "Asosiasi Mobil Bekas")
    assert got == [(2, False, "Ketua Asosiasi Mobil Bekas")]


def test_foreign_ministry_does_not_match_the_indonesian_one():
    assert _build("Bezalel Smotrich", "Menteri Keuangan Israel", "Kementerian Keuangan") == []


def test_office_title_implies_its_institution():
    assert _pairs("Sudarmanto Wijaya", "Kapolres Bogor", "Polres Bogor") == [(2, False, "Kapolres Bogor")]


@pytest.mark.parametrize(
    "role",
    [
        "tersangka kasus korupsi Pertamina",
        "kuasa hukum Pertamina",
        "penasihat hukum Pertamina",
        "korban PHK Pertamina",
        "calon Direktur Pertamina",
        "pemegang saham Pertamina",
        "pemilik saham Pertamina",
        "anggota keluarga karyawan Pertamina",
    ],
)
def test_non_office_roles_are_not_affiliations(role):
    assert _build("Sudarmanto Wijaya", role, "PT Pertamina (Persero)") == []


@pytest.mark.parametrize("name", ["Istri penggugat", "Kapolda Riau", "FEF alias FA", "seorang warga"])
def test_descriptors_offices_and_aliases_are_not_persons(name):
    assert _build(name, "Direktur Utama Pertamina", "PT Pertamina (Persero)") == []


# Evaluator evidence.

_ARTICLE = (
    "Laba perseroan naik pada kuartal ketiga. "
    "Sudarmanto Wijaya hadir dalam rapat. "
    "Direktur Utama PT Pertamina, Sudarmanto Wijaya, menyampaikan rencana investasi baru. "
    "Analis menilai prospeknya baik."
)


def test_evidence_excerpt_is_the_article_sentence_naming_the_person():
    ev = _script("eval_quotes_affiliations")
    got = ev.select_evidence_excerpts(
        [("Rencana Pertamina", _ARTICLE)], "Sudarmanto Wijaya", "Direktur Utama PT Pertamina"
    )
    assert got == [
        "Rencana Pertamina -- Direktur Utama PT Pertamina, Sudarmanto Wijaya, menyampaikan rencana investasi baru."
    ]


def test_evidence_excerpt_falls_back_to_headline_and_never_quotes_the_role_label():
    ev = _script("eval_quotes_affiliations")
    got = ev.select_evidence_excerpts(
        [("Rencana Pertamina", "Tidak ada nama di sini. Sama sekali tidak.")],
        "Sudarmanto Wijaya",
        "Direktur Utama PT Pertamina",
    )
    assert got == ["Rencana Pertamina"]


def test_evidence_excerpts_are_truncated_and_capped_at_three():
    ev = _script("eval_quotes_affiliations")
    long_text = "Dr. Sudarmanto Wijaya " + "menjelaskan rencana " * 60 + "."
    got = ev.select_evidence_excerpts([("H%d" % i, long_text) for i in range(5)], "Sudarmanto Wijaya", "Direktur")
    assert len(got) == 3
    assert all(len(x.split(" -- ", 1)[1]) <= 400 for x in got)


def test_item_id_changes_with_role_label_and_excerpts():
    ev = _script("eval_quotes_affiliations")
    base = ev.affiliation_item_id(1, 2, False, "Direktur", ["a -- b"])
    assert base.startswith("aff|1|2|A|")
    assert base == ev.affiliation_item_id(1, 2, False, "Direktur", ["a -- b"])
    assert base != ev.affiliation_item_id(1, 2, False, "Komisaris", ["a -- b"])
    assert base != ev.affiliation_item_id(1, 2, False, "Direktur", ["a -- c"])


class _SampleCursor:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        s = " ".join(sql.split()).upper()
        self._one, self._rows = None, []
        if "INFORMATION_SCHEMA.COLUMNS" in s:
            self._one = (True,)
        elif "EXTRACTED_TEXT" in s:
            self._rows = [(10, "Rencana Pertamina", _ARTICLE, "Direktur Utama PT Pertamina")]
        elif "FROM ENTITIES" in s:
            self._rows = [
                (1, "Sudarmanto Wijaya", "PERSON", None, None),
                (2, "PT Pertamina (Persero)", "ORGANIZATION", None, None),
            ]
        elif "FROM ENTITY_MENTIONS" in s:
            self._rows = [(10, 1, "Direktur Utama PT Pertamina", 20261201), (10, 2, None, 20261201)]

    def fetchone(self):
        return self._one

    def fetchall(self):
        return list(self._rows)


def test_sampled_affiliation_items_carry_article_sentences():
    ev = _script("eval_quotes_affiliations")

    class Conn:
        def cursor(self):
            return _SampleCursor()

    items, stats = ev.sample_live_affiliations_readonly(Conn(), sample_size=5, seed=1)
    assert stats["sampled_affiliations"] == 1
    excerpts = items[0]["evidence_excerpts"]
    assert excerpts == [
        "Rencana Pertamina -- Direktur Utama PT Pertamina, Sudarmanto Wijaya, menyampaikan rencana investasi baru."
    ]
    assert items[0]["item_id"] == ev.affiliation_item_id(1, 2, False, "Direktur Utama PT Pertamina", excerpts)


# --rebuild.

class _RebuildCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        s = " ".join(sql.split()).upper()
        self._one, self._rows = None, []
        if s.startswith("DELETE") or s.startswith("INSERT"):
            self.conn.writes.append(s.split()[0])
            if s.startswith("INSERT") and self.conn.fail_insert:
                raise RuntimeError("insert failed")
        elif "INFORMATION_SCHEMA.COLUMNS" in s:
            self._one = (True,)
        elif "FROM ENTITIES" in s:
            self._rows = [
                (1, "Sudarmanto Wijaya", "PERSON", None, None),
                (2, "PT Pertamina (Persero)", "ORGANIZATION", None, None),
            ]
        elif "FROM ENTITY_MENTIONS" in s and "FROM ARTICLES" not in s:
            self._rows = [(10, 1, "Direktur Utama PT Pertamina", 20261201), (10, 2, None, 20261201)]

    def fetchone(self):
        return self._one

    def fetchall(self):
        return list(self._rows)


class _RebuildConn:
    def __init__(self, fail_insert=False):
        self.writes, self.commits, self.rollbacks = [], 0, 0
        self.fail_insert = fail_insert

    def cursor(self):
        return _RebuildCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def test_rebuild_replaces_the_table_in_one_transaction():
    mod = _script("build_affiliations_quotes")
    conn = _RebuildConn()
    stats = mod.run_rebuild(conn, since_posted_at=20261213, min_rows=1)
    assert conn.writes == ["DELETE", "INSERT"]
    assert (conn.commits, conn.rollbacks) == (1, 0)
    assert stats.affiliations_upserted == 1


def test_rebuild_below_floor_deletes_nothing():
    mod = _script("build_affiliations_quotes")
    conn = _RebuildConn()
    with pytest.raises(mod.RebuildFloorError):
        mod.run_rebuild(conn, since_posted_at=20261213, min_rows=2)
    assert conn.writes == []
    assert (conn.commits, conn.rollbacks) == (0, 1)


def test_rebuild_rolls_back_on_error():
    mod = _script("build_affiliations_quotes")
    conn = _RebuildConn(fail_insert=True)
    with pytest.raises(RuntimeError, match="insert failed"):
        mod.run_rebuild(conn, since_posted_at=20261213, min_rows=1)
    assert (conn.commits, conn.rollbacks) == (0, 1)


def test_rebuild_dry_run_writes_nothing():
    mod = _script("build_affiliations_quotes")
    conn = _RebuildConn()
    mod.run_rebuild(conn, since_posted_at=20261213, min_rows=1, dry_run=True)
    assert conn.writes == [] and conn.commits == 0


def test_rebuild_cli_requires_a_quote_window_and_has_a_floor():
    mod = _script("build_affiliations_quotes")
    args = mod.build_arg_parser().parse_args(["--rebuild"])
    assert args.rebuild is True and args.min_rows == 8000
    with pytest.raises(SystemExit):
        mod.main(["--rebuild"])
