"""SYS-269 (#561): gate 1 of the mention-level timeline -- can one call per article list its event mentions
truthfully, distinctly and cheaply?

    venv\\Scripts\\python.exe scripts/experiments/timeline_r14_mentions.py --dev-b      # the bar, once, prompt frozen
    venv\\Scripts\\python.exe scripts/experiments/timeline_r14_mentions.py --dev-a -n 40 # tuning: prints, never gates

A mention is a span of an article about one occurrence: `quote` (copied from the text), `who`, `what`, `when`, `role`
(primary | background). One `eval:` call per article (the extractor is `GLM_JUDGE`'s model: the flat GLM price is the
only one that fits $0.30 a day for 2,000 articles, see EXPERIMENTS 2026-12-01). `--dev-b` reads 200 dev B central
articles (seed 20261205) and checks, exiting 0 only when all hold:

- AC1: >= 99% of replies parse, the cost of 2,000 articles a day <= $0.30, total spend over every run <= $1.00. The
  share of mentions whose `quote` is found verbatim in the article text (whitespace collapsed) is printed, not gated
  (owner, 2026-12-01: SYS-270 drops a mention whose quote is not in the text).
- AC2: 200 sampled mentions graded by the new `mention` panel task (strict AND of the two judges): the `real` count and
  its one-sided Wilson 95% lower bound are printed, not gated (owner, 2026-12-01); the panel must be calibrated.
- AC3: up to 200 pairs of mentions of one article graded by the `mention_pair` panel task: one-sided Wilson 95% upper
  bound of the `same` share <= 0.10.

Both tasks count only when the panel is calibrated on constructed anchors built from dev A (OPS-57's convention):
`real` = an extracted mention a script verifies (verbatim quote, the actor's name, numbers and words in the text,
a date near the article's); `wrong` = such a mention attached to another article (swap_article), given another actor
(swap_actor) or a changed number (swap_number); `same` = an article's headline-mention against its lead-sentence
mention; `different` = headline-mentions of one entity's articles >= 21 days apart (same_entity_far) or of two
entities (other_entity). An uncalibrated task fails the run.

Read-only on prod tables; usage `eval:` only; every call's dollars are kept in r14_spend.jsonl so the $1.00 holds
across reruns, and replies are cached so a rerun resumes. A second process on one draw is refused (exit 2), and a
torn jsonl line is skipped with a warning (SYS-269 B2). Writes reports/timeline_eval/r14_mentions_dev_{a,b}.json.
"""
import argparse
import hashlib
import json
import os
import random
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402

SEED = 20261205
N_ARTICLES = 200
N_MENTIONS, N_PAIRS, MIN_PAIRS = 200, 200, 100
MIN_PARSE, MAX_DAILY_USD, DAILY_ARTICLES = 0.99, 0.30, 2000
MAX_SAME_UB = 0.10
MAX_USD = 1.00
TEXT_CHARS = 4000               # what the extractor and the judges read of an article
MAX_MENTIONS, QUOTE_WORDS = 6, 12
MAX_TOKENS, TIMEOUT_S, RETRIES = 1500, 60, 3
EFFORT = "low"                 # the extractor's reasoning effort ("medium" cost $0.30 a day and parsed 93%, dev A)
WORKERS = 8
N_ANCHORS = 30                  # per label, split over the rules below
ANCHOR_ARTICLES = 150           # dev A articles the verified mentions are drawn from
FAR_DAYS = 21
ROLES = ("primary", "background")
WIB = timezone(timedelta(hours=7))
EXTRACT_COST_CEILING = 0.002    # one call may cost at most this; the cap stops starting calls below it
DEV_B_ENTITIES = os.path.join(te.OUT_DIR, "dev_b_entities.json")

