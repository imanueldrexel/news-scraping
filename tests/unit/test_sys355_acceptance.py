"""SYS-355 (#729, ADR-057) acceptance tests AC1 and AC2: the committed 3D engine bundle is reproducible and CDN-free.

Frozen at the Red commit. They read bytes only: no Node, no npm, no network, no DB.

AC1  every sha256 in `jaringan3d.build.json` matches the bytes on disk (source, lockfile, every output); an edited
     source without a rebuild fails; `three` 0.188.0 and `d3-force-3d` 3.0.9 are exact pins; the files are LF; the
     licence file names the seven packages under their licence; the bundle plus the worker are <= 170 KB gzipped.
AC2  the bundle, the worker and `frontend/jaringan3d/` sources hold no absolute URL but the w3.org namespaces and
     wa.me, no `eval`, `new Function` or blob worker, none of the six OPS-88 forbidden boundary terms (that scan
     skips `.js`, so it is applied here), and no `node_modules` is tracked.

AC3 (`npm --prefix frontend/jaringan3d run check`), AC4 and AC5 (`scripts/check_jaringan3d.py`) are live checks.
"""
import gzip
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts.export_springboard_features import FORBIDDEN_BOUNDARY_TERMS

ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = "frontend/jaringan3d"
STATIC = "newscrawler/web/static"
BUILD_JSON = f"{STATIC}/jaringan3d.build.json"
BUNDLE = f"{STATIC}/jaringan3d.js"
WORKER = f"{STATIC}/jaringan3d.worker.js"
LICENSES = f"{STATIC}/jaringan3d.LICENSES.txt"
LOCKFILE = f"{SRC_DIR}/package-lock.json"
OUTPUTS = [BUNDLE, WORKER, LICENSES]
GZIP_BUDGET = 170 * 1000          # "170 KB", counted the strict way (decimal)

