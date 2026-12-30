#!/usr/bin/env python3
"""
SYS-117 (#294, ADR-009): fold the duplicate organisation entities of each listed company into one.

Per listed ticker, by `core.entity_resolution.resolve` (the anchor is listed_company_aliases):
  tier 1/2  a row named by a legal name / reviewed alias (tier 2: alias + a closed branch word) merges into the
            survivor, the tier-1 row with the most mentions; the survivor gets the ticker if it lacks it
  tier 3    a row that holds the ticker but is not named by any alias of it (a model-written ticker) loses it
A ticker listed_companies does not list (AAPL, 0293.HK) is cleared from every row that holds it (SYS-215).
Organisations only. One ticker group is one transaction, all under one batch_id, and every change is in
entity_merges / entity_ticker_removals so `--undo-batch` can reverse it exactly.

Usage:
    python scripts/merge_entities.py                       # dry run: the plan per ticker, nothing written
    python scripts/merge_entities.py --apply               # back up the DB first; needs the run lock and no extraction
    python scripts/merge_entities.py --undo-batch <id>     # reverse a batch, newest change first

Exit codes: 0 ok, 1 a group failed or there is no anchor to resolve against, 2 refused (a scheduled crawl holds
the run lock, extract_knowledge / extract_links is running: they write entities and entity_relations, or an undo
is blocked by a later merge that it does not target or by a later batch's ticker).
entity_ticker_removals.old_ticker is '' when the entity had no ticker before the batch gave it one.
entity_relations rows follow the merged entity (SYS-222): a row that would duplicate the survivor's (news) or
point the survivor at itself is deleted, and a ticker group with a merge whose ksei row would collide with the
survivor's on (holder, issuer, as_of) is skipped whole ("ksei collision") for the owner to decide.
person_org_affiliations and article_quotes rows follow too (SYS-389, ADR-058): an affiliation whose key the
survivor already has is deleted, and the ledger holds every moved and deleted row. An undo crosses batches: it
takes back every later merge that depends on an undone one and applies those again under their own batch ids.

SYS-225 (#497, ADR-034 §3, §5): `--top N` plans a batch over persons and organisations instead: the top N by
mentions and their variants, grouped by a shared QID (data/wikidata/keys.jsonl, SYS-224) or ticker or a name
rule (`core.entity_merge_rules`). It merges, logs and undoes exactly as above, and every merged name becomes an
entity_aliases row pointing at the survivor. A group whose merged member holds a ticker is skipped ("ticker"):
listed companies are folded by the ticker plan.
    python scripts/merge_entities.py --top 500                          # dry run: the batch's groups
    python scripts/merge_entities.py --top 500 --handcheck DIR          # dry run + the owner's samples (AC4)
    python scripts/merge_entities.py --top 500 --apply
    python scripts/merge_entities.py --completeness --sample 30 --seed 20261121    # read-only page completeness
    python scripts/merge_entities.py --undo-merged 428722,33652 --batch <id> [--dry-run]  # undo those merges only
"""
import argparse
import contextlib
import csv
import json
import logging
import os
import random
import re
import sys
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, List, NamedTuple, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from newscrawler.core.batch2_hubs import (  # noqa: E402
    BATCH2_MANIFEST_NAME,
    HubMergeGroup,
    build_batch2_hub_plan,
)
from newscrawler.core.clean_graph import (  # noqa: E402
    COLLISION_TICKERS,
    is_verified_listed_entity,
    load_verified_ticker_aliases,
)
from newscrawler.core.entity_merge_rules import HONORIFICS, Entity, build_batch_plan, strip_name  # noqa: E402
from newscrawler.core.entity_normalizer import EntityNormalizer  # noqa: E402
from newscrawler.core.entity_resolution import normalise_org, resolve  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402
from newscrawler.tools import run_lock  # noqa: E402
from newscrawler.tools.crawl_log_orphans import limit_hours  # noqa: E402

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logger = logging.getLogger("merge_entities")

EXTRACTION_RUNNING_HOURS = 8    # a `started` extract_knowledge row older than this is an orphan (crawl_log_orphans)
KEYS_FILE = os.path.join(ROOT, "data", "wikidata", "keys.jsonl")
MERGE_SAMPLE, PRABOWO_SAMPLE, COMPLETENESS_TOP = 100, 50, 500     # ADR-034 §9's hand checks
SEED = 20261121
_normalize = EntityNormalizer().normalize


class KseiCollision(Exception):
    """A merge would give the survivor two ksei rows of one (holder, issuer, as_of); its group is skipped."""


class TickerOnMerged(Exception):
    """A batch merge would delete an entity that holds a ticker the survivor lacks; its group is skipped."""


class UndoBlocked(Exception):
    """An undo needs a later merge that it does not target to be taken back first (ADR-058); nothing was written."""


class Row(NamedTuple):
    entity_id: int
    name: str
    ticker: Optional[str]
    mentions: int
    tier: int
    resolved: Optional[str]


class Group(NamedTuple):
    ticker: str
    survivor: Optional[Row]
    merged: List[Row]       # tier 1/2 rows folded into the survivor
    stripped: List[Row]     # tier 3 rows that lose the ticker


def load_anchors(session):
    """(normalised alias -> ticker, listed tickers). Empty anchors would make every ticker a model-written one."""
    aliases = {r.normalized_alias: r.ticker for r in session.execute(
        text("SELECT normalized_alias, ticker FROM listed_company_aliases"))}
    listed = {r.ticker for r in session.execute(text("SELECT ticker FROM listed_companies"))}
    return aliases, listed


def load_rows(session, aliases) -> List[Row]:
    rows = session.execute(text(
        "SELECT e.entity_id, e.name, e.ticker, count(m.mention_id) AS mentions FROM entities e "
        "LEFT JOIN entity_mentions m ON m.entity_id = e.entity_id "
        "WHERE e.entity_type = 'ORGANIZATION' GROUP BY e.entity_id")).fetchall()
    out = []
    for r in rows:
        resolution = resolve(r.name, r.ticker, aliases)
        out.append(Row(r.entity_id, r.name, r.ticker, r.mentions, resolution.tier, resolution.ticker))
    return out


