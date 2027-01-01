#!/usr/bin/env python3
"""SYS-335 (#699, ADR-049 / ADR-035): Strictly read-only live evaluator for
`quote_attribution` (Wilson LB >= 0.90, <= 13/200) and `person_affiliation` (Wilson LB >= 0.88, <= 16/200).

Usage:
    venv\\Scripts\\python.exe scripts/eval_quotes_affiliations.py --dry-run --seed 20261219 --sample 200
    venv\\Scripts\\python.exe scripts/eval_quotes_affiliations.py --seed 20261219 --sample 200
    venv\\Scripts\\python.exe scripts/eval_quotes_affiliations.py --seed 20261219 --sample 200 --task quote_attribution

Hard safety:
- Enforces `conn.set_session(readonly=True, autocommit=True)` and verifies `current_database()` and
  `SHOW transaction_read_only = on`.
- ZERO writes to production Postgres (`api_usage_log` is recorded in memory and in the local JSON report only).
- Hard SumoPod spend cap `<= $1.50`.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import re
import sys
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES  # noqa: E402
from newscrawler.core.person_affiliations import (  # noqa: E402
    AffiliationRecord,
    EntityNode,
    MentionInput,
    build_affiliations,
)
from newscrawler.core.quote_parser import (  # noqa: E402
    ArticleQuoteInput,
    EntityCandidate,
    deduplicate_event_quotes,
    extract_article_quotes,
)

MAX_SPEND_USD = 1.50
QUOTE_WILSON_LB_BAR = 0.90
AFFILIATION_WILSON_LB_BAR = 0.88
DEFAULT_REPORT_PATH = ROOT / "reports" / "intel_eval" / "quotes_affiliations_report.json"


def _load_judge_panel_script():
    script_path = ROOT / "scripts" / "judge_panel.py"
    spec = importlib.util.spec_from_file_location("judge_panel_script", script_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def wilson_lower(correct: int, n: int, z: float = jp.Z_ONE_SIDED_95) -> float:
    """One-sided 95% Wilson lower bound of precision (correct / n)."""
    if n <= 0:
        return 0.0
    wrong = n - correct
    return max(0.0, 1.0 - jp.wilson_upper(wrong, n, z=z))


def enforce_readonly_connection(conn) -> Tuple[str, str]:
    """Configure a psycopg2 connection as read-only autocommit and verify current_database() + transaction_read_only=on."""
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SELECT current_database(), current_setting('transaction_read_only')")
        db_name, ro = cur.fetchone()
    if str(ro).strip().lower() != "on":
        raise RuntimeError(f"Expected transaction_read_only=on, got {ro!r}")
    return str(db_name), str(ro)


def open_readonly_connection():
    import psycopg2

    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )
    enforce_readonly_connection(conn)
    return conn


def check_prod_schema_readonly(conn) -> Dict[str, object]:
    """Pre-spend read-only check of prod schema: role_text column, non-null role_text count, and quote candidates."""
    with conn.cursor() as cur:
        cur.execute("SELECT current_database(), current_setting('transaction_read_only')")
        db_name, ro = cur.fetchone()
        if str(ro).strip().lower() != "on":
            raise RuntimeError(f"Expected read-only session, got {ro!r}")

        cur.execute(
            "SELECT EXISTS ("
            "  SELECT 1 FROM information_schema.columns "
            "  WHERE table_name = 'entity_mentions' AND column_name = 'role_text'"
            ")"
        )
        has_role_text = bool(cur.fetchone()[0])
        role_text_non_null = 0
        if has_role_text:
            cur.execute("SELECT count(*) FROM entity_mentions WHERE role_text IS NOT NULL")
            role_text_non_null = int(cur.fetchone()[0])

        cur.execute(
            """
            SELECT count(DISTINCT em.sitemap_id)
            FROM event_members em
            JOIN events ev ON ev.event_id = em.event_id
            JOIN articles a ON a.sitemap_id = em.sitemap_id
            WHERE ev.n_outlets >= 2
              AND a.extracted_text ~* '(ujar|kata|tegas|ungkap|bantah)'
            """
        )
        multi_outlet_quote_articles = int(cur.fetchone()[0])

    return {
        "database": str(db_name),
        "transaction_read_only": str(ro),
        "has_role_text_column": has_role_text,
        "role_text_non_null_rows": role_text_non_null,
        "multi_outlet_quote_articles": multi_outlet_quote_articles,
    }


def sample_live_quotes_readonly(
    conn,
    *,
    sample_size: int,
    seed: int,
    article_pool_limit: int = 2500,
    exclude_item_ids: Optional[Sequence[str]] = None,
    exclude_sitemap_ids: Optional[Sequence[int]] = None,
) -> Tuple[List[dict], Dict[str, object]]:
    """Read-only deterministic extraction & sampling of live attributed Indonesian quotes across multi-outlet articles."""
    excluded_items = set(exclude_item_ids or ())
    excluded_sids = {int(s) for s in (exclude_sitemap_ids or ())}
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT s.sitemap_id,
                   em.event_id,
                   s.sources,
                   s.headline,
                   s.published_at,
                   a.extracted_text
            FROM event_members em
            JOIN events ev ON ev.event_id = em.event_id
            JOIN sitemaps s ON s.sitemap_id = em.sitemap_id
            JOIN articles a ON a.sitemap_id = em.sitemap_id
            WHERE ev.n_outlets >= 2
              AND a.extracted_text IS NOT NULL
              AND length(a.extracted_text) >= 200
              AND a.extracted_text ~* '(ujar|kata|tegas|ungkap|bantah)'
            ORDER BY s.published_at DESC NULLS LAST, s.sitemap_id DESC
            LIMIT %s
            """,
            (article_pool_limit,),
        )
        art_rows = cur.fetchall()
        sids = [int(r[0]) for r in art_rows]
        if not sids:
            return [], {"articles_scanned": 0, "quotes_extracted": 0}

        cur.execute(
            "SELECT EXISTS ("
            "  SELECT 1 FROM information_schema.columns "
            "  WHERE table_name = 'entity_mentions' AND column_name = 'role_text'"
            ")"
        )
        has_role = bool(cur.fetchone()[0])
        role_expr = "m.role_text" if has_role else "NULL::text"

        cur.execute(
            f"""
            SELECT m.sitemap_id, e.entity_id, e.name, e.entity_type, {role_expr}
            FROM entity_mentions m
            JOIN entities e ON e.entity_id = m.entity_id
            WHERE m.sitemap_id = ANY(%s)
              AND e.entity_type = 'PERSON'
            """,
            (sids,),
        )
        cands_by_sid: Dict[int, List[EntityCandidate]] = defaultdict(list)
        for sid, eid, name, etype, rtext in cur.fetchall():
            cands_by_sid[int(sid)].append(
                EntityCandidate(
                    entity_id=int(eid),
                    name=name or "",
                    entity_type=etype or "PERSON",
                    role_text=rtext,
                )
            )

    headline_by_sid: Dict[int, str] = {}
    source_by_sid: Dict[int, str] = {}
    all_quotes = []
    for sid, ev_id, src, head, pub_at, text in art_rows:
        sid_i = int(sid)
        headline_by_sid[sid_i] = (head or "").strip()
        source_by_sid[sid_i] = (src or "").strip().upper()
        qs = extract_article_quotes(
            ArticleQuoteInput(
                sitemap_id=sid_i,
                event_id=int(ev_id) if ev_id is not None else None,
                text=text or "",
                published_at=pub_at,
                entities=cands_by_sid.get(sid_i, ()),
            )
        )
        all_quotes.extend(qs)

    deduped = deduplicate_event_quotes(all_quotes)
    canonical = [q for q in deduped if q.is_canonical_quote]

    attributed_canonical = [q for q in canonical if q.speaker_entity_id is not None]
    pronoun_abstained = [
        q for q in canonical if q.speaker_entity_id is None and q.abstention_reason == "pronoun"
    ]
    unlinked_named_abstained = [
        q for q in canonical if q.speaker_entity_id is None and q.abstention_reason != "pronoun"
    ]

    items = []
    excluded_count = 0
    for q in attributed_canonical:
        item_id = f"q|{q.sitemap_id}|{q.quote_5gram_hash[:12]}"
        if item_id in excluded_items or q.sitemap_id in excluded_sids:
            excluded_count += 1
            continue
        items.append(
            {
                "item_id": item_id,
                "sitemap_id": q.sitemap_id,
                "event_id": q.event_id,
                "source": source_by_sid.get(q.sitemap_id, ""),
                "headline": headline_by_sid.get(q.sitemap_id, ""),
                "context_excerpt": q.context_excerpt,
                "quote_text": q.quote_text,
                "quote_verb": q.quote_verb,
                "speaker_entity_id": q.speaker_entity_id,
                "speaker_name": q.speaker_name or "NONE / ABSTAINED",
                "is_former_speaker": q.is_former_speaker,
            }
        )
    items.sort(key=lambda r: r["item_id"])
    rng = random.Random(seed)
    rng.shuffle(items)
    chosen = sorted(items[: max(0, sample_size)], key=lambda r: r["item_id"])

    stats = {
        "articles_scanned": len(art_rows),
        "quotes_extracted": len(all_quotes),
        "canonical_quotes": len(canonical),
        "collapsed_duplicate_quotes": len(all_quotes) - len(canonical),
        "attributed": len(attributed_canonical),
        "pronoun_abstained": len(pronoun_abstained),
        "unlinked_named_speaker_abstained": len(unlinked_named_abstained),
        "excluded_prior_quotes": excluded_count,
        "eligible_attributed_pool": len(items),
        "sampled_quotes": len(chosen),
    }
    return chosen, stats