PROMPT = (
    "List the real-world occurrences this news article reports. An occurrence is one event, announcement, ruling, "
    "visit, statement, incident or decision that happened at a given time.\n"
    "For each occurrence give:\n"
    "- quote: a short continuous span of the Text below, never of the Title (5 to {words} words) that reports it, copied letter for "
    "letter -- keep its typos, punctuation and quotation marks, never correct it, never join two spans with '...', never paraphrase or write it from memory: if no span says it in the article's own words, copy the nearest sentence of the text;\n"
    "- who: the main actor, named as the article names them;\n"
    "- what: what the actor did or what happened, one clause of at most 15 words, as the article states it;\n"
    "- when: the date of the occurrence as YYYY-MM-DD (resolve 'kemarin', 'Senin lalu', 'hari ini' against the "
    "article date), or \"unstated\";\n"
    "- role: exactly \"primary\" (the article is mainly about it) or \"background\" (it only recalls it).\n"
    "Rules: ONE entry per occurrence. The details of an occurrence -- its cause, figures, casualties, locations, "
    "steps, the quotes of those who spoke about it, and officials' reactions to it -- belong to that one entry, not "
    "to entries of their own. A statement or interview is one occurrence, however many things it says. Add a second "
    "entry only for something that happened separately: another event, on another day or by another actor, that the "
    "article reports or recalls. Merge test: if a reader would call two entries the same news item, they are ONE "
    "entry -- a company's announcement and its executive's remarks about it, an incident and the response to it "
    "(firefighters, rerouted buses, police statements), a ruling and the reactions it drew, a figure and the "
    "report that states it. Do not list opinions, analysis, forecasts, plans without a decision, or generic "
    "statements. At most {max_mentions} entries; most articles have one or two; an article with none gives an "
    "empty list.\n\n"
    "Article date: {date}\nTitle: {title}\nText:\n{text}\n\n"
    'Answer JSON only: {{"mentions": [{{"quote": "...", "who": "...", "what": "...", "when": "...", '
    '"role": "primary"}}]}}')
PROMPT_ID = hashlib.sha256((PROMPT + EFFORT).encode()).hexdigest()[:10]


# ---------------------------------------------------------------------------------------------- pure parts

def norm(text: str) -> str:
    return " ".join((text or "").split())


_QUOTES = str.maketrans({c: '"' for c in "“”‘’'´`�"})


def fold(text: str) -> str:
    """Whitespace collapsed and every quote mark, apostrophe or U+FFFD (the stored text lost many curly quotes to
    it, which no model can copy) one character: the form a quote is compared in."""
    return norm((text or "").replace("­", "")).translate(_QUOTES)


def wib_day(row) -> str:
    return row.published_at.astimezone(WIB).date().isoformat()


def build_prompt(row) -> str:
    return PROMPT.format(words=QUOTE_WORDS, max_mentions=MAX_MENTIONS, date=wib_day(row), title=row.title,
                         text=row.body[:TEXT_CHARS])


def parse_mentions(reply: Optional[str]) -> Optional[List[dict]]:
    """The mentions of a reply, or None when the reply is not the asked JSON (a malformed entry fails the reply)."""
    match = re.search(r"\{.*\}", reply or "", re.S)
    if not match:
        return None
    try:
        items = json.loads(match.group(0))["mentions"]
        if not isinstance(items, list):
            return None
        out = []
        for m in items:
            clean = {k: m[k].strip() for k in ("quote", "who", "what", "when", "role")}
            if not all(clean[k] for k in clean) or clean["role"] not in ROLES:
                return None
            out.append(clean)
        return out
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def verbatim(quote: str, body: str) -> bool:
    return fold(quote) in fold(body)


def ac1_gate(stats: dict, spend: float) -> bool:
    """AC1 as changed by the owner: parse rate, daily cost and total spend gate; the verbatim share does not."""
    return stats["parse_rate"] >= MIN_PARSE and stats["usd_per_day"] <= MAX_DAILY_USD and spend <= MAX_USD


def percentile(values: Sequence[float], q: float) -> float:
    return float(np.percentile(values, q)) if len(values) else 0.0


# ---------------------------------------------------------------------------------------------- spend and cache

