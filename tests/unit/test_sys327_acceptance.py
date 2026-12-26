"""SYS-327 (#688): acceptance tests for media-conglomerate group map, story-level SoV, PR-blast classifier, and eval CLI."""
import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from newscrawler.core import judge_panel as jp
from newscrawler.core.extraction_provider import Completion


ROOT = Path(__file__).resolve().parents[2]
MEDIA_GROUPS_PATH = ROOT / "newscrawler" / "core" / "reference" / "media_groups.json"
JUDGE_PANEL_SCRIPT = ROOT / "scripts" / "judge_panel.py"
EVAL_SCRIPT = ROOT / "scripts" / "eval_pr_blast_precision.py"
GUIDE_PATH = ROOT / "data" / "intel_eval" / "pr_blast_guide.md"
ANCHORS_PATH = ROOT / "data" / "intel_eval" / "pr_blast_anchors.json"
WIB = timezone(timedelta(hours=7))


def _load_module(name: str, path: Path):
    assert path.exists(), f"{path} does not exist"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class _FakeJudge:
    def __init__(self, name: str, text: str):
        self.name, self.text, self.priced = name, text, True

    def complete(self, prompt: str):
        return Completion(self.text, 100, 10)


class _FakeCursor:
    def __init__(self, readonly_value: str):
        self.readonly_value = readonly_value
        self.queries = []

    def execute(self, sql: str):
        self.queries.append(sql)

    def fetchone(self):
        return (self.readonly_value,)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeConn:
    def __init__(self, readonly_value: str = "on"):
        self.session_kwargs = None
        self.readonly_value = readonly_value

    def set_session(self, **kwargs):
        self.session_kwargs = kwargs

    def cursor(self):
        return _FakeCursor(self.readonly_value)


def test_ac1_media_groups_map_and_story_level_sov_collapse():
    """AC1: syndicated copy collapses and 3 MNC portals (INEWS, SINDONEWS, IDXCHANNEL) + KONTAN count as 2 distinct media groups."""
    assert MEDIA_GROUPS_PATH.exists(), f"Missing frozen media groups map at {MEDIA_GROUPS_PATH}"
    from newscrawler.core.media_reach import (
        StoryMember,
        compute_story_reach,
        compute_story_sov,
        load_media_groups,
        media_group_of,
    )

    group_map = load_media_groups()
    assert media_group_of("INEWS", group_map) == "MNC"
    assert media_group_of("SINDONEWS", group_map) == "MNC"
    assert media_group_of("IDXCHANNEL", group_map) == "MNC"
    assert media_group_of("OKEZONE", group_map) == "MNC"
    assert media_group_of("DETIK", group_map) == "CT Corp"
    assert media_group_of("CNBC", group_map) == "CT Corp"
    assert media_group_of("CNN", group_map) == "CT Corp"
    assert media_group_of("KOMPAS", group_map) == "KG Media"
    assert media_group_of("KONTAN", group_map) == "KG Media"
    assert media_group_of("TRIBUN", group_map) == "KG Media"
    assert media_group_of("LIPUTAN6", group_map) == "Emtek"
    assert media_group_of("MERDEKA", group_map) == "Emtek"
    assert media_group_of("BERITASATU", group_map) == "B-Universe"
    assert media_group_of("INVESTORID", group_map) == "B-Universe"
    # Unknown portal falls back deterministically to its own normalized name
    assert media_group_of("unlisted_portal", group_map) == "UNLISTED_PORTAL"

    t0 = datetime(2026, 12, 19, 9, 0, tzinfo=WIB)
    members = [
        StoryMember(sitemap_id=101, source="INEWS", canonical_sitemap_id=101, published_at=t0),
        StoryMember(sitemap_id=102, source="SINDONEWS", canonical_sitemap_id=102, published_at=t0 + timedelta(minutes=5)),
        StoryMember(sitemap_id=103, source="IDXCHANNEL", canonical_sitemap_id=103, published_at=t0 + timedelta(minutes=10)),
        StoryMember(sitemap_id=104, source="KONTAN", canonical_sitemap_id=104, published_at=t0 + timedelta(minutes=12)),
        # Syndicated copy of KONTAN (canonical_sitemap_id=104) from another group must collapse before counting groups
        StoryMember(sitemap_id=105, source="DETIK", canonical_sitemap_id=104, published_at=t0 + timedelta(minutes=20)),
    ]

    reach = compute_story_reach(members, media_groups=group_map)
    assert reach.n_raw_articles == 5
    assert reach.n_canonical_articles == 4
    assert reach.n_syndicated_collapsed == 1
    assert reach.n_media_groups == 2
    assert set(reach.media_groups) == {"MNC", "KG Media"}

    # Story-level Share of Voice across two competing entities
    entity_a_stories = [members]  # 2 distinct media groups
    entity_b_stories = [
        [
            StoryMember(sitemap_id=201, source="DETIK", canonical_sitemap_id=201, published_at=t0),
            StoryMember(sitemap_id=202, source="LIPUTAN6", canonical_sitemap_id=202, published_at=t0 + timedelta(minutes=3)),
        ]
    ]  # 2 distinct media groups (CT Corp, Emtek)
    sov = compute_story_sov({"EntityA": entity_a_stories, "EntityB": entity_b_stories}, media_groups=group_map)
    assert sov["EntityA"]["media_group_reach"] == 2
    assert sov["EntityB"]["media_group_reach"] == 2
    assert abs(sov["EntityA"]["share_of_voice"] - 0.5) < 1e-9
    assert abs(sov["EntityB"]["share_of_voice"] - 0.5) < 1e-9


