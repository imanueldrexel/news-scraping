"""QA 2026-11-29 (queue SYS-135, DBT-76, SYS-235, SYS-247, SYS-250, SYS-251): one mutant per fixed behaviour,
applied in a scratch git worktree of HEAD (never the live tree; DBT-76's AC1 runs `git show`).

    venv\Scripts\python.exe scripts/experiments/qa_20261129/qa_mutants.py <scratch worktree> [ticket ...]

Reuses qa_20261121/qa_mutants.run() (exact-string replace, STALE when not found once, restore after)."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("qa_mutants_a", os.path.join(HERE, "..", "qa_20261121", "qa_mutants.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

NG = "newscrawler/core/newsletter_generator.py"
NE = "newscrawler/core/newsletter_edition.py"
U76 = "tests/unit/test_dbt76_acceptance.py"
NL = ["tests/unit/test_newsletter_edition.py", "tests/unit/test_newsletter_sections.py",
      "tests/unit/test_newsletter_cross_section.py", "tests/unit/test_story_summary.py"]

MUTANTS = {
    "DBT-76": [
        ("AC1 render drops all but one outlet", NG,
         "outlets = [copy.outlet(s) for s in cluster.outlets]", "outlets = [copy.outlet(s) for s in cluster.outlets[:1]]",
         [U76]),
        ("AC1 edition lead link skipped", NE,
         "story, links = cand.story, cand.cluster.links\n    lead = links[0] if links else None\n    lines =",
         "story, links = cand.story, cand.cluster.links[1:]\n    lead = links[0] if links else None\n    lines =",
         [U76]),
        ("AC1 vector_indices not kept", NG,
         "vector_indices=list(vector_indices) if vector_indices is not None else [],", "vector_indices=[],", [U76]),
        ("AC1 fallback text dropped", NG,
         "cluster.fallback or self.headline_summary(cluster.articles), \"\"]", "\"\", \"\"]", [U76]),
        ("AC1 portals counts articles (uniform fixture)", NE,
         "return len(self.cluster.outlets)", "return len(self.cluster.articles)", [U76]),
        ("AC1 portals counts articles (+newsletter suites)", NE,
         "return len(self.cluster.outlets)", "return len(self.cluster.articles)", [U76] + NL),
        ("AC2 dict access reintroduced", NE,
         "    related = cand.cluster.related or cand.cluster.articles\n    named",
         "    related = cand.cluster.related or cand.cluster.articles\n    _ = cluster.get(\"related\") if False else None\n    named",
         [U76]),
        ("AC3 apply related = all articles", NG,
         "self.related = related           # SYS-149", "self.related = self.articles           # SYS-149", [U76]),
        ("AC3 apply source_text from all articles", NG,
         "self.source_text = story_summary.source_text(related)",
         "self.source_text = story_summary.source_text(self.articles)", [U76]),
        ("AC3 apply headline from all articles", NG,
         "self.headline = NewsletterGenerator._pick_cluster_headline(related)",
         "self.headline = NewsletterGenerator._pick_cluster_headline(self.articles)", [U76]),
    ],
    "SYS-235": [
        ("AC1 skip guard removed (HEAD after SYS-247/248)", "newscrawler/core/knowledge_extractor.py",
         "if is_initials_only(name):", "if False and is_initials_only(name):", ["tests/unit/test_sys235_acceptance.py"]),
        ("AC1/AC2 regex allows only 1 initial", "newscrawler/core/comentions.py",
         r'INITIALS_ONLY_RE = re.compile(r"^[A-Z](?:[\s.]*[A-Z]){0,2}\.?$")',
         r'INITIALS_ONLY_RE = re.compile(r"^[A-Z]\.?$")', ["tests/unit/test_sys235_acceptance.py"]),
    ],
}

base.MUTANTS = MUTANTS

if __name__ == "__main__":
    base.run(sys.argv[1], sys.argv[2:] or list(MUTANTS))
