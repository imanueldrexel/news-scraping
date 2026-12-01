"""SYS-270 (#562): gate 2 of the mention-level timeline -- does forming moments from mentions, not articles, split the
mixed moments and keep the pure ones?

    venv\\Scripts\\python.exe scripts/experiments/timeline_r15_mention_moments.py --dev-b

Input: the 12 cap-4 moments both judges called mixed in `r12_size_cap_dev_b.json` and SYS-268's 12 pure control moments
of 3-4 articles (seed 20261204, the same draw as `timeline_r13_bridging.py`). Per article one SYS-269 extractor call
(`timeline_r14_mentions.py`'s prompt, model and effort, unchanged; a reply cached by r14 for the same prompt and article
is reused with its recorded dollars) lists its mentions; a mention whose quote is not verbatim in the article is dropped.
The kept mentions of one original moment are grouped by the production pair judge (`event_judge.PairJudge`, its prompt
and cache key): a mention is a one-article atom whose card reads `who -- what` as headline, `quote` as lead and `when`
(the article's day when unstated) as its span. Pairs of mentions of different articles are asked nearest date first; a
`same` merges two groups unless they share an article (at most one mention of an article per group), anything else is
a cannot-link, as in `event_moments.form_moments_topk` (no embedding edge, card veto or anchor rule: the mentions are
already inside one moment). A moment is `split` when it has >= 2 groups of >= 2 mentions or a mention left alone, else
`joined` (`no_mentions` when no mention survived: neither).

The groups of >= 2 mentions (up to 80, seed 20261205) are graded by the frozen `moment` panel (strict AND of its two
judges; each mention is shown by outlet, date, `what` as headline and `quote` as lead). The SUPPORTED / NOT SUPPORTED /
INCONCLUSIVE line does not gate the exit code. Exit 0 only when every article's reply parses, no judge was stopped, no
group went ungraded and the total spend over every run is <= MAX_USD, usage `eval:` only. Read-only on prod tables.
Writes reports/timeline_eval/r15_mention_moments_dev_b.json.
"""
import argparse
import hashlib
import json
import os
import random
import re
import sys
import threading
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r14_mentions as r14  # noqa: E402

SEED_MOMENTS = 20261204         # SYS-268's control draw
SEED_GROUPS = 20261205
CONTROL = 3
N_CONTROL = 12
MAX_GROUPS = 80
MAX_USD = 0.50
EXTRACT_CAP_USD = 0.20
PAIR_CAP_USD = 0.20
DAILY_ARTICLES = 2000
SUPPORT_SPLIT, SUPPORT_PURE, SUPPORT_JOINED = 9, 0.80, 9
REFUTE_SPLIT, REFUTE_PURE = 6, 0.60
WORKERS = 8
R12 = "r12_size_cap_dev_b.json"
REPORT = "r15_mention_moments_dev_b.json"
WIB = timezone(timedelta(hours=7))


class Ledger:
    """Every call's dollars by kind (extract | pair | panel), one jsonl line each, so the cap holds across reruns."""

    def __init__(self, path: str):
        self.path, self.lock = path, threading.Lock()
        self.rows: List[dict] = []
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.rows = [json.loads(line) for line in f if line.strip()]

    def add(self, kind: str, usd: float) -> None:
        with self.lock:
            self.rows.append({"kind": kind, "usd": float(usd)})
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(self.rows[-1]) + "\n")

    def total(self, kind: Optional[str] = None) -> float:
        with self.lock:
            return sum(r["usd"] for r in self.rows if kind is None or r["kind"] == kind)


class FileStore:
    """`event_judge.MemoryStore` that survives the process: verdicts keyed by the pair's key, one jsonl line each."""

    def __init__(self, path: str):
        self.path, self.lock = path, threading.Lock()
        self.rows: Dict[tuple, str] = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        row = json.loads(line)
                        self.rows[tuple(row["key"])] = row["verdict"]

    def get(self, key) -> Optional[str]:
        with self.lock:
            return self.rows.get(tuple(key))

    def put(self, key, verdict: str, model: str) -> None:
        with self.lock:
            self.rows[tuple(key)] = verdict
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"key": list(key), "verdict": verdict, "model": model}) + "\n")