def test_ac2_unit_origin_kind_classifier_rules():
    """AC2 unit check: classifier separates wire, pr_blast, scoop, and organic strictly within ORIGIN_KINDS."""
    from newscrawler.core.media_reach import (
        ORIGIN_KINDS,
        StoryMember,
        classify_event_origin,
        load_media_groups,
    )

    assert set(ORIGIN_KINDS) == {"scoop", "wire", "pr_blast", "organic"}
    group_map = load_media_groups()
    t0 = datetime(2026, 12, 19, 10, 0, tzinfo=WIB)

    pr_body = (
        "Jakarta - PT Nusantara Energi Hijau Tbk resmi meluncurkan program transisi energi bersih "
        "senilai Rp 2,5 triliun untuk membangun pembangkit listrik tenaga surya di lima kawasan industri "
        "nasional sepanjang tahun 2027. Direktur Utama perseroan menyatakan inisiatif ini memperkuat "
        "komitmen dekarbonisasi serta membuka lapangan kerja baru bagi ribuan tenaga lokal di seluruh Indonesia."
    )

    # 1. PR blast: >= 3 portals spanning >= 2 media groups within 15 min and MinHash Jaccard >= 0.55
    pr_members = [
        StoryMember(1, "KONTAN", 1, t0, pr_body, "Nusantara Energi Luncurkan Program Rp 2,5 T"),
        StoryMember(2, "CNBC", 2, t0 + timedelta(minutes=4), pr_body, "Nusantara Energi Luncurkan Program Rp 2,5 T"),
        StoryMember(3, "LIPUTAN6", 3, t0 + timedelta(minutes=11), pr_body, "Nusantara Energi Luncurkan Program Rp 2,5 T"),
    ]
    res_pr = classify_event_origin(pr_members, media_groups=group_map)
    assert res_pr.origin_kind == "pr_blast"

    # 2. ANTARANEWS wire syndication must be classified as 'wire', NEVER 'pr_blast'
    wire_members = [
        StoryMember(10, "ANTARANEWS", 10, t0, pr_body, "Nusantara Energi Luncurkan Program"),
        StoryMember(11, "METROTVNEWS", 11, t0 + timedelta(minutes=3), pr_body, "Nusantara Energi Luncurkan Program"),
        StoryMember(12, "MERDEKA", 12, t0 + timedelta(minutes=7), pr_body, "Nusantara Energi Luncurkan Program"),
    ]
    res_wire = classify_event_origin(wire_members, media_groups=group_map)
    assert res_wire.origin_kind == "wire"

    # 3. Single conglomerate echo ring (3 MNC portals, only 1 media group) must NOT be pr_blast
    mnc_only = [
        StoryMember(20, "INEWS", 20, t0, pr_body, "Echo MNC 1"),
        StoryMember(21, "SINDONEWS", 21, t0 + timedelta(minutes=3), pr_body, "Echo MNC 2"),
        StoryMember(22, "IDXCHANNEL", 22, t0 + timedelta(minutes=6), pr_body, "Echo MNC 3"),
    ]
    res_mnc = classify_event_origin(mnc_only, media_groups=group_map)
    assert res_mnc.origin_kind != "pr_blast"
    assert res_mnc.origin_kind in ORIGIN_KINDS

    # 4. Scoop: single originating portal leads all other media groups by >= 30 min
    scoop_members = [
        StoryMember(30, "KONTAN", 30, t0, "Laporan eksklusif Kontan tentang rencana akuisisi tambang nikel oleh emiten besar.", "Eksklusif Kontan"),
        StoryMember(31, "DETIK", 31, t0 + timedelta(minutes=45), "Detik mengonfirmasi kabar rencana akuisisi tambang nikel tersebut dari manajemen.", "Konfirmasi Detik"),
        StoryMember(32, "LIPUTAN6", 32, t0 + timedelta(minutes=60), "Analis pasar modal menilai aksi korporasi sektor nikel berdampak positif.", "Analisis Liputan6"),
    ]
    res_scoop = classify_event_origin(scoop_members, media_groups=group_map)
    assert res_scoop.origin_kind == "scoop"

    # 5. Organic: multi-outlet within 15 min across >= 2 groups but genuinely distinct bodies (Jaccard < 0.55)
    organic_members = [
        StoryMember(
            40, "KONTAN", 40, t0,
            "Bank Indonesia mempertahankan suku bunga acuan BI Rate di level 5,75 persen dalam rapat dewan gubernur hari ini.",
            "BI Tahan Suku Bunga",
        ),
        StoryMember(
            41, "DETIK", 41, t0 + timedelta(minutes=4),
            "Gubernur Perry Warjiyo menegaskan stabilitas nilai tukar rupiah menjadi prioritas utama otoritas moneter kuartal ini.",
            "Perry Warjiyo Soal Rupiah",
        ),
        StoryMember(
            42, "LIPUTAN6", 42, t0 + timedelta(minutes=8),
            "Pelaku pasar saham menyambut keputusan bank sentral dengan penguatan indeks sektoral perbankan pada sesi siang.",
            "Respons Pasar Saham",
        ),
    ]
    res_org = classify_event_origin(organic_members, media_groups=group_map)
    assert res_org.origin_kind == "organic"


