"""SYS-248 (#533): acceptance tests for wire-agency outlet rule, dropping key_metrics, bilingual location aliases,
and prompt-hashed eval cache separation."""
import importlib.util
import os

from newscrawler.core.entity_normalizer import EntityNormalizer

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EVAL_SCRIPT = os.path.join(ROOT, "scripts", "experiments", "eval_glm_extraction_day.py")


def test_ac1_prompt_excludes_wire_agencies_and_drops_key_metrics():
    from newscrawler.core.knowledge_extractor import EVENT_TYPES, build_prompt

    prompt = build_prompt("isi")
    assert "key_metrics" not in prompt, "SYS-248 AC1: key_metrics must be removed from the JSON schema"
    for key in ('"persons"', '"organizations"', '"locations"', '"event_type"', '"role"', '"type"'):
        assert key in prompt, f"SYS-248 AC1: schema key {key} must stay unchanged"

    # Preserve existing SYS-76 / SYS-77 outlet and closed-list rules
    for outlet in ("Kompas.com", "Kontan", "Detik", "CNBC Indonesia", "Antara"):
        assert outlet in prompt
    assert "reporters and editors" in prompt and "byline" in prompt and "'Baca juga' line" in prompt
    assert "only when the story is about that outlet" in prompt
    for ev_type in EVENT_TYPES:
        assert ev_type in prompt

    # Exclude wire agencies, leaked Indonesian portals, and attribution cues
    for wire in ("Reuters", "AFP", "AP", "Bloomberg", "detikcom", "CNN Indonesia", "dilansir dari", "mengutip"):
        assert wire in prompt, f"SYS-248 AC1: outlet rule must exclude {wire!r}"

    # Must NOT instruct stripping parenthetical acronyms (which hurt strict ORG F1 in SYS-246 follow-up)
    assert "parenthetical" not in prompt.lower()


def test_ac2_bilingual_location_aliases_resolve_to_indonesian_canonical():
    from newscrawler.core.alias_seed_data import ENTITY_SEED_DATA

    norm = EntityNormalizer()
    alias_to_entry = {}
    duplicates = []
    for entry in ENTITY_SEED_DATA:
        for alias in entry.get("aliases", []):
            key = norm.normalize(alias)
            if key in alias_to_entry and alias_to_entry[key]["canonical_name"] != entry["canonical_name"]:
                duplicates.append((key, alias_to_entry[key]["canonical_name"], entry["canonical_name"]))
            alias_to_entry[key] = entry
    assert not duplicates, f"SYS-248 AC2: duplicate normalized aliases found: {duplicates}"

    alias_map = {k: idx for idx, k in enumerate(alias_to_entry, start=1)}
    entries_by_id = {idx: entry for idx, entry in enumerate(alias_to_entry.values(), start=1)}

    expected = {
        "United States": "Amerika Serikat",
        "US": "Amerika Serikat",
        "USA": "Amerika Serikat",
        "AS": "Amerika Serikat",
        "Singapore": "Singapura",
        "Japan": "Jepang",
        "Russia": "Rusia",
        "Ukraine": "Ukraina",
        "Southeast Asia": "Asia Tenggara",
    }
    for alias, canonical in expected.items():
        eid = norm.resolve_alias(alias, alias_map)
        assert eid is not None, f"SYS-248 AC2: alias {alias!r} missing from ENTITY_SEED_DATA"
        entry = entries_by_id[eid]
        assert entry["canonical_name"] == canonical, f"{alias!r} -> {entry['canonical_name']!r}, expected {canonical!r}"
        assert entry["entity_type"] == "LOCATION"

    # Existing IDX / institution entries stay intact
    for alias, canonical, etype, ticker in (
        ("BCA", "Bank Central Asia", "ORGANIZATION", "BBCA"),
        ("BI", "Bank Indonesia", "ORGANIZATION", None),
        ("OJK", "Otoritas Jasa Keuangan", "ORGANIZATION", None),
        ("Bank Dunia", "World Bank", "ORGANIZATION", None),
    ):
        eid = norm.resolve_alias(alias, alias_map)
        assert eid is not None
        entry = entries_by_id[eid]
        assert entry["canonical_name"] == canonical
        assert entry["entity_type"] == etype
        assert entry.get("ticker") == ticker


def test_ac3_eval_script_uses_prompt_hashed_cache_when_prompt_changes():
    assert os.path.exists(EVAL_SCRIPT)
    spec = importlib.util.spec_from_file_location("sys248_eval_mod", EVAL_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    assert hasattr(mod, "cache_path_for"), "SYS-248 AC3: eval script must expose cache_path_for()"
    assert hasattr(mod, "SYS246_PROMPT_HASH"), "SYS-248 AC3: eval script must expose SYS246_PROMPT_HASH"

    legacy = mod.cache_path_for("2026-11-23", mod.SYS246_PROMPT_HASH)
    assert legacy.endswith("2026-11-23_cache.jsonl")

    current = mod.cache_path_for("2026-11-23")
    assert current.endswith("_cache.jsonl")
    assert not current.endswith("2026-11-23_cache.jsonl"), (
        "SYS-248 AC3: changed prompt must write to a fresh hashed cache file, not overwrite SYS-246 cache"
    )
