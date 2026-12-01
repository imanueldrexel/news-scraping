"""SYS-268 (#560): do articles that report two events bridge the mixed moments? A diagnostic on SYS-266's cap-4 arm.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r13_bridging.py --dev-b

Takes the cap-4 moments both judges called mixed (12 in `r12_size_cap_dev_b.json`) and a control of 12 pure moments of
3-4 articles (seed 20261204). One `eval:` call per moment reads its articles (headline, date, outlet, first 1,800
chars) and lists the distinct occurrences and, per article, the one it is primarily about and the others it only
mentions. A moment is `bridged` when an article primary in one occurrence mentions an occurrence a different article is
primary in (a link that would join two events through an article), `disjoint` when the primaries differ with no such
link, `single_occurrence` otherwise. Not a bar: one model reads, the verdict line is printed, the owner decides.

Exit 0 only when all 24 moments got a parsed answer and spend <= MAX_USD. Read-only on prod tables; usage `eval:` only.
Writes reports/timeline_eval/r13_bridging_dev_b.json.
"""
import argparse
import json
import os
import random
import re
import sys
import time
from typing import Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402

SEED = 20261204
CONTROL = 3
N_CONTROL = 12
MAX_USD = 0.05
BODY_CHARS = 1800
R12 = "r12_size_cap_dev_b.json"
REPORT = "r13_bridging_dev_b.json"
RETRIES = 3

PROMPT = (
    "Below are {n} news articles that a system grouped as one event. For each article, list the distinct real-world "
    "occurrences (one ruling, announcement, incident, meeting, statement) it reports. Then say which one the article is "
    "PRIMARILY about and which others it only MENTIONS (background, earlier events, reactions to something else).\n"
    "Give each distinct occurrence in the whole group one id (E1, E2, ...), the same id for the same occurrence in "
    "different articles. Two reports of one occurrence from different angles are ONE occurrence.\n\n{articles}\n\n"
    'Answer JSON only: {{"occurrences": [{{"id": "E1", "what": "<= 12 words"}}], '
    '"articles": [{{"n": 1, "primary": "E1", "also": ["E2"]}}]}}')


def classify(parsed: dict) -> str:
    """`single_occurrence` | `bridged` | `disjoint` from the model's per-article primary/also ids."""
    arts = parsed["articles"]
    primary = {a["n"]: a["primary"] for a in arts}
    if len(set(primary.values())) < 2:
        return "single_occurrence"
    for a in arts:
        for other in a.get("also") or []:
            if other != a["primary"] and any(p == other and n != a["n"] for n, p in primary.items()):
                return "bridged"
    return "disjoint"


