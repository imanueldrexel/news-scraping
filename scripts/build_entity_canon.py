#!/usr/bin/env python3
"""
SYS-350 (#724, ADR-056): write canon.npz, the deterministic alias map for /jaringan (alias entity_id -> canonical id).

    venv\\Scripts\\python.exe scripts/build_entity_canon.py [--output data/general_network]

Own process, so the network builder's peak stays under its 350 MB gate: it reads entities, entity_aliases and the KSEI
holder rows of entity_relations through a read-only session with JIT off, applies the pure rules of
core/entity_canon.py and writes one file. Nothing in Postgres is changed; delete canon.npz to get today's behaviour.
Exit codes: 0 written, 1 failed.
"""
import argparse
import logging
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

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


def build(conn, output_dir) -> dict:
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
    return {"path": str(path), "entities": len(entities), "groups": len(canon_ids),
            "folded": len(mapping) - len(canon_ids)}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--output", default=os.path.join(ROOT, "data", "general_network"))
    args = ap.parse_args(argv)
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
    try:
        conn = gn.open_readonly(_connect())
        stats = build(conn, args.output)
        conn.close()
    except Exception:  # noqa: BLE001
        logger.exception("entity canon build failed")
        return 1
    logger.info("wrote %(path)s: %(groups)d groups fold %(folded)d of %(entities)d entities", stats)
    return 0


if __name__ == "__main__":
    sys.exit(main())
