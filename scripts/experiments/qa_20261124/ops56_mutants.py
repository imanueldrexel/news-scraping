"""QA of OPS-56 AC1: re-introduce each fixed behaviour's bug in a scratch copy of the tree and run the AC tests.
Usage: python ops56_mutants.py <scratch tree with newscrawler/ and tests/unit/test_ops56_acceptance.py>"""
import os
import subprocess
import sys

PANEL = "newscrawler/core/judge_panel.py"
PROVIDER = "newscrawler/core/extraction_provider.py"
RAISE = ("        if reply.cut_at is not None:\n"
         "            raise NoAnswer(f\"{judge.name}: reply cut at max_tokens={reply.cut_at} for {key}\")\n")
LOG = "        self.log_usage(f\"eval:{judge.name}\", reply.input_tokens, reply.output_tokens, usd)\n"
CACHE = "        self.cache[(judge.name, key)] = reply.text\n"

MUTANTS = {
    "panel ignores cut_at (the bug)": (PANEL, RAISE, ""),
    "provider never sets cut_at": (PROVIDER, "            cut_at = self._max_tokens\n", "            cut_at = None\n"),
    "raise before the spend is logged": (PANEL, LOG + RAISE, RAISE + LOG),
    "cache before the raise": (PANEL, RAISE + CACHE, CACHE + RAISE),
    "reason drops the cap": (PANEL, "max_tokens={reply.cut_at} for {key}", "max_tokens for {key}"),
}


def main(tree: str) -> int:
    py = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
                      "venv", "Scripts", "python.exe")
    survivors = 0
    for name, (rel, old, new) in MUTANTS.items():
        path = os.path.join(tree, rel)
        original = open(path, encoding="utf-8", newline="").read()
        src = original.replace("\r\n", "\n")
        if src.count(old) != 1:
            print(f"SKIP {name}: anchor found {src.count(old)} times")
            survivors += 1
            continue
        open(path, "w", encoding="utf-8", newline="").write(src.replace(old, new))
        try:
            r = subprocess.run([py, "-m", "pytest", "tests/unit/test_ops56_acceptance.py", "-q", "-p",
                                "no:cacheprovider"], cwd=tree, capture_output=True, text=True,
                               env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        finally:
            open(path, "w", encoding="utf-8", newline="").write(original)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
        killed = r.returncode != 0
        survivors += not killed
        print(f"{'KILLED ' if killed else 'SURVIVED'} {name}: {last}")
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
