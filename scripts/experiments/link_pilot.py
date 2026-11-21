#!/usr/bin/env python3
r"""SYS-123 (#300): the link pilot, gate G2 of the entity links (tracker #315, spec 3b "Pilot first").

Read-only on the database: it never writes entity_relations, articles or api_usage_log, so the articles
stay queued and a failed gate can be re-run on the same ones (`run --same-as <jsonl>`).

    venv\Scripts\python.exe scripts/experiments/link_pilot.py run [--per-group 43] [--out reports/link_pilot.jsonl]
    venv\Scripts\python.exe scripts/experiments/link_pilot.py sample [--pilot ...] [--out tests/fixtures/link_handcheck.csv]
    venv\Scripts\python.exe scripts/experiments/link_pilot.py score [--csv tests/fixtures/link_handcheck.csv]

run     draws queued articles (SYS-122's LINK_QUEUE_SQL) stratified over the relation-cue groups of
        EXPERIMENTS.md 2026-10-11, sends each through SYS-122's prompt and validate_links on the configured
        provider (it spends money: ~$0.0004 an article), and writes one JSON line per article.
sample  writes the hand-check file: 150 precision rows (>= 20 each of supplier_of and lender_to, a
        customer_of link folded into supplier_of with subject and object swapped; the rest stratified by type) with a blank `verdict` (y/n), and 50 recall rows (supply/contract
        articles with their links) with a blank `missed` (how many stated links the model missed).
score   precision overall and per type, recall reported. G2 PASSES when overall >= 0.85 and each gated type
        >= 0.80. Exit 0 PASS, 1 FAIL, 2 refused.
"""
import argparse
import collections
import csv
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))

# AC1/AC2 changed (owner, 2026-11-21): "B customer_of A" is "A supplier_of B", and customer_of alone was too
# rare and unstable to judge (14 links in pilot 2, 10 of pilot 1's 15 gone on a re-run), so it is folded.
GATED = ("supplier_of", "lender_to")
FOLDED = {"customer_of": "supplier_of"}
PER_GATED_TYPE = 20
PRECISION_ROWS = 150
RECALL_ROWS = 50
RECALL_GROUPS = ("supply", "contract")
OVERALL_MIN, GATED_MIN = 0.85, 0.80
SEED = 20261121
DEFAULT_PILOT = os.path.join(ROOT, "reports", "link_pilot.jsonl")
DEFAULT_HANDCHECK = os.path.join(ROOT, "tests", "fixtures", "link_handcheck.csv")

# EXPERIMENTS.md 2026-10-11 "entity-links design": the relation-cue groups (board left out: no board
# types in v1). supply and subsidiary are the probe's own regexes; the rest are its group names, spelled
# out here. Postgres ARE syntax (\y is a word boundary), matched case-insensitively.
CUE_GROUPS = {
    "supply": r"\y(pemasok|memasok|pasokan ke|pelanggan utama|offtaker|off-taker|pembeli (utama|tunggal))\y",
    "contract": r"\y(kontrak|perjanjian kerja sama|nota kesepahaman|mou|memenangkan tender)\y",
    "lender": r"\y(pinjaman|fasilitas kredit|kredit sindikasi|pembiayaan (dari|kepada|untuk)|menyalurkan kredit)\y",
    "jv": r"\y(usaha patungan|joint venture|perusahaan patungan|kemitraan strategis|bermitra dengan)\y",
    "ma": r"\y(akuisisi|mengakuisisi|mengambil alih|merger|penggabungan usaha)\y",
    "subsidiary": r"\y(anak usaha|anak perusahaan|induk usaha|pemegang saham (pengendali|mayoritas)|kepemilikan saham)\y",
    "group": r"\y(grup|kelompok usaha|konglomerasi)\y",
}

FIELDS = ["row_id", "kind", "sitemap_id", "headline", "relation", "subject", "object", "state", "evidence",
          "extracted_links", "n_links", "article", "verdict", "missed"]