def build_plan(rows: List[Row]) -> List[Group]:
    anchored: Dict[str, List[Row]] = defaultdict(list)
    stripped: Dict[str, List[Row]] = defaultdict(list)
    for r in rows:
        if r.tier in (1, 2):
            anchored[r.resolved].append(r)
        elif r.ticker:      # a listed ticker this row is not named for, or an unlisted one (SYS-215)
            stripped[r.ticker].append(r)
    groups = []
    for ticker in sorted(set(anchored) | set(stripped)):
        members = anchored.get(ticker, [])
        pool = [r for r in members if r.tier == 1] or members
        survivor = min(pool, key=lambda r: (-r.mentions, r.entity_id)) if pool else None
        merged = [r for r in members if r is not survivor]
        if merged or stripped.get(ticker) or (survivor and survivor.ticker != ticker):
            groups.append(Group(ticker, survivor, merged, stripped.get(ticker, [])))
    return groups


def report(groups: List[Group]) -> None:
    print("ticker  tier12_rows tier12_mentions  tier3_rows tier3_mentions  gains")
    for g in groups:
        members = ([g.survivor] if g.survivor else []) + g.merged
        gains = sum(1 for r in members if not r.ticker)
        print("%-7s %11d %15d  %10d %14d  %5d" % (
            g.ticker, len(members), sum(r.mentions for r in members), len(g.stripped),
            sum(r.mentions for r in g.stripped), gains))
    print("groups: %d, entities folded away: %d, tickers stripped: %d" % (
        len(groups), sum(len(g.merged) for g in groups), sum(len(g.stripped) for g in groups)))


def _jsonb(value) -> str:
    return json.dumps(value, default=str)


def _recount(session, entity_id: int) -> None:
    """mention_count and the seen-dates from entity_mentions, never added up (a deleted duplicate would count twice)."""
    session.execute(text(
        "UPDATE entities SET mention_count = s.c, first_seen_at = s.mn, last_seen_at = s.mx FROM "
        "(SELECT count(*) AS c, min(posted_at) AS mn, max(posted_at) AS mx FROM entity_mentions "
        " WHERE entity_id = :e) s WHERE entities.entity_id = :e"), {"e": entity_id})


def _recount_if_changed(session, entity_id: int) -> None:
    """_recount, written only when the count differs: an undo with no later mentions stays exact row for row."""
    session.execute(text(
        "UPDATE entities SET mention_count = s.c, first_seen_at = s.mn, last_seen_at = s.mx FROM "
        "(SELECT count(*) AS c, min(posted_at) AS mn, max(posted_at) AS mx FROM entity_mentions "
        " WHERE entity_id = :e) s WHERE entities.entity_id = :e AND entities.mention_count IS DISTINCT FROM s.c"),
        {"e": entity_id})


AFFILIATION_KEY = "person_entity_id = :p AND org_entity_id = :o AND is_former = :f"
QUOTE_COLUMNS = ("speaker_entity_id", "speaker_org_id")


def _affiliation_key(row, merged_id: int, survivor_id: int) -> dict:
    """The key `row` has once merged_id is survivor_id."""
    swap = lambda e: survivor_id if e == merged_id else e  # noqa: E731
    return {"p": swap(row["person_entity_id"]), "o": swap(row["org_entity_id"]), "f": row["is_former"]}


def _move_affiliations(session, survivor_id: int, merged_id: int):
    """Move the merged entity's affiliations to the survivor; where the survivor already has the key, its row stays
    and the merged one goes. -> (moved, deleted) rows as they were: the table has no surrogate id."""
    rows = [r[0] for r in session.execute(text(
        "SELECT to_jsonb(a) FROM person_org_affiliations a WHERE person_entity_id = :m OR org_entity_id = :m "
        "ORDER BY person_entity_id, org_entity_id, is_former"), {"m": merged_id})]
    moved, deleted = [], []
    for row in rows:
        old = _affiliation_key(row, merged_id, merged_id)
        new = _affiliation_key(row, merged_id, survivor_id)
        if session.execute(text("SELECT 1 FROM person_org_affiliations WHERE " + AFFILIATION_KEY), new).scalar():
            session.execute(text("DELETE FROM person_org_affiliations WHERE " + AFFILIATION_KEY), old)
            deleted.append(row)
        else:
            session.execute(text("UPDATE person_org_affiliations SET person_entity_id = :np, org_entity_id = :no "
                                 "WHERE " + AFFILIATION_KEY), dict(old, np=new["p"], no=new["o"]))
            moved.append(row)
    return moved, deleted


