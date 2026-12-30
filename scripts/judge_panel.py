#!/usr/bin/env python3
"""OPS-53 (#509, ADR-035): run the frozen two-family judge panel on a task.

    venv\\Scripts\\python.exe scripts/judge_panel.py --task rail --calibrate
    venv\\Scripts\\python.exe scripts/judge_panel.py --task merge --calibrate
    venv\\Scripts\\python.exe scripts/judge_panel.py --task merge --calibrate --constructed --seed 20261124
    venv\\Scripts\\python.exe scripts/judge_panel.py --task merge --batch <batch_id> --prune [--dry-run]

--calibrate judges the task's anchor rows and prints the panel's agreement with them, Cohen's kappa and the spend
(logged as `eval:<model>` in api_usage_log), whatever the agreement. The judges are DeepSeek (OPENAI_MODEL) and
GLM (GLM_JUDGE), both through SumoPod on OPENAI_API_KEY and both priced (OPS-54). Each judge's reply is cached per
item and judge in
reports/judge_panel/<task>_cache.jsonl (local: it holds headlines), so an item is judged once and a run stopped by
a quota resumes. The database is written only by the usage log.

OPS-58 (#523): `--constructed` adds wrong-merge anchors built by key (core.merge_anchors: different tickers, different
accepted QIDs, two different multi-word person names), drawn by `--seed`, and prints recall per delegate / rule.

OPS-57 (#515): `--task moment --calibrate` judges constructed anchors (core.moment_anchors) built from the dev
entities' syndicated copy groups over the last MOMENT_DAYS days -- a group is `pure`, a splice of two groups more
than 7 days apart is `mixed` -- drawn by `--seed`, and prints the share of splices flagged mixed, the share of pure
anchors wrongly flagged, Cohen's kappa and the spend. The dev entities are SYS-243's R0 draw (DEV_ENTITIES).

SYS-225 (#497) AC4: `--prune` calibrates the merge task on its anchors (the delegate's 180 merge ratings, so
`delegate-anchored`), then judges every open merge of the batch and undoes each one judged `wrong` (a disagreement,
an `unsure` or an unparseable answer included) on its own, through merge_entities.undo_merges: the group's other
merges stay. Nothing is undone while the task is uncalibrated or any merge is unjudged. `--dry-run` only lists.
Exit codes: 0 ok, 1 uncalibrated or a remaining merge joins Prabowo Subianto with Listyo Sigit Prabowo,
2 incomplete or refused (the run lock, or extraction is running).
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))

from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core.batch2_hubs import (  # noqa: E402
    BATCH2_MANIFEST_NAME,
    TARGET_HUB_KEYS,
    build_batch2_hub_plan,
)
from newscrawler.core.badge_anchors import (  # noqa: E402
    BADGE_PATTERNS,
    EVENT_BADGES,
    BadgeCandidate,
    construct_badge_anchors,
)
from newscrawler.core.merge_anchors import construct_wrong_merges  # noqa: E402
from newscrawler.core.moment_anchors import construct_moment_anchors  # noqa: E402
from newscrawler.core.ticker_anchors import TickerCandidate, construct_ticker_anchors  # noqa: E402
from newscrawler.core.ticker_story_anchors import (  # noqa: E402
    StoryCandidate,
    construct_ticker_story_anchors,
    panel_item as story_panel_item,
)
from newscrawler.core.event_card import LEAD_CHARS  # noqa: E402
from newscrawler.core import syndication  # noqa: E402
from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL  # noqa: E402
from newscrawler.core.extraction_provider import OpenAICompatProvider, ProviderQuotaExhausted  # noqa: E402
from newscrawler.core.knowledge_extractor import EVENT_TYPES  # noqa: E402

EVENT_TYPE_DEFINITIONS = {
    "earnings_report": "Company financial results or statements reporting quarterly/annual profit (laba), loss (rugi bersih), revenue (pendapatan), or EBITDA.",
    "corporate_action": "Material corporate actions: M&A (akuisisi/merger), dividends (dividen), rights issue/HMETD, private placement, IPO, bond issuance, stock split, buyback, RUPS, board changes, or major expansion.",
    "policy_announcement": "Government, ministry, central bank (BI), OJK, or public authority announcing a policy, subsidy, budget priority, or strategic public program.",
    "regulation_law": "Enactment, amendment, drafting, or enforcement of a law, statute, government regulation, ministerial decree, or formal rule (UU, RUU, PP, Perpres, Permen, POJK).",
    "market_movement": "Financial market price action and trading recaps: stock index (IHSG, LQ45), share price rally/drop, Rupiah exchange rate, bond yields, or foreign capital flows.",
    "commodity_price": "Price movements, benchmarks, or market updates for physical commodities (gold, oil, coal, CPO, nickel, tin, or staple food commodities).",
    "economic_data": "Official macroeconomic statistics and indicators: GDP growth, inflation (inflasi/CPI), PMI, trade balance, foreign reserves, unemployment, or BPS/BI releases.",
    "legal_case": "Court proceedings, lawsuits, trials, indictments, verdicts, appeals, arbitration, Constitutional Court (MK) rulings, or formal prosecution/KPK judicial proceedings.",
    "crime": "Criminal acts, police arrests, investigations, theft, robbery, murder, fraud, narcotics, cybercrime, illegal mining/logging, or law-enforcement crackdowns.",
    "accident": "Unintentional transport, industrial, or workplace mishaps: traffic collisions, plane/train/ship accidents, accidental fires, or drownings.",
    "disaster": "Natural disasters and severe weather events: earthquakes, floods, landslides, volcanic eruptions, tsunamis, forest/land fires (karhutla), or extreme droughts.",
    "politics_election": "Elections (Pemilu/Pilpres/Pilkada/KPU), political party dynamics, coalition talks, parliamentary politics (DPR), campaigns, or cabinet reshuffles.",
    "international_relations": "Diplomacy, foreign policy, bilateral/multilateral summits (ASEAN, G20, UN), foreign wars/geopolitical conflicts, international trade/tariff disputes, or state visits.",
    "social_welfare": "Public welfare, healthcare (BPJS), education, social assistance (bansos/BLT), poverty alleviation, public housing, labor welfare, or community support programs.",
    "technology": "Technology products, AI, smartphones/gadgets, software, digital platforms, telecom/5G, cybersecurity, space/science, or EV/tech innovation.",
    "other": "Articles whose main topic does not fit any of the 15 specific categories (e.g., sports match results, celebrity/entertainment, lifestyle/travel, culinary, or general human interest).",
}


def _event_type_prompt(guide: str, item: dict) -> str:
    event_type = item["event_type"]
    defn = item.get("event_type_definition") or EVENT_TYPE_DEFINITIONS.get(event_type, "")
    entity = item.get("entity_name") or ""
    entity_line = f"Mentioned entity: {entity}\n" if entity else ""
    return (
        f"{guide}\n\n## Judge this event_type assignment\n"
        f"Proposed event_type: {event_type}\n"
        f"Definition: {defn}\n"
        f"{entity_line}"
        f"Article: [{item['date']}, {item['source']}] {item['headline']}\n"
        f"     {item['lead']}\n\n"
        'Answer JSON only: {"label": "correct" (the article\'s primary event accurately matches this event_type), '
        '"wrong" (it does not match this event_type, belongs to a different event_type, or is off-topic) or '
        '"unsure", "why": "<= 15 words"}'
    )


EVENT_TYPE = jp.Task(
    "event_type",
    ("correct", "wrong"),
    "wrong",
    "data/intel_eval/event_type_guide.md",
    _event_type_prompt,
    min_each=10,
)
jp.TASKS[EVENT_TYPE.name] = EVENT_TYPE


def _pr_blast_prompt(guide: str, item: dict) -> str:
    members = item.get("members") or []
    lines = []
    for idx, m in enumerate(members, 1):
        lines.append(
            f"  {idx}. [{m.get('published_at', '')}, {m.get('source', '')} ({m.get('media_group', '')})] "
            f"{m.get('headline', '')}\n     {m.get('lead', '')}"
        )
    members_block = "\n".join(lines) or "  (none)"
    return (
        f"{guide}\n\n## Judge this pr_blast classification\n"
        f"Burst metadata: portals={item.get('n_portals')}, media_groups={item.get('n_media_groups')}, "
        f"span_minutes={item.get('burst_span_minutes')}, min_pair_jaccard={item.get('min_pair_jaccard')}\n"
        f"Articles in burst:\n{members_block}\n\n"
        'Answer JSON only: {"label": "correct" (genuinely a coordinated PR blast / distributed press release across '
        '>= 2 media groups, not ANTARA wire), "wrong" (ANTARA wire syndication, single media group echo, organic '
        'independent reporting, or delayed scoop follow-up) or "unsure", "why": "<= 15 words"}'
    )


PR_BLAST = jp.Task(
    "pr_blast",
    ("correct", "wrong"),
    "wrong",
    "data/intel_eval/pr_blast_guide.md",
    _pr_blast_prompt,
    min_each=10,
)
jp.TASKS[PR_BLAST.name] = PR_BLAST


def _byline_norm_prompt(guide: str, item: dict) -> str:
    variants = item.get("raw_variants") or []
    variants_block = "\n".join(f"  - {v!r}" for v in variants[:5]) or "  (none)"
    return (
        f"{guide}\n\n## Judge this promoted individual journalist_profiles row\n"
        f"Outlet (source): {item.get('source', '')}\n"
        f"Promoted canonical_name (is_desk_or_wire=false): {item.get('canonical_name', '')}\n"
        f"Articles (90d): {item.get('articles_90d', 0)}\n"
        f"Raw articles.writer variants:\n{variants_block}\n\n"
        'Answer JSON only: {"label": "correct" (valid individual human journalist name with wrappers/editors/outlets '
        'cleanly stripped), "wrong" (desk/team/wire/outlet/initials token promoted as individual, unstripped wrapper, '
        'editor misattributed as reporter, or unstripped outlet/city suffix) or "unsure", "why": "<= 15 words"}'
    )


BYLINE_NORM = jp.Task(
    "byline_norm",
    ("correct", "wrong"),
    "wrong",
    "data/intel_eval/byline_norm_guide.md",
    _byline_norm_prompt,
    min_each=10,
)
jp.TASKS[BYLINE_NORM.name] = BYLINE_NORM


def _ews_alert_prompt(guide: str, item: dict) -> str:
    ticker = f" ({item['entity_ticker']})" if item.get("entity_ticker") else ""
    sources = ", ".join(item.get("sources") or []) or "(none)"
    groups = ", ".join(item.get("media_groups") or []) or "(none)"
    return (
        f"{guide}\n\n## Judge this Composite EWS alert\n"
        f"Tier: {item.get('tier', '')} | EWS: {item.get('ews_score', 0):.1f} | "
        f"Novelty z: {item.get('novelty_z', 0):.2f} | Blast z: {item.get('blast_score', 0):.2f} | "
        f"Independent media groups (60m): {item.get('velocity_groups', 0)} ({groups})\n"
        f"Outlets: {sources}\n"
        f"Watched entity: {item.get('entity_name', '')}{ticker} | Watchlist: {item.get('watch_name', '')} "
        f"| Provenance: {item.get('provenance', 'seed')}\n"
        f"Story [{item.get('date', '')}]: {item.get('headline', '')}\n"
        f"Lead: {item.get('lead', '')}\n\n"
        'Answer JSON only: {"label": "correct" (genuine, material, novel breaking/developing corporate, financial, '
        'regulatory, legal, or operational alert for the watched entity/group), "wrong" (recurring daily price/market '
        'recap, single-conglomerate mirror echo, incidental mention/ticker collision, or low-novelty routine fluff/how-to/promo) '
        'or "unsure", "why": "<= 15 words"}'
    )


EWS_ALERT = jp.Task(
    "ews_alert",
    ("correct", "wrong"),
    "wrong",
    "data/intel_eval/ews_alert_guide.md",
    _ews_alert_prompt,
    min_each=10,
)
jp.TASKS[EWS_ALERT.name] = EWS_ALERT


def _quote_attribution_prompt(guide: str, item: dict) -> str:
    speaker = item.get("speaker_name") or "NONE / ABSTAINED"
    former = "true" if item.get("is_former_speaker") else "false"
    return (
        f"{guide}\n\n## Judge this Indonesian quote attribution\n"
        f"Headline: {item.get('headline', '')}\n"
        f"Context excerpt: {item.get('context_excerpt', '')}\n"
        f"Extracted quote_text: {item.get('quote_text', '')}\n"
        f"Reporting verb: {item.get('quote_verb', '')}\n"
        f"Attributed speaker_name: {speaker}\n"
        f"is_former_speaker: {former}\n\n"
        'Answer JSON only: {"label": "correct" (speaker accurately attributed with accurate is_former_speaker, '
        'or properly abstained as NONE / ABSTAINED on an unresolved pronoun), "wrong" (wrong speaker, unresolved '
        'pronoun falsely attributed, former officer marked active, or non-quote narration) or "unsure", '
        '"why": "<= 15 words"}'
    )


QUOTE_ATTRIBUTION = jp.Task(
    "quote_attribution",
    ("correct", "wrong"),
    "wrong",
    "data/intel_eval/quote_attribution_guide.md",
    _quote_attribution_prompt,
    min_each=10,
)
jp.TASKS[QUOTE_ATTRIBUTION.name] = QUOTE_ATTRIBUTION


def _person_affiliation_prompt(guide: str, item: dict) -> str:
    ticker = f" ({item['org_ticker']})" if item.get("org_ticker") else ""
    excerpts = item.get("evidence_excerpts") or []
    excerpts_block = "\n".join(f"  - {e}" for e in excerpts[:5]) or "  (none)"
    return (
        f"{guide}\n\n## Judge this person-organization affiliation\n"
        f"Person: {item.get('person_name', '')}\n"
        f"Organization: {item.get('org_name', '')}{ticker}\n"
        f"role_label: {item.get('role_label', '')}\n"
        f"is_former: {'true' if item.get('is_former') else 'false'} | "
        f"is_corsec_or_spokesperson: {'true' if item.get('is_corsec_or_spokesperson') else 'false'} | "
        f"evidence_count: {item.get('evidence_count', 0)}\n"
        f"Evidence excerpts:\n{excerpts_block}\n\n"
        'Answer JSON only: {"label": "correct" (valid person-org affiliation with accurate is_former status '
        'and real non-outlet organization), "wrong" (wrong organization, former officer marked active, '
        'single-word/initials homonym, credited news outlet as org, or unrelated co-mention) or "unsure", '
        '"why": "<= 15 words"}'
    )


PERSON_AFFILIATION = jp.Task(
    "person_affiliation",
    ("correct", "wrong"),
    "wrong",
    "data/intel_eval/person_affiliation_guide.md",
    _person_affiliation_prompt,
    min_each=10,
)
jp.TASKS[PERSON_AFFILIATION.name] = PERSON_AFFILIATION


def _story_arc_edge_prompt(guide: str, item: dict) -> str:
    shared = ", ".join(item.get("shared_entities") or []) or "(none)"
    p = item["parent"]
    c = item["child"]
    return (
        f"{guide}\n\n## Judge this Story Arc edge (Event A -> Event B)\n"
        f"Shared clean entities: {shared}\n"
        f"Event A (earlier, {p.get('date', '')}): {p.get('headline', '')}\n"
        f"     {p.get('lead', '')}\n"
        f"Event B (later, {c.get('date', '')}): {c.get('headline', '')}\n"
        f"     {c.get('lead', '')}\n\n"
        'Answer JSON only: {"label": "same_arc" (Event B is a direct chronological continuation, follow-up, '
        'escalation, or resolution of the SAME specific saga/case/process as Event A), '
        '"different" (cross-case KPK/Kejagung/Polri collision, daily/weekly price/IHSG/rupiah/weather recap, '
        'or unrelated events of the same broad entity) or "unsure", "why": "<= 15 words"}'
    )


STORY_ARC_EDGE = jp.Task(
    "story_arc_edge",
    ("same_arc", "different"),
    "different",
    "data/intel_eval/story_arc_edge_guide.md",
    _story_arc_edge_prompt,
    min_each=10,
)
jp.TASKS[STORY_ARC_EDGE.name] = STORY_ARC_EDGE

ANCHORS = {"rail": os.path.join(ROOT, "reports", "rail_eval", "heldout", "owner_spot_check.csv"),
           "merge": (os.path.join(ROOT, "reports", "SYS-225-handcheck", "merges.csv"),
                     os.path.join(ROOT, "reports", "SYS-226-tiebreak", "handcheck.csv")),
           "event_type": os.path.join(ROOT, "data", "intel_eval", "event_type_anchors.json"),
           "pr_blast": os.path.join(ROOT, "data", "intel_eval", "pr_blast_anchors.json"),
           "byline_norm": os.path.join(ROOT, "data", "intel_eval", "byline_norm_anchors.json"),
           "ews_alert": os.path.join(ROOT, "data", "intel_eval", "ews_alert_anchors.json"),
           "quote_attribution": os.path.join(ROOT, "data", "intel_eval", "quote_attribution_anchors.json"),
           "person_affiliation": os.path.join(ROOT, "data", "intel_eval", "person_affiliation_anchors.json"),
           "story_arc_edge": os.path.join(ROOT, "data", "intel_eval", "story_arc_edge_anchors.json")}
CALIBRATE_MAX_USD = 0.10
PRUNE_MAX_USD = 0.50            # ~750 merges + 180 anchors at ~$0.0002 a row (EXPERIMENTS 2026-11-23, OPS-54)
BATCH2_MAX_USD = 1.50
BATCH2_SAMPLE_CAP = 200
GLM_JUDGE = "glm-5.3-flash"     # the second family (ADR-035 amended); priced in jp.JUDGE_PRICE_PER_M
RAIL_OWNER_LABELS = {"ok": "ok", "meaningful": "ok", "noise": "noise"}
HEADLINES = 5
CROSS_MERGE = ("prabowo subianto", "listyo sigit prabowo")     # AC4: no remaining merge may join these two
DEV_ENTITIES = os.path.join(ROOT, "reports", "timeline_eval", "dev_entities.json")     # SYS-243's R0 draw
MOMENT_DAYS = 60                # R0's window of articles (entity-timeline.md, "Research experiment")
TICKER_ANCHOR_START, TICKER_ANCHOR_END = 20261001, 20261031   # pre-dev Oct window, disjoint from Nov dev
TICKER_LEAD_CHARS = 600
TICKER_FASTLANE = ("KONTAN", "IDXCHANNEL", "KOMPAS", "CNBC", "WARTAEKONOMI", "EMITENNEWS", "INVESTORID", "BERITASATU")
TICKER_COLLISIONS = frozenset({
    "AKSI", "AMAN", "ASPI", "ASRI", "BALI", "BIMA", "BNBA", "CASA", "CITY",
    "CSIS", "DATA", "JAWA", "JAYA", "KBRI", "KONI", "KOTA", "LIVE", "MICE",
    "NASA", "NATO", "NICE", "NUSA", "PADA", "PSSI", "PTSP", "SATU", "SEMA",
})


def rail_anchors(path):
    """(items by id, anchors) from the owner's rail spot check: `ok`/`meaningful` is ok, `noise` is noise."""
    items, anchors = {}, []
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            item_id = f"{row['set']}|{row['anchor']}|{row['other']}"
            evidence = "\n".join(f"{k}. {e.strip()}" for k, e in enumerate(row["evidence"].split(" || "), 1))
            items[item_id] = {"anchor": row["anchor"], "other": row["other"], "evidence": evidence}
            anchors.append(jp.Anchor(item_id, RAIL_OWNER_LABELS[row["owner_label"]], "owner"))
    return items, anchors