ALLOWED_URL_PREFIXES = ("http://www.w3.org/", "https://wa.me/")
URL_RE = re.compile(r"""https?://[^\s"'`<>)\\]+""", re.IGNORECASE)
FORBIDDEN_CODE = {
    "eval": re.compile(r"\beval\s*\("),
    "new Function": re.compile(r"\bnew\s+Function\b"),
    "blob worker (new Blob)": re.compile(r"\bnew\s+Blob\b"),
    "blob worker (createObjectURL)": re.compile(r"\bcreateObjectURL\b"),
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_build(root: Path = ROOT) -> dict:
    return json.loads((root / BUILD_JSON).read_text(encoding="utf-8"))


def _source_files(root: Path = ROOT):
    """Every file of frontend/jaringan3d/ except the lockfile and node_modules (never committed)."""
    base = root / SRC_DIR
    out = []
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if not p.is_file() or "/node_modules/" in "/" + rel or rel == LOCKFILE:
            continue
        out.append(rel)
    return out


def verify_hashes(root: Path = ROOT) -> list:
    """Problems found comparing jaringan3d.build.json with the bytes under `root` (empty = consistent)."""
    problems = []
    build = _load_build(root)
    for section in ("sources", "lockfile", "outputs"):
        for rel, want in sorted(build[section].items()):
            p = root / rel
            if not p.is_file():
                problems.append(f"{section}: {rel} is listed but missing")
            elif _sha(p) != want:
                problems.append(f"{section}: {rel} hash differs (rebuild with npm run build)")
    listed = set(build["sources"])
    for rel in _source_files(root):
        if rel not in listed:
            problems.append(f"sources: {rel} exists but is not listed")
    return problems


def _scan_text(name: str, text: str) -> list:
    problems = []
    for m in URL_RE.finditer(text):
        if not m.group(0).startswith(ALLOWED_URL_PREFIXES):
            problems.append(f"{name}: absolute URL {m.group(0)[:80]}")
    for label, rx in FORBIDDEN_CODE.items():
        if rx.search(text):
            problems.append(f"{name}: {label}")
    low = text.lower()
    for term in FORBIDDEN_BOUNDARY_TERMS:
        if term.lower() in low:
            problems.append(f"{name}: OPS-88 term {term!r}")
    return problems


def _scanned_files(root: Path = ROOT) -> list:
    """The bundle, the worker and every frontend/jaringan3d source (the lockfile's registry URLs are npm's own)."""
    return [BUNDLE, WORKER] + _source_files(root)


def _tracked(*pathspec) -> list:
    out = subprocess.run(["git", "ls-files", "-z", "--", *pathspec], cwd=ROOT, capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


# --------------------------------------------------------------------------------------------------- AC1

class TestAC1BuildIsReproducible:
    def test_the_committed_files_exist(self):
        for rel in [BUILD_JSON, LOCKFILE, f"{SRC_DIR}/package.json"] + OUTPUTS:
            assert (ROOT / rel).is_file(), f"{rel} is missing"
        assert len(_load_build()["sources"]) >= 4

    def test_every_hash_in_build_json_matches_the_bytes_on_disk(self):
        assert verify_hashes() == []

    def test_build_json_covers_the_package_manifest_and_the_build_script(self):
        build = _load_build()
        assert f"{SRC_DIR}/package.json" in build["sources"]
        assert f"{SRC_DIR}/build.mjs" in build["sources"]
        assert set(build["lockfile"]) == {LOCKFILE}
        assert set(build["outputs"]) == set(OUTPUTS)

    def test_editing_a_source_without_rebuilding_fails_the_check(self, tmp_path):
        for rel in [BUILD_JSON, LOCKFILE] + OUTPUTS + _source_files():
            dest = tmp_path / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, dest)
        assert verify_hashes(tmp_path) == []
        victim = next(r for r in _source_files() if r.endswith(".js"))
        with open(tmp_path / victim, "ab") as f:
            f.write(b"\n// edited, not rebuilt\n")
        assert any(victim in p for p in verify_hashes(tmp_path))

    def test_editing_an_output_or_the_lockfile_fails_the_check(self, tmp_path):
        for rel in [BUILD_JSON, LOCKFILE] + OUTPUTS + _source_files():
            dest = tmp_path / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, dest)
        for rel in (BUNDLE, LOCKFILE):
            original = (tmp_path / rel).read_bytes()
            (tmp_path / rel).write_bytes(original + b"\n")
            assert any(rel in p for p in verify_hashes(tmp_path))
            (tmp_path / rel).write_bytes(original)
        assert verify_hashes(tmp_path) == []

    def test_a_new_unlisted_source_fails_the_check(self, tmp_path):
        for rel in [BUILD_JSON, LOCKFILE] + OUTPUTS + _source_files():
            dest = tmp_path / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, dest)
        (tmp_path / SRC_DIR / "src").mkdir(parents=True, exist_ok=True)
        (tmp_path / SRC_DIR / "src" / "stray.js").write_text("export const x = 1\n")
        assert any("stray.js" in p for p in verify_hashes(tmp_path))

    def test_three_and_d3_force_3d_are_exact_pins(self):
        pkg = json.loads((ROOT / SRC_DIR / "package.json").read_text(encoding="utf-8"))
        deps = pkg["dependencies"]
        assert deps["three"] == "0.188.0"
        assert deps["d3-force-3d"] == "3.0.9"
        assert re.fullmatch(r"\d+\.\d+\.\d+", pkg["devDependencies"]["esbuild"]), "esbuild must be an exact pin"
        assert "check" in pkg["scripts"], "npm run check is AC3"
        lock = json.loads((ROOT / LOCKFILE).read_text(encoding="utf-8"))
        assert lock["packages"]["node_modules/three"]["version"] == "0.188.0"
        assert lock["packages"]["node_modules/d3-force-3d"]["version"] == "3.0.9"
        build = _load_build()
        assert build["three"] == "0.188.0" and build["d3-force-3d"] == "3.0.9"
        assert build["esbuild"] == pkg["devDependencies"]["esbuild"]

    def test_files_are_lf_and_pinned_lf_by_gitattributes(self):
        files = [BUILD_JSON, LOCKFILE] + OUTPUTS + _source_files()
        for rel in files:
            assert b"\r" not in (ROOT / rel).read_bytes(), f"{rel} has a CR; see .gitattributes"
        out = subprocess.run(["git", "check-attr", "eol", "--", *files], cwd=ROOT, capture_output=True,
                             check=True).stdout.decode()
        for line in out.splitlines():
            if line.strip():
                assert line.endswith("eol: lf"), f".gitattributes does not pin {line}"

    def test_licence_file_names_every_bundled_package_under_its_licence(self):
        text = (ROOT / LICENSES).read_text(encoding="utf-8")
        found = {m.group(1): m.group(2) for m in re.finditer(r"^==\s*(\S+)\s+\S+\s+\((MIT|ISC)\)\s*==", text, re.M)}
        for name in ("three", "d3-force-3d", "d3-binarytree", "d3-octree"):
            assert found.get(name) == "MIT", f"{name} (MIT) is not named in {LICENSES}"
        for name in ("d3-dispatch", "d3-quadtree", "d3-timer"):
            assert found.get(name) == "ISC", f"{name} (ISC) is not named in {LICENSES}"
        assert "Permission is hereby granted" in text and "Permission to use, copy, modify" in text

    def test_bundle_plus_worker_are_within_170_kb_gzipped(self):
        total = sum(len(gzip.compress((ROOT / rel).read_bytes(), 9)) for rel in (BUNDLE, WORKER))
        assert 0 < total <= GZIP_BUDGET, f"{total} bytes gzipped"

    def test_the_bundle_and_worker_are_non_trivial_and_mount_is_exported(self):
        assert (ROOT / BUNDLE).stat().st_size > 50_000
        assert (ROOT / WORKER).stat().st_size > 5_000
        assert "Jaringan3D" in (ROOT / BUNDLE).read_text(encoding="utf-8")