def parse(text: Optional[str], n: int) -> Optional[dict]:
    if not text:
        return None
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        if sorted(a["n"] for a in parsed["articles"]) != list(range(1, n + 1)):
            return None
        for a in parsed["articles"]:
            if not isinstance(a["primary"], str):
                return None
        return parsed
    except (ValueError, KeyError, TypeError):
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-268: do two-event articles bridge mixed moments?")
    parser.add_argument("--dev-b", action="store_true", help="SYS-266's dev B moments (the only input)")
    args = parser.parse_args()
    if not args.dev_b:
        raise SystemExit("pass --dev-b")

    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from sqlalchemy import text
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
    from newscrawler.core.extraction_provider import OpenAICompatProvider, ProviderTransientError
    from newscrawler.core.peak_hours import cost_usd, is_peak
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )

    graded = json.load(open(os.path.join(te.OUT_DIR, R12), encoding="utf-8"))["arms"]["4"]["moments_graded"]
    mixed = [g for g in graded if g["verdict"] != "pure" and all(v != "pure" for v in g["judges"].values())]
    pure = sorted((g for g in graded if g["verdict"] == "pure" and len(g["sids"]) >= CONTROL), key=lambda g: g["key"])
    control = random.Random(SEED).sample(pure, min(N_CONTROL, len(pure)))
    picked = [("mixed", g) for g in mixed] + [("pure_control", g) for g in control]
    print(f"{len(mixed)} both-mixed moments, {len(control)} pure control moments of {CONTROL}+ articles", flush=True)

    db = te.client()
    sids = sorted({s for _, g in picked for s in g["sids"]})
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        rows = session.execute(text(
            "SELECT s.sitemap_id, s.sources, s.headline, a.extracted_text, COALESCE((s.published_at AT TIME ZONE "
            "'Asia/Jakarta')::date, to_date(CAST(s.posted_at AS text), 'YYYYMMDD')) AS day FROM sitemaps s "
            "JOIN articles a ON a.sitemap_id = s.sitemap_id WHERE s.sitemap_id = ANY(:ids)"), {"ids": sids}).fetchall()
    by_id = {r.sitemap_id: r for r in rows}

    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    if not api_key:
        raise SystemExit("SYS-268 needs OPENAI_API_KEY (SumoPod)")
    provider = OpenAICompatProvider(os.environ.get("OPENAI_MODEL") or OPENAI_MODEL, api_key,
                                    os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL, timeout_s=60,
                                    max_tokens=900, reasoning_effort="none")
    usage = SQLAlchemyKnowledgeDataSource(db)
    spent = 0.0
    results: List[dict] = []
    failures: List[str] = []
    for group, g in picked:
        arts = sorted((by_id[s] for s in g["sids"]), key=lambda r: (r.day, r.sitemap_id))
        block = "\n\n".join(f"[{i}] {r.day} · {r.sources} · {r.headline}\n{' '.join((r.extracted_text or '').split())[:BODY_CHARS]}"
                            for i, r in enumerate(arts, 1))
        reply = None
        for attempt in range(RETRIES + 1):
            if spent + 0.002 > MAX_USD:
                break
            try:
                reply = provider.complete(PROMPT.format(n=len(arts), articles=block))
                break
            except ProviderTransientError as e:
                if attempt == RETRIES:
                    failures.append(f"{g['key']}: {e}"[:200])
                time.sleep(2.0 * 2 ** attempt)
        if reply is None:
            failures.append(f"{g['key']}: no reply (spend cap or provider)")
            continue
        usd = cost_usd(reply.input_tokens, reply.output_tokens, is_peak(), model=provider.name)
        spent += usd
        usage.increment_api_call_count(f"eval:{provider.name}", reply.input_tokens, reply.output_tokens, usd)
        parsed = parse(reply.text, len(arts))
        if parsed is None:
            failures.append(f"{g['key']}: unparsed reply {str(reply.text)[:80]!r}")
            continue
        order = {i: r.sitemap_id for i, r in enumerate(arts, 1)}
        results.append({
            "group": group, "key": g["key"], "n_articles": len(arts), "class": classify(parsed),
            "n_occurrences": len(parsed.get("occurrences") or []), "occurrences": parsed.get("occurrences"),
            "articles": [{"sitemap_id": order[a["n"]], "headline": by_id[order[a["n"]]].headline,
                          "primary": a["primary"], "also": a.get("also") or []} for a in parsed["articles"]],
        })
        print(f"  {group:12s} {len(arts)} articles -> {results[-1]['class']} ({results[-1]['n_occurrences']} occurrences)",
              flush=True)

    counts: Dict[str, Dict[str, int]] = {}
    for r in results:
        counts.setdefault(r["group"], {}).setdefault(r["class"], 0)
        counts[r["group"]][r["class"]] += 1
    n_mixed = sum(1 for r in results if r["group"] == "mixed")
    b_mixed = counts.get("mixed", {}).get("bridged", 0)
    b_control = counts.get("pure_control", {}).get("bridged", 0)
    if n_mixed == 12 and b_mixed >= 7 and b_mixed - b_control >= 4:
        verdict = "SUPPORTED"
    elif n_mixed == 12 and (b_mixed <= 3 or b_control >= b_mixed):
        verdict = "NOT SUPPORTED"
    else:
        verdict = "INCONCLUSIVE"
    complete = not failures and len(results) == len(picked) and spent <= MAX_USD
    report = {"seed": SEED, "source": R12, "counts": counts, "bridged_mixed": b_mixed, "bridged_control": b_control,
              "verdict": verdict, "spend_usd": round(spent, 6), "failures": failures, "complete": complete,
              "moments": results}
    path = te.write_report(REPORT, report)
    print(f"mixed:   {counts.get('mixed', {})}\ncontrol: {counts.get('pure_control', {})}", flush=True)
    print(f"bridged: mixed {b_mixed}/{n_mixed}, control {b_control}/{sum(counts.get('pure_control', {}).values())}",
          flush=True)
    print(f"spend ${spent:.4f} of <= ${MAX_USD:.2f}; usage eval: only; wrote {path}", flush=True)
    for line in failures:
        print(f"INCOMPLETE {line}", flush=True)
    print(verdict, flush=True)
    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(main())
