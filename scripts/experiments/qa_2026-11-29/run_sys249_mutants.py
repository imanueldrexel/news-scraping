"""QA of SYS-249 (#534), 2026-11-29: re-introduce each fixed behaviour as a mutant in a COPY of the tree
(newscrawler/ + scripts/**/*.py + the acceptance test) and confirm tests/unit/test_sys249_acceptance.py goes red.

    venv\\Scripts\\python.exe scripts\\experiments\\qa_2026-11-29\\run_sys249_mutants.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
PY = os.path.join(ROOT, "venv", "Scripts", "python.exe")
TEST = "tests/unit/test_sys249_acceptance.py"
ATOMS = "newscrawler/core/event_atoms.py"
SEARCH = "scripts/experiments/timeline_r5_search.py"

MUTANTS = [
    ("no_span_veto", ATOMS,
     "        distance[np.abs(times[:, None] - times[None, :]) > max_span_hours * 3600.0] = _VETOED\n",
     "        pass\n"),
    ("span_veto_ge", ATOMS,
     "> max_span_hours * 3600.0] = _VETOED", ">= max_span_hours * 3600.0] = _VETOED"),
    ("default_span_168", ATOMS,
     "DEFAULT_MAX_SPAN_HOURS = 72.0", "DEFAULT_MAX_SPAN_HOURS = 168.0"),
    ("evorg2_drop_economic", ATOMS,
     'EXCLUDED_EVENT_TYPES = frozenset({"market_movement", "commodity_price", "economic_data"})',
     'EXCLUDED_EVENT_TYPES = frozenset({"market_movement", "commodity_price"})'),
    ("evorg2_ignore_map", ATOMS,
     "et = event_types.get(article.sitemap_id) if event_types is not None else getattr(article, \"event_type\", None)",
     "et = getattr(article, \"event_type\", None)"),
    ("cut0_via_fcluster", ATOMS,
     "    if cut == 0.0:\n", "    if False:\n"),
    ("no_read_only", SEARCH,
     '    with db_client.get_session() as session:\n        session.execute(text("SET TRANSACTION READ ONLY"))\n',
     '    with db_client.get_session() as session:\n'),
    ("no_spend_cap", SEARCH,
     "            if self.spent + self.reserved + est_usd > limit + 1e-12:\n                return False\n",
     "            pass\n"),
    ("overwrites_frozen", SEARCH,
     "    out_path = os.path.join(out_dir, SEARCH_REPORT)\n",
     "    open(os.path.join(out_dir, 'r5_gates_dev.json'), 'w').write('{}')\n"
     "    out_path = os.path.join(out_dir, SEARCH_REPORT)\n"),
]


def copy_tree(dst):
    shutil.copytree(os.path.join(ROOT, "newscrawler"), os.path.join(dst, "newscrawler"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    for base, _, files in os.walk(os.path.join(ROOT, "scripts")):
        if "__pycache__" in base:
            continue
        for f in files:
            if f.endswith(".py"):
                rel = os.path.relpath(os.path.join(base, f), ROOT)
                os.makedirs(os.path.dirname(os.path.join(dst, rel)), exist_ok=True)
                shutil.copy2(os.path.join(ROOT, rel), os.path.join(dst, rel))
    os.makedirs(os.path.join(dst, "tests", "unit"))
    for rel in ("tests/unit/__init__.py", "tests/unit/conftest.py", TEST, "pytest.ini"):
        shutil.copy2(os.path.join(ROOT, rel), os.path.join(dst, rel))


def run(dst):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", POSTGRES_DB_PORT="1", TELEGRAM_BOT_TOKEN="")
    p = subprocess.run([PY, "-m", "pytest", TEST, "-q", "-p", "no:cacheprovider"], cwd=dst, env=env,
                       capture_output=True, text=True)
    return p.returncode, (p.stdout.strip().splitlines() or [""])[-1]


def main():
    scratch = tempfile.mkdtemp(prefix="qa_sys249_")
    copy_tree(scratch)
    code, tail = run(scratch)
    print(f"CONTROL  rc={code}  {tail}")
    if code != 0:
        return 2
    survived = 0
    for name, rel, old, new in MUTANTS:
        path = os.path.join(scratch, rel)
        src = open(path, encoding="utf-8", newline="").read()
        if src.count(old) != 1:
            print(f"SKIP     {name}: pattern occurs {src.count(old)} times")
            survived += 1
            continue
        open(path, "w", encoding="utf-8", newline="").write(src.replace(old, new))
        code, tail = run(scratch)
        open(path, "w", encoding="utf-8", newline="").write(src)
        verdict = "KILLED" if code != 0 else "SURVIVED"
        survived += code == 0
        print(f"{verdict:8} {name}  {tail}")
    shutil.rmtree(scratch, ignore_errors=True)
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
