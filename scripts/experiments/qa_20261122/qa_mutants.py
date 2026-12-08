"""QA 2026-11-22 (queue SRC-42, SRC-47, SYS-135, SYS-224, SRC-65): one mutant per fixed behaviour, applied in a
scratch copy of HEAD (never the live tree).

    venv\Scripts\python.exe scripts/experiments/qa_20261122/qa_mutants.py <scratch tree> [ticket ...]

Reuses qa_20261121/qa_mutants.run() (exact-string replace, STALE when not found once, restore after); SRC-42's
mutants are qa_20261121b's, re-run at HEAD (importance_filter.py changed since, SRC-65)."""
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
prev = _load("qa_mutants_b", "qa_20261121b")

IF = "newscrawler/core/importance_filter.py"
DT = "newscrawler/infrastructure/datasource/scrapers/detik/detik_crawler.py"
NE = "newscrawler/core/newsletter_edition.py"
WK = "newscrawler/core/wikidata_keys.py"
U65 = "tests/unit/test_src65_acceptance.py"
U135 = "tests/unit/test_sys135_acceptance.py"
U224 = "tests/unit/test_sys224_acceptance.py"

MUTANTS = {
    "SRC-42": prev.MUTANTS["SRC-42"],
    "SRC-65": [
        ("AC1 ramadan not in DETIK leaves", IF,
         '        # SRC-65 (#501): food.detik.com/ramadan, recipes and kuliner ("Resep\n'
         '        # Dadar Gulung Isi Unti Kelapa"); listed since SRC-42 freed the name\n        "ramadan",\n', '',
         [U65]),
        ("AC1 DETIK crawler deny removed", DT, '    SOFT_BRANCH_DENY = SOURCE_SOFT_LEAVES["DETIK"]\n', '', [U65]),
        ("AC2 ramadan back fleet-wide (exact)", IF, '"religi", "forum-mahasiswa",',
         '"religi", "ramadan", "forum-mahasiswa",', [U65]),
    ],
    "SYS-135": [
        ("AC1 least mentioned first", NE, "key=lambda m: (-news.week[m], news.tickers[m])",
         "key=lambda m: (news.week[m], news.tickers[m])", [U135]),
        ("AC1 no cap at 3", NE, "for m in ranked[:GROUP_TERKAIT_MAX]]", "for m in ranked]", [U135]),
        ("AC1 named company listed too", NE, "              if m not in named and m in news.tickers",
         "              if m in news.tickers", [U135]),
        ("AC1 unlisted holder kept (no ticker filter)", NE,
         "if m not in named and m in news.tickers and news.week.get(m, 0) > 0}",
         "if m not in named and news.week.get(m, 0) > 0}", [U135]),
        ("AC2 members not in the week's news", NE, " and news.week.get(m, 0) > 0}", "}", [U135]),
        ("AC2 any group, not the story's", NE, "for g in news.groups if g & named for m in g",
         "for g in news.groups for m in g", [U135]),
        ("AC3 label hard-coded", NE, 'f"**{copy.GROUP_TERKAIT}** {', 'f"**Terkait:** {', [U135]),
        ("AC1 line dropped from _story", NE,
         '        lines.append(f"**{copy.WHY_IT_MATTERS}** {story.mengapa_penting}")\n    lines += _terkait(cand, news)\n',
         '        lines.append(f"**{copy.WHY_IT_MATTERS}** {story.mengapa_penting}")\n', [U135]),
        ("AC3 budget counted without the line", NE,
         "                             digest_stories, arcs, group_news)\n        count = reader_words(markdown)",
         "                             digest_stories, arcs, group_news)\n"
         "        count = reader_words(_markdown(by_id, choice, sekilas, unsummarized, digest_date, article_count,"
         " outlet_count, digest_stories, arcs, None))", [U135]),
    ],
    "SYS-224": [
        ("AC2 single word accepted", WK, "if len(name.split()) < 2:", "if len(name.split()) < 1:", [U224]),
        ("AC2 ambiguous accepted (first)", WK, "if len(right) == 1:", "if len(right) >= 1:", [U224]),
        ("AC2 kind reason -> ambiguous", WK, '"ambiguous" if right else "kind"', '"ambiguous"', [U224]),
        ("AC1/AC2 kind ignored", WK, "right = [c for c in hits if c[KIND_FLAG[entity_type]]]", "right = hits",
         [U224]),
        ("AC1 aliases ignored", WK, 'list(candidate["labels"]) + list(candidate["aliases"])',
         'list(candidate["labels"])', [U224]),
        ("AC3 cache bypassed", WK, "        if name not in self.records:\n            self.records[name] = self.fetch",
         "        if True:\n            self.records[name] = self.fetch", [U224]),
    ],
}

base.MUTANTS = MUTANTS

if __name__ == "__main__":
    base.run(sys.argv[1], sys.argv[2:] or list(MUTANTS))