def _refuse(message: str) -> int:
    print(f"refusing: {message}", file=sys.stderr)
    return 2


# ── run ──────────────────────────────────────────────────────────────────────

def _draw_sql():
    from sqlalchemy import text
    from newscrawler.core.link_extractor import LINK_QUEUE_SQL
    return text(f"SELECT q.articles_id, q.sitemap_id, q.extracted_text, s.headline FROM ({LINK_QUEUE_SQL.text}) q "
                "JOIN sitemaps s ON s.sitemap_id = q.sitemap_id "
                "WHERE q.extracted_text ~* :cue AND NOT (q.sitemap_id = ANY(CAST(:taken AS bigint[]))) LIMIT :n")


def _same_as_sql():
    from sqlalchemy import text
    return text("SELECT a.articles_id, a.sitemap_id, a.extracted_text, s.headline FROM articles a "
                "JOIN sitemaps s ON s.sitemap_id = a.sitemap_id WHERE a.sitemap_id = ANY(CAST(:ids AS bigint[]))")


def _counts(session):
    from sqlalchemy import text
    return (session.execute(text("SELECT count(*) FROM entity_relations WHERE source = 'news'")).scalar(),
            session.execute(text("SELECT count(*) FROM articles WHERE links_extracted")).scalar())


def cmd_run(args) -> int:
    from sqlalchemy import text
    from newscrawler.core.constants import KNOWLEDGE_EXTRACT_MAX_ATTEMPTS, KNOWLEDGE_MAX_CONSECUTIVE_ERRORS
    from newscrawler.core.extraction_provider import ProviderTransientError, build_provider
    from newscrawler.core.filter_rubric import TOPICS_FINANCE
    from newscrawler.core.link_extractor import (LINK_ENTITIES_SQL, build_link_prompt, parse_link_reply,
                                                 validate_links)
    from newscrawler.core.peak_hours import cost_usd, is_peak
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    from datetime import datetime, timezone

    provider = build_provider()
    if provider is None:
        return _refuse("no extraction provider configured (KNOWLEDGE_LLM_PROVIDER and its API key)")
    if os.path.exists(args.out):
        return _refuse(f"{args.out} exists; move it or pass another --out")

    with SQLAlchemyClient().get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        print("database:", session.execute(text("SELECT current_database()")).scalar(), " provider:", provider.name)
        before = _counts(session)
        drawn = []
        if args.same_as:
            with open(args.same_as, encoding="utf-8") as f:
                groups = {r["sitemap_id"]: r["cue_group"] for r in map(json.loads, f)}
            for row in session.execute(_same_as_sql(), {"ids": list(groups)}).fetchall():
                drawn.append((groups[row.sitemap_id], row))
        else:
            taken = []
            for group, cue in CUE_GROUPS.items():
                rows = session.execute(_draw_sql(), {"cue": cue, "taken": taken, "n": args.per_group,
                                                     "batch_size": 10 ** 9,
                                                     "max_attempts": KNOWLEDGE_EXTRACT_MAX_ATTEMPTS,
                                                     "finance_topics": list(TOPICS_FINANCE)}).fetchall()
                print(f"  {group}: {len(rows)} articles")
                taken += [r.sitemap_id for r in rows]
                drawn += [(group, r) for r in rows]
        entities = {r.sitemap_id: session.execute(LINK_ENTITIES_SQL, {"sitemap_id": r.sitemap_id}).fetchall()
                    for _, r in drawn}

    sent = kept = transient = unusable = in_tok = out_tok = in_a_row = 0
    cost = 0.0
    drops = collections.Counter()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as out:
        for group, row in drawn:
            names = [e.name for e in entities[row.sitemap_id]]
            peak = is_peak(datetime.now(timezone.utc))
            try:
                completion = provider.complete(build_link_prompt(row.extracted_text, names))
            except ProviderTransientError as e:
                transient += 1
                in_a_row += 1
                print(f"  {row.sitemap_id}: no response ({e})", file=sys.stderr)
                if in_a_row >= KNOWLEDGE_MAX_CONSECUTIVE_ERRORS:
                    print(f"stopped: {in_a_row} calls in a row got no response", file=sys.stderr)
                    break
                continue
            in_a_row = 0
            sent += 1
            in_tok += completion.input_tokens
            out_tok += completion.output_tokens
            cost += cost_usd(completion.input_tokens, completion.output_tokens, peak) if provider.priced else 0.0
            links = parse_link_reply(completion.text)
            if links is None:
                unusable += 1
                links_kept, article_drops = [], {"unusable_reply": 1}
            else:
                links_kept, article_drops = validate_links(links, len(names), row.extracted_text)
            drops.update(article_drops)
            kept += len(links_kept)
            out.write(json.dumps({"sitemap_id": row.sitemap_id, "cue_group": group, "headline": row.headline,
                                  "text": (row.extracted_text or "")[:3000], "entities": names,
                                  "links": links_kept, "drops": dict(article_drops)}, ensure_ascii=False) + "\n")

    with SQLAlchemyClient().get_session() as session:
        after = _counts(session)
    print(f"articles sent: {sent} (+{transient} with no response, {unusable} unusable replies)")
    print(f"links kept: {kept}; drops: {dict(sorted(drops.items())) or 'none'}")
    print(f"tokens: {in_tok} in / {out_tok} out; cost: ${cost:.4f} (not logged in api_usage_log)")
    print(f"entity_relations(news) before/after: {before[0]}/{after[0]}; "
          f"articles links_extracted before/after: {before[1]}/{after[1]}")
    print(f"wrote {args.out}")
    return 0