def _merge(session, batch_id: str, survivor_id: int, merged: Row, ledger_ticker: Optional[str] = None) -> None:
    before = session.execute(text("SELECT to_jsonb(e) FROM entities e WHERE entity_id = :s"),
                             {"s": survivor_id}).scalar()
    entity = session.execute(text("SELECT to_jsonb(e) FROM entities e WHERE entity_id = :m"),
                             {"m": merged.entity_id}).scalar()
    ids = {"s": survivor_id, "m": merged.entity_id}
    deleted = [r[0] for r in session.execute(text(
        "DELETE FROM entity_mentions m WHERE m.entity_id = :m AND EXISTS (SELECT 1 FROM entity_mentions k "
        "WHERE k.entity_id = :s AND k.sitemap_id = m.sitemap_id) RETURNING to_jsonb(m)"), ids)]
    repointed = [r[0] for r in session.execute(text(
        "UPDATE entity_mentions SET entity_id = :s WHERE entity_id = :m RETURNING mention_id"), ids)]
    moved_aliases = [r[0] for r in session.execute(text(
        "UPDATE entity_aliases SET entity_id = :s WHERE entity_id = :m RETURNING alias_id"), ids)]
    added = [r[0] for r in session.execute(text(
        "INSERT INTO entity_aliases (alias_name, normalized_alias, entity_id) "
        "VALUES (:name, :nn, :s) ON CONFLICT (normalized_alias) DO NOTHING RETURNING alias_id"),
        {"name": entity["name"], "nn": entity["normalized_name"], "s": survivor_id})]
    dropped = [r[0] for r in session.execute(text(
        "DELETE FROM entity_relations r WHERE (r.subject_id = :m AND r.object_id = :s) "
        "OR (r.subject_id = :s AND r.object_id = :m) OR (r.source = 'news' AND EXISTS ("
        "SELECT 1 FROM entity_relations k WHERE k.source = 'news' AND k.relation_type = r.relation_type "
        "AND k.sitemap_id = r.sitemap_id AND ((r.subject_id = :m AND k.subject_id = :s AND k.object_id = r.object_id) "
        "OR (r.object_id = :m AND k.object_id = :s AND k.subject_id = r.subject_id)))) RETURNING to_jsonb(r)"), ids)]
    relations = [{"relation_id": r[0], "side": "subject", "other": r[1]} for r in session.execute(text(
        "UPDATE entity_relations SET subject_id = :s WHERE subject_id = :m RETURNING relation_id, object_id"), ids)]
    relations += [{"relation_id": r[0], "side": "object", "other": r[1]} for r in session.execute(text(
        "UPDATE entity_relations SET object_id = :s WHERE object_id = :m RETURNING relation_id, subject_id"), ids)]
    moved_affiliations, deleted_affiliations = _move_affiliations(session, survivor_id, merged.entity_id)
    quotes = {column: [r[0] for r in session.execute(text(
        "UPDATE article_quotes SET %s = :s WHERE %s = :m RETURNING quote_id" % (column, column)), ids)]
        for column in QUOTE_COLUMNS}
    deleted_ticker_removals = [r[0] for r in session.execute(text(
        "DELETE FROM entity_ticker_removals r WHERE r.entity_id = :m RETURNING to_jsonb(r)"),
        {"m": merged.entity_id})]
    session.execute(text("DELETE FROM entities WHERE entity_id = :m"), {"m": merged.entity_id})
    _recount(session, survivor_id)
    if ledger_ticker:       # a replay whose entity was restored without it (_undo_merge)
        entity["ticker"] = ledger_ticker
    entity["_repointed_aliases"] = moved_aliases       # the ledger has no column for them
    entity["_repointed_relations"] = relations
    entity["_deleted_relations"] = dropped
    entity["_deleted_ticker_removals"] = deleted_ticker_removals
    entity["_moved_affiliations"] = moved_affiliations
    entity["_deleted_affiliations"] = deleted_affiliations
    entity["_repointed_quotes"] = quotes
    session.execute(text(
        "INSERT INTO entity_merges (batch_id, survivor_id, merged_entity, repointed_mentions, deleted_mentions, "
        "aliases_added, survivor_before) VALUES (:b, :s, CAST(:me AS jsonb), :rm, CAST(:dm AS jsonb), :aa, "
        "CAST(:sb AS jsonb))"),
        {"b": batch_id, "s": survivor_id, "me": _jsonb(entity), "rm": repointed, "dm": _jsonb(deleted),
         "aa": added, "sb": _jsonb(before)})


def _ksei_collision(session, survivor_id: int, merged_id: int) -> bool:
    """A ksei row of the merged entity whose repointed copy would hit the survivor's row of the same other end and
    as_of: entity_relations_ksei_uq would fail, and which stake is right is the owner's call."""
    return session.execute(text(
        "SELECT EXISTS (SELECT 1 FROM entity_relations r JOIN entity_relations k ON k.source = 'ksei' "
        "AND k.as_of = r.as_of AND ((r.subject_id = :m AND k.subject_id = :s AND k.object_id = r.object_id) "
        "OR (r.object_id = :m AND k.object_id = :s AND k.subject_id = r.subject_id)) WHERE r.source = 'ksei')"),
        {"s": survivor_id, "m": merged_id}).scalar()


def _set_ticker(session, batch_id: str, entity_id: int, new: Optional[str]) -> None:
    old = session.execute(text("SELECT ticker FROM entities WHERE entity_id = :e"), {"e": entity_id}).scalar()
    session.execute(text("INSERT INTO entity_ticker_removals (entity_id, batch_id, old_ticker) VALUES (:e, :b, :o)"),
                    {"e": entity_id, "b": batch_id, "o": old or ""})
    session.execute(text("UPDATE entities SET ticker = :t WHERE entity_id = :e"), {"t": new, "e": entity_id})


def apply_group(session, batch_id: str, group: Group) -> None:
    for row in group.stripped:
        _set_ticker(session, batch_id, row.entity_id, None)
    if group.survivor:
        for row in group.merged:
            if _ksei_collision(session, group.survivor.entity_id, row.entity_id):
                raise KseiCollision("%d (%s) into %d" % (row.entity_id, row.name, group.survivor.entity_id))
            _merge(session, batch_id, group.survivor.entity_id, row)
        if group.survivor.ticker != group.ticker:
            _set_ticker(session, batch_id, group.survivor.entity_id, group.ticker)


def load_entities(session) -> List[Entity]:
    rows = session.execute(text(
        "SELECT e.entity_id, e.name, e.normalized_name, e.entity_type, e.ticker, count(m.mention_id) AS mentions "
        "FROM entities e LEFT JOIN entity_mentions m ON m.entity_id = e.entity_id "
        "WHERE e.entity_type IN ('PERSON', 'ORGANIZATION') GROUP BY e.entity_id")).fetchall()
    return [Entity(r.entity_id, r.name, r.normalized_name, r.entity_type, r.ticker, r.mentions) for r in rows]


def top_ids(entities: List[Entity], n: int) -> List[int]:
    """The top n by mentions, ordered as scripts/wikidata_keys.py ranks them."""
    ranked = sorted((e for e in entities if e.mentions), key=lambda e: (-e.mentions, e.entity_id))
    return [e.entity_id for e in ranked[:n]]


def load_qids(entities: List[Entity], path: str = KEYS_FILE) -> Dict[int, str]:
    """SYS-224's accepted QIDs, each kept only while its row's name is still that entity's (ids differ per DB)."""
    names = {e.entity_id: e.normalized_name for e in entities}
    qids = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            if row["qid"] and names.get(row["entity_id"]) == row["normalized_name"]:
                qids[row["entity_id"]] = row["qid"]
    return qids


def batch_plan(session, top: int):
    entities = load_entities(session)
    return build_batch_plan(entities, top_ids(entities, top), load_qids(entities))


def batch_report(groups) -> None:
    for g in groups:
        print("%-12s %7d  %s <- %s" % (g.survivor.entity_type, g.survivor.mentions, g.survivor.name,
                                       "; ".join("%s (%d)" % (m.name, m.mentions) for m in g.merged)))
    print("groups: %d, entities folded away: %d, mentions moved: %d" % (
        len(groups), sum(len(g.merged) for g in groups), sum(m.mentions for g in groups for m in g.merged)))


