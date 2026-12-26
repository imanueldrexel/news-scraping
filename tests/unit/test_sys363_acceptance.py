"""SYS-363 (#749): the modified font files are renamed as the licence asks.

AC1 no family, unique, full or PostScript name record holds a reserved word; copyright and licence records stay.
AC2 no font-family value, font variable or local() entry holds one; every font file is named by its content hash.
AC3 each publisher's licence text with its reserved-name line, and a notice with the originals and the rebuild script.

No DB, no network. The venv has no Brotli, so the WOFF2 stream is unpacked with node.
"""
import hashlib
import re
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

import newscrawler.web.app as app_mod

WEB = Path(app_mod.__file__).parent
ROOT = Path(__file__).resolve().parents[2]
FONTS = WEB / "static" / "fonts"
FILES = sorted(FONTS.glob("*.woff2"))
RESERVED = re.compile(r"plex|ibm|source|adobe", re.I)
LEGAL_IDS = {0, 7, 8, 9, 10, 11, 12, 13, 14}      # copyright, trademark, maker, description, licence


def _base128(data, at):
    value = 0
    while True:
        byte = data[at]
        at += 1
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            return value, at


def _name_records(path):
    """[(nameID, text)] of a WOFF2 file."""
    data = path.read_bytes()
    assert data[:4] == b"wOF2", path.name
    count, = struct.unpack_from(">H", data, 12)
    packed, = struct.unpack_from(">I", data, 20)
    at, offset, name = 48, 0, None
    for _ in range(count):
        flags = data[at]
        at += 1
        known, version = flags & 0x3F, flags >> 6
        tag = None
        if known == 63:
            tag, at = data[at:at + 4], at + 4
        length, at = _base128(data, at)
        transformed = version != 3 if known in (10, 11) else version != 0      # glyf and loca count the other way
        if transformed:
            length, at = _base128(data, at)
        if known == 5 or tag == b"name":
            name = (offset, length)
        offset += length
    assert shutil.which("node"), "node is needed to unpack WOFF2"
    out = subprocess.run(["node", "-e", "const z=require('zlib');const c=[];process.stdin.on('data',d=>c.push(d))"
                          ".on('end',()=>process.stdout.write(z.brotliDecompressSync(Buffer.concat(c))))"],
                         input=data[at:at + packed], capture_output=True, check=True).stdout
    table = out[name[0]:name[0] + name[1]]
    _, records, strings = struct.unpack_from(">HHH", table)
    found = []
    for i in range(records):
        platform, _, _, name_id, length, start = struct.unpack_from(">6H", table, 6 + 12 * i)
        raw = table[strings + start:strings + start + length]
        found.append((name_id, raw.decode("mac_roman" if platform == 1 else "utf-16-be")))
    return found


# ------------------------------------------------------------------------------------------------ AC1
@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_ac1_no_name_record_holds_a_reserved_word(path):
    records = _name_records(path)
    assert {1, 3, 4, 6} <= {i for i, _ in records}
    assert [(i, v) for i, v in records if i not in LEGAL_IDS and RESERVED.search(v)] == []
    assert not RESERVED.search(path.name), path.name


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_ac1_the_copyright_and_licence_records_stay(path):
    records = dict(_name_records(path))
    assert records[14] == "http://scripts.sil.org/OFL"
    if "sans" in path.name:
        assert records[0] == "Copyright 2019 IBM Corp. All rights reserved."
    else:
        assert "Adobe Systems Incorporated" in records[0] and "Reserved Font Name" in records[0]


def test_ac1_all_twelve_subsets_are_still_there():
    assert len(FILES) == 12


# ------------------------------------------------------------------------------------------------ AC2
def _served_sources():
    static = WEB / "static"
    return list(static.glob("*.css")) + list(FONTS.glob("*.css")) + list((WEB / "templates").glob("*.html")) \
        + list(static.glob("*.js"))


def test_ac2_no_font_family_variable_or_local_entry_holds_a_reserved_word():
    for path in _served_sources():
        text = path.read_text(encoding="utf-8")
        named = re.findall(r"""(?:font-family|--font-[\w-]+|fontFamily)\s*[:=]\s*([^;{}\n]+)""", text)
        named += re.findall(r"local\(([^)]*)\)", text) if path.suffix == ".css" else []
        named += re.findall(r"""\.font\s*=\s*([^;\n]+)""", text) if path.name != "jaringan3d.js" else []
        assert [v for v in named if RESERVED.search(v)] == [], path.name
        assert not re.search(r"IBM ?Plex|Source ?Serif|ibm-plex|source-serif", text, re.I), path.name


def test_ac2_the_stylesheet_and_preload_name_files_by_content():
    css = (FONTS / "fonts.css").read_text(encoding="utf-8")
    urls = set(re.findall(r"url\(([^)]+)\)", css))
    assert {u.rsplit("/", 1)[1] for u in urls} == {p.name for p in FILES}
    for path in FILES:
        assert path.name.endswith(hashlib.sha256(path.read_bytes()).hexdigest()[:8] + ".woff2"), path.name
    preload = re.findall(r'rel="preload" href="/static/fonts/([^"]+)"',
                         (WEB / "templates" / "base.html").read_text(encoding="utf-8"))
    assert preload and all((FONTS / name).is_file() for name in preload)


# ------------------------------------------------------------------------------------------------ AC3
def test_ac3_licences_keep_their_reserved_name_lines():
    sans = (FONTS / "OFL-NusaSans.txt").read_text(encoding="utf-8")
    serif = (FONTS / "OFL-NusaSerif.txt").read_text(encoding="utf-8")
    assert re.search(r"IBM Corp\. with Reserved Font Name \"Plex\"", sans)
    assert re.search(r"Adobe .*with Reserved Font Name .Source.", serif)
    for text in (sans, serif):
        assert "SIL OPEN FONT LICENSE Version 1.1" in text
    assert sorted(p.name for p in FONTS.glob("OFL-*")) == ["OFL-NusaSans.txt", "OFL-NusaSerif.txt"]


def test_ac3_the_notice_names_the_originals_and_the_rebuild_script():
    notice = (FONTS / "NOTICE.txt").read_text(encoding="utf-8")
    for needed in ("modified", "IBM Plex Sans", "Source Serif 4", "scripts/build_web_fonts.py"):
        assert needed in notice
    assert (ROOT / "scripts" / "build_web_fonts.py").is_file()