class Ledger:
    """Every call's dollars, one jsonl line each, so the cap holds across reruns."""

    def __init__(self, path: str):
        self.path, self.lock = path, threading.Lock()
        self.rows: List[dict] = []
        if os.path.exists(path):
            self.rows, torn = te.read_jsonl(path)
            te.warn_torn(path, torn)

    def add(self, kind: str, usd: float) -> None:
        with self.lock:
            self.rows.append({"kind": kind, "usd": float(usd)})
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(self.rows[-1]) + "\n")

    def total(self) -> float:
        with self.lock:
            return sum(r["usd"] for r in self.rows)


class ReplyCache:
    """sitemap_id -> the extractor's reply and tokens, keyed by the prompt's id too, one jsonl line each."""

    def __init__(self, path: str):
        self.path, self.lock, self.rows = path, threading.Lock(), {}
        if os.path.exists(path):
            rows, torn = te.read_jsonl(path)
            te.warn_torn(path, torn)
            for row in rows:
                self.rows[(row["prompt"], row["sid"])] = row

    def get(self, sid: int) -> Optional[dict]:
        return self.rows.get((PROMPT_ID, sid))

    def put(self, sid: int, row: dict) -> None:
        row = {"prompt": PROMPT_ID, "sid": sid, **row}
        with self.lock:
            self.rows[(PROMPT_ID, sid)] = row
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------------------------- data

def load_pool(db, entities: Sequence[dict]) -> Tuple[Dict[int, object], Dict[int, List[int]], Dict[int, str]]:
    """(rows by id, entity ids by sitemap id, entity names): the entities' central articles with a body."""
    from sqlalchemy import text
    rows: Dict[int, object] = {}
    entity_of: Dict[int, List[int]] = {}
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for e in entities:
            for r in te.load_rows(session, e["entity_id"]):
                if len(norm(r.body)) >= 300:
                    rows[r.sitemap_id] = r
                    entity_of.setdefault(r.sitemap_id, []).append(e["entity_id"])
    return rows, entity_of, {e["entity_id"]: e["name"] for e in entities}


def article_item(row, mention: dict) -> dict:
    return {"headline": row.title, "date": wib_day(row), "source": row.source, "text": row.body[:TEXT_CHARS],
            "mention": mention}


def mention_key(sid: int, i: int, m: dict) -> str:
    return f"{sid}|{i}|{hashlib.md5((m['quote'] + m['what']).encode()).hexdigest()[:8]}"


def pair_key(sid: int, a: Tuple[int, dict], b: Tuple[int, dict]) -> str:
    return f"{sid}|{a[0]}|{b[0]}|" + hashlib.md5((a[1]["quote"] + a[1]["what"] + b[1]["quote"] + b[1]["what"])
                                                 .encode()).hexdigest()[:8]


# ---------------------------------------------------------------------------------------------- extraction

def extract_all(rows: Sequence, provider, cache: ReplyCache, ledger: Ledger, usage, cap_usd: float) -> dict:
    """One call per article. Returns {sid: {"mentions": [...] | None, "usd", "in", "out", "reply"}} and the failures."""
    from newscrawler.core.extraction_provider import ProviderContentRejected, ProviderTransientError
    from newscrawler.core.peak_hours import cost_usd
    out: Dict[int, dict] = {}
    failures: List[str] = []
    lock = threading.Lock()

    def one(row) -> None:
        hit = cache.get(row.sitemap_id)
        if hit is None:
            reply = None
            for attempt in range(RETRIES + 1):
                if ledger.total() + EXTRACT_COST_CEILING > cap_usd:
                    with lock:
                        failures.append(f"{row.sitemap_id}: spend cap")
                    return
                try:
                    reply = provider.complete(build_prompt(row))
                    break
                except ProviderContentRejected as e:
                    hit = {"reply": None, "in": 0, "out": 0, "usd": 0.0, "why": f"rejected: {str(e)[:80]}"}
                    break
                except ProviderTransientError as e:
                    if attempt == RETRIES:
                        with lock:
                            failures.append(f"{row.sitemap_id}: {str(e)[:100]}")
                        return
                    time.sleep(2.0 * 2 ** attempt)
            if hit is None:
                usd = cost_usd(reply.input_tokens, reply.output_tokens, False, model=provider.name)
                ledger.add("extract", usd)
                with lock:
                    usage.increment_api_call_count(f"eval:{provider.name}", reply.input_tokens, reply.output_tokens, usd)
                hit = {"reply": None if reply.cut_at is not None else reply.text, "in": reply.input_tokens,
                       "out": reply.output_tokens, "usd": usd, "why": "cut at max_tokens" if reply.cut_at else ""}
            cache.put(row.sitemap_id, hit)
        with lock:
            out[row.sitemap_id] = {**hit, "mentions": parse_mentions(hit["reply"])}

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        list(pool.map(one, rows))
    return {"by_sid": out, "failures": failures}


