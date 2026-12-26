#!/usr/bin/env python3
"""
SYS-350 (#724, ADR-056): write canon.npz, the deterministic alias map for /jaringan (alias entity_id -> canonical id).

    venv\\Scripts\\python.exe scripts/build_entity_canon.py [--output data/general_network] [--compare prev/canon.npz]

Own process, so the network builder's peak stays under its 350 MB gate: it reads entities, entity_aliases and the KSEI
holder rows of entity_relations through a read-only session with JIT off, applies the pure rules of
core/entity_canon.py and writes one file. Nothing in Postgres is changed; delete canon.npz to get today's behaviour.
`--compare` (SYS-353) reads an earlier canon.npz and prints the merges the new map lost, the folded delta and every
newly joined group with a KSEI flag (a member holds KSEI rows).
Exit codes: 0 written, 1 failed.
"""
import argparse
import logging
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from newscrawler.core import entity_canon as ec  # noqa: E402
from newscrawler.core import general_network as gn  # noqa: E402

logger = logging.getLogger("build_entity_canon")
TYPES = ("PERSON", "ORGANIZATION", "LOCATION")


def _connect():
    import functools
    import psycopg2
    return functools.partial(psycopg2.connect, host=os.environ["POSTGRES_DB_HOST"],
                             port=os.environ["POSTGRES_DB_PORT"], user=os.environ["POSTGRES_DB_USER"],
                             password=os.environ["POSTGRES_DB_PASS"], dbname=os.environ["POSTGRES_DB_NAME"])


def load_entities(conn) -> List[ec.Entity]:
    cur = conn.cursor(name="canon_entities")
    cur.itersize = 20000
    cur.execute("SELECT entity_id, name, entity_type, mention_count, ticker FROM entities WHERE entity_type = ANY(%s)",
                (list(TYPES),))
    out = [ec.Entity(int(i), str(n), str(t), int(m or 0), (str(k) if k else None)) for i, n, t, m, k in cur]
    cur.close()
    conn.rollback()
    return out


def load_aliases(conn) -> List[Tuple[str, int]]:
    with conn.cursor() as cur:
        cur.execute("SELECT alias_name, entity_id FROM entity_aliases")
        rows = [(str(a), int(e)) for a, e in cur.fetchall()]
    conn.rollback()
    return rows


def load_ksei_issuers(conn) -> Dict[int, Set[int]]:
    """holder entity_id -> the issuer entity ids it has KSEI rows of (subject = holder, object = issuer)."""
    out: Dict[int, Set[int]] = defaultdict(set)
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT subject_id, object_id FROM entity_relations WHERE source = 'ksei'")
        for holder, issuer in cur.fetchall():
            out[int(holder)].add(int(issuer))
    conn.rollback()
    return out


def _folded(mapping: Mapping[int, int]) -> int:
    return len(mapping) - len(set(mapping.values()))


def compare_canons(old: Mapping[int, int], new: Mapping[int, int], ksei_holders: Collection[int] = ()) -> dict:
    """What the new map changed against an earlier one. A group of the old map whose members the new map puts under
    more than one canonical id is a lost merge; a group of the new map holding members of two or more old groups
    (an entity the old map did not hold is its own old group) is newly joined; a group none of whose members the old
    map held is `new_groups`. `ksei` is True when a member holds KSEI rows."""
    ksei = set(ksei_holders)
    old_members: Dict[int, List[int]] = defaultdict(list)
    for a, c in old.items():
        old_members[c].append(a)
    lost = []
    for canon in sorted(old_members):
        ids = sorted(old_members[canon])
        split = sorted({new.get(i, i) for i in ids})
        if len(ids) > 1 and len(split) > 1:
            lost.append({"canon": canon, "ids": ids, "split_into": split})
    new_members: Dict[int, List[int]] = defaultdict(list)
    for a, c in new.items():
        new_members[c].append(a)
    joined, fresh = [], []
    for canon in sorted(new_members):
        ids = sorted(new_members[canon])
        groups = {old.get(i, i) for i in ids}
        row = {"canon": canon, "ids": ids, "old_groups": len(groups), "ksei": any(i in ksei for i in ids)}
        if not any(i in old for i in ids):
            fresh.append(row)                      # a group the old map had no member of: all new folds
        elif len(groups) > 1:
            joined.append(row)
    return {"folded_old": _folded(old), "folded_new": _folded(new), "folded_delta": _folded(new) - _folded(old),
            "lost": lost, "lost_count": len(lost), "joined": joined, "new_groups": fresh}


def format_compare(report: dict, names: Optional[Mapping[int, str]] = None) -> List[str]:
    """The `--compare` lines: totals first, then one line per lost merge and per newly joined group."""
    names = names or {}
    lines = ["lost merges: %d" % report["lost_count"],
             "folded: %d -> %d (%+d)" % (report["folded_old"], report["folded_new"], report["folded_delta"]),
             "newly joined groups: %d (%d with KSEI rows)" % (
                 len(report["joined"]), sum(1 for j in report["joined"] if j["ksei"])),
             "new groups of previously unmapped entities: %d (%d with KSEI rows)" % (
                 len(report["new_groups"]), sum(1 for j in report["new_groups"] if j["ksei"]))]
    for item in report["lost"]:
        lines.append("LOST canon=%d ids=%s now under %s" % (item["canon"], item["ids"], item["split_into"]))
    for tag, rows in (("JOINED", report["joined"]), ("NEW", report["new_groups"])):
        for j in rows:
            shown = "; ".join("%d %s" % (i, names.get(i, "?")) for i in j["ids"][:6])
            lines.append("%s canon=%d ids=%s old_groups=%d KSEI=%s | %s" % (
                tag, j["canon"], j["ids"], j["old_groups"], "yes" if j["ksei"] else "no", shown))
    return lines


def build(conn, output_dir, compare: Optional[str] = None) -> dict:
    cur = conn.cursor()
    cur.execute("SHOW transaction_read_only")
    if cur.fetchone()[0] != "on":
        raise RuntimeError("session is not read-only")
    cur.close()
    entities, aliases, ksei = load_entities(conn), load_aliases(conn), load_ksei_issuers(conn)
    mapping = ec.build_canon(entities, aliases, ksei)
    path = Path(output_dir) / "canon.npz"
    ec.write_canon(path, mapping)
    canon_ids = set(mapping.values())
    stats = {"path": str(path), "entities": len(entities), "groups": len(canon_ids),
             "folded": len(mapping) - len(canon_ids)}
    if compare:
        report = compare_canons(ec.load_canon(compare).as_dict(), mapping, {h for h, v in ksei.items() if v})
        stats["compare"] = report
        stats["report_lines"] = format_compare(report, {e.entity_id: e.name for e in entities})
    return stats


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--output", default=os.path.join(ROOT, "data", "general_network"))
    ap.add_argument("--compare", default=None, metavar="PREV_CANON_NPZ",
                    help="an earlier canon.npz: print lost merges, the folded delta and every newly joined group")
    args = ap.parse_args(argv)
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
    try:
        conn = gn.open_readonly(_connect())
        stats = build(conn, args.output, args.compare)
        conn.close()
    except Exception:  # noqa: BLE001
        logger.exception("entity canon build failed")
        return 1
    for line in stats.get("report_lines", ()):
        print(line)
    logger.info("wrote %(path)s: %(groups)d groups fold %(folded)d of %(entities)d entities", stats)
    return 0


if __name__ == "__main__":
    sys.exit(main())