def test_ac3_judge_panel_pr_blast_task_and_eval_dry_run(tmp_path):
    """AC3 offline checks: judge_panel pr_blast registration, >=30 anchors (>=10 failing), readonly guard, and --dry-run."""
    jp_script = _load_module("judge_panel_script_sys327", JUDGE_PANEL_SCRIPT)
    assert "pr_blast" in jp.TASKS, "scripts/judge_panel.py did not register 'pr_blast' task"
    task = jp.TASKS["pr_blast"]
    assert task.labels == ("correct", "wrong")
    assert task.failing == "wrong"
    assert task.guide == "data/intel_eval/pr_blast_guide.md"
    assert GUIDE_PATH.exists(), f"{GUIDE_PATH} does not exist"
    assert ANCHORS_PATH.exists(), f"{ANCHORS_PATH} does not exist"

    # Strict-AND panel combination
    for a, b in (("correct", "wrong"), ("wrong", "correct"), ("correct", "unsure"), ("correct", None)):
        assert jp.combine(task, {"deepseek": a, "glm": b}).label == "wrong"
    assert jp.combine(task, {"deepseek": "correct", "glm": "correct"}).label == "correct"

    anchor_items, anchors = jp_script.pr_blast_anchors()
    assert len(anchors) >= jp.MIN_ANCHORS
    failing = [a for a in anchors if a.label == task.failing]
    passing = [a for a in anchors if a.label == "correct"]
    assert len(failing) >= jp.MIN_FAILING_ANCHORS
    assert len(passing) >= jp.MIN_FAILING_ANCHORS
    assert all(a.labeller == "constructed" for a in anchors)
    assert set(anchor_items) == {a.item_id for a in anchors}

    # Eval script safety guards + deterministic --dry-run at $0
    eval_mod = _load_module("eval_pr_blast_sys327", EVAL_SCRIPT)
    fake_ok = _FakeConn("on")
    eval_mod.enforce_readonly_connection(fake_ok)
    assert fake_ok.session_kwargs == {"readonly": True, "autocommit": True}

    fake_bad = _FakeConn("off")
    try:
        eval_mod.enforce_readonly_connection(fake_bad)
        raise AssertionError("enforce_readonly_connection must fail when transaction_read_only != 'on'")
    except RuntimeError:
        pass

    fixtures = [
        {
            "event_id": 9000 + i,
            "origin_kind": "pr_blast",
            "n_portals": 3,
            "n_media_groups": 3,
            "burst_span_minutes": 6.5,
            "min_pair_jaccard": 0.78,
            "members": [
                {"source": "KONTAN", "media_group": "KG Media", "published_at": "2026-12-19T09:00:00+07:00", "headline": f"Rilis Korporasi {i}", "lead": f"Siaran pers resmi perseroan {i}."},
                {"source": "CNBC", "media_group": "CT Corp", "published_at": "2026-12-19T09:03:00+07:00", "headline": f"Rilis Korporasi {i}", "lead": f"Siaran pers resmi perseroan {i}."},
                {"source": "LIPUTAN6", "media_group": "Emtek", "published_at": "2026-12-19T09:06:00+07:00", "headline": f"Rilis Korporasi {i}", "lead": f"Siaran pers resmi perseroan {i}."},
            ],
        }
        for i in range(10)
    ]
    fx_path = tmp_path / "pr_blast_fixtures.json"
    fx_path.write_text(json.dumps(fixtures), encoding="utf-8")
    proc = subprocess.run(
        [
            sys.executable,
            str(EVAL_SCRIPT),
            "--dry-run",
            "--seed",
            "20261219",
            "--sample",
            "5",
            "--fixtures",
            str(fx_path),
        ],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, f"dry-run failed: stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "DRY-RUN OK" in proc.stdout
    assert "spend=$0.0000" in proc.stdout
