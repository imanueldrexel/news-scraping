#!/usr/bin/env python3
"""
SYS-212 (#478) design probe, 2026-11-19: on a real KSEI > 1% holder file, compare
owner-group rules -- SYS-212's "non-custodian stake >= 20%" against the file's own
CONTROLLER_OR_AFFILIATE flag (issuer-reported via IDX form E009).

Read-only; stdlib only (the venv has no xlsx reader yet). The custodian test is a
rough name/classification proxy, not SYS-121's committed pattern list.

    venv\\Scripts\\python.exe scripts/experiments/probe_ksei_groups.py data/ksei/<file>.xlsx
"""
import collections
import sys
import xml.etree.ElementTree as ET
import zipfile

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
HEADER_ROW = 5
MAX_GROUP = 60  # SYS-212 AC3's split size

CUSTODIAN_CLASSES = {"Securities Company", "Private Bank"}
CUSTODIAN_WORDS = ("S/A", "A/C", "NOMINEE", "CUSTOD", "CLIENT", "BRANCH", "MASYARAKAT",
                   "PRIVATE LIMITED", "SECURITIES", "BANK OF SINGAPORE", "PTE LTD", "PTE. LTD")
LEGAL_WORDS = {"PT", "TBK", "PT.", "TBK.", "(PERSERO)", "PERSERO", "PERSEROAN", "PERUSAHAAN"}


def read_rows(path):
    z = zipfile.ZipFile(path)
    strings = [''.join(t.text or '' for t in si.iter(NS + 't'))
               for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall(NS + 'si')]
    rows = []
    for r in ET.fromstring(z.read('xl/worksheets/sheet1.xml')).iter(NS + 'row'):
        cells = {}
        for c in r.findall(NS + 'c'):
            v = c.find(NS + 'v')
            col = ''.join(ch for ch in c.get('r') if ch.isalpha())
            cells[col] = (strings[int(v.text)] if c.get('t') == 's' else v.text) if v is not None else ''
        rows.append(cells)
    header = rows[HEADER_ROW - 1]
    return [{header[k]: v for k, v in row.items() if k in header} for row in rows[HEADER_ROW:]]


def norm(name):
    return ' '.join(w for w in name.upper().replace(',', ' ').split() if w not in LEGAL_WORDS)


def is_custodian(row):
    name = row['INVESTOR_NAME'].upper()
    return row['INVESTOR_CLASSIFICATION'] in CUSTODIAN_CLASSES or any(w in name for w in CUSTODIAN_WORDS)


RULES = {
    "A stake>=20 non-custodian (SYS-212)": lambda r: float(r['PERCENTAGE']) >= 20 and not is_custodian(r),
    "B flag CONTROLLER or AFFILIATE": lambda r: r['CONTROLLER_OR_AFFILIATE'] != '',
    "B' flag CONTROLLER only": lambda r: r['CONTROLLER_OR_AFFILIATE'] == 'CONTROLLER',
    "C A or B": lambda r: (float(r['PERCENTAGE']) >= 20 and not is_custodian(r))
                          or r['CONTROLLER_OR_AFFILIATE'] != '',
    # Issuers flag the controller's custodian/nominee accounts as affiliates (UOB
    # Nominees, UBS AG Singapore, LGT Bank), which chains unrelated groups.
    "B2 flag, non-custodian": lambda r: r['CONTROLLER_OR_AFFILIATE'] != '' and not is_custodian(r),
    "C2 A or B2": lambda r: not is_custodian(r)
                            and (float(r['PERCENTAGE']) >= 20 or r['CONTROLLER_OR_AFFILIATE'] != ''),
}


def groups(rows, rule):
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    issuer_by_name = {norm(r['ISSUER_NAME']): r['SHARE_CODE'] for r in rows}
    issuers = {r['SHARE_CODE'] for r in rows}
    for code in issuers:
        find(code)
    for r in rows:
        if not rule(r):
            continue
        holder = issuer_by_name.get(norm(r['INVESTOR_NAME']), 'H:' + norm(r['INVESTOR_NAME']))
        union(holder, r['SHARE_CODE'])
    comps = collections.defaultdict(set)
    for code in issuers:
        comps[find(code)].add(code)
    return [c for c in comps.values() if len(c) >= 2]


def main(path):
    rows = read_rows(path)
    print(f"{len(rows)} rows, {len({r['SHARE_CODE'] for r in rows})} issuers")
    a = RULES["A stake>=20 non-custodian (SYS-212)"]
    b = RULES["B flag CONTROLLER or AFFILIATE"]
    na, nb, both = sum(map(a, rows)), sum(map(b, rows)), sum(1 for r in rows if a(r) and b(r))
    print(f"edge rows: A {na}, B {nb}, both {both} (A not flagged {na - both}, B under 20%/custodian {nb - both})")
    for name, rule in RULES.items():
        g = groups(rows, rule)
        sizes = sorted((len(c) for c in g), reverse=True)
        print(f"\n== {name}: {len(g)} groups >= 2 listed, {sum(s >= 3 for s in sizes)} >= 3, "
              f"{sum(sizes)} issuers grouped, largest {sizes[:5]}, over {MAX_GROUP}: {sum(s > MAX_GROUP for s in sizes)}")
        for c in sorted(g, key=len, reverse=True)[:5]:
            print(f"   {len(c):3d}: {', '.join(sorted(c)[:14])}{' ...' if len(c) > 14 else ''}")
    probe = ('BBCA', 'AADI', 'ADRO', 'BRPT', 'TPIA', 'INKP', 'INDF', 'ICBP', 'BUMI', 'BBRI')
    for name, rule in RULES.items():
        g = groups(rows, rule)
        where = {code: next((len(c) for c in g if code in c), 1) for code in probe}
        print(f"{name[:2]} group size of {', '.join(f'{k}={v}' for k, v in where.items())}")


if __name__ == "__main__":
    main(sys.argv[1])
