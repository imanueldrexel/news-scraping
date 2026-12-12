"""QA 2026-12-12 (SRC-79): re-introduce each AC1/AC2 behaviour as a mutant in a git-archive copy
and confirm tests/unit/test_src79_acceptance.py goes red. Never touches the live tree."""
import shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PY = ROOT / "venv" / "Scripts" / "python.exe"
PROBE = "scripts/experiments/probe_homepage_freshness.py"
TEST = "tests/unit/test_src79_acceptance.py"

MUTANTS = {
    "M1 no dedup of repeated links": ("        if link not in seen:", "        if True:"),
    "M2 link not in _get_link form (no ?page=all)": ('/read{m.group(1)}/{m.group(2)}?page=all"', '/read{m.group(1)}/{m.group(2)}"'),
    "M3 any host accepted": (r"(?:https?://(?:www\.)?wartaekonomi\.co\.id)?", r"(?:https?://[^/]+)?"),
    "M4 p90 bar strict (< 30)": ("p90 <= MAX_P90_MIN", "p90 < MAX_P90_MIN"),
    "M5 coverage bar strict (> 0.95)": ("coverage >= MIN_COVERAGE", "coverage > MIN_COVERAGE"),
    "M6 one day is enough": ("len(per_day) == 2 and all(", "len(per_day) >= 1 and all("),
    "M7 one passing day is enough (any)": ('all(d.status == "PASS" for d in per_day.values())', 'any(d.status == "PASS" for d in per_day.values())'),
    "M8 undated page counts as lag 0": ("            unjoined += 1\n            continue", "            unjoined += 1\n            pub = seen"),
    "M9 n=0 day is not UNMEASURED": ("if not lags or coverage is None:", "if coverage is None:"),
    "M10 p50 used for the bar": ("p90 = psf.pct(lags, 0.9)", "p90 = psf.pct(lags, 0.5)"),
    "M11 first pass counted as new": ("        if p <= 1:\n            continue", "        if False:\n            continue"),
}


def run(dest: Path):
    r = subprocess.run([str(PY), "-m", "pytest", TEST, "-q", "-x", "-p", "no:cacheprovider"], cwd=dest,
                       capture_output=True, text=True)
    return r.returncode, (r.stdout.strip().splitlines() or [""])[-1]


def main():
    tmp = Path(tempfile.mkdtemp(prefix="qa_src79_"))
    try:
        tar = tmp / "tree.tar"
        subprocess.run(["git", "archive", "-o", str(tar), "HEAD"], cwd=ROOT, check=True)
        dest = tmp / "t"; dest.mkdir()
        subprocess.run(["tar", "-xf", str(tar), "-C", str(dest)], check=True)
        rc, last = run(dest)
        print(f"control: rc={rc} {last}")
        if rc != 0:
            sys.exit("control is not green")
        probe = dest / PROBE
        orig = open(probe, encoding="utf-8", newline="").read()
        killed = 0
        for name, (old, new) in MUTANTS.items():
            text = orig
            if old not in text:
                text = text.replace("\r\n", "\n")
                if old not in text:
                    print(f"{name}: PATTERN NOT FOUND"); continue
            assert text.count(old) == 1, (name, text.count(old))
            open(probe, "w", encoding="utf-8", newline="").write(text.replace(old, new))
            rc, last = run(dest)
            ok = rc != 0
            killed += ok
            print(f"{name}: {'KILLED' if ok else 'SURVIVED'} ({last})")
            open(probe, "w", encoding="utf-8", newline="").write(orig)
        print(f"{killed}/{len(MUTANTS)} killed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


main()
