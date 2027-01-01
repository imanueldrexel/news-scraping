"""DBT-76 (#348): typed Story dataclass replacing untyped cluster dicts in the newsletter plan."""
import importlib.util
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import newscrawler.core.newsletter_generator as ng
import newscrawler.core.story_summary as ss
from tests.unit.newsletter_fakes import FakeNewsroom

ROOT = Path(__file__).resolve().parent.parent.parent
DAY = date(2026, 9, 29)
BEFORE_SHA = "13fbb240cdcb2ffa172c9a397fd92311f2b6896d"


def _load_module_from_source(src: str, mod_name: str, origin: str):
    spec = importlib.util.spec_from_loader(mod_name, loader=None)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    exec(compile(src, origin, "exec"), mod.__dict__)
    return mod


def _load_git_module(sha: str, rel_path: str, mod_name: str):
    src = subprocess.check_output(["git", "show", f"{sha}:{rel_path}"], cwd=ROOT, text=True, encoding="utf-8")
    return _load_module_from_source(src, mod_name, f"{sha}:{rel_path}")


def _fixture_day(n_clusters: int) -> list:
    sources = ("KONTAN", "KOMPAS", "DETIK")
    topics = ng.SECTION_ORDER
    arts = []
    for c in range(n_clusters):
        topic = topics[c % len(topics)]
        for k, src in enumerate(sources):
            sid = 10 * c + k + 1
            arts.append({
                "sitemap_id": sid,
                "headline": f"Berita {topic} klaster {c} versi {k}",
                "source": src,
                "category": "news",
                "link": f"http://{src.lower()}.example/{sid}",
                "posted_at": 20260929,
                "topic": topic,
                "l1_text": f"Isi berita {topic} klaster {c} oleh {src}.",
                "_cluster": c,
            })
    return arts


def _valid_editor(prompt: str) -> str:
    topic_by_name = {v: k for k, v in ng.copy.SECTION_NAMES.items()}
    block = prompt.split("KANDIDAT\n", 1)[1]
    cands = []
    for line in block.strip().splitlines():
        parts = [p.strip() for p in line.split("|", 4)]
        cid = int(parts[0])
        topic = topic_by_name[parts[1]]
        cands.append((cid, topic, topic in ng.TOPICS_FINANCE))
    if len(cands) <= 3:
        utama = [cid for cid, _, _ in cands]
    else:
        non_fin = [cid for cid, _, fin in cands if not fin][:2]
        fin = [cid for cid, _, f in cands if f][: 6 - len(non_fin)]
        utama = fin + non_fin
    sixty = [{"id": cid, "kalimat": "Ringkasan singkat berita utama hari ini."} for cid in utama[:3]]
    return json.dumps({"duplikat": [], "utama": utama, "ringkas_60_detik": sixty})


def _run_generator(mod_ng, monkeypatch, out_dir: Path, arts: list, summarizer):
    ds = MagicMock()
    ds.save_digest.return_value = 1
    ds.get_articles_for_date.return_value = arts
    ds.get_group_news_rows.return_value = {"edges": [], "tickers": {}, "mentions": []}
    ds.get_recent_editions.return_value = []
    gen = mod_ng.NewsletterGenerator(ds, summarizer=summarizer, embed_documents=lambda t: [[0.0, 1.0]] * len(t))
    monkeypatch.setattr(mod_ng, "NEWSLETTER_ARCS", False)
    monkeypatch.setattr(mod_ng, "NEWSLETTER_MAX_CLUSTERS_PER_TOPIC", 100)
    monkeypatch.setattr(mod_ng, "NEWSLETTER_MIN_CLUSTER_SIZE", 2)
    monkeypatch.setattr(gen, "_cluster", lambda vectors: [int(v[0]) for v in vectors])
    monkeypatch.setattr(gen, "_merge_across_sections", lambda entries, vectors: entries)
    monkeypatch.setattr(gen, "_encode", lambda texts: [[a["_cluster"]] for a in arts])
    path = gen.generate(DAY, digests_dir=str(out_dir))
    return path, ds


