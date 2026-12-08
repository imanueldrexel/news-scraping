"""QA 2026-11-21 evening (queue SRC-42, SRC-64, OPS-52, SYS-222, SYS-223): one mutant per fixed behaviour,
applied in a scratch copy of HEAD (never the live tree).

    venv\Scripts\python.exe scripts/experiments/qa_20261121b/qa_mutants.py <scratch tree> [ticket ...]

Reuses qa_20261121/qa_mutants.run() (exact-string replace, STALE when not found once, restore after)."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("qa_mutants_a", os.path.join(HERE, "..", "qa_20261121", "qa_mutants.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

IF = "newscrawler/core/importance_filter.py"
CR = "newscrawler/infrastructure/datasource/scrapers/crawler.py"
MI = "newscrawler/infrastructure/datasource/scrapers/media_indonesia/mediaindonesia_crawler.py"
IDX = "newscrawler/infrastructure/datasource/scrapers/idx_channel/idxchannel_crawler.py"
CC = "scripts/check_crawlers.py"
KE = "newscrawler/core/knowledge_extractor.py"
ME = "scripts/merge_entities.py"
U42 = "tests/unit/test_src42_acceptance.py"
U64 = "tests/unit/test_src64_acceptance.py"
U52 = "tests/unit/test_ops52_acceptance.py"
U223 = "tests/unit/test_sys223_acceptance.py"
I222 = "tests/integration/test_sys222_acceptance.py"

MUTANTS = {
    "SRC-42": [
        ("AC1 kalam back in SOFT_BRANCH_WORDS", CR, '    "religi",\n    # games', '    "religi", "kalam",\n    # games', [U42]),
        ("AC1 ramadan back in SOFT_BRANCH_WORDS", CR, '    "religi",\n    # games', '    "religi", "ramadan",\n    # games', [U42]),
        ("AC1 ramadan back in OFFTOPIC exact", IF, '"religi", "forum-mahasiswa",', '"religi", "ramadan", "forum-mahasiswa",', [U42]),
        ("AC1 kalam back in OFFTOPIC exact", IF, '"religi", "forum-mahasiswa",', '"religi", "kalam", "forum-mahasiswa",', [U42]),
        ("AC2 MEDIAINDONESIA leaf emptied", IF, '    "MEDIAINDONESIA": frozenset({\n        "ramadan",\n    }),',
         '    "MEDIAINDONESIA": frozenset(),', [U42]),
        ("AC2 MEDIAINDONESIA crawler deny removed", MI, '    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["MEDIAINDONESIA"]\n', '', [U42]),
        ("AC2 INEWS ramadan removed", IF, '        # SRC-42 (#145): 6 navigation rows; `ramadan` left the fleet list\n        "ramadan",\n', '', [U42]),
        ("AC2 religi out of OFFTOPIC exact", IF, '"religi", "forum-mahasiswa",', '"forum-mahasiswa",', [U42]),
    ],
    "SRC-64": [
        ("AC1 IDXCHANNEL crawler deny removed", IDX, '    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["IDXCHANNEL"]\n', '', [U64]),
        ("AC2 video not in IDXCHANNEL leaves", IF, '        "idxc-live", "video",', '        "idxc-live",', [U64]),
        ("AC1 idxc-live not in IDXCHANNEL leaves", IF, '        "idxc-live", "video",', '        "video",', [U64]),
        ("AC1/AC2 foto denied too", IF, '        "idxc-live", "video",', '        "idxc-live", "video", "foto",', [U64]),
        ("AC2 video denied fleet-wide", IF, '"religi", "forum-mahasiswa",', '"religi", "forum-mahasiswa", "video",', [U64]),
    ],
    "OPS-52": [
        ("AC1 fix reverted (no other branches)", CC, "        if age_days is not None and age_days > HEALTH_STALE_LISTING_DAYS:\n            for other_name",
         "        if False:\n            for other_name", [U52]),
        ("AC2 non-finance branches counted", CC, " or not FINANCE_BRANCH_PATTERN.search(other_name):", ":", [U52]),
        ("AC1 keeps the stalest", CC, "if other_age is not None and other_age < age_days:", "if other_age is not None and other_age > age_days:", [U52]),
    ],
    "SYS-223": [
        ("AC1 fix reverted (LIMIT want)", KE, "get_articles_pending_extraction(want + run.attempted - run.processed)",
         "get_articles_pending_extraction(want)", [U223]),
        ("AC1 over-fetch by failures only", KE, "want + run.attempted - run.processed", "want + (run.attempted - run.processed) // 2", [U223]),
        ("AC2 seen filter dropped", KE, 'if a["article_id"] not in run.seen][:want]', '][:want]', [U223]),
        ("extra: no [:want] slice", KE, 'if a["article_id"] not in run.seen][:want]', 'if a["article_id"] not in run.seen]', [U223]),
    ],
    "SYS-222": [
        ("AC1 subject not repointed", ME, '"UPDATE entity_relations SET subject_id = :s WHERE subject_id = :m RETURNING relation_id"',
         '"UPDATE entity_relations SET subject_id = :s WHERE false RETURNING relation_id"', [I222]),
        ("AC1 object not repointed", ME, '"UPDATE entity_relations SET object_id = :s WHERE object_id = :m RETURNING relation_id"',
         '"UPDATE entity_relations SET object_id = :s WHERE false RETURNING relation_id"', [I222]),
        ("AC2 news duplicates kept", ME, "OR (r.source = 'news' AND EXISTS (", "OR (false AND EXISTS (", [I222]),
        ("AC2 self rows kept", ME,
         '"DELETE FROM entity_relations r WHERE (r.subject_id = :m AND r.object_id = :s) "\n        "OR (r.subject_id = :s AND r.object_id = :m) OR',
         '"DELETE FROM entity_relations r WHERE (false) "\n        "OR (false) OR', [I222]),
        ("AC2/AC4 deleted rows not in ledger", ME, 'entity["_deleted_relations"] = dropped', 'entity["_deleted_relations"] = []', [I222]),
        ("AC3 no collision check", ME, "            if _ksei_collision(session, group.survivor.entity_id, row.entity_id):",
         "            if False:", [I222]),
        ("AC3 collision counted as failure", ME, "            except KseiCollision as e:\n", "            except ZeroDivisionError as e:\n", [I222]),
        ("AC4 undo does not repoint relations", ME, 'for side in ("subject", "object"):', 'for side in ():', [I222]),
        ("AC4 undo does not reinsert deleted", ME, '_jsonb(merged.get("_deleted_relations", []))', '_jsonb([])', [I222]),
        ("AC5 extract_links not refused", ME,
         '(("extract_knowledge", EXTRACTION_RUNNING_HOURS), ("extract_links", int(limit_hours("extract_links"))))',
         '(("extract_knowledge", EXTRACTION_RUNNING_HOURS),)', [I222]),
    ],
}

base.MUTANTS = MUTANTS

if __name__ == "__main__":
    base.run(sys.argv[1], sys.argv[2:] or list(MUTANTS))