def extraction_stats(rows_by_id: dict, by_sid: Dict[int, dict]) -> dict:
    parsed = {s: r for s, r in by_sid.items() if r["mentions"] is not None}
    mentions = [(s, i, m) for s, r in sorted(parsed.items()) for i, m in enumerate(r["mentions"])]
    found = sum(verbatim(m["quote"], rows_by_id[s].body) for s, _, m in mentions)
    counts = [len(r["mentions"]) for r in parsed.values()]
    usd = [r["usd"] for r in by_sid.values()]
    per_article = float(np.mean(usd)) if usd else 0.0
    return {"articles": len(by_sid), "parsed": len(parsed), "parse_rate": len(parsed) / len(by_sid) if by_sid else 0.0,
            "mentions": len(mentions), "verbatim": found, "verbatim_rate": found / len(mentions) if mentions else 0.0,
            "mentions_p50": percentile(counts, 50), "mentions_p95": percentile(counts, 95),
            "usd_per_article": per_article, "usd_per_day": per_article * DAILY_ARTICLES,
            "tokens_in_mean": float(np.mean([r["in"] for r in by_sid.values()])) if by_sid else 0.0,
            "tokens_out_mean": float(np.mean([r["out"] for r in by_sid.values()])) if by_sid else 0.0,
            "_mentions": mentions}


# ---------------------------------------------------------------------------------------------- anchors

def first_sentence(row) -> Optional[str]:
    """The article's first sentence of 6+ words (<= QUOTE_WORDS words), a verbatim span of its text."""
    for sentence in re.split(r"(?<=[.!?])\s+", norm(te.lead_of(row.body))):
        words = sentence.split()
        if len(words) >= 6:
            return " ".join(words[:QUOTE_WORDS])
    return None


def headline_mention(row, who: str, quote: str) -> dict:
    return {"quote": quote, "who": who, "what": row.title, "when": wib_day(row), "role": "primary"}


