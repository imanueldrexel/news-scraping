#!/usr/bin/env python3
"""
SYS-224 (#496, ADR-034 §2): a Wikidata QID for each of the top N persons and organisations by mentions, or the
tie queue. Reads the database only (a read-only transaction). The Wikidata answers live in a committed cache file,
so a run reproduces offline; the rule is `core.wikidata_keys.match`.

    venv\\Scripts\\python.exe scripts/wikidata_keys.py --top 500            # fetch names the cache lacks, write files
    venv\\Scripts\\python.exe scripts/wikidata_keys.py --top 500 --report   # cache only: no HTTP, no file written

Files (data/wikidata/): cache.json (the answers), keys.jsonl (one row per entity: qid, reason, candidate qids),
tie_queue.jsonl (the rows queued as ambiguous / single_word / kind, with their candidates, for SYS-225/226).
Exit codes: 0 ok, 1 --report met a name the cache lacks, or a lookup failed (the files lack it; run again).
"""
import argparse
import json
import os
import sys
import time
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

import requests  # noqa: E402
from sqlalchemy import text  # noqa: E402

from newscrawler.core.constants import CRAWLER_USER_AGENT  # noqa: E402
from newscrawler.core.wikidata_keys import QUEUED, WikidataCache, match  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

OUT_DIR = os.path.join(ROOT, "data", "wikidata")
API = "https://www.wikidata.org/w/api.php"
SPARQL = "https://query.wikidata.org/sparql"
# Wikimedia's policy asks for a contact in the User-Agent
USER_AGENT = f"{CRAWLER_USER_AGENT} (https://github.com/imanueldrexel/news-scraping; entity keys)"
SEARCH_LANGUAGES = ("id", "en")
SEARCH_LIMIT = 10
PAUSE_S = 0.2                   # between requests: a few hundred names, no hurry
TRIES = 3
HUMAN, ORGANIZATION = "Q5", "Q43229"
_ORG_CLASS = {}                 # class qid -> subclass of organisation, asked once per run


def top_entities(n: int):
    with SQLAlchemyClient().get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        return session.execute(text("""
            SELECT e.entity_id, e.name, e.normalized_name, e.entity_type, count(*) AS mentions
            FROM entity_mentions m JOIN entities e ON e.entity_id = m.entity_id
            WHERE e.entity_type IN ('PERSON', 'ORGANIZATION')
            GROUP BY e.entity_id ORDER BY mentions DESC, e.entity_id LIMIT :n
        """), {"n": n}).fetchall()


def _get(http: requests.Session, url: str, params: dict) -> dict:
    for attempt in range(1, TRIES + 1):
        time.sleep(PAUSE_S * attempt ** 2)
        try:
            response = http.get(url, params=params, timeout=60)
            response.raise_for_status()
            return response.json()
        except (requests.Timeout, requests.ConnectionError, requests.HTTPError):
            if attempt == TRIES:
                raise


def _is_org_class(http: requests.Session, cls: str) -> bool:
    """A bound class walked up P279 is fast; `?item wdt:P31/wdt:P279* wd:Q43229` over a VALUES list timed out."""
    if cls not in _ORG_CLASS:
        _ORG_CLASS[cls] = _get(http, SPARQL, {"format": "json",
                                              "query": f"ASK {{ wd:{cls} wdt:P279* wd:{ORGANIZATION} }}"})["boolean"]
    return _ORG_CLASS[cls]


def fetch(http: requests.Session, name: str) -> list:
    """The candidates for `name`: items whose label or alias matches it in Indonesian or English, with those
    labels and aliases and whether each is a human (P31 Q5) or an organisation (P31/P279* Q43229)."""
    qids = []
    for language in SEARCH_LANGUAGES:
        found = _get(http, API, {"action": "wbsearchentities", "search": name, "language": language,
                                 "uselang": language, "type": "item", "limit": SEARCH_LIMIT, "format": "json"})
        qids += [hit["id"] for hit in found.get("search", []) if hit["id"] not in qids]
    if not qids:
        return []
    entities = _get(http, API, {"action": "wbgetentities", "ids": "|".join(qids), "props": "labels|aliases|claims",
                                "languages": "|".join(SEARCH_LANGUAGES), "format": "json"})["entities"]
    out = []
    for qid in qids:
        entity = entities.get(qid, {})
        classes = [c["mainsnak"]["datavalue"]["value"]["id"] for c in entity.get("claims", {}).get("P31", [])
                   if c["mainsnak"].get("datavalue")]
        human = HUMAN in classes
        org = any(_is_org_class(http, cls) for cls in classes if cls != HUMAN)
        out.append({"qid": qid, "labels": sorted({v["value"] for v in entity.get("labels", {}).values()}),
                    "aliases": sorted({a["value"] for vs in entity.get("aliases", {}).values() for a in vs}),
                    "human": human, "org": org})
    return out


def _missing(name):
    raise LookupError(name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--top", type=int, default=500)
    parser.add_argument("--report", action="store_true", help="cache only: no HTTP request, no file written")
    args = parser.parse_args()

    os.makedirs(OUT_DIR, exist_ok=True)
    http = requests.Session()
    http.headers["User-Agent"] = USER_AGENT
    cache = WikidataCache(os.path.join(OUT_DIR, "cache.json"),
                          fetch=_missing if args.report else (lambda name: fetch(http, name)))
    entities = top_entities(args.top)
    missing = [e.normalized_name for e in entities if e.normalized_name not in cache]
    if args.report and missing:
        print(f"{len(missing)} of {len(entities)} names are not in the cache (run without --report): {missing[:10]}")
        return 1
    rows, failed = [], []
    for k, e in enumerate(entities, 1):
        fetched = e.normalized_name not in cache
        try:
            candidates = cache.lookup(e.normalized_name)
        except requests.RequestException as error:
            print(f"lookup failed for {e.normalized_name!r}: {error}")
            failed.append(e.normalized_name)
            continue
        if fetched:
            cache.save()
        qid, reason = match(e.entity_type, e.normalized_name, candidates)
        rows.append({"entity_id": e.entity_id, "name": e.name, "normalized_name": e.normalized_name,
                     "entity_type": e.entity_type, "mentions": e.mentions, "qid": qid, "reason": reason,
                     "candidates": [c["qid"] for c in candidates]})
        if not args.report and k % 50 == 0:
            print(f"{k}/{len(entities)} looked up")
    reasons = Counter(r["reason"] for r in rows)
    queued = sum(reasons[r] for r in QUEUED)
    print(f"top {len(rows)}: accepted {reasons['exact']} / queued {queued} "
          f"({', '.join(f'{r} {reasons[r]}' for r in QUEUED)}) / no-candidate {reasons['no_candidate']} "
          f"= {reasons['exact'] + queued + reasons['no_candidate']}")
    if args.report:
        return 0
    cache.save()
    _write_jsonl(os.path.join(OUT_DIR, "keys.jsonl"), rows)
    _write_jsonl(os.path.join(OUT_DIR, "tie_queue.jsonl"), [
        dict(r, candidates=[c for c in cache.lookup(r["normalized_name"])]) for r in rows if r["reason"] in QUEUED])
    print(f"wrote {OUT_DIR}: cache.json, keys.jsonl, tie_queue.jsonl")
    if failed:
        print(f"{len(failed)} lookup(s) failed and are not in the files; run again: {failed}")
        return 1
    return 0


def _write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    sys.exit(main())
