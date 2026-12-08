"""QA 2026-11-23 (queue SRC-47, SYS-135, SYS-225, SYS-226, SYS-227, SYS-228): one mutant per fixed behaviour,
applied in a scratch copy of HEAD (never the live tree).

    venv\Scripts\python.exe scripts/experiments/qa_20261123/qa_mutants.py <scratch tree> [ticket ...]

Reuses qa_20261121/qa_mutants.run() (exact-string replace, STALE when not found once, restore after)."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, "..", rel, "qa_mutants.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


base = _load("qa_mutants_a", "qa_20261121")

MR = "newscrawler/core/entity_merge_rules.py"
ME = "scripts/merge_entities.py"
U225 = "tests/unit/test_sys225_acceptance.py"
I225 = "tests/integration/test_sys225_acceptance.py"
TB = "newscrawler/core/entity_tiebreak.py"
U226 = "tests/unit/test_sys226_acceptance.py"
KX = "newscrawler/core/knowledge_extractor.py"
U227 = "tests/unit/test_sys227_acceptance.py"
CM = "newscrawler/core/comentions.py"
U228 = "tests/unit/test_sys228_acceptance.py"
I228 = "tests/integration/test_sys228_acceptance.py"

MUTANTS = {
    "SYS-225": [
        ("AC1 qid key ignored", MR,
         '        if qids.get(e.entity_id):\n            buckets[("qid", e.entity_type, qids[e.entity_id])]'
         '.append(e.entity_id)\n', '', [U225]),
        ("AC1 ticker key ignored", MR,
         '        if e.ticker:\n            buckets[("ticker", e.entity_type, e.ticker)].append(e.entity_id)\n', '',
         [U225]),
        ("AC1 Name (ACR) long name not keyed", MR, "        keys.add(long_name)\n", "", [U225]),
        ("AC1 ACR not keyed", MR, "            keys.add(acr)\n", "            pass\n", [U225]),
        ("AC1 honorifics kept", MR, "while len(words) > 1 and words[0] in HONORIFICS:", "while False:", [U225]),
        ("AC1 RI suffix kept", MR, 'if len(words) > 1 and words[-1] == "ri":', "if False:", [U225]),
        ("AC1 edit distance never unions", MR, "                    union(a, e.entity_id)\n",
         "                    pass\n", [U225]),
        ("AC1 edit distance on short names", MR, "and len(e.normalized_name) >= MIN_EDIT_LENGTH\n",
         "and True\n", [U225]),
        ("AC1 survivor = fewest mentions", MR, "survivor = min(members, key=lambda e: (-e.mentions, e.entity_id))",
         "survivor = min(members, key=lambda e: (e.mentions, e.entity_id))", [U225]),
        ("AC2 single-word persons kept in rows", MR,
         'rows = [e for e in entities if not (e.entity_type == "PERSON" and len(e.normalized_name.split()) < 2)]',
         "rows = list(entities)", [U225]),
        ("AC2 single-word person keys kept", MR, "        keys = {k for k in keys if len(k.split()) > 1}\n",
         "        pass\n", [U225]),
        ("AC3 no alias written for the merged name", ME,
         "VALUES (:name, :nn, :s) ON CONFLICT (normalized_alias)",
         "SELECT :name, :nn, :s WHERE false ON CONFLICT (normalized_alias)", [I225]),
        ("AC3 undo leaves the added aliases", ME,
         '"DELETE FROM entity_aliases WHERE alias_id = ANY(CAST(:ids AS bigint[]))"',
         '"SELECT CAST(:ids AS bigint[])"', [I225]),
        ("AC3 undo does not restore the merged entity", ME,
         'session.execute(text("INSERT INTO entities SELECT * FROM jsonb_populate_record(NULL::entities, "\n'
         '                             "CAST(:j AS jsonb))"), {"j": _jsonb(merged)})',
         'pass', [I225]),
    ],
    "SYS-226": [
        ("AC1 unsure merges", TB, 'return Decision(verdict == "same", ', 'return Decision(verdict != "different", ',
         [U226]),
        ("AC1 unparseable merges", TB, 'return Decision(False, "unparseable: the answer is no JSON")',
         'return Decision(True, "unparseable: the answer is no JSON")', [U226]),
        ("AC1 missing field accepted", TB, "    if missing:\n", "    if False:\n", [U226]),
        ("AC1 wrong pair accepted", TB,
         "    if (str(answer[\"a\"]), str(answer[\"b\"])) != (str(pair.a.entity_id), str(pair.b.entity_id)):",
         "    if False:", [U226]),
        ("AC2 cap compares strictly", TB, "if spent >= TIEBREAK_DAILY_COST_LIMIT_USD:",
         "if spent > TIEBREAK_DAILY_COST_LIMIT_USD:", [U226]),
        ("AC2 cap never checked", TB, "            stopped = stopped or self._stop_reason()\n",
         "            stopped = None\n", [U226]),
        ("AC2 cost read under another name", TB, 'self.api_name = f"kb:{provider.name}"',
         'self.api_name = f"web:{provider.name}"', [U226]),
    ],
    "SYS-227": [
        ("AC1 person alias not looked up", KX,
         '        (SYS-20): insert_entity_mention moves them when it inserts one."""\n'
         '        entity_id = self.normalizer.resolve_alias(name, self.alias_map)\n',
         '        (SYS-20): insert_entity_mention moves them when it inserts one."""\n'
         '        entity_id = None\n', [U227]),
        ("AC2 single word never takes the full name", KX, "            if len(holders) == 1:\n",
         "            if False:\n", [U227]),
        ("AC3 single word takes one of two full names", KX, "            if len(holders) == 1:\n",
         "            if holders:\n", [U227]),
        ("AC2 old path: every person resolved alone", KX,
         "            entity_id = self._resolve_person(name, full_names, session)\n",
         '            entity_id = self._resolve_or_upsert(name, "PERSON", subtype=None, ticker=None, session=session)\n',
         [U227]),
    ],
    "SYS-228": [
        ("AC1 outlet floor gone", CM, "if n_xy >= MIN_ARTICLES and n_outlets >= MIN_OUTLETS:",
         "if n_xy >= MIN_ARTICLES:", [U228]),
        ("AC1 article floor gone", CM, "if n_xy >= MIN_ARTICLES and n_outlets >= MIN_OUTLETS:",
         "if n_outlets >= MIN_OUTLETS:", [U228]),
        ("AC1 NPMI normalised by -log p(x)", CM,
         "return math.log(p_xy / ((n_x / n) * (n_y / n))) / -math.log(p_xy)",
         "return math.log(p_xy / ((n_x / n) * (n_y / n))) / -math.log(n_x / n)", [U228]),
        ("AC1 outlets never counted", CM, "counts[key] = (counts.get(key, 0) + one) | bit",
         "counts[key] = (counts.get(key, 0) + one) | 1", [U228]),
        ("AC2 hub rule on every type", CM,
         'not (entity_types.get(e) == "LOCATION" and c >= HUB_SHARE * n)', "not (c >= HUB_SHARE * n)", [U228]),
        ("AC2 hub rule gone", CM,
         'not (entity_types.get(e) == "LOCATION" and c >= HUB_SHARE * n)', "True", [U228]),
        ("AC3 window ignored", CM, '{"since": self.since})', '{"since": self.since - timedelta(days=365)})', [I228]),
        ("AC3 delete committed before the insert", CM,
         '        session.execute(text("DELETE FROM entity_comentions"))\n',
         '        session.execute(text("DELETE FROM entity_comentions"))\n        session.commit()\n', [I228]),
    ],
}

base.MUTANTS = MUTANTS

if __name__ == "__main__":
    base.run(sys.argv[1], sys.argv[2:] or list(MUTANTS))