# --------------------------------------------------------------------------------------------------- AC2

class TestAC2BundleIsSelfContained:
    def test_scanned_set_includes_bundle_worker_and_sources(self):
        files = _scanned_files()
        assert BUNDLE in files and WORKER in files
        assert any(f.startswith(f"{SRC_DIR}/src/") for f in files)
        assert not any("node_modules" in f for f in files)

    def test_the_scan_catches_what_it_is_meant_to_catch(self):
        assert _scan_text("t", "fetch('https://cdn.example.com/a.js')")
        assert _scan_text("t", "var x = eval('1')")
        assert _scan_text("t", "new Function('return 1')")
        assert _scan_text("t", "new Worker(URL.createObjectURL(new Blob([s])))")
        assert _scan_text("t", "const price_source = 1")
        assert _scan_text("t", "from YFinance")
        assert _scan_text("t", "xmlns='http://www.w3.org/1999/xhtml' https://wa.me/62812") == []

    def test_only_w3_namespaces_and_wa_me_are_absolute_urls(self):
        problems = []
        for rel in _scanned_files():
            for m in URL_RE.finditer((ROOT / rel).read_text(encoding="utf-8")):
                if not m.group(0).startswith(ALLOWED_URL_PREFIXES):
                    problems.append(f"{rel}: {m.group(0)[:80]}")
        assert problems == []

    def test_no_eval_new_function_or_blob_worker(self):
        problems = []
        for rel in _scanned_files():
            text = (ROOT / rel).read_text(encoding="utf-8")
            for label, rx in FORBIDDEN_CODE.items():
                if rx.search(text):
                    problems.append(f"{rel}: {label}")
        assert problems == []

    def test_none_of_the_six_ops88_boundary_terms_occurs(self):
        assert len(FORBIDDEN_BOUNDARY_TERMS) == 6
        problems = []
        for rel in _scanned_files():
            low = (ROOT / rel).read_text(encoding="utf-8").lower()
            problems += [f"{rel}: {t}" for t in FORBIDDEN_BOUNDARY_TERMS if t.lower() in low]
        assert problems == []

    def test_the_worker_is_a_real_same_origin_file_not_a_blob(self):
        bundle = (ROOT / BUNDLE).read_text(encoding="utf-8")
        assert "jaringan3d.worker.js" in bundle
        assert "new Worker" in bundle

    def test_no_node_modules_is_tracked(self):
        assert [p for p in _tracked() if "node_modules" in p.split("/")] == []
        assert "frontend/jaringan3d/node_modules/" in (ROOT / ".gitignore").read_text(encoding="utf-8")

    def test_no_source_or_build_tool_lives_under_newscrawler_or_scripts(self):
        offenders = [p for p in _tracked("newscrawler", "scripts")
                     if p.endswith((".mjs", ".ts", ".jsx", ".tsx")) or p.endswith("package.json")
                     or p.endswith("package-lock.json")]
        assert offenders == []
        js_in_scripts = [p for p in _tracked("scripts") if p.endswith(".js")]
        assert js_in_scripts == []