# ---------------------------------------------------------------------------------------------- pure parts

def parse_any_role(reply: Optional[str]) -> Optional[List[dict]]:
    """`r14.parse_mentions` with the role left unchecked (this run reads no role): the mentions of a reply whose entries
    carry the five non-empty fields, or None. SYS-269's parser refuses a whole reply for a role outside
    primary | background, which loses its other mentions; the replies it refuses are counted and printed."""
    match = re.search(r"\{.*\}", reply or "", re.S)
    if not match:
        return None
    try:
        items = json.loads(match.group(0))["mentions"]
        if not isinstance(items, list):
            return None
        out = [{k: m[k].strip() for k in ("quote", "who", "what", "when", "role")} for m in items]
        return out if all(all(m.values()) for m in out) else None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def mention_day(row, m: dict) -> date:
    """The mention's own day, the article's when it states none (or none that parses)."""
    try:
        return date.fromisoformat(m["when"])
    except ValueError:
        return row.published_at.astimezone(WIB).date()


def mention_atom(row, i: int, m: dict):
    """A mention as a one-article atom the production pair judge can read: sitemap_id = article * 10 + i."""
    from newscrawler.core import event_card
    day = mention_day(row, m)
    article = event_card.Article(row.sitemap_id * 10 + i, datetime(day.year, day.month, day.day, 12, tzinfo=WIB),
                                 f"{m['who']} -- {m['what']}", m["quote"], {})
    return event_card.Atom(f"{row.sitemap_id}.{i}", (article,), (0.0,))


def article_of(atom) -> int:
    return atom.articles[0].sitemap_id // 10


def form_groups(atoms: Sequence, judge) -> Tuple[List[tuple], int, Optional[str]]:
    """(groups, pairs judged, why it stopped): the greedy merge described in the module doc."""
    from newscrawler.core.event_moments import VERDICTS, BudgetSpent
    branch_of = {a.atom_id: (a,) for a in atoms}
    cannot = set()
    judged = 0
    pairs = sorted(((abs((x.articles[0].published_at - y.articles[0].published_at).days), x.atom_id, y.atom_id)
                    for k, x in enumerate(atoms) for y in atoms[k + 1:] if article_of(x) != article_of(y)))
    by_id = {a.atom_id: a for a in atoms}
    for _, ix, iy in pairs:
        x, y = branch_of[ix], branch_of[iy]
        if x is y or {article_of(a) for a in x} & {article_of(a) for a in y}:
            continue
        if any(frozenset((u.atom_id, v.atom_id)) in cannot for u in x for v in y):
            continue
        try:
            verdict = judge(x, y)
            if verdict not in VERDICTS:
                raise ValueError(f"the judge returned {verdict!r}, not one of {VERDICTS}")
        except BudgetSpent as e:
            return _groups(branch_of, by_id), judged, f"budget_spent: {e}"
        except Exception as e:  # noqa: BLE001 -- a down judge leaves the rest split and the run incomplete
            return _groups(branch_of, by_id), judged, f"judge_error: {type(e).__name__}: {e}"
        judged += 1
        if verdict == "same":
            merged = tuple(sorted(x + y, key=lambda a: a.atom_id))
            for a in merged:
                branch_of[a.atom_id] = merged
        else:
            cannot |= {frozenset((u.atom_id, v.atom_id)) for u in x for v in y}
    return _groups(branch_of, by_id), judged, None


def _groups(branch_of: dict, by_id: dict) -> List[tuple]:
    return sorted({id(b): b for b in branch_of.values()}.values(), key=lambda b: b[0].atom_id)