@pytest.mark.parametrize("n_clusters", [1, 3, 8, 14])
@pytest.mark.parametrize("mode", ["valid", "refused_fallback"])
def test_ac1_eight_fixture_days_byte_identical_before_after(monkeypatch, tmp_path, n_clusters, mode):
    assert hasattr(ng, "Story"), "newsletter_generator.Story dataclass is required"
    temp_mods = ("_dbt76_old_sg", "_dbt76_old_ne", "_dbt76_old_ng")
    try:
        old_sg = _load_git_module(BEFORE_SHA, "newscrawler/core/story_grouping.py", "_dbt76_old_sg")
        old_ne = _load_git_module(BEFORE_SHA, "newscrawler/core/newsletter_edition.py", "_dbt76_old_ne")
        old_ng = _load_git_module(BEFORE_SHA, "newscrawler/core/newsletter_generator.py", "_dbt76_old_ng")
        old_ng.newsletter_edition = old_ne
        old_ng.group_clusters = old_sg.group_clusters
        old_ng.pick_shown = old_sg.pick_shown

        arts = _fixture_day(n_clusters)
        make_llm = (
            (lambda: FakeNewsroom(editor=[_valid_editor]))
            if mode == "valid"
            else (lambda: FakeNewsroom(story=["bukan json", "bukan json"]))
        )
        old_path, old_ds = _run_generator(old_ng, monkeypatch, tmp_path / "old", arts, make_llm())
        # SYS-308 (#663) intentionally added edition relevance filtering after BEFORE_SHA;
        # disable it on the new run so DBT-76's Story-refactor parity check still compares
        # all 12 SECTION_ORDER topics byte-for-byte against BEFORE_SHA.
        monkeypatch.setattr(ng.newsletter_edition.relevance, "edition_eligible", lambda *a, **kw: True)
        new_path, new_ds = _run_generator(ng, monkeypatch, tmp_path / "new", arts, make_llm())

        assert Path(new_path).read_bytes() == Path(old_path).read_bytes()
        assert (new_path.edition is None) == (old_path.edition is None)
        if new_path.edition is not None:
            assert Path(new_path.edition).read_bytes() == Path(old_path.edition).read_bytes()

        old_row = dict(old_ds.save_digest.call_args.kwargs)
        new_row = dict(new_ds.save_digest.call_args.kwargs)
        for row in (old_row, new_row):
            row.pop("generation_ms", None)
            row.pop("file_path", None)
        assert new_row == old_row

        for section in new_path.trace["plan"].sections:
            for story in section["clusters"] + section["ranked"]:
                assert isinstance(story, ng.Story)
                assert len(story.vector_indices) == len(story.articles) and story.vector_indices
    finally:
        for name in temp_mods:
            sys.modules.pop(name, None)


def test_ac2_no_cluster_dict_access_in_newsletter_or_story_modules():
    core_dir = ROOT / "newscrawler" / "core"
    files = sorted(list(core_dir.glob("newsletter_*.py")) + list(core_dir.glob("story_*.py")))
    assert files
    cluster_re = re.compile(r'\bcluster\s*(?:\[\s*["\']|\.get\s*\(\s*["\'])')
    c_re = re.compile(
        r'\bc\s*(?:\[\s*["\'](?:articles|sources|headline|links|story|source_text|related|fallback)["\']'
        r'|\.get\s*\(\s*["\'](?:articles|sources|headline|links|story|source_text|related|fallback)["\'])'
    )
    hits = []
    for path in files:
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if cluster_re.search(line) or c_re.search(line):
                hits.append(f"{path.name}:{lineno}: {line.strip()}")
    assert hits == [], f"untyped cluster dict accesses remain: {hits}"


def _story_apply_holds(mod_ng) -> bool:
    off = {
        "sitemap_id": 1,
        "source": "BISNIS",
        "headline": "Berita tidak terkait soal lain",
        "link": "http://x/off",
        "l1_text": "Angka lain Rp999.",
    }
    on = {
        "sitemap_id": 2,
        "source": "DETIK",
        "headline": "Harga emas Antam naik",
        "link": "http://x/on",
        "l1_text": "Harga emas Antam Rp1.500.000.",
    }
    summary = ss.StorySummary(
        "Emas Antam naik",
        "Harga emas Antam Rp1.500.000.",
        [],
        "",
        "Emas Antam naik.",
        [1],
        [0],
    )
    st = mod_ng.Story(
        articles=[off, on],
        headline=off["headline"],
        outlets=["BISNIS", "DETIK"],
        links=[{"source": "BISNIS", "link": "http://x/off", "headline": off["headline"]}],
    )
    st.apply(summary)
    return (
        st.summary is summary
        and st.headline == "Harga emas Antam naik"
        and [l["link"] for l in st.links] == ["http://x/on"]
        and st.outlets == ["DETIK"]
        and st.related == [on]
        and "1.500.000" in st.source_text
        and "999" not in st.source_text
    )


def test_ac3_story_apply_terkait_only_and_mutants_killed():
    assert hasattr(ng, "Story") and hasattr(ng.Story, "apply"), "Story.apply is required"
    assert _story_apply_holds(ng)

    src_path = Path(ng.__file__)
    src = src_path.read_text(encoding="utf-8")
    mutants = [
        (
            "headline",
            "self.headline = NewsletterGenerator._pick_cluster_headline(related)",
            "self.headline = NewsletterGenerator._pick_cluster_headline(self.articles)",
        ),
        (
            "links",
            "self.links = NewsletterGenerator._top_links(related)",
            "self.links = NewsletterGenerator._top_links(self.articles)",
        ),
        (
            "outlets",
            "self.outlets = NewsletterGenerator._unique_sources([a for a in self.articles if id(a) not in unrelated])",
            "self.outlets = NewsletterGenerator._unique_sources(self.articles)",
        ),
    ]
    for name, old, new in mutants:
        assert src.count(old) == 1, f"{name} pattern occurred {src.count(old)} times"
        mod_name = f"_dbt76_mutant_{name}"
        try:
            mut = _load_module_from_source(src.replace(old, new), mod_name, str(src_path))
            assert not _story_apply_holds(mut), f"mutant {name} survived Story.apply checks"
        finally:
            sys.modules.pop(mod_name, None)