def apply_batch_group(session, batch_id: str, group) -> None:
    for row in group.merged:
        if row.ticker and row.ticker != group.survivor.ticker:
            raise TickerOnMerged("%d (%s) holds %s" % (row.entity_id, row.name, row.ticker))
    apply_group(session, batch_id, Group(group.survivor.ticker, group.survivor, group.merged, []))


def batch2_hubs_plan(session) -> List[HubMergeGroup]:
    return build_batch2_hub_plan(load_entities(session))


def apply_hub_group(session, batch_id: str, group: HubMergeGroup) -> None:
    effective_ticker = group.canonical_ticker or group.survivor.ticker
    for row in group.merged:
        if row.ticker and row.ticker != effective_ticker:
            raise TickerOnMerged("%d (%s) holds %s" % (row.entity_id, row.name, row.ticker))
    apply_group(session, batch_id, Group(effective_ticker, group.survivor, group.merged, []))


def write_handcheck(session, groups, out_dir: str, seed: int) -> None:
    """ADR-034 §9 / AC4: 100 planned merges drawn weighted by the merged entity's mentions, and 50 articles that
    mention a Prabowo with where each of their Prabowo mentions would go."""
    os.makedirs(out_dir, exist_ok=True)
    rng = random.Random(seed)
    pairs = [(g.survivor, m) for g in groups for m in g.merged]
    # weighted draw without replacement: the largest u ** (1 / w) (Efraimidis-Spirakis)
    drawn = sorted(pairs, key=lambda p: rng.random() ** (1.0 / max(p[1].mentions, 1)), reverse=True)[:MERGE_SAMPLE]
    with open(os.path.join(out_dir, "merges.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["entity_type", "survivor_id", "survivor", "survivor_mentions", "merged_id", "merged",
                    "merged_mentions", "correct (y/n)"])
        for survivor, merged in drawn:
            w.writerow([survivor.entity_type, survivor.entity_id, survivor.name, survivor.mentions,
                        merged.entity_id, merged.name, merged.mentions, ""])
    into = {m.entity_id: g.survivor for g in groups for m in g.merged}
    mentions = session.execute(text(
        "SELECT m.sitemap_id, e.entity_id, e.name, s.headline, s.link FROM entity_mentions m "
        "JOIN entities e ON e.entity_id = m.entity_id JOIN sitemaps s ON s.sitemap_id = m.sitemap_id "
        "WHERE e.entity_type = 'PERSON' AND e.normalized_name ~ '(^| )prabowo( |$)' "
        "ORDER BY m.sitemap_id, e.entity_id")).fetchall()
    articles: Dict[int, list] = defaultdict(list)
    for r in mentions:
        articles[r.sitemap_id].append(r)
    picked = rng.sample(sorted(articles), min(PRABOWO_SAMPLE, len(articles)))
    with open(os.path.join(out_dir, "prabowo_articles.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["sitemap_id", "headline", "link", "prabowo mentions: name -> after the batch",
                    "cross-merge (y/n)"])
        for sid in sorted(picked):
            rows = articles[sid]
            w.writerow([sid, rows[0].headline, rows[0].link, "; ".join(
                "%s -> %s" % (r.name, into[r.entity_id].name if r.entity_id in into else "(unchanged)")
                for r in rows), ""])
    print("hand check: %d merges, %d articles in %s" % (len(drawn), len(picked), out_dir))


def _clean_words(normalized: str) -> List[str]:
    return [w for w in strip_name(normalized).split() if w not in HONORIFICS] or normalized.split()


def _initials(words: List[str]) -> str:
    return "".join(w[0] for w in words) if len(words) >= 3 else ""


def _within_two_edits(a: str, b: str) -> bool:
    if abs(len(a) - len(b)) > 2:
        return False
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        if min(current) > 2:
            return False
        previous = current
    return previous[-1] <= 2


def name_forms(name: str, normalized: str) -> List[List[str]]:
    """The cleaned words of a name and, for "A (B)", of A and of B; a legal form in the parenthesis is no name."""
    m = re.match(r"^(.+?)\s*\(([^()]+)\)$", name.strip())
    parts = [normalized] + ([_normalize(m.group(1)), _normalize(m.group(2))] if m else [])
    return [_clean_words(p) for p in parts if p and p not in ("persero", "perseroda", "perum", "tbk")]


def is_variant(canonical: List[str], other: List[str]) -> bool:
    """Name search for page completeness, wider than the merge rules: the same words in any order (honorifics
    anywhere, the RI suffix off), an acronym of three or more initials, or two edits on names of 8+ characters.
    It is applied to each side of a parenthesis too, so "Kepolisian RI (Polri)" is a variant of "Polri"."""
    a, b = " ".join(canonical), " ".join(other)
    if set(canonical) == set(other):
        return True
    if (len(other) == 1 and other[0] == _initials(canonical)) or (len(canonical) == 1 and
                                                                  canonical[0] == _initials(other)):
        return True
    return min(len(a), len(b)) >= 8 and a[0] == b[0] and _within_two_edits(a, b)


def completeness(session, sample: int, seed: int) -> int:
    """ADR-034 §9 / AC5: for `sample` entities of the top 500 (seed), their mentions over theirs plus their name
    variants'; and how many entities carry the name or an alias "komisi pemberantasan korupsi" / "kpk"."""
    session.execute(text("SET TRANSACTION READ ONLY"))
    entities = load_entities(session)
    by_id = {e.entity_id: e for e in entities}
    forms = {e.entity_id: name_forms(e.name, e.normalized_name) for e in entities}
    by_first = defaultdict(set)     # a variant has a form starting with the first letter of a canonical's word
    for e in entities:
        if e.mentions:
            for form in forms[e.entity_id]:
                by_first[(e.entity_type, form[0][:1])].add(e.entity_id)
    scores, pooled = [], [0, 0]
    for eid in random.Random(seed).sample(top_ids(entities, COMPLETENESS_TOP), sample):
        c = by_id[eid]
        pool = {o for form in forms[eid] for w in form for o in by_first[(c.entity_type, w[:1])]}
        found = [by_id[o] for o in pool if o != eid and any(
            is_variant(a, b) for a in forms[eid] for b in forms[o])]
        variants = sum(v.mentions for v in found)
        scores.append(c.mentions / (c.mentions + variants))
        pooled[0] += c.mentions
        pooled[1] += c.mentions + variants
        print("%.3f %-12s %7d  %s | %s" % (scores[-1], c.entity_type, c.mentions, c.name, "; ".join(
            "%s (%d)" % (v.name, v.mentions) for v in sorted(found, key=lambda v: -v.mentions)[:6])))
    names = ("komisi pemberantasan korupsi", "kpk")
    kpk = session.execute(text(
        "SELECT entity_id FROM entities WHERE normalized_name = ANY(:n) UNION "
        "SELECT entity_id FROM entity_aliases WHERE normalized_alias = ANY(:n)"), {"n": list(names)}).scalars().all()
    print("completeness: mean %.3f (pooled %.3f) over %d entities; kpk / komisi pemberantasan korupsi: %d "
          "entit%s %s" % (sum(scores) / len(scores), pooled[0] / pooled[1], len(scores), len(kpk),
                          "y" if len(kpk) == 1 else "ies", sorted(kpk)))
    return 0


