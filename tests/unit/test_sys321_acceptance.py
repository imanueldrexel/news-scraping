"""SYS-321 (#681, ADR-041) acceptance tests (unit): Batch 2 hub canonicalisation safety guards,
hub grouping, and dry-run audit gate logic."""
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

from newscrawler.core import judge_panel as jp
from newscrawler.core.entity_merge_rules import Entity
from newscrawler.core.entity_normalizer import EntityNormalizer

ROOT = Path(__file__).resolve().parents[2]
_normalize = EntityNormalizer().normalize


def _ent(entity_id: int, name: str, entity_type: str = "ORGANIZATION", ticker=None, mentions: int = 10) -> Entity:
    return Entity(entity_id, name, _normalize(name), entity_type, ticker, mentions)


def _load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ac2_zero_global_single_word_and_zero_prabowo_listyo_cross_merges():
    from newscrawler.core.batch2_hubs import build_batch2_hub_plan

    entities = [
        _ent(1, "Prabowo", "PERSON", mentions=500),
        _ent(2, "Prabowo Subianto", "PERSON", mentions=2000),
        _ent(3, "Listyo Sigit Prabowo", "PERSON", mentions=400),
        _ent(4, "Budi", "PERSON", mentions=300),
        _ent(5, "Budi Santoso", "PERSON", mentions=250),
        _ent(6, "Budi Gunawan", "PERSON", mentions=150),
        _ent(7, "Isam", "PERSON", mentions=4),
        _ent(8, "Andi Syamsuddin Arsyad", "PERSON", mentions=445),
        _ent(9, "Haji Isam", "PERSON", mentions=258),
        _ent(10, "H Isam", "PERSON", mentions=24),
        _ent(11, "Putri Haji Isam", "PERSON", mentions=5),
        _ent(12, "Grup Haji Isam", "ORGANIZATION", mentions=5),
        _ent(13, "Wisma Danantara", "LOCATION", mentions=168),
        _ent(14, "Danantara", "ORGANIZATION", mentions=2796),
        _ent(15, "Danantara Indonesia", "ORGANIZATION", mentions=2243),
        _ent(16, "Danantara Monitor", "ORGANIZATION", mentions=8),
    ]

    groups = build_batch2_hub_plan(entities)
    merged_entities = [m for g in groups for m in g.merged]
    all_grouped = [e for g in groups for e in ([g.survivor] + list(g.merged))]

    assert all(e.entity_type != "LOCATION" for e in all_grouped)
    assert all(
        not (e.entity_type == "PERSON" and len(e.normalized_name.split()) < 2)
        for e in all_grouped
    )
    forbidden_ids = {1, 2, 3, 4, 5, 6, 7, 11, 12, 13, 16}
    assert not any(e.entity_id in forbidden_ids for e in all_grouped)
    assert not any(
        {"prabowo subianto", "listyo sigit prabowo"} <= {e.normalized_name for e in ([g.survivor] + list(g.merged))}
        for g in groups
    )
    assert {m.entity_id for m in merged_entities} == {9, 10, 15}


