"""QA of SYS-252 (#537), 2026-11-29: re-introduce each fixed behaviour as a mutant in a scratch copy of HEAD and
confirm tests/unit/test_sys252_acceptance.py goes red. Never touches the live tree.

    venv\\Scripts\\python.exe scripts/experiments/qa_20261129/sys252_mutants.py <scratch_dir>
"""
import io
import os
import shutil
import subprocess
import sys
import tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
PY = os.path.join(ROOT, "venv", "Scripts", "python.exe")
R6 = "scripts/experiments/timeline_r6_search.py"
R5S = "scripts/experiments/timeline_r5_search.py"
TEST = "tests/unit/test_sys252_acceptance.py"

MUTANTS = [
    ("M1 anchor gate never refuses", R6,
     "        if not shared_anchor(card_a, card_b, target_id):\n",
     "        if False:\n"),
    ("M2 target name counts as anchor", R6,
     "    return set(story_words.content_words(card.headline)) - target_names\n",
     "    return set(story_words.content_words(card.headline))\n"),
    ("M3 target entity counts as anchor", R6,
     "card_b.entities}) - {target_id}:",
     "card_b.entities}):"),
    ("M4 refusal not counted", R6,
     "            counts[\"no_shared_anchor\"] += 1\n",
     ""),
    ("M5 non-eval usage passes", R6,
     "        if not model_key.startswith(\"eval:\"):\n            raise ValueError(f\"SYS-252: refusing non-eval usage key {model_key!r}\")\n        log_usage(model_key, inp, out, usd)\n",
     "        log_usage(model_key, inp, out, usd)\n"),
    ("M6 exit 0 when incomplete", R6,
     "    return 1 if report[\"incomplete\"] else 0\n",
     "    return 0\n"),
    ("M7 stopped arm scored", R6,
     "    if not stops:\n        rng = random.Random(seed)\n",
     "    if True:\n        rng = random.Random(seed)\n"),
    ("M8 stopped arm not listed incomplete", R6,
     "        if summary[\"merge_stopped_components\"]:\n            incomplete.append(",
     "        if False:\n            incomplete.append("),
    ("M9 cap above $3", R6,
     "MAX_USD = 3.00\n",
     "MAX_USD = 3.50\n"),
    ("M10 no READ ONLY on dataset read", R5S,
     "    with db_client.get_session() as session:\n        session.execute(text(\"SET TRANSACTION READ ONLY\"))\n        for e in entities:\n",
     "    with db_client.get_session() as session:\n        for e in entities:\n"),
    ("M11 report not written", R6,
     "    with open(out_path, \"w\", encoding=\"utf-8\", newline=\"\\n\") as f:\n        json.dump(",
     "    with open(os.devnull, \"w\", encoding=\"utf-8\", newline=\"\\n\") as f:\n        json.dump("),
]


def run(tree: str) -> int:
    r = subprocess.run([PY, "-m", "pytest", TEST, "-q", "-p", "no:cacheprovider", "-x"], cwd=tree,
                       capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    return r.returncode


def main() -> int:
    scratch = sys.argv[1]
    base = os.path.join(scratch, "base")
    if os.path.exists(base):
        shutil.rmtree(base)
    os.makedirs(base)
    archive = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT, capture_output=True, check=True)
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tf:
        tf.extractall(base)
    print(f"baseline: {'green' if run(base) == 0 else 'RED'}")
    survivors = 0
    for name, rel, old, new in MUTANTS:
        path = os.path.join(base, rel)
        src = open(path, encoding="utf-8", newline="").read()
        if "\r\n" in src:       # git archive honours core.autocrlf
            old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        if src.count(old) != 1:
            print(f"{name}: STALE ({src.count(old)} matches)")
            survivors += 1
            continue
        open(path, "w", encoding="utf-8", newline="").write(src.replace(old, new))
        try:
            rc = run(base)
        finally:
            open(path, "w", encoding="utf-8", newline="").write(src)
        killed = rc != 0
        survivors += not killed
        print(f"{name}: {'killed' if killed else 'SURVIVED'}")
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
