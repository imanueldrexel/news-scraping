"""QA 2026-11-23b (queue SYS-133, SYS-229, SYS-230, SYS-231): one mutant per fixed behaviour, applied in a scratch
copy of HEAD (never the live tree).

    venv\\Scripts\\python.exe scripts/experiments/qa_20261123b/qa_mutants.py <scratch tree> [ticket ...]

Reuses qa_20261121/qa_mutants.run() (exact-string replace, STALE when not found once, restore after)."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

spec = importlib.util.spec_from_file_location("qa_mutants_a", os.path.join(HERE, "..", "qa_20261121", "qa_mutants.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

EP = "newscrawler/web/entity_pages.py"
TPL = "newscrawler/web/templates/entitas.html"
U133 = "tests/unit/test_sys133_acceptance.py"
LG = "newscrawler/core/link_graph.py"
NDS = "newscrawler/infrastructure/datasource/dataflow/write/sqlalchemy/sql_alchemy_newsletter_data_source.py"
U229 = "tests/unit/test_sys229_acceptance.py"
NE = "newscrawler/core/newsletter_edition.py"
NG = "newscrawler/core/newsletter_generator.py"
U230 = "tests/unit/test_sys230_acceptance.py"
U231 = "tests/unit/test_sys231_acceptance.py"

MUTANTS = {
    "SYS-133": [
        ("AC1 locations listed", EP, "if r.entity_type in PAGE_TYPES]", "]", [U133]),
        ("AC1 sorted by name", EP, "key=lambda r: (-r.mention_count, r.name))", "key=lambda r: r.name)", [U133]),
        ("AC2 25 weeks", EP, "WEEKS = 26", "WEEKS = 25", [U133]),
        ("AC2 25 headlines", EP, "HEADLINES = 20\n", "HEADLINES = 25\n", [U133]),
        ("AC2 L1 chunk ignored", EP, ' or pattern.search((a.l1_text or "").casefold())]', "]", [U133]),
        ("AC2 name filter gone", EP,
         ' if pattern.search(a.headline.casefold()) or pattern.search((a.l1_text or "").casefold())]', "]", [U133]),
        ("AC2 12 rail pairs", EP, "RAIL_SIZE = 10\n", "RAIL_SIZE = 12\n", [U133]),
        ("AC2 rail links dropped", EP, '"articles": [_article(a) for a in shared.get(p.entity_id, [])[:RAIL_LINKS]]',
         '"articles": []', [U133]),
        ("AC3 person gets KSEI sections", EP, '_listed(store, entity) if entity.entity_type == "ORGANIZATION" else None',
         "_listed(store, entity)", [U133]),
        ("AC3 group never found", EP, "if entity.entity_id in g), frozenset())", "if False), frozenset())", [U133]),
        ("AC4 same_story ignored", EP, 'if ENTITY_RAIL == "same_story"', "if False", [U133]),
        ("AC4 template | safe", TPL, "{{ page.entity.name }}</h2>", "{{ page.entity.name | safe }}</h2>", [U133]),
    ],
    "SYS-229": [
        ("AC1 state-holder rule gone", LG,
         "    if EntityNormalizer().normalize(edge.holder_name) in NOT_GROUP_HOLDERS:\n        return False\n", "",
         [U229]),
        ("AC1 TASPEN not listed", LG, '"pt taspen persero", ', "", [U229]),
        ("AC1 ASABRI not listed", LG, ', "pt asabri persero"}', "}", [U229]),
        ("wiring: newsletter edges lose the name", NDS, "r.holder_kind, h.name\n", "r.holder_kind\n",
         ["tests/unit"]),
    ],
    "SYS-230": [
        ("AC1 wrap rule gone", NE, "    if len(named & news.tickers.keys()) > GROUP_TERKAIT_WRAP:\n        return []\n",
         "", [U230]),
        ("AC2 wrap at 5", NE, "> GROUP_TERKAIT_WRAP:", ">= GROUP_TERKAIT_WRAP:", [U230]),
        ("AC1 wrap at 7", NE, "GROUP_TERKAIT_WRAP = 5 ", "GROUP_TERKAIT_WRAP = 6 ", [U230]),
    ],
    "SYS-231": [
        ("AC1 memory never read", NE, "return [] if frozenset(members) in news.shown else members", "return members",
         [U231]),
        ("AC1 order-sensitive match", NE, "return [] if frozenset(members) in news.shown else members",
         "return [] if any(list(s) == members for s in news.shown) else members", [U231]),
        ("AC1 6-day memory", NE, "GROUP_TERKAIT_MEMORY_DAYS = 7 ", "GROUP_TERKAIT_MEMORY_DAYS = 6 ", [U231]),
        ("AC2 8-day memory", NE, "GROUP_TERKAIT_MEMORY_DAYS = 7 ", "GROUP_TERKAIT_MEMORY_DAYS = 8 ", [U231]),
        ("AC3 line not stored", NE, '"terkait_tickers": group_members(cand, group_news) if group_news else []',
         '"terkait_tickers": []', [U231]),
        ("AC1 generator ignores stored lines", NG, 'for story in edition["stories"] if story.get("terkait_tickers")]',
         'for story in edition["stories"] if False]', [U231]),
    ],
}

base.MUTANTS = MUTANTS

if __name__ == "__main__":
    base.run(sys.argv[1], sys.argv[2:] or list(MUTANTS))