# ── sample ───────────────────────────────────────────────────────────────────

def _folded(link: dict) -> dict:
    """A customer_of link as the supplier_of link it states (subject and object swapped)."""
    if link["relation"] not in FOLDED:
        return link
    return {**link, "relation": FOLDED[link["relation"]], "subject": link["object"], "object": link["subject"]}


def _link_rows(records):
    for record in records:
        names = record["entities"]
        for link in map(_folded, record["links"]):
            yield record, link, names[link["subject"] - 1], names[link["object"] - 1]


def _described(record) -> str:
    names = record["entities"]
    return "; ".join(f"{names[l['subject'] - 1]} {l['relation']} {names[l['object'] - 1]} ({l['state']})"
                     for l in map(_folded, record["links"])) or "(none)"


def cmd_sample(args) -> int:
    with open(args.pilot, encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    links = list(_link_rows(records))
    by_type = collections.defaultdict(list)
    for item in links:
        by_type[item[1]["relation"]].append(item)
    short = [f"{t} has {len(by_type[t])}" for t in GATED if len(by_type[t]) < PER_GATED_TYPE]
    if short:
        return _refuse(f"{', '.join(short)} links in the pilot; the hand check needs at least {PER_GATED_TYPE} "
                       f"of each of {', '.join(GATED)} (run the pilot on more articles)")
    if len(links) < PRECISION_ROWS:
        return _refuse(f"the pilot kept {len(links)} links; the hand check needs {PRECISION_ROWS}")
    recall_pool = [r for r in records if r["cue_group"] in RECALL_GROUPS]
    if len(recall_pool) < RECALL_ROWS:
        return _refuse(f"{len(recall_pool)} pilot articles from {'/'.join(RECALL_GROUPS)}; recall needs {RECALL_ROWS}")
    if os.path.exists(args.out) and not args.force:
        return _refuse(f"{args.out} exists (it may hold verdicts); pass --force to replace it")

    rng = random.Random(SEED)
    chosen = []
    for t in GATED:
        chosen += rng.sample(by_type[t], PER_GATED_TYPE)
    # the rest stratified by type: one at a time from each type in turn
    rest = {t: rng.sample(items, len(items)) for t, items in by_type.items() if t not in GATED}
    rest.update({t: [i for i in by_type[t] if i not in chosen] for t in GATED})
    while len(chosen) < PRECISION_ROWS:
        for t in sorted(rest):
            if rest[t] and len(chosen) < PRECISION_ROWS:
                chosen.append(rest[t].pop())
    rng.shuffle(chosen)

    rows = []
    for record, link, subject, obj in chosen:
        rows.append({"kind": "precision", "sitemap_id": record["sitemap_id"], "headline": record["headline"],
                     "relation": link["relation"], "subject": subject, "object": obj, "state": link["state"],
                     "evidence": link["evidence"], "article": record["text"], "verdict": ""})
    for record in rng.sample(recall_pool, RECALL_ROWS):
        rows.append({"kind": "recall", "sitemap_id": record["sitemap_id"], "headline": record["headline"],
                     "extracted_links": _described(record), "n_links": len(record["links"]),
                     "article": record["text"], "missed": ""})
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for row_id, row in enumerate(rows, start=1):
            writer.writerow({**{k: "" for k in FIELDS}, **row, "row_id": row_id})
    per_type = collections.Counter(link["relation"] for _, link, _, _ in chosen)
    print(f"wrote {args.out}: {PRECISION_ROWS} precision rows "
          f"({', '.join(f'{t} {per_type[t]}' for t in GATED)}), {RECALL_ROWS} recall rows")
    return 0


# ── score ────────────────────────────────────────────────────────────────────

def cmd_score(args) -> int:
    with open(args.csv, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    precision = [r for r in rows if r["kind"] == "precision"]
    if not precision:
        return _refuse(f"{args.csv} has no precision rows")
    right = collections.Counter()
    total = collections.Counter()
    for r in precision:
        verdict = (r.get("verdict") or "").strip().lower()
        if not verdict:
            return _refuse(f"row {r['row_id']}: verdict is blank")
        if verdict not in ("y", "n"):
            return _refuse(f"row {r['row_id']}: verdict {verdict!r} is not y or n")
        total[r["relation"]] += 1
        right[r["relation"]] += verdict == "y"
    overall = sum(right.values()) / sum(total.values())
    print(f"precision overall: {overall:.3f} ({sum(right.values())}/{sum(total.values())})")
    for t in sorted(total):
        print(f"  {t}: {right[t] / total[t]:.3f} ({right[t]}/{total[t]})")

    recall_rows = [r for r in rows if r["kind"] == "recall"]
    blank = [r for r in recall_rows if not (r.get("missed") or "").strip()]
    if not recall_rows:
        print("recall: no recall rows")
    elif blank:
        print(f"recall: not filled ({len(blank)} of {len(recall_rows)} rows blank)")
    else:
        found = sum(int(r.get("n_links") or 0) for r in recall_rows)
        missed = sum(int(r["missed"]) for r in recall_rows)
        print(f"recall: {found / max(found + missed, 1):.3f} ({found} found, {missed} missed; reported, not gated)")

    failures = [f"overall {overall:.3f} < {OVERALL_MIN}"] if overall < OVERALL_MIN else []
    for t in GATED:
        p = right[t] / total[t] if total[t] else 0.0
        if p < GATED_MIN:
            failures.append(f"{t} {p:.3f} < {GATED_MIN}" if total[t] else f"{t} has no rows")
    print("G2: PASS" if not failures else f"G2: FAIL ({'; '.join(failures)})")
    return 0 if not failures else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--per-group", type=int, default=43, help="articles per cue group (7 groups)")
    run.add_argument("--same-as", help="re-run on the articles of an earlier pilot JSONL")
    run.add_argument("--out", default=DEFAULT_PILOT)
    sample = sub.add_parser("sample")
    sample.add_argument("--pilot", default=DEFAULT_PILOT)
    sample.add_argument("--out", default=DEFAULT_HANDCHECK)
    sample.add_argument("--force", action="store_true")
    score = sub.add_parser("score")
    score.add_argument("--csv", default=DEFAULT_HANDCHECK)
    args = parser.parse_args(argv)
    return {"run": cmd_run, "sample": cmd_sample, "score": cmd_score}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