def status_of(groups: Sequence[tuple]) -> str:
    """`split` (>= 2 groups of >= 2 mentions, or a mention left alone), `joined`, or `no_mentions`."""
    if not groups:
        return "no_mentions"
    big = sum(len(g) >= 2 for g in groups)
    return "split" if big >= 2 or any(len(g) == 1 for g in groups) else "joined"


def supported_line(n_mixed: int, mixed_split: int, control_joined: int, graded: int, pure: int) -> str:
    share = pure / graded if graded else 0.0
    if mixed_split >= SUPPORT_SPLIT and graded and share >= SUPPORT_PURE and control_joined >= SUPPORT_JOINED:
        return "SUPPORTED"
    if mixed_split < REFUTE_SPLIT or (graded and share < REFUTE_PURE) or not graded:
        return "NOT SUPPORTED"
    return "INCONCLUSIVE"


# ---------------------------------------------------------------------------------------------- run

def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-270: mention-level moments on SYS-266's dev B moments.")
    parser.add_argument("--dev-b", action="store_true", help="SYS-266's 24 dev B moments (the only input)")
    args = parser.parse_args()
    if not args.dev_b:
        raise SystemExit("pass --dev-b")

    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from sqlalchemy import text
    from newscrawler.core import event_judge, judge_panel as jp
    from newscrawler.core.constants import (OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL,
                                            TIMELINE_DAILY_COST_LIMIT_USD)
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    script = te.panel_script()
    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    if not api_key:
        raise SystemExit("SYS-270 needs OPENAI_API_KEY (SumoPod)")

    # the 24 moments: SYS-268's draw
    graded = json.load(open(os.path.join(te.OUT_DIR, R12), encoding="utf-8"))["arms"]["4"]["moments_graded"]
    mixed = [g for g in graded if g["verdict"] != "pure" and all(v != "pure" for v in g["judges"].values())]
    pure = sorted((g for g in graded if g["verdict"] == "pure" and len(g["sids"]) >= CONTROL), key=lambda g: g["key"])
    control = random.Random(SEED_MOMENTS).sample(pure, min(N_CONTROL, len(pure)))
    picked = [("mixed", g) for g in mixed] + [("pure_control", g) for g in control]
    print(f"{len(mixed)} both-mixed moments, {len(control)} pure control moments of {CONTROL}+ articles", flush=True)

    db = te.client()
    entities = json.load(open(r14.DEV_B_ENTITIES, encoding="utf-8"))["entities"]
    names = {e["entity_id"]: e["name"] for e in entities}
    wanted = {s for _, g in picked for s in g["sids"]}
    rows_by_id: Dict[int, object] = {}
    entity_of: Dict[int, List[int]] = {}
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for e in entities:
            for r in te.load_rows(session, e["entity_id"]):
                if r.sitemap_id in wanted:
                    rows_by_id[r.sitemap_id] = r
                    entity_of.setdefault(r.sitemap_id, []).append(e["entity_id"])
    missing = sorted(wanted - set(rows_by_id))
    if missing:
        raise SystemExit(f"SYS-270: {len(missing)} moment articles not found among dev B's central rows: {missing[:5]}")

    os.makedirs(te.OUT_DIR, exist_ok=True)
    ledger = Ledger(os.path.join(te.OUT_DIR, "r15_spend.jsonl"))
    print(f"resuming with ${ledger.total():.4f} already spent", flush=True)
    cache = r14.ReplyCache(os.path.join(te.OUT_DIR, "r15_extract_cache.jsonl"))
    reused = 0
    for name in ("r14_extract_cache_dev_b.jsonl", "r14_extract_cache_dev_a.jsonl", "r15_extract_cache.jsonl"):
        path = os.path.join(te.OUT_DIR, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        row = json.loads(line)
                        if row["prompt"] == r14.PROMPT_ID and row["sid"] in wanted:
                            if (row["prompt"], row["sid"]) not in cache.rows:
                                reused += name.startswith("r14")
                            cache.rows[(row["prompt"], row["sid"])] = row
    usage = SQLAlchemyKnowledgeDataSource(db)
    extractor = OpenAICompatProvider(script.GLM_JUDGE, api_key, OPENAI_BASE_URL, timeout_s=r14.TIMEOUT_S,
                                     max_tokens=r14.MAX_TOKENS, reasoning_effort=r14.EFFORT)

    # AC1: one extractor call per article, a mention whose quote is not verbatim is dropped
    rows = [rows_by_id[s] for s in sorted(wanted)]
    print(f"AC1: extracting {len(rows)} articles (prompt {r14.PROMPT_ID}; {reused} replies reused from SYS-269's runs)",
          flush=True)
    run = r14.extract_all(rows, extractor, cache, ledger, usage, EXTRACT_CAP_USD)
    incomplete: List[str] = list(run["failures"])
    by_sid = run["by_sid"]
    articles: Dict[int, dict] = {}
    strict_refused: List[int] = []
    for row in rows:
        r = by_sid.get(row.sitemap_id)
        if r is None:
            continue
        mentions = r["mentions"]
        if mentions is None:
            mentions = parse_any_role(r["reply"])
            if mentions is not None:
                strict_refused.append(row.sitemap_id)
        if mentions is None:
            incomplete.append(f"{row.sitemap_id}: reply does not parse ({r.get('why') or str(r['reply'])[:60]!r})")
            continue
        r = {**r, "mentions": mentions}
        kept = [m for m in r["mentions"] if r14.verbatim(m["quote"], row.body)]
        articles[row.sitemap_id] = {"n_mentions": len(r["mentions"]), "dropped": len(r["mentions"]) - len(kept),
                                    "kept": kept, "usd": r["usd"]}
    n_listed = sum(a["n_mentions"] for a in articles.values())
    n_dropped = sum(a["dropped"] for a in articles.values())
    print(f"AC1: {len(articles)}/{len(rows)} replies parse; {n_listed} mentions listed, {n_dropped} dropped as not "
          f"verbatim, {n_listed - n_dropped} kept", flush=True)
    print(f"     {len(strict_refused)} replies {strict_refused} that SYS-269's parser refuses (a role other than "
          f"primary | background) are read with the role unchecked", flush=True)

    # AC2: the production pair judge groups the kept mentions of each moment
    def eval_usage(model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-270: refusing non-eval usage key {model_key!r}")
        ledger.add("pair", usd)
        with usage_lock:
            usage.increment_api_call_count(model_key, inp, out, usd)

    usage_lock = threading.Lock()
    pair_provider = OpenAICompatProvider(os.environ.get("OPENAI_MODEL") or OPENAI_MODEL, api_key,
                                         os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL, timeout_s=30,
                                         max_tokens=event_judge.MAX_OUTPUT_TOKENS, reasoning_effort="none")
    judge = event_judge.PairJudge(pair_provider, FileStore(os.path.join(te.OUT_DIR, "r15_pair_cache.jsonl")),
                                  eval_usage, cap=PAIR_CAP_USD, spent=ledger.total("pair"), usage_prefix="eval:")
    moments: List[dict] = []
    for group, g in picked:
        atoms, meta = [], {}
        for sid in g["sids"]:
            if sid not in articles:
                continue
            for i, m in enumerate(articles[sid]["kept"]):
                atom = mention_atom(rows_by_id[sid], i, m)
                atoms.append(atom)
                meta[atom.atom_id] = {"sitemap_id": sid, "source": rows_by_id[sid].source, **m,
                                      "day": mention_day(rows_by_id[sid], m).isoformat()}
        groups, judged, stopped = form_groups(atoms, judge)
        if stopped:
            incomplete.append(f"{g['key']}: {stopped}")
        entity = names[min(entity_of[g["sids"][0]])]
        moments.append({"group": group, "key": g["key"], "sids": g["sids"], "entity": entity, "judged": judged,
                        "status": status_of(groups), "n_mentions": len(atoms),
                        "groups": [[meta[a.atom_id] | {"atom_id": a.atom_id} for a in grp] for grp in groups]})
        print(f"  {group:12s} {len(g['sids'])} articles, {len(atoms)} mentions, {len(groups)} groups "
              f"({sorted((len(x) for x in groups), reverse=True)}), {judged} pairs asked -> {moments[-1]['status']}",
              flush=True)

    # AC3: the frozen moment panel on the groups of >= 2 mentions
    candidates = sorted(((m["key"], k, grp) for m in moments for k, grp in enumerate(m["groups"]) if len(grp) >= 2),
                        key=lambda t: (t[0], t[1]))
    sample = random.Random(SEED_GROUPS).sample(candidates, min(MAX_GROUPS, len(candidates)))
    by_key = {m["key"]: m for m in moments}
    items: Dict[str, dict] = {}
    for key, k, grp in sample:
        digest = hashlib.md5("|".join(f"{x['atom_id']}{x['quote']}{x['what']}" for x in grp).encode()).hexdigest()[:8]
        items[f"r15|{key}|{k}|{digest}"] = {
            "entity": by_key[key]["entity"],
            "members": [{"date": x["day"], "source": x["source"], "headline": x["what"], "lead": x["quote"]}
                        for x in sorted(grp, key=lambda x: (x["day"], x["atom_id"]))]}
    panel, _ = te.panel(jp.MOMENT, db)
    original = panel.log_usage

    def panel_log(model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-270: refusing non-eval usage key {model_key!r}")
        ledger.add("panel", usd)
        original(model_key, inp, out, usd)

    panel.log_usage = panel_log
    stop_at = max(0.0, panel.spent + (MAX_USD - ledger.total()) - WORKERS * 0.005)
    print(f"AC3: grading {len(items)} groups of >= 2 mentions (of {len(candidates)}, seed {SEED_GROUPS})", flush=True)
    verdicts, unjudged, stopped = te.judge_all_parallel(panel, items, stop_at, WORKERS)
    if unjudged or stopped or len(verdicts) < len(items):
        incomplete.append(f"moment panel: {len(verdicts)}/{len(items)} judged ({len(unjudged)} unjudged"
                          f"{', stopped: ' + stopped if stopped else ''})")
    label_of = {}
    for (key, k, _), item_key in zip(sample, items):
        if item_key in verdicts:
            label_of[(key, k)] = verdicts[item_key].label
    for m in moments:
        for k, grp in enumerate(m["groups"]):
            m.setdefault("group_labels", {})[str(k)] = label_of.get((m["key"], k))

    summary: Dict[str, dict] = {}
    for side in ("mixed", "pure_control"):
        ms = [m for m in moments if m["group"] == side]
        labels = [label_of[(m["key"], k)] for m in ms for k in range(len(m["groups"])) if (m["key"], k) in label_of]
        summary[side] = {"moments": len(ms), "split": sum(m["status"] == "split" for m in ms),
                         "joined": sum(m["status"] == "joined" for m in ms),
                         "no_mentions": sum(m["status"] == "no_mentions" for m in ms),
                         "two_big_groups": sum(sum(len(g) >= 2 for g in m["groups"]) >= 2 for m in ms),
                         "one_group_only": sum(len(m["groups"]) == 1 for m in ms),
                         "groups_graded": len(labels), "pure": sum(label == "pure" for label in labels)}
        s = summary[side]
        share = f"{s['pure'] / s['groups_graded']:.3f}" if s["groups_graded"] else "n/a"
        print(f"AC3: {side:12s} {s['groups_graded']} groups graded, pure share {s['pure']}/{s['groups_graded']} "
              f"({share}); {s['split']}/{s['moments']} original moments split, {s['joined']} joined, "
              f"{s['no_mentions']} without a mention (info, not gating: {s['two_big_groups']} have >= 2 groups of >= "
              f"2 mentions, {s['one_group_only']} have one group)", flush=True)
    n_graded = sum(s["groups_graded"] for s in summary.values())
    n_pure = sum(s["pure"] for s in summary.values())
    pooled = n_pure / n_graded if n_graded else 0.0
    line = supported_line(summary["mixed"]["moments"], summary["mixed"]["split"], summary["pure_control"]["joined"],
                          n_graded, n_pure)
    print(f"AC3: pooled pure share {n_pure}/{n_graded} ({pooled:.3f}); mixed split {summary['mixed']['split']}/"
          f"{summary['mixed']['moments']} (>= {SUPPORT_SPLIT}), control joined {summary['pure_control']['joined']}/"
          f"{summary['pure_control']['moments']} (>= {SUPPORT_JOINED})", flush=True)
    print(line, flush=True)

    # AC4: dollars
    n_art = len(rows)
    ext_per = sum(a["usd"] for a in articles.values()) / max(1, len(articles))
    pair_per = ledger.total("pair") / n_art
    ext_day, pair_day = ext_per * DAILY_ARTICLES, pair_per * DAILY_ARTICLES
    total_day = ext_day + pair_day
    verdict_cost = "WITHIN" if total_day <= TIMELINE_DAILY_COST_LIMIT_USD else "OVER"
    print(f"AC4: extractor ${ext_per:.6f} + pair judge ${pair_per:.6f} per article on this input "
          f"({judge.calls} new pair calls this run; the pair dollars are those of every run) = "
          f"${ext_day:.4f} + ${pair_day:.4f} = ${total_day:.4f} for {DAILY_ARTICLES} articles a day against "
          f"${TIMELINE_DAILY_COST_LIMIT_USD:.2f} (the existing judge ~$0.12 on top of the extractor: "
          f"${ext_day + 0.12:.4f}); pairs asked only inside the 24 moments", flush=True)
    print(verdict_cost, flush=True)

    spend = ledger.total()
    if spend > MAX_USD:
        incomplete.append(f"spend ${spend:.4f} over ${MAX_USD:.2f}")
    report = {"seed_moments": SEED_MOMENTS, "seed_groups": SEED_GROUPS, "prompt": r14.PROMPT_ID,
              "extractor": extractor.name, "pair_judge": pair_provider.name,
              "articles": {str(s): {k: v for k, v in a.items() if k in ("n_mentions", "dropped", "usd")}
                           for s, a in articles.items()},
              "extraction": {"articles": len(rows), "parsed": len(articles), "parsed_by_r14": len(articles) - len(strict_refused),
                             "role_refused_by_r14": strict_refused, "mentions": n_listed,
                             "dropped": n_dropped, "reused_replies": reused},
              "moments": moments, "summary": summary, "pooled_pure": [n_pure, n_graded], "ac3_line": line,
              "cost": {"extractor_per_article": ext_per, "pair_per_article": pair_per,
                       "per_day": {"extractor": ext_day, "pair": pair_day, "total": total_day,
                                   "limit": TIMELINE_DAILY_COST_LIMIT_USD}, "line": verdict_cost},
              "spend_usd": round(spend, 6), "spend_by_kind": {k: round(ledger.total(k), 6)
                                                              for k in ("extract", "pair", "panel")},
              "incomplete": incomplete}
    path = te.write_report(REPORT, report)
    print(f"spend ${spend:.4f} of <= ${MAX_USD:.2f} over every run (extractor ${ledger.total('extract'):.4f}, pair "
          f"${ledger.total('pair'):.4f}, panel ${ledger.total('panel'):.4f}); usage eval: only; wrote {path}",
          flush=True)
    for text_ in incomplete:
        print(f"INCOMPLETE {text_}", flush=True)
    return 0 if not incomplete else 1


if __name__ == "__main__":
    sys.exit(main())