def verified(m: dict, row) -> bool:
    """A mention a script can check against its article: the quote is a verbatim span, the actor's name and the
    mention's numbers and long words are in the text, and its date is unstated or near the article's."""
    body = fold(row.body).casefold()
    if not verbatim(m["quote"], row.body):
        return False
    who = [w for w in re.findall(r"\w+", m["who"].casefold()) if len(w) >= 3]
    if not who or sum(w in body for w in who) < max(1, (len(who) + 1) // 2):
        return False
    if any(n not in body for n in re.findall(r"\d+", m["what"])):
        return False
    words = [w for w in re.findall(r"\w+", m["what"].casefold()) if len(w) >= 4]
    if words and sum(w in body for w in words) < 0.8 * len(words):
        return False
    if m["when"] != "unstated":
        try:
            when = date.fromisoformat(m["when"])
        except ValueError:
            return False
        published = row.published_at.astimezone(WIB).date()
        return published - timedelta(days=45) <= when <= published + timedelta(days=1)
    return True


def build_anchors(rows_by_id: dict, entity_of: Dict[int, List[int]], names: Dict[int, str], seed: int,
                  extracted: Dict[int, List[dict]]):
    """(mention items, mention anchors, pair items, pair anchors) from dev A, constructed (OPS-57). `real` is an
    extracted mention that `verified` accepts; `wrong` corrupts one by a key: its article (swap_article), its actor
    (swap_actor) or a number (swap_number). Pairs: a headline-mention against the lead-sentence mention of the same
    article, and headline-mentions of other articles."""
    from newscrawler.core import judge_panel as jp
    rng = random.Random(f"{seed}-anchors")
    good = [(rows_by_id[sid], m) for sid in sorted(extracted) for m in extracted[sid] if verified(m, rows_by_id[sid])]
    by_article: Dict[int, List[dict]] = {}
    for row, m in good:
        by_article.setdefault(row.sitemap_id, []).append(m)
    picks = [(rows_by_id[sid], rng.choice(ms)) for sid, ms in sorted(by_article.items())]      # one per article
    rng.shuffle(picks)
    numbered = [(r, m) for r, m in picks if re.search(r"\d+", m["what"])]
    if len(picks) < 3 * N_ANCHORS or len(numbered) < N_ANCHORS // 3:
        raise SystemExit(f"only {len(picks)} verified mentions ({len(numbered)} with a number) from dev A")
    third = N_ANCHORS // 3
    items, anchors = {}, []

    def add(rule: str, label: str, row, m: dict) -> None:
        key = f"a|{rule}|{row.sitemap_id}|{hashlib.md5((m['quote'] + m['who'] + m['what']).encode()).hexdigest()[:6]}"
        items[key] = article_item(row, m)
        anchors.append(jp.Anchor(key, label, "constructed", rule))

    for row, m in picks[:N_ANCHORS]:
        add("verified", "real", row, m)
    rest = picks[N_ANCHORS:]
    for row, m in rest[:third]:                       # the mention on an article of another entity and day
        other = next((o for o, _ in picks if entity_of[o.sitemap_id][0] != entity_of[row.sitemap_id][0]
                      and abs((o.published_at - row.published_at).days) >= 7), None)
        if other is not None:
            add("swap_article", "wrong", other, m)
    for row, m in rest[third:2 * third]:              # another mention's actor
        body = fold(row.body).casefold()
        other = next((m2["who"] for _, m2 in picks if fold(m2["who"]).casefold() not in body), None)
        if other is not None:
            add("swap_actor", "wrong", row, {**m, "who": other})
    for row, m in numbered:                           # a number of `what` moved by 7 (a figure the text lacks)
        if sum(a.rule == "swap_number" for a in anchors) >= third + (N_ANCHORS - 3 * third):
            break
        if (row, m) in picks[:N_ANCHORS]:
            continue
        digits = re.search(r"\d+", m["what"]).group(0)
        changed = m["what"].replace(digits, str(int(digits) + 7), 1)
        if str(int(digits) + 7) not in fold(row.body):
            add("swap_number", "wrong", row, {**m, "what": changed})

    usable = []
    for sid in sorted(rows_by_id):
        row, quote = rows_by_id[sid], first_sentence(rows_by_id[sid])
        if quote and entity_of.get(sid):
            usable.append((row, names[entity_of[sid][0]], entity_of[sid][0], quote))
    rng.shuffle(usable)
    pairs_pool = usable

    pair_items, pair_anchors = {}, []
    for row, who, _, quote in pairs_pool[:N_ANCHORS]:          # headline vs the lead sentence of one article
        key = f"p|same|{row.sitemap_id}"
        pair_items[key] = {"a": headline_mention(row, who, quote),
                           "b": {"quote": quote, "who": who, "what": " ".join(quote.split()[:15]),
                                 "when": wib_day(row), "role": "primary"}}
        pair_anchors.append(jp.Anchor(key, "same", "constructed", "headline_vs_lead"))
    by_entity: Dict[int, list] = {}
    for u in usable:
        by_entity.setdefault(u[2], []).append(u)
    far = []
    for eid, group in sorted(by_entity.items()):
        group = sorted(group, key=lambda u: u[0].published_at)
        for a in group:
            for b in group:
                if (b[0].published_at - a[0].published_at).days >= FAR_DAYS:
                    far.append((a, b))
    rng.shuffle(far)
    for a, b in far[:N_ANCHORS // 2]:
        key = f"p|far|{a[0].sitemap_id}|{b[0].sitemap_id}"
        pair_items[key] = {"a": headline_mention(a[0], a[1], a[3]), "b": headline_mention(b[0], b[1], b[3])}
        pair_anchors.append(jp.Anchor(key, "different", "constructed", "same_entity_far"))
    for _ in range(N_ANCHORS // 2):
        a, b = rng.sample(usable, 2)
        while a[2] == b[2]:
            a, b = rng.sample(usable, 2)
        key = f"p|other|{a[0].sitemap_id}|{b[0].sitemap_id}"
        pair_items[key] = {"a": headline_mention(a[0], a[1], a[3]), "b": headline_mention(b[0], b[1], b[3])}
        pair_anchors.append(jp.Anchor(key, "different", "constructed", "other_entity"))
    return items, anchors, pair_items, pair_anchors


# ---------------------------------------------------------------------------------------------- run

def grade(db, task, items: Dict[str, dict], ledger: Ledger, cap_usd: float):
    """(panel, verdicts, incomplete text or "") for `items` on `task`; the panel's dollars go to the ledger."""
    panel, _ = te.panel(task, db)
    original = panel.log_usage

    def log(model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-269: refusing non-eval usage key {model_key!r}")
        ledger.add(task.name, usd)
        original(model_key, inp, out, usd)

    panel.log_usage = log
    # every started item may still finish: stop early enough that they cannot pass the cap
    stop_at = max(0.0, panel.spent + (cap_usd - ledger.total()) - WORKERS * 0.005)
    verdicts, unjudged, stopped = te.judge_all_parallel(panel, items, stop_at, WORKERS)
    why = ""
    if unjudged or stopped or len(verdicts) < len(items):
        why = f"{task.name}: {len(verdicts)}/{len(items)} judged ({len(unjudged)} unjudged" \
              f"{', stopped: ' + stopped if stopped else ''})"
    return panel, verdicts, why


def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-269: a one-call event-mention extractor per article.")
    parser.add_argument("--dev-a", action="store_true", help="tuning on dev A: prints, never gates")
    parser.add_argument("--dev-b", action="store_true", help="the bar on dev B (seed 20261205), prompt frozen")
    parser.add_argument("-n", type=int, default=40, help="--dev-a: articles (mentions and pairs graded: n each)")
    args = parser.parse_args()
    if args.dev_a == args.dev_b:
        raise SystemExit("pass exactly one of --dev-a, --dev-b")
    with te.exclusive_run(f"r14_{'dev_b' if args.dev_b else 'dev_a'}"):
        return run(args)


def run(args) -> int:
    bar = args.dev_b
    draw = "dev_b" if bar else "dev_a"

    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from newscrawler.core import judge_panel as jp
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    script = te.panel_script()
    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    if not api_key:
        raise SystemExit("SYS-269 needs OPENAI_API_KEY (SumoPod)")

    db = te.client()
    dev_a_rows, dev_a_entity_of, dev_a_names = load_pool(db, te.dev_entities())
    if bar:
        if not os.path.exists(DEV_B_ENTITIES):
            raise SystemExit(f"no dev B draw at {DEV_B_ENTITIES} (SYS-257)")
        rows_by_id, entity_of, _ = load_pool(db, json.load(open(DEV_B_ENTITIES, encoding="utf-8"))["entities"])
        shared = set(rows_by_id) & set(dev_a_rows)      # central to an entity of each draw: dev A tuned on it
        rows_by_id = {k: v for k, v in rows_by_id.items() if k not in shared}
        print(f"left out {len(shared)} dev B articles that are also dev A's", flush=True)
    else:
        rows_by_id, entity_of = dev_a_rows, dev_a_entity_of
    n_articles = N_ARTICLES if bar else args.n
    sample_ids = random.Random(SEED).sample(sorted(rows_by_id), min(n_articles, len(rows_by_id)))
    rows = [rows_by_id[s] for s in sorted(sample_ids)]
    print(f"{draw}: {len(rows_by_id)} central articles with a body, {len(rows)} sampled (seed {SEED}), "
          f"prompt {PROMPT_ID}", flush=True)

    os.makedirs(te.OUT_DIR, exist_ok=True)
    ledger = Ledger(os.path.join(te.OUT_DIR, f"r14_spend_{draw}.jsonl"))
    cache = ReplyCache(os.path.join(te.OUT_DIR, f"r14_extract_cache_{draw}.jsonl"))
    print(f"resuming with ${ledger.total():.4f} already spent", flush=True)
    usage = SQLAlchemyKnowledgeDataSource(db)
    provider = OpenAICompatProvider(script.GLM_JUDGE, api_key, OPENAI_BASE_URL, timeout_s=TIMEOUT_S,
                                    max_tokens=MAX_TOKENS, reasoning_effort=EFFORT)

    result = extract_all(rows, provider, cache, ledger, usage, MAX_USD)
    stats = extraction_stats(rows_by_id, result["by_sid"])
    incomplete: List[str] = list(result["failures"])
    print(f"AC1: {stats['parsed']}/{stats['articles']} replies parse ({stats['parse_rate']:.3f}, bar >= {MIN_PARSE}); "
          f"{stats['verbatim']}/{stats['mentions']} quotes verbatim ({stats['verbatim_rate']:.3f}, reported, not "
          f"gated); mentions per article p50 {stats['mentions_p50']:.1f}, p95 {stats['mentions_p95']:.1f}",
          flush=True)
    print(f"     cost ${stats['usd_per_article']:.6f} per article ({stats['tokens_in_mean']:.0f} in, "
          f"{stats['tokens_out_mean']:.0f} out tokens) = ${stats['usd_per_day']:.4f} for {DAILY_ARTICLES} articles a day "
          f"(bar <= ${MAX_DAILY_USD:.2f})", flush=True)

    # AC2 and AC3: the samples
    mentions = stats.pop("_mentions")
    rng = random.Random(SEED)
    n_m, n_p = (N_MENTIONS, N_PAIRS) if bar else (args.n, args.n)
    mention_sample = rng.sample(mentions, min(n_m, len(mentions)))
    by_article: Dict[int, List[Tuple[int, dict]]] = {}
    for s, i, m in mentions:
        by_article.setdefault(s, []).append((i, m))
    all_pairs = [(s, a, b) for s, ms in sorted(by_article.items()) for k, a in enumerate(ms) for b in ms[k + 1:]]
    pair_sample = rng.sample(all_pairs, min(n_p, len(all_pairs)))
    if bar and len(mention_sample) < N_MENTIONS:
        incomplete.append(f"only {len(mention_sample)} mentions (need {N_MENTIONS})")
    if bar and len(pair_sample) < MIN_PAIRS:
        incomplete.append(f"only {len(pair_sample)} within-article pairs (need >= {MIN_PAIRS})")
    print(f"{len(mentions)} mentions, {len(all_pairs)} within-article pairs; grading {len(mention_sample)} mentions "
          f"and {len(pair_sample)} pairs", flush=True)

    m_items = {mention_key(s, i, m): article_item(rows_by_id[s], m) for s, i, m in mention_sample}
    p_items = {pair_key(s, a, b): {"a": a[1], "b": b[1]} for s, a, b in pair_sample}
    anchor_ids = random.Random(SEED + 1).sample(sorted(dev_a_rows), min(ANCHOR_ARTICLES, len(dev_a_rows)))
    anchor_run = extract_all([dev_a_rows[x] for x in sorted(anchor_ids)], provider, cache, ledger, usage, MAX_USD)
    incomplete += anchor_run["failures"]
    extracted = {x: r["mentions"] for x, r in anchor_run["by_sid"].items() if r["mentions"]}
    cal_items, cal_anchors, cal_pair_items, cal_pair_anchors = build_anchors(dev_a_rows, dev_a_entity_of,
                                                                             dev_a_names, SEED, extracted)
    print("anchors: " + ", ".join(f"{r} {sum(a.rule == r for a in cal_anchors + cal_pair_anchors)}"
                                  for r in sorted({a.rule for a in cal_anchors + cal_pair_anchors})), flush=True)
    report = {"draw": draw, "seed": SEED, "prompt": PROMPT_ID, "extractor": provider.name,
              "extraction": {k: v for k, v in stats.items()}, "mention_samples": [], "pair_samples": []}

    ok_ac3 = False
    for task, items, extra_items, anchors in ((jp.MENTION, m_items, cal_items, cal_anchors),
                                              (jp.MENTION_PAIR, p_items, cal_pair_items, cal_pair_anchors)):
        panel, verdicts, why = grade(db, task, {**items, **extra_items}, ledger, MAX_USD)
        if why:
            incomplete.append(why)
            continue
        cal = jp.report_calibration(task, verdicts, anchors)
        calibrated = jp.calibrated(cal, task)
        if bar and not calibrated:
            incomplete.append(f"{task.name}: panel uncalibrated ({jp.calibration_text(task, cal)})")
        got = [verdicts[k] for k in items]
        n = len(got)
        if task is jp.MENTION:
            k = sum(v.label == "real" for v in got)
            lb = 1 - jp.wilson_upper(n - k, n)
            print(f"AC2: {k}/{n} real ({k / n:.3f}), one-sided 95% Wilson lower bound {lb:.3f} (reported, not gated)"
                  f"{'' if calibrated or not bar else ' (UNCALIBRATED)'}", flush=True)
            report["calibration_mention"] = jp.calibration_text(task, cal)
            report["ac2"] = {"real": k, "n": n, "lower": lb, "labels": {l: sum(v.label == l for v in got)
                                                                       for l in ("real", "wrong")}}
            report["mention_samples"] = [{"key": key, "label": verdicts[key].label, "reason": verdicts[key].reason,
                                          "mention": items[key]["mention"], "headline": items[key]["headline"]}
                                         for key in items]
        else:
            k = sum(v.label == "same" for v in got)
            ub = jp.wilson_upper(k, n)
            not_diff = sum(v.label != "different" for v in got)
            ok_ac3 = calibrated and n >= (MIN_PAIRS if bar else 1) and ub <= MAX_SAME_UB
            print(f"AC3: {k}/{n} same ({k / n:.3f}), one-sided 95% Wilson upper bound {ub:.3f}, bar <= {MAX_SAME_UB}; "
                  f"not unanimously different {not_diff}/{n}{'' if calibrated or not bar else ' (UNCALIBRATED)'}",
                  flush=True)
            report["calibration_mention_pair"] = jp.calibration_text(task, cal)
            report["ac3"] = {"same": k, "n": n, "upper": ub, "not_unanimously_different": not_diff}
            report["pair_samples"] = [{"key": key, "label": verdicts[key].label, "reason": verdicts[key].reason,
                                       **items[key]} for key in items]

    spend = ledger.total()
    ac1 = ac1_gate(stats, spend)
    passed = bar and ac1 and ok_ac3 and not incomplete
    report.update({"spend_usd": round(spend, 6), "incomplete": incomplete, "ac1": ac1, "passed": passed})
    path = te.write_report(f"r14_mentions_{draw}.json", report)
    print(f"spend ${spend:.4f} over every run (<= ${MAX_USD:.2f}); usage eval: only; wrote {path}", flush=True)
    for line in incomplete:
        print(f"INCOMPLETE {line}", flush=True)
    if not bar:
        print("dev A tuning: nothing gated", flush=True)
        return 0
    print("PASS" if passed else "FAIL", flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