def _refusal(session) -> Optional[str]:
    for task, hours in (("extract_knowledge", EXTRACTION_RUNNING_HOURS), ("extract_links", int(limit_hours("extract_links")))):
        running = session.execute(text(
            "SELECT count(*) FROM crawl_log WHERE task = :t AND status = 'started' "
            "AND started_at > NOW() - make_interval(hours => :h)"), {"t": task, "h": hours}).scalar()
        if running:
            logger.error("refusing to write: %s is running (%d crawl_log row(s) in `started`)", task, running)
            return "%s is running" % task
    return None


MERGE_COLUMNS = ("merge_id, batch_id, survivor_id, merged_entity, repointed_mentions, deleted_mentions, "
                 "aliases_added, survivor_before")


def _undo_merge(session, m, replayed: bool = False) -> bool:
    """Reverse one entity_merges row. Only exact once every later merge that depends on it is reversed (_unwind).
    replayed: the merge is applied again, so the entity is deleted again and a ticker another entity holds by now is
    left off instead of refusing (#796). -> whether it was left off."""
    merged = m.merged_entity
    # a merge never changes the survivor's ticker, so only one it has since taken from the merged entity is freed
    session.execute(text(
        "UPDATE entities SET ticker = NULL WHERE entity_id = :s AND ticker = :t AND "
        "CAST(:before AS text) IS DISTINCT FROM :t"),
        {"s": m.survivor_id, "t": merged["ticker"], "before": m.survivor_before["ticker"]})
    session.execute(text(
        "UPDATE entities e SET first_seen_at = r.first_seen_at, last_seen_at = r.last_seen_at, "
        "mention_count = r.mention_count, updated_at = r.updated_at FROM jsonb_populate_record(NULL::entities, "
        "CAST(:j AS jsonb)) r WHERE e.entity_id = :s"), {"j": _jsonb(m.survivor_before), "s": m.survivor_id})
    left_off = bool(replayed and merged["ticker"] and session.execute(
        text("SELECT 1 FROM entities WHERE ticker = :t"), {"t": merged["ticker"]}).scalar())
    session.execute(text("INSERT INTO entities SELECT * FROM jsonb_populate_record(NULL::entities, "
                         "CAST(:j AS jsonb))"), {"j": _jsonb(dict(merged, ticker=None) if left_off else merged)})
    session.execute(text("INSERT INTO entity_ticker_removals SELECT * FROM jsonb_populate_recordset("
                         "NULL::entity_ticker_removals, CAST(:j AS jsonb))"),
                    {"j": _jsonb(merged.get("_deleted_ticker_removals", []))})
    session.execute(text("UPDATE entity_mentions SET entity_id = :m WHERE mention_id = ANY(CAST(:ids AS bigint[]))"),
                    {"m": merged["entity_id"], "ids": m.repointed_mentions})
    moved = merged.get("_moved_affiliations", [])
    for row in moved:
        session.execute(text("DELETE FROM person_org_affiliations WHERE " + AFFILIATION_KEY),
                        _affiliation_key(row, merged["entity_id"], m.survivor_id))
    session.execute(text("INSERT INTO person_org_affiliations SELECT * FROM jsonb_populate_recordset("
                         "NULL::person_org_affiliations, CAST(:j AS jsonb))"),
                    {"j": _jsonb(moved + merged.get("_deleted_affiliations", []))})
    for column in QUOTE_COLUMNS:
        session.execute(text("UPDATE article_quotes SET %s = :m WHERE quote_id = ANY(CAST(:ids AS bigint[]))"
                             % column),
                        {"m": merged["entity_id"], "ids": merged.get("_repointed_quotes", {}).get(column, [])})
    for side in ("subject", "object"):
        session.execute(text("UPDATE entity_relations SET %s_id = :m WHERE relation_id = ANY(CAST(:ids AS bigint[]))"
                             % side), {"m": merged["entity_id"], "ids": [
                                 r["relation_id"] for r in merged.get("_repointed_relations", []) if r["side"] == side]})
    session.execute(text("INSERT INTO entity_relations SELECT * FROM jsonb_populate_recordset("
                         "NULL::entity_relations, CAST(:j AS jsonb))"), {"j": _jsonb(merged.get("_deleted_relations", []))})
    session.execute(text("INSERT INTO entity_mentions SELECT * FROM jsonb_populate_recordset("
                         "NULL::entity_mentions, CAST(:j AS jsonb))"), {"j": _jsonb(m.deleted_mentions)})
    session.execute(text("DELETE FROM entity_aliases WHERE alias_id = ANY(CAST(:ids AS bigint[]))"),
                    {"ids": m.aliases_added})
    session.execute(text("UPDATE entity_aliases SET entity_id = :m WHERE alias_id = ANY(CAST(:ids AS bigint[]))"),
                    {"m": merged["entity_id"], "ids": merged.get("_repointed_aliases", [])})
    session.execute(text("UPDATE entity_merges SET undone_at = NOW() WHERE merge_id = :i"), {"i": m.merge_id})
    return left_off