MAX_EXCERPTS = 3
MAX_SENTENCE_CHARS = 400
_EVIDENCE_ARTICLES = 6
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])[\"\u201d\u2019]?\s+(?=[\"\u201c\u2018]?[A-Z0-9])|\n+")
_ABBREVIATION_END_RE = re.compile(r"\b(?:Dr|Drs|Dra|Ir|Prof|H|Hj|KH|Jl|No|[A-Z])\.$")
_DEGREE_TAIL_RE = re.compile(r",.*$")
_RANKS = frozenset("dr drs dra ir prof h hj kh kombes akbp kompol akp iptu irjen brigjen mayjen letjen jenderal pol".split())


def _words(text: str) -> List[str]:
    return re.findall(r"\w+", text.lower())


def _sentences(text: str) -> List[str]:
    out: List[str] = []
    for part in _SENTENCE_SPLIT_RE.split(text or ""):
        part = " ".join(part.split())
        if not part:
            continue
        if out and _ABBREVIATION_END_RE.search(out[-1]):
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
    return out


def person_sentences(text: str, person_name: str) -> List[str]:
    """Sentences naming the person: the full name without rank or degree, else first plus last name."""
    words = _words(_DEGREE_TAIL_RE.sub("", person_name))
    while len(words) > 1 and words[0] in _RANKS:
        words = words[1:]
    if not words:
        return []
    sentences = [(s, f" {' '.join(_words(s))} ") for s in _sentences(text)]
    for needle in (" ".join(words), f"{words[0]} {words[-1]}"):
        found = [s for s, folded in sentences if f" {needle} " in folded]
        if found:
            return found
    return []


