"""OPS-72: the three ablation conditions, built from one source tree. They differ only in .md text.

A  full: the tree as it is.
B  domain only: CLAUDE.md cut before "## Workflow"; no skill, QA rule, issue template, decision,
   review or handoff text. Domain references stay (OPERATIONS, PRD, EXPERIMENTS, ADRs, specs).
C  minimal: a root CLAUDE.md of a few lines; no skill and no doc (README and ticket ledgers stay:
   ledgers are data `scripts/ticket.py` reads, the same in every condition).

Skill *code* (verify_web.py, check.py, .tla) stays in every condition: only SKILL.md and the
skills' .md feature files go, which is what makes a skill exist for the agent.
"""
import fnmatch
import shutil
import subprocess
from pathlib import Path

CONDITIONS = ("A", "B", "C")
# Never part of any condition: the experiment itself (its hidden tests, its design).
EXCLUDED = ("scripts/experiments/ablation/*", "tickets/OPS-72.md")

WORKFLOW_MD = (
    ".claude/*.md", ".claude/skills/*.md", ".github/ISSUE_TEMPLATE/*.md",
    ".10x/decisions/*.md", ".10x/reviews/*.md", ".10x/handoff.md", ".10x/status.md", "docs/*.md",
)
DOC_MD = (
    "*.md",  # every root doc (CLAUDE.md and README.md are kept below)
    ".10x/*.md",
)
KEEP_IN_C = ("CLAUDE.md", "README.md", "tickets/*.md")

MINIMAL_CLAUDE_MD = """# CLAUDE.md

NewsAggregator: crawls Indonesian news portals, keeps the news-worthy articles, embeds and stores them
(PostgreSQL + FAISS), and serves a daily newsletter and a RAG search UI. The live code is `newscrawler/`.

- Python: `venv\\Scripts\\python.exe`. Unit tests: `venv\\Scripts\\python.exe -m pytest tests/unit -q` (no DB, no network).
- Never write to the `newsaggregator` database (production).
"""


def _match(path, patterns):
    # fnmatch's * crosses "/", so ".claude/skills/*.md" covers every .md under .claude/skills/
    return any(fnmatch.fnmatch(path, p) for p in patterns)


def domain_claude_md(text):
    """CLAUDE.md up to its "## Workflow" heading."""
    head, sep, _ = text.partition("\n## Workflow")
    if not sep:
        raise ValueError("CLAUDE.md has no '## Workflow' section to cut")
    return head.rstrip() + "\n"


def plan(paths, cond):
    """{path: action} for one condition over the source tree's paths.

    action: "drop" (left out), "domain" (CLAUDE.md cut to its domain part), "minimal"
    (CLAUDE.md replaced). A path not in the result is copied unchanged.
    """
    if cond not in CONDITIONS:
        raise ValueError(cond)
    out = {}
    for p in paths:
        if _match(p, EXCLUDED):
            out[p] = "drop"
        elif cond == "B":
            if p == "CLAUDE.md":
                out[p] = "domain"
            elif _match(p, WORKFLOW_MD):
                out[p] = "drop"
        elif cond == "C":
            if p == "CLAUDE.md":
                out[p] = "minimal"
            elif p.endswith(".md") and not _match(p, KEEP_IN_C) and (
                    _match(p, WORKFLOW_MD) or _match(p, DOC_MD) or p.startswith(".10x/")):
                out[p] = "drop"
    return out


def tracked_paths(repo):
    out = subprocess.run(["git", "ls-files", "-z"], cwd=repo, capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def build(src, dst, cond, paths=None):
    """Copy src's tracked tree into dst as `cond`; returns the plan applied."""
    src, dst = Path(src), Path(dst)
    paths = tracked_paths(src) if paths is None else paths
    actions = plan(paths, cond)
    for p in paths:
        action = actions.get(p)
        if action == "drop" or not (src / p).is_file():
            continue
        target = dst / p
        target.parent.mkdir(parents=True, exist_ok=True)
        if action == "domain":
            target.write_text(domain_claude_md((src / p).read_text(encoding="utf-8")), encoding="utf-8")
        elif action == "minimal":
            target.write_text(MINIMAL_CLAUDE_MD, encoding="utf-8")
        elif p.endswith(".md") and DESIGN_BEGIN in (text := (src / p).read_text(encoding="utf-8")):
            target.write_text(strip_design(text), encoding="utf-8")
        else:
            shutil.copy2(src / p, target)
    return actions


DESIGN_BEGIN, DESIGN_END = "<!-- OPS-72:design:begin -->", "<!-- OPS-72:design:end -->"


def strip_design(text):
    """The experiment's own pre-registration (in EXPERIMENTS.md) is withheld from every condition."""
    out, rest = [], text
    while DESIGN_BEGIN in rest:
        head, _, tail = rest.partition(DESIGN_BEGIN)
        out.append(head)
        _, _, rest = tail.partition(DESIGN_END)
    out.append(rest)
    return "".join(out)
