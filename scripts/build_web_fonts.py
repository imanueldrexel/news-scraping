"""Rebuild the hosted web fonts (SYS-363): the original subset files with our own family names.

Needs `pip install fonttools==4.60.1 brotli==1.1.0` (not a dependency of the app). Downloads each pinned original,
checks its hash, rewrites only the name table (glyphs, metrics, variation axes, copyright and licence records stay),
writes `newscrawler/web/static/fonts/nusa-*-<hash>.woff2` and points fonts.css and base.html at the new names.

    python scripts/build_web_fonts.py
"""
import hashlib
import io
import re
import urllib.request
from pathlib import Path

from fontTools.ttLib import TTFont

WEB = Path(__file__).resolve().parents[1] / "newscrawler" / "web"
FONTS = WEB / "static" / "fonts"
GSTATIC = "https://fonts.gstatic.com/s/"
SANS = GSTATIC + "ibmplexsans/v23/zYXzKVElMYYaJe8bpLHnCwDKr932-G7dytD-Dmu1s"
SERIF = GSTATIC + "sourceserif4/v15/vEFI2_tTDB4M7-auWDN0ahZJW1g"

# (our name, start of the original's SHA-256, original)
SOURCES = [
    ("nusa-sans-cyrillic", "9409ee21", SANS + "yxaKYbABA.woff2"),
    ("nusa-sans-cyrillic-ext", "7d0037a1", SANS + "yxTKYbABA.woff2"),
    ("nusa-sans-greek", "f598dd07", SANS + "yxdKYbABA.woff2"),
    ("nusa-sans-latin", "e2291e84", SANS + "yxeKYY.woff2"),
    ("nusa-sans-latin-ext", "d160e209", SANS + "yxQKYbABA.woff2"),
    ("nusa-sans-vietnamese", "73e7f7b1", SANS + "yxRKYbABA.woff2"),
    ("nusa-serif-cyrillic", "e553fa82", SERIF + "f8tenXg.woff2"),
    ("nusa-serif-cyrillic-ext", "c4fbd999", SERIF + "W8tenXg.woff2"),
    ("nusa-serif-greek", "d69b8909", SERIF + "Y8tenXg.woff2"),
    ("nusa-serif-latin-ext", "155f6e70", SERIF + "V8tenXg.woff2"),
    ("nusa-serif-latin", "f2ea9c12", SERIF + "b8tc.woff2"),
    ("nusa-serif-vietnamese", "eb9684d1", SERIF + "U8tenXg.woff2"),
]

RENAMES = [("IBM Plex Sans", "Nusa Sans"), ("IBMPlexSans", "NusaSans"),
           ("Source Serif 4", "Nusa Serif"), ("SourceSerif4", "NusaSerif")]
LEGAL_IDS = {0, 7, 8, 9, 10, 11, 12, 13, 14}          # copyright, trademark, maker, description, licence: kept
RESERVED = re.compile(r"plex|ibm|source|adobe|adbo", re.I)


def renamed(text: str, name_id: int) -> str:
    for old, new in RENAMES:
        text = text.replace(old, new)
    if name_id == 3:                                   # unique id: "version;vendor;postscript name;vendor"
        text = ";".join(part for part in text.split(";") if not RESERVED.search(part))
    if RESERVED.search(text):
        raise SystemExit("name record %d still holds a reserved word: %r" % (name_id, text))
    return text


def build(data: bytes) -> bytes:
    font = TTFont(io.BytesIO(data), recalcTimestamp=False, recalcBBoxes=False)
    for record in font["name"].names:
        if record.nameID not in LEGAL_IDS:
            record.string = renamed(record.toUnicode(), record.nameID)
    out = io.BytesIO()
    font.flavor = "woff2"
    font.save(out)
    return out.getvalue()


def main() -> None:
    names = {}
    for stem, expected, url in SOURCES:
        data = urllib.request.urlopen(url, timeout=60).read()
        if not hashlib.sha256(data).hexdigest().startswith(expected):
            raise SystemExit("the original of %s changed: %s" % (stem, url))
        built = build(data)
        names[stem] = "%s-%s.woff2" % (stem, hashlib.sha256(built).hexdigest()[:8])
        (FONTS / names[stem]).write_bytes(built)
        print(names[stem], len(built))
    for path in (FONTS / "fonts.css", WEB / "templates" / "base.html"):
        text = path.read_bytes().decode("utf-8")
        for stem, name in names.items():
            old = stem.replace("nusa-sans", "(?:nusa-sans|ibm-plex-sans)").replace(
                "nusa-serif", "(?:nusa-serif|source-serif-4)")
            text = re.sub(r"(/static/fonts/)%s-[0-9a-f]{8}\.woff2" % old, r"\g<1>" + name, text)
        for old, new in (("'IBM Plex Sans'", "'Nusa Sans'"), ("'Source Serif 4'", "'Nusa Serif'")):
            text = text.replace(old, new)
        path.write_bytes(text.encode("utf-8"))


if __name__ == "__main__":
    main()
