"""SYS-348 (#721): export the public-safe editions.

Copies every `YYYY-MM-DD-edition.json` of the digests directory to `--out`, scrubbed of the
market strip and of every benchmark / FX figure (`core.public_safe`). Nothing else leaves:
never the markdown editions, the PDFs or the WhatsApp teasers. The source directory is only read.

    venv\\Scripts\\python.exe scripts/export_public_editions.py --out <dir> [--src <digests dir>]

`--src` defaults to NEWSLETTER_DIGESTS_DIR, then the repo's `digests/`. Exit 0 when done, 1 on a bad input.
The export is public by definition: it scrubs whatever NUSARADAR_PUBLIC_SAFE says.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO_ROOT / ".env")

from newscrawler.core import public_safe  # noqa: E402

EDITION_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-edition\.json$")


def export(src: Path, out: Path) -> list:
    """Write the scrubbed copy of every edition.json of `src` into `out`; return the file names."""
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for path in sorted(src.iterdir()):
        if not (path.is_file() and EDITION_RE.match(path.name)):
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        scrubbed = public_safe.scrub_edition_payload(payload)
        (out / path.name).write_text(json.dumps(scrubbed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written.append(path.name)
    return written


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="Directory to write the scrubbed *-edition.json files to")
    ap.add_argument("--src", default=None, help="Digests directory (default: NEWSLETTER_DIGESTS_DIR or digests/)")
    args = ap.parse_args(argv)
    src = Path(args.src or os.environ.get("NEWSLETTER_DIGESTS_DIR", "").strip() or REPO_ROOT / "digests")
    out = Path(args.out)
    if not src.is_dir():
        print(f"source directory not found: {src}", file=sys.stderr)
        return 1
    if out.resolve() == src.resolve():
        print("--out must not be the source directory", file=sys.stderr)
        return 1
    written = export(src, out)
    print(f"exported {len(written)} public-safe edition(s) to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
