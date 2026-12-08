"""DBT-89 (#580): the hash-pinned timeline guides under data/timeline_eval/ keep LF bytes on any checkout."""
import hashlib
import io
import os
import subprocess
import sys
import tarfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GUIDE_DIR = "data/timeline_eval"
CASE_GUIDE = "data/timeline_eval/moment_case_guide.md"


def _git(*args):
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, check=True).stdout


def test_ac1_every_timeline_guide_is_pinned_eol_lf():
    paths = [p for p in _git("ls-files", GUIDE_DIR).decode().splitlines() if p]
    assert paths, "no tracked file under %s" % GUIDE_DIR
    out = _git("check-attr", "eol", "--", *paths).decode().splitlines()
    not_lf = [line for line in out if not line.endswith(": eol: lf")]
    assert not_lf == []


def test_ac2_archived_case_guide_hashes_to_the_pinned_sha256(tmp_path):
    sys.path.insert(0, os.path.join(REPO, "scripts", "experiments"))
    import timeline_r11_ship_bar

    tar = _git("archive", "--format=tar", "HEAD", "--", CASE_GUIDE)
    with tarfile.open(fileobj=io.BytesIO(tar)) as archive:
        archive.extractall(str(tmp_path))
    with open(os.path.join(str(tmp_path), CASE_GUIDE), "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    assert digest == timeline_r11_ship_bar.CASE_GUIDE_SHA256
