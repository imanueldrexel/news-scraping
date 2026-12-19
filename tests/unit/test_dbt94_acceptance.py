"""DBT-94 (#632): the hash-pinned ticker guide data/ticker_eval/ticker_guide.md keeps LF bytes on any checkout."""
import hashlib
import io
import os
import re
import subprocess
import tarfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GUIDE = "data/ticker_eval/ticker_guide.md"
TICKER_E1 = os.path.join(REPO, "scripts", "experiments", "ticker_e1.py")


def _git(*args):
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, check=True).stdout


def _frozen_guide_sha256():
    # Read the pin from source: importing ticker_e1 pulls in the DB and LLM clients.
    with open(TICKER_E1, encoding="utf-8") as f:
        match = re.search(r'^FROZEN_GUIDE_SHA256 = "([0-9a-f]{64})"$', f.read(), re.M)
    assert match, "FROZEN_GUIDE_SHA256 not found in %s" % TICKER_E1
    return match.group(1)


def test_ac1_archived_guide_under_autocrlf_hashes_to_frozen_sha256(tmp_path):
    tar = _git("-c", "core.autocrlf=true", "archive", "--format=tar", "HEAD", "--", GUIDE)
    with tarfile.open(fileobj=io.BytesIO(tar)) as archive:
        archive.extractall(str(tmp_path))
    with open(os.path.join(str(tmp_path), GUIDE), "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    assert digest == _frozen_guide_sha256()


def test_ac2_ticker_guide_is_pinned_eol_lf():
    out = _git("check-attr", "eol", "--", GUIDE).decode().strip()
    assert out == "%s: eol: lf" % GUIDE