def merge_evidence(session, entity_id: int):
    """(article count, newest headlines) of one side of a merge: a folded-away entity's are the mentions its open
    merge repointed; any other entity's are its own mentions minus those its open merges brought in."""
    from sqlalchemy import text
    repointed = session.execute(text(
        "SELECT repointed_mentions FROM entity_merges WHERE merged_entity->>'entity_id' = :e AND undone_at IS NULL "
        "ORDER BY merge_id DESC LIMIT 1"), {"e": str(entity_id)}).scalar()
    if repointed is not None:
        where, params = "m.mention_id = ANY(:ids)", {"ids": repointed}
    else:
        where = ("m.entity_id = :e AND NOT m.mention_id = ANY(COALESCE((SELECT array_agg(r) FROM entity_merges g, "
                 "unnest(g.repointed_mentions) r WHERE g.survivor_id = :e AND g.undone_at IS NULL), '{}'))")
        params = {"e": entity_id}
    count = session.execute(text(f"SELECT count(*) FROM entity_mentions m WHERE {where}"), params).scalar()
    headlines = session.execute(text(
        f"SELECT s.headline FROM entity_mentions m JOIN sitemaps s ON s.sitemap_id = m.sitemap_id WHERE {where} "
        "ORDER BY m.posted_at DESC, m.mention_id DESC LIMIT :n"), dict(params, n=HEADLINES)).scalars().all()
    return count, headlines