def _other_ends(session, m):
    """(the other ends of the affiliations and relations this merge moved or deleted, the relation ids)."""
    me = m.merged_entity
    repointed = me.get("_repointed_relations", [])
    deleted = me.get("_deleted_relations", [])
    ends = {r[k] for r in deleted for k in ("subject_id", "object_id")}
    ends |= {r[k] for k in ("person_entity_id", "org_entity_id")
             for r in me.get("_moved_affiliations", []) + me.get("_deleted_affiliations", [])}
    ends |= {r["other"] for r in repointed if "other" in r}
    unnamed = [r["relation_id"] for r in repointed if "other" not in r]     # logged before SYS-389
    if unnamed:
        for r in session.execute(text("SELECT subject_id, object_id FROM entity_relations WHERE relation_id = "
                                      "ANY(CAST(:ids AS bigint[]))"), {"ids": unnamed}):
            ends |= {r.subject_id, r.object_id}
    return ends - {me["entity_id"]}, {r["relation_id"] for r in repointed + deleted}


def _with_dependents(session, merges, targets):
    """The targeted merges and every later open one that depends on one of them, in merge order. A later merge
    depends on an earlier one when they share the survivor, when one of its two entities is that survivor or the
    other end of an affiliation or relation the earlier one moved or deleted (a key the two can collide on), when
    it touched one of the same relations, or when it merged away the name the earlier one added as an alias."""
    entities, relations, names, out = set(), set(), set(), []
    for m in merges:
        me = m.merged_entity
        ends, touched = _other_ends(session, m)
        if not (m.merge_id in targets or {m.survivor_id, me["entity_id"]} & entities or touched & relations
                or me["normalized_name"] in names):
            continue
        out.append(m)
        entities |= ends | {m.survivor_id}
        relations |= touched
        if m.aliases_added:
            names.add(me["normalized_name"])
    return out


def _set_tickers(session, tickers: Dict[int, Optional[str]], only_free: bool = False) -> None:
    """Give each entity its ticker; the ones that change are cleared first so a ticker can move between them.
    only_free: a ticker another entity holds by then is not given a second time."""
    changed = {}
    for entity_id, ticker in tickers.items():
        cleared = session.execute(text("UPDATE entities SET ticker = NULL WHERE entity_id = :e AND ticker IS "
                                       "DISTINCT FROM :t RETURNING entity_id"), {"e": entity_id, "t": ticker}).scalar()
        if cleared and ticker:
            changed[entity_id] = ticker
    for entity_id, ticker in changed.items():
        free = " AND NOT EXISTS (SELECT 1 FROM entities o WHERE o.ticker = :t)" if only_free else ""
        session.execute(text("UPDATE entities SET ticker = :t WHERE entity_id = :e" + free),
                        {"e": entity_id, "t": ticker})


def _unwind(session, targets, between=lambda: ()) -> None:
    """_take_back, with a ticker that another entity holds by now turned into a refusal (#794)."""
    try:
        _take_back(session, targets, between)
    except IntegrityError as e:
        if "entities_ticker_uq" not in str(e.orig):
            raise
        raise UndoBlocked("a ticker to give back is held by another entity: %s"
                          % e.orig.diag.message_detail) from e


def _take_back(session, targets, between) -> None:
    """Undo the open merges `targets` (merge ids) across batches: take back them and their dependents newest first,
    run `between` (it returns the entities whose ticker it set), then apply the untargeted ones again in order under
    their own batch ids. Raises UndoBlocked,
    before any write, when a target's survivor was merged away by a later merge that is not targeted. The caller
    commits, or rolls back on an error."""
    merges = session.execute(text(
        "SELECT %s FROM entity_merges WHERE merge_id >= :i AND undone_at IS NULL ORDER BY merge_id" % MERGE_COLUMNS),
        {"i": min(targets)}).fetchall() if targets else []
    survivors = {}
    for m in merges:
        gone = m.merged_entity["entity_id"]
        if m.merge_id in targets:
            survivors[m.survivor_id] = m.merge_id
        elif gone in survivors:
            raise UndoBlocked("merge %d (batch %s) merged away entity %d, the survivor of merge %d; undo it first"
                              % (m.merge_id, m.batch_id, gone, survivors[gone]))
    unwound = _with_dependents(session, merges, targets)
    # tickers are not a merge's to change (they are logged in entity_ticker_removals): keep each entity's latest
    tickers = {m.merged_entity["entity_id"]: m.merged_entity["ticker"] for m in unwound}
    tickers.update({r.entity_id: r.ticker for r in session.execute(text(
        "SELECT entity_id, ticker FROM entities WHERE entity_id = ANY(:e)"),
        {"e": [m.survivor_id for m in unwound]})})
    left_off = {}       # merge_id -> the ticker its restored entity could not take
    for m in reversed(unwound):
        if _undo_merge(session, m, replayed=m.merge_id not in targets):
            left_off[m.merge_id] = m.merged_entity["ticker"]
    _set_tickers(session, tickers, only_free=True)
    reset = set(between())
    for m in unwound:
        if m.merge_id not in targets:
            e = m.merged_entity
            _merge(session, m.batch_id, m.survivor_id, Row(e["entity_id"], e["name"], e["ticker"], 0, 0, None),
                   left_off.get(m.merge_id))
            # a ticker the survivor took from this entity was held by it until now (#795); given back here, before
            # a later replay logs the survivor
            ticker = tickers.get(m.survivor_id)
            if ticker and m.survivor_id not in reset:
                _set_tickers(session, {m.survivor_id: ticker}, only_free=True)
    for entity_id in {i for m in unwound for i in (m.survivor_id, m.merged_entity["entity_id"])}:
        _recount_if_changed(session, entity_id)