def _clip(sentence: str, person_name: str) -> str:
    """At most MAX_SENTENCE_CHARS, keeping the person's last name inside the window."""
    if len(sentence) <= MAX_SENTENCE_CHARS:
        return sentence
    words = _words(_DEGREE_TAIL_RE.sub("", person_name))
    at = sentence.lower().find(words[-1]) if words else -1
    start = max(0, min(at - MAX_SENTENCE_CHARS // 2, len(sentence) - MAX_SENTENCE_CHARS))
    return sentence[start : start + MAX_SENTENCE_CHARS]


def select_evidence_excerpts(
    articles: Sequence[Tuple[str, str]], person_name: str, role_label: str
) -> List[str]:
    """Up to 3 `headline -- sentence` excerpts from (headline, article text) pairs, newest first.

    The sentence is the one naming the person that shares most words with `role_label`; without one the
    headline stands alone. `role_label` is never written into an excerpt: the builder cannot vouch for itself.
    """
    role = set(_words(role_label))
    with_sentence: List[str] = []
    headline_only: List[str] = []
    for headline, text in articles:
        head = " ".join((headline or "").split())
        sentences = person_sentences(text, person_name)
        if sentences:
            best = max(sentences, key=lambda s: len(role & set(_words(s))))
            with_sentence.append(f"{head} -- {_clip(best, person_name)}")
        elif head:
            headline_only.append(head)
    return (with_sentence or headline_only)[:MAX_EXCERPTS]


def affiliation_item_id(
    person_id: int, org_id: int, is_former: bool, role_label: str, excerpts: Sequence[str]
) -> str:
    """The judge cache is keyed by item id, not content, so the id carries a hash of what the judge is shown."""
    digest = hashlib.sha256("\x1f".join([role_label, *excerpts]).encode("utf-8")).hexdigest()[:12]
    return f"aff|{person_id}|{org_id}|{'F' if is_former else 'A'}|{digest}"


def _evidence_articles(cur, aff: AffiliationRecord, person: EntityNode, org: EntityNode) -> List[Tuple[str, str]]:
    """(headline, text) of the newest articles whose own `role_text` produces this affiliation."""
    cur.execute(
        """
        SELECT s.sitemap_id, s.headline, a.extracted_text, m1.role_text
        FROM entity_mentions m1
        JOIN sitemaps s ON s.sitemap_id = m1.sitemap_id
        JOIN articles a ON a.sitemap_id = m1.sitemap_id
        WHERE m1.entity_id = %s AND m1.role_text IS NOT NULL
          AND EXISTS (SELECT 1 FROM entity_mentions m2 WHERE m2.sitemap_id = m1.sitemap_id AND m2.entity_id = %s)
        ORDER BY s.posted_at DESC NULLS LAST, s.sitemap_id DESC
        """,
        (aff.person_entity_id, aff.org_entity_id),
    )
    articles: List[Tuple[str, str]] = []
    seen = set()
    for sid, headline, text, role_text in cur.fetchall():
        if sid in seen:
            continue
        mentions = [
            MentionInput(sid, aff.person_entity_id, role_text),
            MentionInput(sid, aff.org_entity_id),
        ]
        if any(r.is_former == aff.is_former for r in build_affiliations(entities=[person, org], mentions=mentions)):
            seen.add(sid)
            articles.append((headline or "", text or ""))
            if len(articles) == _EVIDENCE_ARTICLES:
                break
    return articles


def sample_live_affiliations_readonly(
    conn,
    *,
    sample_size: int,
    seed: int,
    allow_comention_fallback: bool = True,
) -> Tuple[List[dict], Dict[str, object]]:
    """Read-only deterministic build & sampling of person-org affiliations from live DB.

    `allow_comention_fallback` (`--no-comention-fallback`) is kept for old command lines; the builder ignores it.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT EXISTS ("
            "  SELECT 1 FROM information_schema.columns "
            "  WHERE table_name = 'entity_mentions' AND column_name = 'role_text'"
            ")"
        )
        has_role = bool(cur.fetchone()[0])

        cur.execute(
            "SELECT entity_id, name, entity_type, ticker, subtype "
            "FROM entities WHERE entity_type = ANY(%s)",
            (list(CLEAN_ENTITY_TYPES),),
        )
        entities = [
            EntityNode(int(eid), name or "", etype or "", ticker, subtype)
            for eid, name, etype, ticker, subtype in cur.fetchall()
        ]
        ent_by_id = {e.entity_id: e for e in entities}

        mentions: List[MentionInput] = []
        if has_role:
            cur.execute(
                """
                SELECT m.sitemap_id, m.entity_id, m.role_text, m.posted_at
                FROM entity_mentions m
                WHERE m.sitemap_id IN (
                    SELECT DISTINCT sitemap_id FROM entity_mentions WHERE role_text IS NOT NULL
                )
                """
            )
            mentions = [
                MentionInput(int(sid), int(eid), rtext, pa)
                for sid, eid, rtext, pa in cur.fetchall()
            ]

        affs = build_affiliations(entities=entities, mentions=mentions)

        # Sample deterministically before fetching evidence
        ordered = sorted(affs, key=lambda a: (a.person_entity_id, a.org_entity_id, a.is_former))
        rng = random.Random(seed + 1)
        rng.shuffle(ordered)
        chosen_affs = sorted(
            ordered[: max(0, sample_size)],
            key=lambda a: (a.person_entity_id, a.org_entity_id, a.is_former),
        )

        items: List[dict] = []
        for a in chosen_affs:
            p = ent_by_id[a.person_entity_id]
            o = ent_by_id[a.org_entity_id]
            excerpts = select_evidence_excerpts(_evidence_articles(cur, a, p, o), p.name, a.role_label)
            items.append(
                {
                    "item_id": affiliation_item_id(
                        a.person_entity_id, a.org_entity_id, a.is_former, a.role_label, excerpts
                    ),
                    "person_entity_id": a.person_entity_id,
                    "org_entity_id": a.org_entity_id,
                    "person_name": p.name,
                    "org_name": o.name,
                    "org_ticker": o.ticker or "",
                    "role_label": a.role_label,
                    "is_former": a.is_former,
                    "is_corsec_or_spokesperson": a.is_corsec_or_spokesperson,
                    "evidence_count": a.evidence_count,
                    "confidence": a.confidence,
                    "evidence_excerpts": excerpts,
                }
            )

    stats = {
        "has_role_text_column": has_role,
        "role_mentions_loaded": len(mentions),
        "total_affiliations_built": len(affs),
        "sampled_affiliations": len(items),
    }
    return items, stats


def _load_guide(task: jp.Task) -> Tuple[str, str]:
    guide_bytes = (ROOT / task.guide).read_bytes()
    return guide_bytes.decode("utf-8"), hashlib.sha256(guide_bytes).hexdigest()


def _open_cache(task: jp.Task, guide_sha256: str) -> Tuple[dict, object, Path]:
    cache_path = ROOT / "reports" / "judge_panel" / f"{task.name}_cache.jsonl"
    cache = {}
    if cache_path.exists():
        with open(cache_path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("guide_sha256") != guide_sha256:
                    continue
                cache[(row["judge"], row["key"])] = row["reply"]
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    def remember(judge, key, reply):
        rec = {"judge": judge, "key": key, "reply": reply, "guide_sha256": guide_sha256}
        with open(cache_path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    return cache, remember, cache_path


def _run_task_eval(
    jp_script,
    task_name: str,
    anchor_loader,
    sampled_items: Sequence[dict],
    wilson_bar: float,
    remaining_usd: float,
    calibrate_only: bool,
) -> Tuple[dict, float, int]:
    """Calibrate panel on anchors and (unless calibrate_only) judge sampled_items. Returns (result_dict, spend_usd, exit_code)."""
    task = jp.TASKS[task_name]
    guide_text, guide_sha256 = _load_guide(task)
    cache, remember, cache_path = _open_cache(task, guide_sha256)

    usage_log: List[dict] = []

    def _record_usage_local(api_name, count=1, input_tokens=0, output_tokens=0, cost_usd=0.0):
        usage_log.append(
            {
                "api_name": api_name,
                "count": count,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost_usd": float(cost_usd),
            }
        )

    panel = jp.Panel(task, jp_script.judges(), _record_usage_local, guide_text, cache, remember)
    anchor_items, anchors = anchor_loader()
    anchor_verdicts, anchor_unjudged, anchor_stopped = jp_script.judge_all(panel, anchor_items, remaining_usd)
    cal = jp.calibrate(task, anchor_verdicts, anchors)
    cal_ok = jp.calibrated(cal, task)
    print(
        f"[{task_name}] calibration: {jp.calibration_text(task, cal)} -> "
        f"{'CALIBRATED' if cal_ok else 'UNCALIBRATED'} (spend=${panel.spent:.4f}){jp.anchor_tag(cal)}"
    )
    jp.report_calibration(task, anchor_verdicts, anchors)

    res: Dict[str, object] = {
        "task": task_name,
        "guide_sha256": guide_sha256,
        "cache_path": str(cache_path),
        "calibration": {
            "agreement": round(cal.agreement, 4),
            "kappa": round(cal.kappa, 4) if cal.kappa is not None else None,
            "failing_found": cal.failing_found,
            "failing_n": cal.failing_n,
            "recall": round(cal.recall, 4),
            "n": cal.n,
            "calibrated": cal_ok,
        },
        "spend_usd": round(panel.spent, 6),
    }

    if anchor_stopped or anchor_unjudged:
        res["status"] = "calibration_incomplete"
        return res, panel.spent, 2
    if not cal_ok:
        res["status"] = "uncalibrated"
        return res, panel.spent, 1
    if calibrate_only:
        res["status"] = "calibrated_only"
        return res, panel.spent, 0

    item_map = {r["item_id"]: r for r in sampled_items}
    verdicts, unjudged, stopped = jp_script.judge_all(panel, item_map, remaining_usd)
    res["spend_usd"] = round(panel.spent, 6)
    if stopped or unjudged:
        res["status"] = "eval_incomplete"
        res["judged"] = len(verdicts)
        res["unjudged"] = len(unjudged)
        res["stopped"] = stopped
        return res, panel.spent, 2

    correct = sum(1 for k in item_map if verdicts[k].label == "correct")
    wrong_items = [
        {
            "item_id": k,
            "label": verdicts[k].label,
            "reason": verdicts[k].reason,
            "item": item_map[k],
        }
        for k in item_map
        if verdicts[k].label != "correct"
    ]
    n = len(item_map)
    precision = correct / n if n else 0.0
    wlb = wilson_lower(correct, n)
    passed = n > 0 and wlb >= wilson_bar
    print(
        f"[{task_name}] live eval: {correct}/{n} correct ({precision:.4f}), "
        f"wrong={len(wrong_items)}/{n}, Wilson LB={wlb:.4f} (bar>={wilson_bar:.2f}) -> "
        f"{'PASS' if passed else 'FAIL'} | spend=${panel.spent:.4f}"
    )
    res.update(
        {
            "status": "pass" if passed else "fail",
            "n": n,
            "correct": correct,
            "wrong": len(wrong_items),
            "precision": round(precision, 4),
            "wilson_lb": round(wlb, 4),
            "wilson_bar": wilson_bar,
            "wrong_items": wrong_items,
        }
    )
    return res, panel.spent, (0 if passed else 1)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="SYS-335 read-only live evaluator (ADR-049 / ADR-035).")
    parser.add_argument("--seed", type=int, default=20261219, help="Deterministic sampling seed")
    parser.add_argument("--sample", type=int, default=200, help="Target sample size per task")
    parser.add_argument(
        "--task",
        choices=("both", "quote_attribution", "person_affiliation"),
        default="both",
        help="Which task(s) to evaluate",
    )
    parser.add_argument("--dry-run", action="store_true", help="Schema + anchor + sampling check at $0 spend")
    parser.add_argument("--calibrate-only", action="store_true", help="Run calibration on constructed anchors only")
    parser.add_argument("--no-comention-fallback", action="store_true", help="Require role_text match only for affiliations")
    parser.add_argument("--max-usd", type=float, default=MAX_SPEND_USD, help="Hard USD spend cap (<= $1.50)")
    parser.add_argument("--exclude-manifest", type=str, default="", help="Optional JSON manifest with run1_item_ids/run1_sitemap_ids to exclude for disjoint held-out eval")
    parser.add_argument("--report-out", type=str, default=str(DEFAULT_REPORT_PATH), help="Output JSON report path")
    args = parser.parse_args(argv)

    if args.max_usd <= 0 or args.max_usd > MAX_SPEND_USD:
        print(f"ERROR: --max-usd must be in (0, {MAX_SPEND_USD:.2f}], got {args.max_usd:.2f}", file=sys.stderr)
        return 2

    jp_script = _load_judge_panel_script()
    conn = open_readonly_connection()
    try:
        schema_info = check_prod_schema_readonly(conn)
        print(
            f"prod schema check: db={schema_info['database']} ro={schema_info['transaction_read_only']} "
            f"has_role_text={schema_info['has_role_text_column']} "
            f"role_text_non_null={schema_info['role_text_non_null_rows']} "
            f"multi_outlet_quote_articles={schema_info['multi_outlet_quote_articles']}"
        )

        quote_items: List[dict] = []
        quote_stats: Dict[str, object] = {}
        aff_items: List[dict] = []
        aff_stats: Dict[str, object] = {}

        exclude_item_ids: List[str] = []
        exclude_sitemap_ids: List[int] = []
        if args.exclude_manifest:
            ex = json.loads(Path(args.exclude_manifest).read_text(encoding="utf-8"))
            exclude_item_ids = list(ex.get("run1_item_ids", ()))
            exclude_sitemap_ids = [int(s) for s in ex.get("run1_sitemap_ids", ())]

        if args.task in ("both", "quote_attribution") and not args.calibrate_only:
            quote_items, quote_stats = sample_live_quotes_readonly(
                conn,
                sample_size=args.sample,
                seed=args.seed,
                exclude_item_ids=exclude_item_ids,
                exclude_sitemap_ids=exclude_sitemap_ids,
            )
            print(f"quote_attribution sample: {json.dumps(quote_stats)}")

        if args.task in ("both", "person_affiliation") and not args.calibrate_only:
            aff_items, aff_stats = sample_live_affiliations_readonly(
                conn,
                sample_size=args.sample,
                seed=args.seed,
                allow_comention_fallback=not args.no_comention_fallback,
            )
            print(f"person_affiliation sample: {json.dumps(aff_stats)}")
    finally:
        conn.close()

    if args.dry_run:
        # Validate anchor files and calibration gate self-checks at $0 spend
        for tname, loader in (
            ("quote_attribution", jp_script.quote_attribution_anchors),
            ("person_affiliation", jp_script.person_affiliation_anchors),
        ):
            task = jp.TASKS[tname]
            anchor_items, anchors = loader()
            failing_n = sum(a.label == task.failing for a in anchors)
            if len(anchors) < jp.MIN_ANCHORS or failing_n < jp.MIN_FAILING_ANCHORS:
                print(f"DRY-RUN FAIL [{tname}]: anchors={len(anchors)}, failing={failing_n}", file=sys.stderr)
                return 1
            perfect = {a.item_id: jp.Verdict(a.label, "dry-run") for a in anchors}
            rubber = {a.item_id: jp.Verdict("correct", "rubber") for a in anchors}
            if not jp.calibrated(jp.calibrate(task, perfect, anchors), task):
                print(f"DRY-RUN FAIL [{tname}]: perfect verdicts did not calibrate", file=sys.stderr)
                return 1
            if jp.calibrated(jp.calibrate(task, rubber, anchors), task):
                print(f"DRY-RUN FAIL [{tname}]: rubber-stamp verdicts calibrated", file=sys.stderr)
                return 1
            guide_text, gsha = _load_guide(task)
            for item in anchor_items.values():
                _ = task.prompt(guide_text, item)
            print(f"DRY-RUN OK [{tname}]: anchors={len(anchors)} (failing={failing_n}) guide_sha256={gsha[:12]} spend=$0.0000")
        return 0

    report: Dict[str, object] = {
        "seed": args.seed,
        "sample": args.sample,
        "schema_check": schema_info,
        "quote_stats": quote_stats,
        "affiliation_stats": aff_stats,
        "tasks": {},
    }
    total_spend = 0.0
    exit_code = 0

    if args.task in ("both", "quote_attribution"):
        q_res, q_spend, q_rc = _run_task_eval(
            jp_script,
            "quote_attribution",
            jp_script.quote_attribution_anchors,
            quote_items,
            QUOTE_WILSON_LB_BAR,
            max(0.0, args.max_usd - total_spend),
            args.calibrate_only,
        )
        total_spend += q_spend
        report["tasks"]["quote_attribution"] = q_res
        if q_rc != 0:
            exit_code = q_rc

    if args.task in ("both", "person_affiliation") and exit_code == 0:
        has_role = bool(schema_info.get("has_role_text_column"))
        non_null_role = int(schema_info.get("role_text_non_null_rows") or 0)
        aff_calibrate_only = args.calibrate_only or (not has_role) or (non_null_role < args.sample)
        a_res, a_spend, a_rc = _run_task_eval(
            jp_script,
            "person_affiliation",
            jp_script.person_affiliation_anchors,
            aff_items,
            AFFILIATION_WILSON_LB_BAR,
            max(0.0, args.max_usd - total_spend),
            aff_calibrate_only,
        )
        total_spend += a_spend
        if (not args.calibrate_only) and ((not has_role) or (non_null_role < args.sample)) and a_rc == 0:
            a_res["status"] = "held"
            a_res["held_reason"] = (
                f"prod entity_mentions.role_text missing or < {args.sample} non-null rows "
                f"(has_role_text={has_role}, role_text_non_null={non_null_role}); "
                "live n=200 person_affiliation HELD pending SYS-319 prod migration & role_text accumulation"
            )
            print(f"[person_affiliation] live eval: HELD ({a_res['held_reason']})")
        report["tasks"]["person_affiliation"] = a_res
        if a_rc != 0:
            exit_code = a_rc

    report["total_spend_usd"] = round(total_spend, 6)
    out_path = Path(args.report_out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"report written to {out_path} | total_spend=${total_spend:.4f}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