def merge_item(session, entity_type: str, a_id: int, a: str, b_id: int, b: str) -> dict:
    a_count, a_headlines = merge_evidence(session, a_id)
    b_count, b_headlines = merge_evidence(session, b_id)
    return {"entity_type": entity_type, "a": a, "a_mentions": a_count, "a_headlines": a_headlines,
            "b": b, "b_mentions": b_count, "b_headlines": b_headlines}


def _common_repo_root():
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        common = os.path.abspath(os.path.join(ROOT, out))
        if os.path.basename(common) == ".git":
            return os.path.dirname(common)
    except Exception:
        return None
    return None


def _resolve_report_path(path: str) -> str:
    if os.path.exists(path):
        return path
    common = _common_repo_root()
    if common:
        rel = os.path.relpath(path, ROOT)
        alt = os.path.join(common, rel)
        if os.path.exists(alt):
            return alt
    return path


def _cache_load_paths(cache_path: str) -> list:
    """OPS-89 (#709): the common-repo seed cache (when in a git worktree and it exists) loads first, then
    `cache_path`, so worktree rows win on a key collision. Outside a worktree: `cache_path` alone."""
    paths = []
    common = _common_repo_root()
    if common:
        seed = os.path.join(common, os.path.relpath(cache_path, ROOT))
        if os.path.exists(seed):
            paths.append(seed)
    paths.append(cache_path)
    seen, ordered = set(), []
    for p in paths:
        norm = os.path.normcase(os.path.abspath(p))
        if norm not in seen:
            seen.add(norm)
            ordered.append(p)
    return ordered


def _load_cache(task, cache_path: str, guide_sha256: str) -> dict:
    cache = {}
    for path_to_load in _cache_load_paths(cache_path):
        if os.path.exists(path_to_load):
            with open(path_to_load, encoding="utf-8") as f:
                for line in f:
                    row = json.loads(line)
                    if task in (jp.TICKER, jp.BADGE, jp.TICKER_STORY, EVENT_TYPE, PR_BLAST, BYLINE_NORM, EWS_ALERT, QUOTE_ATTRIBUTION, PERSON_AFFILIATION, STORY_ARC_EDGE) and row.get("guide_sha256") != guide_sha256:
                        continue
                    cache[(row["judge"], row["key"])] = row["reply"]
    return cache