def undo_batch(session, batch_id: str) -> int:
    merge_ids = set(session.execute(text(
        "SELECT merge_id FROM entity_merges WHERE batch_id = :b AND undone_at IS NULL"), {"b": batch_id}).scalars())
    removals_of = text("SELECT entity_id, old_ticker FROM entity_ticker_removals WHERE batch_id = :b "
                       "AND undone_at IS NULL ORDER BY applied_at")
    # an entity merged away since took its removal rows into that merge's ledger row
    blocking = session.execute(text(
        "SELECT merge_id, batch_id, merged_entity->>'entity_id' AS entity_id FROM entity_merges WHERE undone_at IS NULL "
        "AND batch_id <> :b AND merged_entity->'_deleted_ticker_removals' @> CAST(:j AS jsonb) ORDER BY merge_id"),
        {"b": batch_id, "j": _jsonb([{"batch_id": batch_id, "undone_at": None}])}).first()
    if blocking:
        logger.error("refused: merge %d (batch %s) merged away entity %s, whose ticker batch %s changed; undo it "
                     "first; nothing was changed", blocking.merge_id, blocking.batch_id, blocking.entity_id, batch_id)
        session.rollback()
        return 2
    # restoring this batch's old ticker must not write over one a later batch gave the entity since (#797)
    later = session.execute(text(
        "SELECT l.batch_id, l.entity_id, e.ticker FROM entity_ticker_removals r "
        "JOIN entity_ticker_removals l ON l.entity_id = r.entity_id AND l.batch_id <> r.batch_id "
        "AND l.applied_at > r.applied_at AND l.undone_at IS NULL "
        "JOIN entities e ON e.entity_id = r.entity_id "
        "WHERE r.batch_id = :b AND r.undone_at IS NULL AND e.ticker IS NOT NULL "
        "AND e.ticker IS DISTINCT FROM NULLIF(r.old_ticker, '') ORDER BY l.applied_at DESC"), {"b": batch_id}).first()
    if later:
        logger.error("refused: batch %s changed the ticker of entity %s after batch %s (it now holds %s); undo it "
                     "first; nothing was changed", later.batch_id, later.entity_id, batch_id, later.ticker)
        session.rollback()
        return 2
    if not merge_ids and not session.execute(removals_of, {"b": batch_id}).first():
        logger.error("nothing to undo for batch %s (unknown, or already undone)", batch_id)
        return 1
    changes = []

    def restore_tickers():
        original: Dict[int, Optional[str]] = {}
        for r in session.execute(removals_of, {"b": batch_id}):
            changes.append(r)
            original.setdefault(r.entity_id, r.old_ticker or None)
        _set_tickers(session, original)
        session.execute(text("UPDATE entity_ticker_removals SET undone_at = NOW() WHERE batch_id = :b "
                             "AND undone_at IS NULL"), {"b": batch_id})
        return original

    try:
        _unwind(session, merge_ids, restore_tickers)
    except UndoBlocked as e:
        session.rollback()
        logger.error("refused: %s; nothing was changed", e)
        return 2
    session.commit()
    logger.info("undid batch %s: %d merge(s), %d ticker change(s)", batch_id, len(merge_ids), len(changes))
    return 0


def undo_merges(session, batch_id: str, merge_ids) -> int:
    """Undo these merges of one batch and keep every other merge (SYS-225 AC4, SYS-389): _unwind, in one
    transaction. Returns the number undone."""
    targets = set(merge_ids)
    unknown = targets - set(session.execute(text(
        "SELECT merge_id FROM entity_merges WHERE batch_id = :b AND undone_at IS NULL"), {"b": batch_id}).scalars())
    if unknown:
        raise ValueError("not open merges of batch %s: %s" % (batch_id, sorted(unknown)))
    _unwind(session, targets)
    session.commit()
    logger.info("batch %s: undid %d merge(s) on their own", batch_id, len(targets))
    return len(targets)


def undo_merged(session, batch_id: str, entity_ids, dry_run: bool = False) -> int:
    """Undo the batch's open merges of these merged entity ids through undo_merges, printing each (SYS-225 AC4).
    An id with no open merge is reported and skipped, so a second run undoes nothing and exits 0."""
    merges = session.execute(text(
        "SELECT merge_id, survivor_id, merged_entity->>'name' AS name, (merged_entity->>'entity_id')::bigint AS "
        "entity_id, cardinality(repointed_mentions) AS moved FROM entity_merges WHERE batch_id = :b "
        "AND undone_at IS NULL AND (merged_entity->>'entity_id')::bigint = ANY(:e) ORDER BY merge_id"),
        {"b": batch_id, "e": list(entity_ids)}).fetchall()
    for m in merges:
        print("%s merge %d: %s (%d) out of survivor %d, %d mention(s) back" % (
            "would undo" if dry_run else "undo", m.merge_id, m.name, m.entity_id, m.survivor_id, m.moved))
    missing = sorted(set(entity_ids) - {m.entity_id for m in merges})
    if missing:
        print("nothing to undo for %s: no open merge in batch %s" % (missing, batch_id))
    if dry_run or not merges:
        return 0
    try:
        undo_merges(session, batch_id, [m.merge_id for m in merges])
    except UndoBlocked as e:
        session.rollback()
        logger.error("refused: %s; nothing was changed", e)
        return 2
    print("undid %d merge(s) of batch %s" % (len(merges), batch_id))
    return 0


def _merged_verified_aliases(session) -> Dict[str, set]:
    merged = {t: set(names) for t, names in load_verified_ticker_aliases().items()}
    for ticker, legal_name in session.execute(text("SELECT ticker, legal_name FROM listed_companies")).fetchall():
        norm = normalise_org(legal_name or "")
        if ticker and norm:
            merged.setdefault(ticker.upper(), set()).add(norm)
    for norm_alias, ticker, kind in session.execute(
        text("SELECT normalized_alias, ticker, kind FROM listed_company_aliases")
    ).fetchall():
        if ticker and norm_alias and (kind or "").strip().lower() != "ticker":
            merged.setdefault(ticker.upper(), set()).add(norm_alias)
    return merged


