"""SYS-335 (#699, ADR-049) frozen unit acceptance tests (AC1 + judge/anchor contract)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from newscrawler.core.person_affiliations import (
    EntityNode,
    MentionInput,
    build_affiliations,
    is_corsec_or_spokesperson_role,
    is_former_role,
)
from newscrawler.core.quote_parser import (
    ArticleQuoteInput,
    EntityCandidate,
    deduplicate_event_quotes,
    extract_article_quotes,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class TestAC1QuoteParserAndFormerGuard:
    """AC1: Indonesian direct/indirect quote verbs, pronoun abstention, is_former guard, 5-gram dedup."""

    def test_explicit_named_speakers_across_all_five_ac1_verbs(self):
        article = (
            '"Kami menargetkan pertumbuhan kredit 12 persen tahun ini," ujar Darmawan Junaidi, '
            'Direktur Utama PT Bank Mandiri Tbk di Jakarta.\n\n'
            'Sementara itu, kata Sunarso, likuiditas perbankan nasional tetap terjaga kuat sepanjang kuartal ketiga.\n\n'
            'Mahendra Siregar menegaskan bahwa OJK terus mengawasi kecukupan modal seluruh bank umum.\n\n'
            'Perry Warjiyo mengungkapkan inflasi inti berada dalam sasaran Bank Indonesia.\n\n'
            'Erick Thohir membantah kabar pergantian mendadak jajaran direksi perseroan.'
        )
        candidates = [
            EntityCandidate(entity_id=101, name="Darmawan Junaidi", entity_type="PERSON", role_text="Direktur Utama PT Bank Mandiri Tbk"),
            EntityCandidate(entity_id=102, name="Sunarso", entity_type="PERSON", role_text="Direktur Utama BRI"),
            EntityCandidate(entity_id=103, name="Mahendra Siregar", entity_type="PERSON", role_text="Ketua Dewan Komisioner OJK"),
            EntityCandidate(entity_id=104, name="Perry Warjiyo", entity_type="PERSON", role_text="Gubernur Bank Indonesia"),
            EntityCandidate(entity_id=105, name="Erick Thohir", entity_type="PERSON", role_text="Menteri BUMN"),
        ]
        quotes = extract_article_quotes(
            ArticleQuoteInput(
                sitemap_id=1001,
                event_id=501,
                text=article,
                published_at=datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc),
                entities=candidates,
            )
        )
        by_speaker = {q.speaker_entity_id: q for q in quotes if q.speaker_entity_id is not None}
        assert 101 in by_speaker and by_speaker[101].quote_verb == "ujar"
        assert 102 in by_speaker and by_speaker[102].quote_verb == "kata"
        assert 103 in by_speaker and by_speaker[103].quote_verb == "tegas"
        assert 104 in by_speaker and by_speaker[104].quote_verb == "ungkap"
        assert 105 in by_speaker and by_speaker[105].quote_verb == "bantah"
        assert all(not q.is_former_speaker for q in by_speaker.values())

    def test_unresolved_pronouns_abstain_with_null_speaker_entity_id(self):
        article = (
            'Rapat pembahasan kinerja dihadiri Darmawan Junaidi dan Mahendra Siregar.\n\n'
            '"Kami masih menunggu hasil audit internal," ujarnya singkat.\n\n'
            '"Semua dokumen sudah diserahkan kepada penyidik," kata beliau usai rapat.\n\n'
            'Pihaknya menegaskan tidak ada transaksi afiliasi yang disembunyikan.\n\n'
            'Ia membantah adanya kebocoran data nasabah di sistem inti perseroan.'
        )
        candidates = [
            EntityCandidate(entity_id=101, name="Darmawan Junaidi", entity_type="PERSON"),
            EntityCandidate(entity_id=103, name="Mahendra Siregar", entity_type="PERSON"),
        ]
        quotes = extract_article_quotes(
            ArticleQuoteInput(
                sitemap_id=1002,
                event_id=502,
                text=article,
                published_at=datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc),
                entities=candidates,
            )
        )
        assert len(quotes) >= 4
        assert all(q.speaker_entity_id is None for q in quotes), (
            f"Unresolved pronouns must abstain (speaker_entity_id=None), got: {quotes}"
        )

    def test_former_titles_set_is_former_true_in_affiliations_and_quotes(self):
        assert is_former_role("mantan Direktur Utama PT Pertamina") is True
        assert is_former_role("eks Komisaris Independen Bank Mandiri") is True
        assert is_former_role("bekas pejabat Kementerian ESDM") is True
        assert is_former_role("eks-Direktur Keuangan Garuda Indonesia") is True
        assert is_former_role("Direktur Utama PT Bank Mandiri Tbk") is False
        assert is_former_role("Corporate Secretary PT Telkom Indonesia Tbk") is False

        assert is_corsec_or_spokesperson_role("Corporate Secretary PT Bank Rakyat Indonesia Tbk") is True
        assert is_corsec_or_spokesperson_role("Juru Bicara OJK") is True
        assert is_corsec_or_spokesperson_role("Sekretaris Perusahaan PT Telkom Indonesia Tbk") is True
        assert is_corsec_or_spokesperson_role("Pengamat Ekonomi") is False

        entities = [
            EntityNode(entity_id=201, name="Karen Agustiawan", entity_type="PERSON"),
            EntityNode(entity_id=202, name="Basuki Tjahaja Purnama", entity_type="PERSON"),
            EntityNode(entity_id=203, name="Ahmad Rizal", entity_type="PERSON"),
            EntityNode(entity_id=301, name="PT Pertamina (Persero)", entity_type="ORGANIZATION"),
        ]
        mentions = [
            MentionInput(sitemap_id=1, entity_id=201, role_text="mantan Direktur Utama PT Pertamina", posted_at=20261218),
            MentionInput(sitemap_id=1, entity_id=301, role_text=None, posted_at=20261218),
            MentionInput(sitemap_id=2, entity_id=202, role_text="eks Komisaris Utama Pertamina", posted_at=20261218),
            MentionInput(sitemap_id=2, entity_id=301, role_text=None, posted_at=20261218),
            MentionInput(sitemap_id=3, entity_id=203, role_text="bekas pejabat Pertamina", posted_at=20261218),
            MentionInput(sitemap_id=3, entity_id=301, role_text=None, posted_at=20261218),
        ]
        affs = build_affiliations(entities=entities, mentions=mentions, comentions=[])
        by_person = {a.person_entity_id: a for a in affs}
        assert by_person[201].is_former is True
        assert by_person[202].is_former is True
        assert by_person[203].is_former is True
        assert all(a.org_entity_id == 301 for a in by_person.values())

        # Quote parser also flags former speaker on the quote row
        article = '"Kontrak LNG tersebut sudah sesuai prosedur saat itu," ujar Karen Agustiawan, mantan Direktur Utama Pertamina.'
        quotes = extract_article_quotes(
            ArticleQuoteInput(
                sitemap_id=1003,
                event_id=503,
                text=article,
                published_at=datetime(2026, 12, 19, 11, 0, tzinfo=timezone.utc),
                entities=[EntityCandidate(entity_id=201, name="Karen Agustiawan", entity_type="PERSON", role_text="mantan Direktur Utama Pertamina")],
            )
        )
        assert len(quotes) == 1
        assert quotes[0].speaker_entity_id == 201
        assert quotes[0].is_former_speaker is True

    def test_duplicate_5gram_quotes_within_event_collapse_to_one_canonical(self):
        candidates = [EntityCandidate(entity_id=101, name="Darmawan Junaidi", entity_type="PERSON")]
        q1 = extract_article_quotes(
            ArticleQuoteInput(
                sitemap_id=2001,
                event_id=900,
                text='"Kami memastikan seluruh dana nasabah aman dan terlindungi secara penuh," ujar Darmawan Junaidi.',
                published_at=datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc),
                entities=candidates,
            )
        )
        q2 = extract_article_quotes(
            ArticleQuoteInput(
                sitemap_id=2002,
                event_id=900,
                text='"Kami memastikan seluruh dana nasabah aman dan terlindungi secara penuh," kata Darmawan Junaidi kepada wartawan.',
                published_at=datetime(2026, 12, 19, 8, 15, tzinfo=timezone.utc),
                entities=candidates,
            )
        )
        q3 = extract_article_quotes(
            ArticleQuoteInput(
                sitemap_id=2003,
                event_id=900,
                text='"Terkait isu tersebut, kami memastikan seluruh dana nasabah aman dan terlindungi," tegas Darmawan Junaidi.',
                published_at=datetime(2026, 12, 19, 8, 30, tzinfo=timezone.utc),
                entities=candidates,
            )
        )
        # Same quote in a DIFFERENT event_id must stay canonical in its own event
        q_other_event = extract_article_quotes(
            ArticleQuoteInput(
                sitemap_id=2004,
                event_id=901,
                text='"Kami memastikan seluruh dana nasabah aman dan terlindungi secara penuh," ujar Darmawan Junaidi.',
                published_at=datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc),
                entities=candidates,
            )
        )
        deduped = deduplicate_event_quotes(q1 + q2 + q3 + q_other_event)
        ev900 = [q for q in deduped if q.event_id == 900]
        ev901 = [q for q in deduped if q.event_id == 901]
        assert len(ev900) == 3
        assert sum(1 for q in ev900 if q.is_canonical_quote) == 1
        assert sum(1 for q in ev900 if not q.is_canonical_quote) == 2
        assert len(ev901) == 1 and ev901[0].is_canonical_quote is True

    def test_single_word_and_homonym_persons_never_produce_affiliations(self):
        entities = [
            EntityNode(entity_id=401, name="Budi", entity_type="PERSON"),
            EntityNode(entity_id=402, name="Budi Santoso", entity_type="PERSON"),
            EntityNode(entity_id=403, name="A.B.", entity_type="PERSON"),
            EntityNode(entity_id=404, name="Kompas.com", entity_type="ORGANIZATION"),
            EntityNode(entity_id=405, name="PT Bank Central Asia Tbk", entity_type="ORGANIZATION"),
            EntityNode(entity_id=406, name="Jahja Setiaatmadja", entity_type="PERSON"),
        ]
        mentions = [
            MentionInput(sitemap_id=10, entity_id=401, role_text="Direktur BCA", posted_at=20261218),
            MentionInput(sitemap_id=10, entity_id=402, role_text="Direktur BCA", posted_at=20261218),
            MentionInput(sitemap_id=10, entity_id=403, role_text="Direktur BCA", posted_at=20261218),
            MentionInput(sitemap_id=10, entity_id=404, role_text=None, posted_at=20261218),
            MentionInput(sitemap_id=10, entity_id=405, role_text=None, posted_at=20261218),
            MentionInput(sitemap_id=10, entity_id=406, role_text="Presiden Direktur PT Bank Central Asia Tbk", posted_at=20261218),
        ]
        affs = build_affiliations(entities=entities, mentions=mentions, comentions=[])
        assert [(a.person_entity_id, a.org_entity_id) for a in affs] == [(406, 405)]


class TestADR035JudgeRegistrationAndAnchors:
    """AC3 contract: judge_panel.py tasks and constructed anchors exist with >=30 anchors (>=10 failing)."""

    @pytest.mark.parametrize(
        "task_name,guide_rel,anchors_rel",
        [
            ("quote_attribution", "data/intel_eval/quote_attribution_guide.md", "data/intel_eval/quote_attribution_anchors.json"),
            ("person_affiliation", "data/intel_eval/person_affiliation_guide.md", "data/intel_eval/person_affiliation_anchors.json"),
        ],
    )
    def test_guide_and_constructed_anchors_meet_adr035_counts(self, task_name, guide_rel, anchors_rel):
        import importlib.util

        jp_path = REPO_ROOT / "scripts" / "judge_panel.py"
        spec = importlib.util.spec_from_file_location("judge_panel_sys335_test", jp_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        assert task_name in mod.jp.TASKS
        guide_path = REPO_ROOT / guide_rel
        anchors_path = REPO_ROOT / anchors_rel
        assert guide_path.exists() and guide_path.stat().st_size > 200
        assert anchors_path.exists()

        rows = json.loads(anchors_path.read_text(encoding="utf-8"))
        assert len(rows) >= 30
        failing = [r for r in rows if r["label"] == "wrong"]
        passing = [r for r in rows if r["label"] == "correct"]
        assert len(failing) >= 10
        assert len(passing) >= 10
        assert len({r["item_id"] for r in rows}) == len(rows)