def merge_anchors(session, paths=ANCHORS["merge"]):
    """(items by `a_id<-b_id`, anchors) from the delegate's two merge checks: SYS-225's planned merges (`correct
    (y/n)` rates the merge) and SYS-226's tie-break pairs (it rates the model's same/different reason)."""
    from sqlalchemy import text
    items, anchors = {}, []
    batch_csv, tie_csv = (_resolve_report_path(p) for p in paths)
    rows = []
    with open(batch_csv, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows.append((int(r["survivor_id"]), r["survivor"], int(r["merged_id"]), r["merged"],
                         r["correct (y/n)"] == "y"))
    with open(tie_csv, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            same = r["model reason"].split(":", 1)[0].strip() == "same"
            rows.append((int(r["a_id"]), r["a"], int(r["b_id"]), r["b"], same == (r["correct (y/n)"] == "y")))
    for a_id, a, b_id, b, correct in rows:
        # a tie-break pair's side may since have been folded away by the batch: its type is in its merge row
        entity_type = session.execute(text(
            "SELECT COALESCE((SELECT entity_type FROM entities WHERE entity_id = :e), (SELECT merged_entity->>"
            "'entity_type' FROM entity_merges WHERE merged_entity->>'entity_id' = CAST(:e AS text) "
            "AND undone_at IS NULL ORDER BY merge_id DESC LIMIT 1))"), {"e": a_id}).scalar()
        if entity_type is None:
            raise SystemExit(f"merge anchor {a_id} ({a}) is not in entities: the anchors were rated on production")
        key = f"{a_id}<-{b_id}"
        items[key] = merge_item(session, entity_type, a_id, a, b_id, b)
        anchors.append(jp.Anchor(key, "correct" if correct else "wrong", "delegate"))
    return items, anchors


def constructed_anchors(session, items, seed: int):
    """The constructed wrong merges (OPS-58) as (items, anchors), less any pair already among `items`."""
    me = _merge_entities()
    entities = me.load_entities(session)
    extra, anchors = {}, []
    for c in construct_wrong_merges(entities, me.load_qids(entities), seed):
        if c.anchor.item_id in items or f"{c.b.entity_id}<-{c.a.entity_id}" in items:
            continue
        extra[c.anchor.item_id] = merge_item(session, c.a.entity_type, c.a.entity_id, c.a.name, c.b.entity_id,
                                             c.b.name)
        anchors.append(c.anchor)
    return extra, anchors


def moment_anchors(session, seed: int):
    """(items, anchors) of the `moment` task: constructed from the dev entities' copy groups (OPS-57)."""
    from sqlalchemy import text
    if not os.path.exists(DEV_ENTITIES):
        raise SystemExit(f"no dev draw at {DEV_ENTITIES}: run scripts/experiments/timeline_r0_draws.py (SYS-243)")
    with open(DEV_ENTITIES, encoding="utf-8") as f:
        entities = [(e["entity_id"], e["name"]) for e in json.load(f)["entities"]]
    groups = {}
    for entity_id, name in entities:
        # published_at exists only from 2026-11-16 (SYS-114, no backfill): an older row is placed at the midnight
        # (WIB) of its posted_at date, so a splice can span more than 7 days
        rows = session.execute(text(
            "SELECT s.sitemap_id, s.sources, COALESCE(s.published_at, to_timestamp(CAST(s.posted_at AS text) || "
            "' +07', 'YYYYMMDD TZH')) AS published_at, s.headline, a.extracted_text FROM entity_mentions m "
            "JOIN sitemaps s ON s.sitemap_id = m.sitemap_id JOIN articles a ON a.sitemap_id = s.sitemap_id "
            "WHERE m.entity_id = :e AND s.posted_at >= CAST(to_char(now() - make_interval(days => :d), 'YYYYMMDD') "
            "AS integer)"), {"e": entity_id, "d": MOMENT_DAYS}).fetchall()
        groups[(entity_id, name)] = syndication.collapse(
            [syndication.Article(r.sitemap_id, r.sources, r.published_at, r.headline, r.extracted_text) for r in rows])
    items, anchors = {}, []
    for c in construct_moment_anchors(groups, seed):
        items[c.anchor.item_id] = {"entity": c.entity, "members": [
            {"date": m.published_at.strftime("%Y-%m-%d"), "source": m.source, "headline": m.title,
             "lead": " ".join(m.body.split())[:LEAD_CHARS]} for m in c.members]}
        anchors.append(c.anchor)
    print(f"constructed anchors from {len(entities)} dev entities: " + ", ".join(
        f"{r} {sum(a.rule == r for a in anchors)}" for r in ("splice", "syndicated")))
    return items, anchors


def ticker_anchors(session, seed: int):
    """(items, anchors) of the `ticker` task: constructed from Oct 2026 pre-dev articles (SYS-277 AC2)."""
    from sqlalchemy import text
    companies = dict(session.execute(text(
        "SELECT ticker, legal_name FROM listed_companies WHERE delisting_date IS NULL")).fetchall())
    valid = set(companies)
    code_re = re.compile(r"\b([A-Z]{4})\b")
    tbk_re = re.compile(r"(?i:\btbk\.?\s*)\(\s*([A-Z]{4})\s*\)")
    paren_re = re.compile(r"\(\s*([A-Z]{4})\s*\)")
    ctx_re = re.compile(r"\b(saham|emiten|tbk|perseroan|bursa|ihsg)\b", re.I)
    exclude_about = re.compile(r"\b(top gainers?|top losers?|rekomendasi|saham pilihan|target harga|prospek saham|ihsg)\b", re.I)
    list_head = re.compile(r"\b(ihsg|top gainers?|top losers?|daftar|lq45|indeks)\b", re.I)

    rows = session.execute(text(
        "SELECT s.sitemap_id, s.sources, s.posted_at, s.headline, left(a.extracted_text, 1500) "
        "FROM sitemaps s JOIN articles a USING (sitemap_id) "
        "WHERE s.posted_at BETWEEN :s AND :e AND s.sources = ANY(:srcs)"
    ), {"s": TICKER_ANCHOR_START, "e": TICKER_ANCHOR_END, "srcs": list(TICKER_FASTLANE)}).fetchall()

    about_cands, list_cands = [], []
    for sid, src, posted_at, head, body in rows:
        head, body = head or "", body or ""
        date_str = f"{posted_at // 10000:04d}-{(posted_at // 100) % 100:02d}-{posted_at % 100:02d}"
        lead = " ".join(body.split())[:TICKER_LEAD_CHARS]
        h_codes = [t for t in code_re.findall(head) if t in valid and t not in TICKER_COLLISIONS]
        tbk_codes = {t for t in tbk_re.findall(body) if t in valid and t not in TICKER_COLLISIONS}
        all_paren = {t for t in paren_re.findall(head + "\n" + body) if t in valid}
        if len(set(h_codes)) == 1 and h_codes[0] in tbk_codes and len(all_paren) == 1 and not exclude_about.search(head):
            t = h_codes[0]
            about_cands.append(TickerCandidate(sid, date_str, src, t, companies[t], head, lead))
        if len(all_paren) >= 5 and list_head.search(head):
            head_set = set(code_re.findall(head))
            for t in sorted(all_paren - head_set - TICKER_COLLISIONS):
                list_cands.append(TickerCandidate(sid, date_str, src, t, companies[t], head, lead))

    fin_topics = ["markets", "corporate", "macro_policy", "commodities_energy", "consumer"]
    nonfin_rows = session.execute(text(
        "SELECT s.sitemap_id, s.sources, s.posted_at, s.headline, left(a.extracted_text, 1000) "
        "FROM sitemaps s JOIN articles a USING (sitemap_id) "
        "WHERE s.posted_at BETWEEN :s AND :e AND (a.topic IS NULL OR a.topic <> ALL(:fin))"
    ), {"s": TICKER_ANCHOR_START, "e": TICKER_ANCHOR_END, "fin": fin_topics}).fetchall()
    collision_cands = []
    for sid, src, posted_at, head, body in nonfin_rows:
        head, body = head or "", body or ""
        if ctx_re.search(head + "\n" + body):
            continue
        toks = [t for t in code_re.findall(head) if t in TICKER_COLLISIONS and t in valid and t != src]
        if toks:
            t = toks[0]
            date_str = f"{posted_at // 10000:04d}-{(posted_at // 100) % 100:02d}-{posted_at % 100:02d}"
            lead = " ".join(body.split())[:TICKER_LEAD_CHARS]
            collision_cands.append(TickerCandidate(sid, date_str, src, t, companies[t], head, lead))

    items, anchors = {}, []
    for c in construct_ticker_anchors(about_cands, list_cands, collision_cands, seed):
        d = c.candidate
        items[c.anchor.item_id] = {
            "ticker": d.ticker, "company": d.company, "date": d.date,
            "source": d.source, "headline": d.headline, "lead": d.lead,
        }
        anchors.append(c.anchor)
    print("constructed ticker anchors: " + ", ".join(
        f"{r} {sum(a.rule == r for a in anchors)}" for r in ("code_anchored", "listed_only", "collision")))
    return items, anchors


def ticker_story_anchors(seed: int):
    """(items, anchors) of the `ticker_story` task (SYS-295 AC4): syndicated copies and >= 14-day-apart pairs of
    the production tagger's clear_A items in the Oct 2026 pre-dev window, disjoint from E4's Nov dev draw."""
    exp_dir = os.path.join(ROOT, "scripts", "experiments")
    if exp_dir not in sys.path:
        sys.path.insert(0, exp_dir)
    import ticker_e4_stories as e4

    found, _ = e4.load_tier_a_items(TICKER_ANCHOR_START, TICKER_ANCHOR_END)
    cands = [StoryCandidate(it.sitemap_id, it.source, it.ticker, it.company, it.published_at, it.headline, it.body)
             for it in found]
    items, anchors = {}, []
    for c in construct_ticker_story_anchors(cands, seed):
        items[c.anchor.item_id] = story_panel_item(c.a.ticker, c.a.company, c.a, c.b)
        anchors.append(c.anchor)
    print(f"constructed ticker_story anchors from {len(cands)} clear_A items: " + ", ".join(
        f"{r} {sum(a.rule == r for a in anchors)}" for r in ("syndicated", "far_apart")))
    return items, anchors


def badge_anchors(session, seed: int):
    """SYS-278 AC3: constructed true-positive and same-headline swapped-badge anchors from Tier-A corpus rows."""
    from sqlalchemy import text
    exp_dir = os.path.join(ROOT, "scripts", "experiments")
    if exp_dir not in sys.path:
        sys.path.insert(0, exp_dir)
    import ticker_e1_arms as arms
    import ticker_tagger_e1 as tt

    universe = tt.load_default_universe()
    raw_conn = session.connection().connection
    with raw_conn.cursor() as cur:
        short_map = arms.load_short_aliases_db(cur, universe.valid_tickers)
    short_re = arms.compile_short_regex(short_map)

    suspensi_ctx = re.compile(
        r"\b(saham|emiten|bei|idx|ihsg|bursa|tbk|perseroan|fca|ara|arb|pasar modal)\b",
        re.I,
    )
    sql_rx = (
        r"(dividen|laba|rugi bersih|laporan keuangan|kinerja keuangan|pendapatan|"
        r"rights issue|hmetd|private placement|pmthmetd|penambahan modal|"
        r"suspensi|suspend|disuspensi|\muma\M|unusual market activity|digembok|"
        r"akuisisi|mengakuisisi|diakuisisi|merger|caplok|mencaplok|dicaplok|ambil alih|pengambilalihan)"
    )
    rows = session.execute(
        text(
            "SELECT s.sitemap_id, s.sources, s.posted_at, s.headline, left(a.extracted_text, 1500) "
            "FROM sitemaps s JOIN articles a USING (sitemap_id) "
            "WHERE s.headline IS NOT NULL AND a.extracted_text IS NOT NULL "
            "  AND length(trim(a.extracted_text)) > 0 AND s.headline ~* :rx"
        ),
        {"rx": sql_rx},
    ).fetchall()

    cands = []
    for sid, src, posted_at, head, body in rows:
        head, body = head or "", body or ""
        if tt.TIER_F_RE.search(head):
            continue
        matched = []
        for b in EVENT_BADGES:
            if BADGE_PATTERNS[b].search(head):
                if b == "SUSPENSI/UMA" and not suspensi_ctx.search(head + " " + body[:600]):
                    continue
                matched.append(b)
        if len(matched) != 1:
            continue
        head_codes = {t for t in tt.CODE_RE.findall(head) if t in universe.valid_tickers}
        head_aliases = tt.find_aliases(head, universe)
        head_short = arms.find_short_aliases(head, short_map, short_re)
        lead_text = tt.lead_text(body)
        ctx = bool(tt.CTX_RE.search(head)) or bool(tt.CTX_RE.search(body))
        lead_anchors = tt.find_anchors(lead_text, universe, ctx)
        lead_aliases = tt.find_aliases(lead_text, universe)
        ticker_cands = sorted(head_codes | head_aliases | head_short | lead_anchors | lead_aliases)
        clear_t = [
            t
            for t in ticker_cands
            if arms.arm_b_route(head, body, t, universe, short_map, short_re, b_prime=True) == "clear_A"
        ]
        if len(clear_t) != 1:
            continue
        t = clear_t[0]
        p = int(posted_at or 0)
        date_str = f"{p // 10000:04d}-{(p // 100) % 100:02d}-{p % 100:02d}" if p else "unknown"
        lead = " ".join(body.split())[:TICKER_LEAD_CHARS]
        cands.append(
            BadgeCandidate(
                sitemap_id=int(sid),
                date=date_str,
                source=src or "",
                ticker=t,
                company=universe.company_names.get(t, t),
                headline=head,
                lead=lead,
                matched_badges=(matched[0],),
            )
        )

    items, anchors = {}, []
    for c in construct_badge_anchors(cands, seed, n_each=25):
        items[c.anchor.item_id] = c.item
        anchors.append(c.anchor)
    print(
        "constructed badge anchors: "
        + ", ".join(f"{r} {sum(a.rule == r for a in anchors)}" for r in ("true_positive", "swapped_badge"))
    )
    return items, anchors


def event_type_anchors(path=ANCHORS["event_type"]):
    """SYS-322 (#682): constructed positive and mismatched-label anchors for the `event_type` task."""
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    items, anchors = {}, []
    for row in rows:
        item_id = row["item_id"]
        et = row["event_type"]
        if et not in EVENT_TYPES:
            raise ValueError(f"anchor {item_id} has unknown event_type {et!r}")
        items[item_id] = {
            "event_type": et,
            "event_type_definition": EVENT_TYPE_DEFINITIONS[et],
            "entity_name": row.get("entity_name", ""),
            "date": row["date"],
            "source": row["source"],
            "headline": row["headline"],
            "lead": row["lead"],
        }
        anchors.append(jp.Anchor(item_id, row["label"], "constructed", row.get("rule", "")))
    return items, anchors


def story_arc_edge_anchors(path=ANCHORS["story_arc_edge"]):
    """SYS-340 (#706): constructed positive and failing anchors for the `story_arc_edge` task."""
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    items, anchors = {}, []
    for row in rows:
        item_id = row["item_id"]
        items[item_id] = {
            "shared_entities": row.get("shared_entities", []),
            "parent": row["parent"],
            "child": row["child"],
        }
        anchors.append(jp.Anchor(item_id, row["label"], "constructed", row.get("rule", "")))
    return items, anchors


def pr_blast_anchors(path=ANCHORS["pr_blast"]):
    """SYS-327 (#688): constructed positive and failing anchors for the `pr_blast` task."""
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    items, anchors = {}, []
    for row in rows:
        item_id = row["item_id"]
        items[item_id] = {
            "n_portals": row["n_portals"],
            "n_media_groups": row["n_media_groups"],
            "burst_span_minutes": row["burst_span_minutes"],
            "min_pair_jaccard": row["min_pair_jaccard"],
            "members": row["members"],
        }
        anchors.append(jp.Anchor(item_id, row["label"], "constructed", row.get("rule", "")))
    return items, anchors


def story_arc_edge_anchors(path=ANCHORS["story_arc_edge"]):
    """SYS-340 (#706): constructed positive and failing anchors for the `story_arc_edge` task."""
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    items, anchors = {}, []
    for row in rows:
        item_id = row["item_id"]
        items[item_id] = {
            "shared_entities": row.get("shared_entities", []),
            "parent": row["parent"],
            "child": row["child"],
        }
        anchors.append(jp.Anchor(item_id, row["label"], "constructed", row.get("rule", "")))
    return items, anchors


def byline_norm_anchors(path=ANCHORS["byline_norm"]):
    """SYS-329 (#690): constructed positive and failing anchors for the `byline_norm` task."""
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    items, anchors = {}, []
    for row in rows:
        item_id = row["item_id"]
        items[item_id] = {
            "source": row["source"],
            "canonical_name": row["canonical_name"],
            "raw_variants": row.get("raw_variants", []),
            "articles_90d": row.get("articles_90d", 0),
        }
        anchors.append(jp.Anchor(item_id, row["label"], "constructed", row.get("rule", "")))
    return items, anchors


def story_arc_edge_anchors(path=ANCHORS["story_arc_edge"]):
    """SYS-340 (#706): constructed positive and failing anchors for the `story_arc_edge` task."""
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    items, anchors = {}, []
    for row in rows:
        item_id = row["item_id"]
        items[item_id] = {
            "shared_entities": row.get("shared_entities", []),
            "parent": row["parent"],
            "child": row["child"],
        }
        anchors.append(jp.Anchor(item_id, row["label"], "constructed", row.get("rule", "")))
    return items, anchors


def ews_alert_anchors(path=ANCHORS["ews_alert"]):
    """SYS-330 (#692): constructed positive and failing anchors for the `ews_alert` task."""
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    items, anchors = {}, []
    for row in rows:
        item_id = row["item_id"]
        items[item_id] = {
            "tier": row["tier"],
            "ews_score": row["ews_score"],
            "novelty_z": row["novelty_z"],
            "blast_score": row["blast_score"],
            "velocity_groups": row["velocity_groups"],
            "media_groups": row.get("media_groups", []),
            "sources": row.get("sources", []),
            "entity_name": row["entity_name"],
            "entity_ticker": row.get("entity_ticker", ""),
            "watch_name": row.get("watch_name", ""),
            "provenance": row.get("provenance", "seed"),
            "date": row["date"],
            "headline": row["headline"],
            "lead": row["lead"],
        }
        anchors.append(jp.Anchor(item_id, row["label"], "constructed", row.get("rule", "")))
    return items, anchors


def story_arc_edge_anchors(path=ANCHORS["story_arc_edge"]):
    """SYS-340 (#706): constructed positive and failing anchors for the `story_arc_edge` task."""
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    items, anchors = {}, []
    for row in rows:
        item_id = row["item_id"]
        items[item_id] = {
            "shared_entities": row.get("shared_entities", []),
            "parent": row["parent"],
            "child": row["child"],
        }
        anchors.append(jp.Anchor(item_id, row["label"], "constructed", row.get("rule", "")))
    return items, anchors


def quote_attribution_anchors(path=ANCHORS["quote_attribution"]):
    """SYS-335 (#699): constructed positive and failing anchors for the `quote_attribution` task."""
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    items, anchors = {}, []
    for row in rows:
        item_id = row["item_id"]
        items[item_id] = {
            "headline": row.get("headline", ""),
            "context_excerpt": row.get("context_excerpt", ""),
            "quote_text": row["quote_text"],
            "quote_verb": row.get("quote_verb", ""),
            "speaker_name": row.get("speaker_name") or "NONE / ABSTAINED",
            "is_former_speaker": bool(row.get("is_former_speaker", False)),
        }
        anchors.append(jp.Anchor(item_id, row["label"], "constructed", row.get("rule", "")))
    return items, anchors


def story_arc_edge_anchors(path=ANCHORS["story_arc_edge"]):
    """SYS-340 (#706): constructed positive and failing anchors for the `story_arc_edge` task."""
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    items, anchors = {}, []
    for row in rows:
        item_id = row["item_id"]
        items[item_id] = {
            "shared_entities": row.get("shared_entities", []),
            "parent": row["parent"],
            "child": row["child"],
        }
        anchors.append(jp.Anchor(item_id, row["label"], "constructed", row.get("rule", "")))
    return items, anchors


def person_affiliation_anchors(path=ANCHORS["person_affiliation"]):
    """SYS-335 (#699): constructed positive and failing anchors for the `person_affiliation` task."""
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    items, anchors = {}, []
    for row in rows:
        item_id = row["item_id"]
        items[item_id] = {
            "person_name": row["person_name"],
            "org_name": row["org_name"],
            "org_ticker": row.get("org_ticker", ""),
            "role_label": row.get("role_label", ""),
            "is_former": bool(row.get("is_former", False)),
            "is_corsec_or_spokesperson": bool(row.get("is_corsec_or_spokesperson", False)),
            "evidence_count": int(row.get("evidence_count", 0)),
            "evidence_excerpts": row.get("evidence_excerpts", []),
        }
        anchors.append(jp.Anchor(item_id, row["label"], "constructed", row.get("rule", "")))
    return items, anchors


def story_arc_edge_anchors(path=ANCHORS["story_arc_edge"]):
    """SYS-340 (#706): constructed positive and failing anchors for the `story_arc_edge` task."""
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    items, anchors = {}, []
    for row in rows:
        item_id = row["item_id"]
        items[item_id] = {
            "shared_entities": row.get("shared_entities", []),
            "parent": row["parent"],
            "child": row["child"],
        }
        anchors.append(jp.Anchor(item_id, row["label"], "constructed", row.get("rule", "")))
    return items, anchors


def batch_merges(session, batch_id: str):
    """{`survivor_id<-merged_id`: (merge_id, item)} for every open merge of the batch."""
    from sqlalchemy import text
    rows = session.execute(text(
        "SELECT g.merge_id, g.survivor_id, e.name, e.entity_type, (g.merged_entity->>'entity_id')::bigint AS merged_id, "
        "g.merged_entity->>'name' AS merged FROM entity_merges g JOIN entities e ON e.entity_id = g.survivor_id "
        "WHERE g.batch_id = :b AND g.undone_at IS NULL ORDER BY g.merge_id"), {"b": batch_id}).fetchall()
    return {f"{r.survivor_id}<-{r.merged_id}": (r.merge_id, merge_item(session, r.entity_type, r.survivor_id, r.name,
                                                                        r.merged_id, r.merged)) for r in rows}


def cross_merges(session, batch_id: str, skip=(), names=CROSS_MERGE):
    """The survivors whose open merges of the batch, less the `skip` keys, hold every one of `names` (normalised)
    in one group."""
    from sqlalchemy import text
    rows = session.execute(text(
        "SELECT g.survivor_id, e.normalized_name, g.merged_entity->>'entity_id' AS merged_id, "
        "g.merged_entity->>'normalized_name' AS merged FROM entity_merges g "
        "JOIN entities e ON e.entity_id = g.survivor_id WHERE g.batch_id = :b AND g.undone_at IS NULL"),
        {"b": batch_id}).fetchall()
    groups = {}
    for r in rows:
        held = groups.setdefault(r.survivor_id, {r.normalized_name})
        if f"{r.survivor_id}<-{r.merged_id}" not in skip:
            held.add(r.merged)
    return sorted(s for s, held in groups.items() if set(names) <= held)


def judges():
    if not OPENAI_API_KEY:
        raise SystemExit("the panel needs OPENAI_API_KEY: both judges are called through SumoPod")
    return [OpenAICompatProvider(OPENAI_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL),
            # OPS-56: under "none" GLM still reasons to any cap on ~1 call in 9; "low" bounds it (EXPERIMENTS 2026-11-24)
            OpenAICompatProvider(GLM_JUDGE, OPENAI_API_KEY, OPENAI_BASE_URL, reasoning_effort="low")]


def judge_all(panel, items, max_usd):
    """(verdicts, unjudged ids, stop reason or None): every item judged until the spend cap or a quota stops it."""
    verdicts, unjudged = {}, []
    for item_id, item in items.items():
        if panel.spent >= max_usd:
            return verdicts, unjudged, f"spend cap ${max_usd:.2f}"
        try:
            verdicts[item_id] = panel.judge(item, key=item_id)
        except jp.NoAnswer as e:
            print(e, file=sys.stderr)
            unjudged.append(item_id)
        except ProviderQuotaExhausted as e:
            return verdicts, unjudged, f"quota ({e.quota})"
    return verdicts, unjudged, None


def _merge_entities():
    spec = importlib.util.spec_from_file_location("merge_entities", os.path.join(ROOT, "scripts", "merge_entities.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _readonly_batch2_audit_inputs(client):
    """Load merge calibration anchors and planned Batch 2 hub merges on a strictly read-only Postgres session."""
    from sqlalchemy import text
    me = _merge_entities()
    with client.get_session() as session:
        raw_conn = session.connection().connection
        raw_conn.rollback()
        raw_conn.set_session(readonly=True, autocommit=True)
        try:
            ro = session.execute(text("SHOW transaction_read_only")).scalar()
            if ro != "on":
                raise RuntimeError(f"Expected transaction_read_only=on, got {ro!r}")
            anchor_items, anchors = merge_anchors(session)
            extra_items, extra_anchors = constructed_anchors(session, anchor_items, 20261124)
            anchor_items.update(extra_items)
            anchors = list(anchors) + list(extra_anchors)
            entities = me.load_entities(session)
            groups = build_batch2_hub_plan(entities)
            planned = {}
            hub_survivors = {}
            cross = []
            for g in groups:
                hub_survivors[g.hub_key] = g.survivor.entity_id
                member_names = {g.survivor.normalized_name} | {m.normalized_name for m in g.merged}
                if set(CROSS_MERGE) <= member_names:
                    cross.append(g.survivor.entity_id)
                for m in g.merged:
                    if len(planned) >= BATCH2_SAMPLE_CAP:
                        break
                    item = merge_item(session, g.survivor.entity_type, g.survivor.entity_id, g.survivor.name,
                                      m.entity_id, m.name)
                    item["hub_key"] = g.hub_key
                    planned[f"{g.survivor.entity_id}<-{m.entity_id}"] = (None, item)
        finally:
            raw_conn.set_session(readonly=False, autocommit=False)
    return anchor_items, anchors, planned, hub_survivors, cross


def prune(panel, client, batch_id: str, dry_run: bool) -> int:
    """SYS-225 AC4 / SYS-321 AC3: undo each merge of the batch the calibrated panel does not judge correct, on its own."""
    task = panel.task
    if batch_id == BATCH2_MANIFEST_NAME and dry_run:
        items, anchors, merges, hub_survivors, cross = _readonly_batch2_audit_inputs(client)
        max_usd = BATCH2_MAX_USD
        verdicts, unjudged, stopped = judge_all(panel, items, max_usd)
        cal = jp.calibrate(task, verdicts, anchors)
        tag = f" {jp.DELEGATE_TAG}" if cal.delegate_only else ""
        print(f"{task.name}: panel {jp.calibration_text(task, cal)} ({len(anchors)} anchors){tag}")
        jp.report_calibration(task, verdicts, anchors)
        if not stopped and not unjudged:
            if not jp.calibrated(cal):
                print(f"{task.name}: uncalibrated ({jp.GATE_TEXT}); nothing undone")
                return 1
            judged, more, stopped = judge_all(panel, {k: item for k, (_, item) in merges.items()}, max_usd)
            unjudged += more
        if stopped or unjudged:
            print(f"incomplete: {len(unjudged)} without an answer{', stopped: ' + stopped if stopped else ''}; "
                  f"spend ${panel.spent:.4f}; nothing undone, a rerun resumes from the cache")
            return 2
        wrong = [k for k, v in judged.items() if v.label == task.failing]
        for k in wrong:
            item = merges[k][1]
            print(f"undo {k:<16} {item['a']} <- {item['b']}: {judged[k].reason}")
        n = len(judged)
        kept = n - len(wrong)
        precision = kept / n if n else 0.0
        wilson_lb = (1.0 - jp.wilson_upper(len(wrong), n)) if n else 0.0
        print(
            f"{task.name} ({batch_id}): judged {n}, kept {kept}, would undo {len(wrong)}, "
            f"precision {precision:.4f}, wilson_lb {wilson_lb:.4f}; spend ${panel.spent:.4f}{tag}"
        )
        missing_hubs = [h for h in TARGET_HUB_KEYS if h not in hub_survivors]
        print(
            f"batch2_hubs targets ({len(TARGET_HUB_KEYS) - len(missing_hubs)}/{len(TARGET_HUB_KEYS)}): "
            + ", ".join(f"{h}=>{hub_survivors.get(h, 'MISSING')}" for h in TARGET_HUB_KEYS)
        )
        print(f"{' ~ '.join(CROSS_MERGE)}: " + (f"joined under survivor(s) {cross}" if cross else
                                                "no remaining merge joins them"))
        return 1 if (cross or missing_hubs or n == 0) else 0

    with client.get_session() as session:
        items, anchors = merge_anchors(session)
        merges = batch_merges(session, batch_id)
    verdicts, unjudged, stopped = judge_all(panel, items, PRUNE_MAX_USD)
    cal = jp.calibrate(task, verdicts, anchors)
    tag = f" {jp.DELEGATE_TAG}" if cal.delegate_only else ""
    print(f"{task.name}: panel {jp.calibration_text(task, cal)} ({len(anchors)} anchors){tag}")
    if not stopped and not unjudged:
        if not jp.calibrated(cal):
            print(f"{task.name}: uncalibrated ({jp.GATE_TEXT}); nothing undone")
            return 1
        judged, more, stopped = judge_all(panel, {k: item for k, (_, item) in merges.items()}, PRUNE_MAX_USD)
        unjudged += more
    if stopped or unjudged:
        print(f"incomplete: {len(unjudged)} without an answer{', stopped: ' + stopped if stopped else ''}; "
              f"spend ${panel.spent:.4f}; nothing undone, a rerun resumes from the cache")
        return 2
    wrong = [k for k, v in judged.items() if v.label == task.failing]
    for k in wrong:
        item = merges[k][1]
        print(f"undo {k:<16} {item['a']} <- {item['b']}: {judged[k].reason}")
    print(f"{task.name}: judged {len(judged)}, kept {len(judged) - len(wrong)}, "
          f"{'would undo' if dry_run else 'undid'} {len(wrong)}; spend ${panel.spent:.4f}{tag}")
    if wrong and not dry_run:
        from newscrawler.tools import run_lock
        me = _merge_entities()
        try:
            with run_lock.RunLock(purpose="judge_panel --prune"), client.get_session() as session:
                reason = me._refusal(session)
                if reason:
                    print(f"refused: {reason}; nothing undone")
                    return 2
                try:
                    me.undo_merges(session, batch_id, [merges[k][0] for k in wrong])
                except me.UndoBlocked as e:
                    session.rollback()
                    print(f"refused: {e}; nothing undone")
                    return 2
        except run_lock.RunLockHeld as e:
            print(f"refused: {e}; nothing undone")
            return 2
    with client.get_session() as session:
        joined = cross_merges(session, batch_id, skip=set(wrong) if dry_run else ())
    print(f"{' ~ '.join(CROSS_MERGE)}: " + (f"joined under survivor(s) {joined}" if joined else
                                            "no remaining merge joins them"))
    return 1 if joined else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--task", required=True, choices=sorted(jp.TASKS))
    parser.add_argument("--calibrate", action="store_true", help="judge the anchor rows and print the agreement")
    parser.add_argument("--batch", help="--task merge --prune: the merge_entities.py batch to prune")
    parser.add_argument("--prune", action="store_true", help="undo each merge of --batch the panel judges wrong")
    parser.add_argument("--dry-run", action="store_true", help="--prune: list the merges, undo nothing")
    parser.add_argument("--constructed", action="store_true",
                        help="--task merge|ticker|badge|ticker_story|event_type|pr_blast|byline_norm|ews_alert|quote_attribution|person_affiliation|story_arc_edge --calibrate: add constructed anchors "
                             "(OPS-58 / SYS-277 / SYS-278 / SYS-295 / SYS-322 / SYS-327 / SYS-329 / SYS-330 / SYS-335 / SYS-340)")
    parser.add_argument("--seed", type=int, default=20261124, help="--constructed / --task moment: the draw's seed")
    args = parser.parse_args()
    if args.constructed and (args.task not in ("merge", "ticker", "badge", "ticker_story", "event_type", "pr_blast", "byline_norm", "ews_alert", "quote_attribution", "person_affiliation", "story_arc_edge") or not args.calibrate):
        parser.error("--constructed needs --task merge|ticker|badge|ticker_story|event_type|pr_blast|byline_norm|ews_alert|quote_attribution|person_affiliation|story_arc_edge --calibrate")
    if args.prune and (args.task != "merge" or not args.batch):
        parser.error("--prune needs --task merge and --batch")
    if args.dry_run and not args.prune:
        parser.error("--dry-run goes with --prune")
    if not args.calibrate and not args.prune:
        raise SystemExit("only --calibrate (or --prune for merge) exists: a scored run needs the task's items")
    task = jp.TASKS[args.task]

    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    client = SQLAlchemyClient()
    usage = SQLAlchemyKnowledgeDataSource(client)

    guide_bytes = open(os.path.join(ROOT, task.guide), "rb").read()
    guide_sha256 = hashlib.sha256(guide_bytes).hexdigest()
    guide = guide_bytes.decode("utf-8")

    cache_path = os.path.join(ROOT, "reports", "judge_panel", f"{task.name}_cache.jsonl")
    cache = _load_cache(task, cache_path, guide_sha256)
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)

    def remember(judge, key, reply):
        rec = {"judge": judge, "key": key, "reply": reply}
        if task in (jp.TICKER, jp.BADGE, jp.TICKER_STORY, EVENT_TYPE, PR_BLAST, BYLINE_NORM, EWS_ALERT, QUOTE_ATTRIBUTION, PERSON_AFFILIATION, STORY_ARC_EDGE):
            rec["guide_sha256"] = guide_sha256
        with open(cache_path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    panel = jp.Panel(task, judges(), usage.increment_api_call_count, guide, cache, remember)
    if args.prune:
        return prune(panel, client, args.batch, args.dry_run)
    print(f"guide: {task.guide} sha256={guide_sha256}")
    if task is jp.MERGE:
        with client.get_session() as session:
            items, anchors = merge_anchors(session)
            if args.constructed:
                extra, more = constructed_anchors(session, items, args.seed)
                items.update(extra)
                anchors += more
                print(f"constructed anchors: {len(more)} (" + ", ".join(
                    f"{r} {sum(a.rule == r for a in more)}" for r in sorted({a.rule for a in more})) + ")")
    elif task is jp.MOMENT:
        with client.get_session() as session:
            items, anchors = moment_anchors(session, args.seed)
    elif task is jp.TICKER:
        if not args.constructed:
            raise SystemExit("--task ticker --calibrate needs --constructed")
        with client.get_session() as session:
            items, anchors = ticker_anchors(session, args.seed)
    elif task is jp.BADGE:
        if not args.constructed:
            raise SystemExit("--task badge --calibrate needs --constructed")
        with client.get_session() as session:
            items, anchors = badge_anchors(session, args.seed)
    elif task is jp.TICKER_STORY:
        if not args.constructed:
            raise SystemExit("--task ticker_story --calibrate needs --constructed")
        items, anchors = ticker_story_anchors(args.seed)
    elif task is EVENT_TYPE:
        items, anchors = event_type_anchors()
    elif task is PR_BLAST:
        items, anchors = pr_blast_anchors()
    elif task is BYLINE_NORM:
        items, anchors = byline_norm_anchors()
    elif task is EWS_ALERT:
        items, anchors = ews_alert_anchors()
    elif task is QUOTE_ATTRIBUTION:
        items, anchors = quote_attribution_anchors()
    elif task is PERSON_AFFILIATION:
        items, anchors = person_affiliation_anchors()
    elif task is STORY_ARC_EDGE:
        items, anchors = story_arc_edge_anchors()
    elif task.name in ANCHORS:
        items, anchors = rail_anchors(ANCHORS[task.name])
    else:
        raise SystemExit(f"--task {task.name} has no anchor rows yet: its silver set is built in SYS-240/241")
    verdicts, unjudged, stopped = judge_all(panel, items, CALIBRATE_MAX_USD)

    by_id = {a.item_id: a for a in anchors}
    for item_id, verdict in verdicts.items():
        a = by_id[item_id]
        mark = "  " if verdict.label == a.label else "!="
        print(f"{mark} {item_id:<45} {(a.labeller + ' ' + a.rule).strip():<18} {a.label:<6} panel {verdict.label:<6} "
              f"{verdict.reason}")
    cal = jp.calibrate(task, verdicts, anchors)
    tag = jp.anchor_tag(cal)
    names = ", ".join(j.name for j in panel.judges)
    kinds = ' + '.join(sorted({a.labeller for a in anchors})) if cal.delegate_only or cal.constructed_only else 'owner'
    print(f"{task.name}: panel ({names}) agreement {cal.agreement:.3f} on {cal.n} of {len(anchors)} "
          f"{kinds} rows, Cohen's kappa {jp.kappa_text(cal.kappa)}, "
          f"{task.recalled} found {cal.failing_found} of {cal.failing_n}, recall {cal.recall:.3f}, "
          f"{'calibrated' if jp.calibrated(cal, task) else 'uncalibrated (' + jp.GATE_TEXT + jp.missing_text(task, cal) + ')'}; "
          f"spend ${panel.spent:.4f} (eval:<model>) + {panel.unpriced_calls} unpriced calls{tag}")
    if task is jp.MOMENT:
        pure = [a.item_id for a in anchors if a.label == "pure" and a.item_id in verdicts]
        flagged = sum(verdicts[i].label == "mixed" for i in pure)
        print(f"moment: splices flagged mixed {cal.failing_found} of {cal.failing_n} ({cal.recall:.3f}); "
              f"pure anchors wrongly flagged {flagged} of {len(pure)} ({flagged / len(pure) if pure else 0:.3f}); "
              f"Cohen's kappa {jp.kappa_text(cal.kappa)}; spend ${panel.spent:.4f} (eval:<model>){tag}")
    if args.constructed:
        jp.report_calibration(task, verdicts, anchors)
    if stopped or unjudged:
        print(f"incomplete: {len(verdicts)} of {len(items)} rows judged ({len(unjudged)} without an answer"
              f"{', stopped: ' + stopped if stopped else ''}); a rerun resumes from {cache_path}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