def test_ac2_four_target_hubs_group_cleanly_and_exclude_distinct_entities():
    from newscrawler.core.batch2_hubs import TARGET_HUB_KEYS, build_batch2_hub_plan

    entities = [
        _ent(815, "Danantara", "ORGANIZATION", mentions=2796),
        _ent(2850, "Danantara Indonesia", "ORGANIZATION", mentions=2243),
        _ent(5166, "Badan Pengelola Investasi Daya Anagata Nusantara (BPI Danantara)", "ORGANIZATION", mentions=342),
        _ent(808, "Badan Pengelola Investasi (BPI) Danantara", "ORGANIZATION", mentions=310),
        _ent(1597, "Danantara Asset Management", "ORGANIZATION", mentions=160),
        _ent(21223, "PT Danantara Investment Management (DIM)", "ORGANIZATION", mentions=274),
        _ent(703297, "Danantara Monitor", "ORGANIZATION", mentions=8),
        _ent(9695, "Wisma Danantara", "LOCATION", mentions=168),
        _ent(289, "Andi Syamsuddin Arsyad", "PERSON", mentions=445),
        _ent(6195, "Haji Isam", "PERSON", mentions=258),
        _ent(336629, "Andi Syamsuddin Arsyad (Haji Isam)", "PERSON", mentions=42),
        _ent(28981, "Isam", "PERSON", mentions=4),
        _ent(45932, "Putri Haji Isam", "PERSON", mentions=1),
        _ent(845730, "Grup Haji Isam", "ORGANIZATION", mentions=1),
        _ent(1877, "Kementerian Agraria dan Tata Ruang/Badan Pertanahan Nasional (ATR/BPN)", "ORGANIZATION", mentions=1332),
        _ent(2289, "Kementerian ATR/BPN", "ORGANIZATION", mentions=749),
        _ent(46278, "Kementerian Agraria dan Tata Ruang", "ORGANIZATION", mentions=30),
        _ent(96547, "Kantor Wilayah ATR/BPN Jawa Barat", "ORGANIZATION", mentions=25),
        _ent(180961, "Kanwil ATR/BPN Jawa Timur", "ORGANIZATION", mentions=2),
        _ent(207875, "Kantor Kementerian ATR/BPN", "LOCATION", mentions=4),
        _ent(1747, "Trimegah Sekuritas Indonesia", "ORGANIZATION", mentions=47),
        _ent(8837, "PT Trimegah Sekuritas Indonesia Tbk", "ORGANIZATION", mentions=42),
        _ent(571814, "Trimegah Sekuritas Indonesia T", "ORGANIZATION", ticker="TRIM", mentions=38),
        _ent(6198, "Trimegah Sekuritas", "ORGANIZATION", mentions=30),
        _ent(1884, "PT Trimegah Bangun Persada Tbk", "ORGANIZATION", ticker="NCKL", mentions=132),
        _ent(710, "PT Trimegah Karya Pratama Tbk", "ORGANIZATION", ticker="UVCR", mentions=48),
        _ent(22907, "Trimegah Asset Management", "ORGANIZATION", mentions=8),
        _ent(58830, "Trimegah", "ORGANIZATION", mentions=2),
    ]

    groups = build_batch2_hub_plan(entities)
    by_hub = {g.hub_key: g for g in groups}

    assert set(by_hub) == set(TARGET_HUB_KEYS)
    assert by_hub["danantara"].survivor.entity_id == 815
    assert {m.entity_id for m in by_hub["danantara"].merged} == {2850, 5166, 808}

    assert by_hub["haji_isam"].survivor.entity_id == 289
    assert {m.entity_id for m in by_hub["haji_isam"].merged} == {6195, 336629}

    assert by_hub["kementerian_atr_bpn"].survivor.entity_id == 1877
    assert {m.entity_id for m in by_hub["kementerian_atr_bpn"].merged} == {2289, 46278}

    assert by_hub["trim"].canonical_ticker == "TRIM"
    assert by_hub["trim"].survivor.entity_id in {1747, 8837}
    assert 571814 in {m.entity_id for m in by_hub["trim"].merged}
    trim_ids = {by_hub["trim"].survivor.entity_id} | {m.entity_id for m in by_hub["trim"].merged}
    assert trim_ids == {1747, 8837, 571814, 6198}


def test_ac3_judge_panel_batch2_dry_run_wilson_and_hub_check(monkeypatch, capsys):
    jp_script = _load_script("judge_panel")

    anchors = [jp.Anchor(f"a{i}", "correct" if i < 20 else "wrong", "delegate") for i in range(30)]
    anchor_items = {a.item_id: {"entity_type": "ORGANIZATION", "a": "A", "a_mentions": 10, "a_headlines": [], "b": "B", "b_mentions": 5, "b_headlines": []} for a in anchors}
    planned_merges = {
        "815<-2850": (None, {"hub_key": "danantara", "entity_type": "ORGANIZATION", "a": "Danantara", "a_mentions": 100, "a_headlines": [], "b": "Danantara Indonesia", "b_mentions": 50, "b_headlines": []}),
        "289<-6195": (None, {"hub_key": "haji_isam", "entity_type": "PERSON", "a": "Andi Syamsuddin Arsyad", "a_mentions": 100, "a_headlines": [], "b": "Haji Isam", "b_mentions": 50, "b_headlines": []}),
        "1877<-2289": (None, {"hub_key": "kementerian_atr_bpn", "entity_type": "ORGANIZATION", "a": "Kementerian Agraria dan Tata Ruang/Badan Pertanahan Nasional (ATR/BPN)", "a_mentions": 100, "a_headlines": [], "b": "Kementerian ATR/BPN", "b_mentions": 50, "b_headlines": []}),
        "1747<-571814": (None, {"hub_key": "trim", "entity_type": "ORGANIZATION", "a": "Trimegah Sekuritas Indonesia", "a_mentions": 47, "a_headlines": [], "b": "Trimegah Sekuritas Indonesia T", "b_mentions": 38, "b_headlines": []}),
    }

    fake_panel = MagicMock()
    fake_panel.task = jp.MERGE
    fake_panel.spent = 0.0123

    def _fake_judge(item, key=""):
        for a in anchors:
            if a.item_id == key:
                return jp.Verdict(a.label, "anchor")
        return jp.Verdict("correct", "same entity")

    fake_panel.judge.side_effect = _fake_judge

    class _FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    fake_client = MagicMock()
    fake_client.get_session.return_value = _FakeSession()

    monkeypatch.setattr(jp_script, "_readonly_batch2_audit_inputs", lambda client: (anchor_items, anchors, planned_merges, {"danantara": 815, "haji_isam": 289, "kementerian_atr_bpn": 1877, "trim": 1747}, []))

    rc = jp_script.prune(fake_panel, fake_client, "batch2_hubs", dry_run=True)
    out = capsys.readouterr().out
    assert rc == 0
    assert "wilson_lb" in out.lower() or "wilson lb" in out.lower()
    assert "would undo 0" in out
    assert "batch2_hubs" in out
