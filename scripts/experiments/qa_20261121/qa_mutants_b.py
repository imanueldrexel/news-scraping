"""QA 2026-11-21 (second queue: SYS-122, SYS-123, SYS-142, SYS-210, SYS-211): one mutant per fixed behaviour,
applied in a scratch copy of HEAD (never the live tree).

    venv\\Scripts\\python.exe scripts/experiments/qa_20261121/qa_mutants_b.py <scratch tree> [ticket ...]

Reuses qa_mutants.run(): each mutant replaces one exact string in one file of the copy, runs the named
acceptance tests there with the main venv, records red/green and restores the file. STALE = old string not
found exactly once, never counted as killed."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("qa_mutants_a", os.path.join(HERE, "qa_mutants.py"))
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

U122 = "tests/unit/test_sys122_acceptance.py"
I122 = "tests/integration/test_sys122_acceptance.py"
LX = "newscrawler/core/link_extractor.py"
U123 = "tests/unit/test_sys123_acceptance.py"
LP = "scripts/experiments/link_pilot.py"
U142 = "tests/unit/test_sys142_acceptance.py"
CH = "newscrawler/core/chunker.py"
U210 = "tests/unit/test_sys210_acceptance.py"
NE = "newscrawler/core/newsletter_edition.py"
U211 = "tests/unit/test_sys211_acceptance.py"
SA = "newscrawler/core/story_arc.py"
KDS = "newscrawler/infrastructure/datasource/dataflow/write/sqlalchemy/sql_alchemy_knowledge_data_source.py"

MUTANTS = {
    "SYS-122": [
        ("AC1 evidence not checked", LX,
         '        elif not (isinstance(link.get("evidence"), str) and normalise_space(link["evidence"])',
         '        elif False and not (isinstance(link.get("evidence"), str) and normalise_space(link["evidence"])',
         [U122]),
        ("AC1 article not whitespace-normalised", LX, "    article = normalise_space(article_text)",
         "    article = article_text", [U122]),
        ("AC1 subject = object kept", LX, '        elif link["subject"] == link["object"]:', "        elif False:",
         [U122]),
        ("AC1 director_of on the list", LX, '"shareholder_of", "same_group")', '"shareholder_of", "same_group", "director_of")', [U122]),
        ("AC2 links_extracted not excluded", LX, "      AND NOT a.links_extracted\n", "", [I122]),
        ("AC2 one-entity articles queued", LX, ">= 2\n    ORDER BY", ">= 1\n    ORDER BY", [I122]),
        ("AC2 attempt cap ignored", LX, "      AND a.links_extract_attempts < :max_attempts\n", "", [I122]),
        ("AC2 finance-first dropped", LX, "             COALESCE(a.topic = ANY(:finance_topics), FALSE) DESC,\n", "",
         [I122]),
        ("AC2 links_extracted never set", KDS,
         '            session.execute(text("UPDATE articles SET links_extracted = true WHERE articles_id = :a"),\n'
         '                            {"a": article_id})\n', "", [I122]),
        ("AC2 source not news", KDS, "VALUES (:subject_id, :object_id, :relation_type, 'news',",
         "VALUES (:subject_id, :object_id, :relation_type, 'kb',", [I122]),
        ("AC3 unparseable reply not counted", LX,
         '            self.ds.record_link_failure(article_id, "no usable reply (safety block/parse failure)")\n', "",
         [I122]),
        ("AC3 transient error counted", LX,
         "            run.transient_failures += 1\n            run.consecutive_failures += 1\n",
         "            run.transient_failures += 1\n            self.ds.record_link_failure(article_id, str(e))\n"
         "            run.consecutive_failures += 1\n", [I122]),
        ("AC3 no stop after 5 in a row", LX,
         "            if run.consecutive_failures >= KNOWLEDGE_MAX_CONSECUTIVE_ERRORS:", "            if False:", [I122]),
        ("AC4 budget ignored", LX, "            if spent >= LINKS_DAILY_COST_LIMIT_USD:", "            if False:",
         [I122]),
        ("AC4 note without drops", LX, "dropped: {dropped}; ", "", [I122]),
        ("AC4 note without cost", LX, "${self.cost_usd:.4f}; ", "", [I122]),
        ("AC4 note without tokens", LX, 'f"{self.processed}/{self.attempted} articles linked; {self.input_tokens} in / "',
         'f"{self.processed}/{self.attempted} articles linked; "', [I122]),
        ("AC4 usage not logged", LX,
         "        self.ds.increment_api_call_count(self.api_name, input_tokens=completion.input_tokens,",
         "        (lambda *a, **k: None)(self.api_name, input_tokens=completion.input_tokens,", [I122]),
    ],
    "SYS-123": [
        ("AC1 refusal threshold 19", LP, "PER_GATED_TYPE = 20", "PER_GATED_TYPE = 19", [U123]),
        ("AC1 no refusal", LP, "    if short:\n        return _refuse(", "    if False:\n        return _refuse(", [U123]),
        ("AC1 no recall rows", LP, "    for record in rng.sample(recall_pool, RECALL_ROWS):",
         "    for record in []:", [U123]),
        ("AC1 gated quota not drawn first", LP, "        chosen += rng.sample(by_type[t], PER_GATED_TYPE)",
         "        chosen += []", [U123]),
        ("AC2 gated min 0.75", LP, "OVERALL_MIN, GATED_MIN = 0.85, 0.80", "OVERALL_MIN, GATED_MIN = 0.85, 0.75",
         [U123]),
        ("AC2 overall min 0.83", LP, "OVERALL_MIN, GATED_MIN = 0.85, 0.80", "OVERALL_MIN, GATED_MIN = 0.83, 0.80",
         [U123]),
        ("AC2 gated compare <=", LP, "        if p < GATED_MIN:", "        if p <= GATED_MIN:", [U123]),
        ("AC2 blank verdict skipped", LP,
         '        if not verdict:\n            return _refuse(f"row {r[\'row_id\']}: verdict is blank")',
         "        if not verdict:\n            continue", [U123]),
    ],
    "SYS-142": [
        ("AC1 fix reverted", CH, "        if step < rest < step + step / 2:\n", "        if False:\n", [U142]),
        ("AC1 split band a quarter step", CH, "if step < rest < step + step / 2:", "if step < rest < step + step / 4:",
         [U142]),
        ("AC2 split point a third", CH, "            end = start + (rest + 1) // 2 + overlap_tokens",
         "            end = start + rest // 3 + overlap_tokens", [U142]),
        ("AC2 split without overlap", CH, "            end = start + (rest + 1) // 2 + overlap_tokens",
         "            end = start + (rest + 1) // 2", [U142]),
        ("AC3 a full window split too", CH, "if step < rest < step + step / 2:", "if step <= rest < step + step / 2:",
         [U142]),
    ],
    "SYS-210": [
        ("AC1 a story with no latar matched", NE, '            if story.get("latar") and _overlaps(story, ids):',
         "            if _overlaps(story, ids):", [U210]),
        ("AC2 fallback not looked up (pre-fix log)", NE,
         "                    skipped = None if previous else fell_back_match(timeline, inputs.past)",
         "                    skipped = None", [U210]),
        ("AC2 fallback line without the date", NE,
         'found = f"edition of {skipped} fell back (no latar), skipped"', 'found = "fell back (no latar), skipped"',
         [U210]),
        ("AC2 oldest fallen-back edition", NE, "    return max(days) if days else None",
         "    return min(days) if days else None", [U210]),
        ("AC3 no-match wording changed", NE, '                        found = "no match"',
         '                        found = "nothing"', [U210]),
        ("AC3 edition wording changed", NE, '                        found = f"edition of {previous[0]}"',
         '                        found = "matched"', [U210]),
    ],
    "SYS-211": [
        ("AC1 pre-fix message (no quote)", SA, 'f"latar mengulang latar edisi sebelumnya ({quoted}): ganti',
         'f"latar mengulang latar edisi sebelumnya: ganti', [U211]),
        ("AC1 sentence cut to 40 chars", SA, """quoted = "; ".join(f'"{s}"' for s in repeated)""",
         """quoted = "; ".join(f'"{s[:40]}"' for s in repeated)""", [U211]),
        ("AC2 only the first repeated sentence", SA, """quoted = "; ".join(f'"{s}"' for s in repeated)""",
         """quoted = "; ".join(f'"{s}"' for s in repeated[:1])""", [U211]),
        ("AC2 the whole latar quoted", SA, """quoted = "; ".join(f'"{s}"' for s in repeated)""",
         "quoted = latar", [U211]),
        ("AC3 repeat never refused", SA, "    repeated = repeated_sentences(latar, previous_latar) if previous_latar else []",
         "    repeated = []", ["tests/unit/test_sys151_acceptance.py"]),
    ],
}

if __name__ == "__main__":
    base.MUTANTS = MUTANTS
    tree = sys.argv[1]
    results = base.run(tree, sys.argv[2:] or list(MUTANTS))
    print("killed %d / %d" % (sum(r[2] == "KILLED" for r in results), len(results)))