def strip_collision_tickers(session, batch_id: Optional[str] = None, *, apply: bool = False,
                            tickers=None) -> List[tuple]:
    target_tickers = sorted(COLLISION_TICKERS if tickers is None else tickers)
    verified = _merged_verified_aliases(session)
    rows = session.execute(
        text(
            "SELECT entity_id, name, entity_type, ticker FROM entities "
            "WHERE ticker = ANY(:tickers) ORDER BY entity_id"
        ),
        {"tickers": target_tickers},
    ).fetchall()
    contaminated = [
        (r.entity_id, r.name, r.ticker)
        for r in rows
        if not is_verified_listed_entity(r.name, r.ticker, entity_type=r.entity_type, verified_aliases=verified)
    ]
    if not apply:
        for entity_id, name, ticker in contaminated:
            print("%-6s %7d  %s" % (ticker, entity_id, name))
        print("collision tickers to strip: %d" % len(contaminated))
        return contaminated
    if not batch_id:
        batch_id = "strip-%s-%s" % (datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S"), uuid.uuid4().hex[:6])
    for entity_id, _, _ in contaminated:
        _set_ticker(session, batch_id, entity_id, None)
    session.commit()
    logger.info("batch %s: stripped %d contaminated collision ticker(s)", batch_id, len(contaminated))
    return contaminated


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Write the plan (default: report only)")
    parser.add_argument("--undo-batch", metavar="BATCH_ID", help="Reverse every change of one --apply run")
    parser.add_argument("--top", type=int, metavar="N",
                        help="Plan the ADR-034 batch: the top N persons and organisations and their variants")
    parser.add_argument("--handcheck", metavar="DIR", help="With --top, dry run only: write the owner's samples")
    parser.add_argument("--completeness", action="store_true", help="Read-only: page completeness of a sample")
    parser.add_argument("--sample", type=int, default=30, help="--completeness: entities drawn from the top 500")
    parser.add_argument("--seed", type=int, default=SEED, help="--completeness / --handcheck draw seed")
    parser.add_argument("--undo-merged", metavar="IDS",
                        help="Comma-separated merged entity ids: undo only their merges of --batch, keep the rest")
    parser.add_argument("--batch", metavar="BATCH_ID", help="--undo-merged: the batch the merges belong to")
    parser.add_argument("--dry-run", action="store_true", help="--undo-merged: print the merges, change nothing")
    parser.add_argument("--strip-collision-tickers", action="store_true",
                        help="Strip contaminated collision tickers from non-issuer rows via entity_ticker_removals")
    parser.add_argument("--batch-manifest", choices=[BATCH2_MANIFEST_NAME],
                        help="Plan/apply a named hub canonicalisation manifest (e.g. batch2_hubs)")
    args = parser.parse_args(argv)
    if args.handcheck and (args.apply or not args.top):
        parser.error("--handcheck needs --top and is a dry run")
    if bool(args.undo_merged) != bool(args.batch):
        parser.error("--undo-merged and --batch go together")
    if args.dry_run and not args.undo_merged:
        parser.error("--dry-run is for --undo-merged")

    writes = args.apply or args.undo_batch or (args.undo_merged and not args.dry_run)
    try:
        # Held for the whole write: a scheduled crawl or extraction must not start under it (ADR-009).
        lock = run_lock.RunLock(purpose="merge_entities") if writes else contextlib.nullcontext()
        lock.__enter__()
    except run_lock.RunLockHeld as e:
        logger.error("refused: %s; nothing was changed", e)
        return 2
    try:
        return _run(args)
    finally:
        lock.__exit__(None, None, None)


def _run(args) -> int:
    client = SQLAlchemyClient()
    with client.get_session() as session:
        if args.apply or args.undo_batch or (args.undo_merged and not args.dry_run):
            reason = _refusal(session)
            if reason:
                logger.error("refused: %s; nothing was changed", reason)
                return 2
        if args.undo_batch:
            return undo_batch(session, args.undo_batch)
        if args.undo_merged:
            return undo_merged(session, args.batch, [int(i) for i in args.undo_merged.split(",")], args.dry_run)
        if args.completeness:
            return completeness(session, args.sample, args.seed)
        if args.strip_collision_tickers:
            strip_collision_tickers(session, apply=args.apply)
            return 0
        if args.batch_manifest:
            return _run_batch_manifest(session, args)
        if args.top:
            return _run_batch(session, args)
        aliases, listed = load_anchors(session)
        if not aliases or not listed:
            logger.error("listed_companies / listed_company_aliases are empty: without the anchor every ticker "
                         "would be read as model-written (load them with scripts/load_listed_companies.py)")
            return 1
        groups = build_plan(load_rows(session, aliases))
        if not args.apply:
            report(groups)
            return 0
        batch_id = "merge-%s-%s" % (datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S"), uuid.uuid4().hex[:6])
        failed = skipped = 0
        for group in groups:
            try:
                apply_group(session, batch_id, group)
                session.commit()
            except KseiCollision as e:
                session.rollback()
                skipped += 1
                print("%s: group skipped, merge of %s: ksei collision" % (group.ticker, e))
            except Exception:
                session.rollback()
                failed += 1
                logger.exception("group %s rolled back", group.ticker)
        logger.info("batch %s: %d group(s) applied, %d skipped (ksei collision), %d failed", batch_id,
                    len(groups) - failed - skipped, skipped, failed)
        return 1 if failed else 0


def _run_batch(session, args) -> int:
    groups = batch_plan(session, args.top)
    if not args.apply:
        batch_report(groups)
        if args.handcheck:
            write_handcheck(session, groups, args.handcheck, args.seed)
        return 0
    batch_id = "batch-%s-%s" % (datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S"), uuid.uuid4().hex[:6])
    failed = skipped = 0
    for group in groups:
        try:
            apply_batch_group(session, batch_id, group)
            session.commit()
        except (KseiCollision, TickerOnMerged) as e:
            session.rollback()
            skipped += 1
            print("%s: group skipped, merge of %s: %s" % (group.survivor.name, e,
                                                          "ksei collision" if isinstance(e, KseiCollision) else "ticker"))
        except Exception:
            session.rollback()
            failed += 1
            logger.exception("group %s rolled back", group.survivor.name)
    logger.info("batch %s: %d group(s) applied, %d skipped (ksei collision / ticker), %d failed", batch_id,
                len(groups) - failed - skipped, skipped, failed)
    return 1 if failed else 0


def _run_batch_manifest(session, args) -> int:
    groups = batch2_hubs_plan(session)
    if not args.apply:
        batch_report(groups)
        return 0
    batch_id = "%s-%s-%s" % (
        args.batch_manifest,
        datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S"),
        uuid.uuid4().hex[:6],
    )
    failed = skipped = 0
    for group in groups:
        try:
            apply_hub_group(session, batch_id, group)
            session.commit()
        except (KseiCollision, TickerOnMerged) as e:
            session.rollback()
            skipped += 1
            print("%s: group skipped, merge of %s: %s" % (group.survivor.name, e,
                                                          "ksei collision" if isinstance(e, KseiCollision) else "ticker"))
        except Exception:
            session.rollback()
            failed += 1
            logger.exception("group %s rolled back", group.survivor.name)
    logger.info("batch %s: %d group(s) applied, %d skipped (ksei collision / ticker), %d failed", batch_id,
                len(groups) - failed - skipped, skipped, failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
