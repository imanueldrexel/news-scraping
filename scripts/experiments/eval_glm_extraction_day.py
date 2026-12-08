"""SYS-246 (#531): Read-only full-day replay of glm-5.3-flash vs stored DeepSeek knowledge extraction.

    venv\\Scripts\\python.exe scripts/experiments/eval_glm_extraction_day.py --date 2026-11-23 --limit 50
    venv\\Scripts\\python.exe scripts/experiments/eval_glm_extraction_day.py --date 2026-11-23

Reads extracted articles, DB mentions, aliases, and listed-company anchors under `SET TRANSACTION READ ONLY`.
Writes nothing to production tables (`articles`, `entities`, `entity_mentions`); logs live API spend only
under `eval:glm-5.3-flash`, capped at `MAX_USD` ($1.00; $0.05 for `--limit <= 50` smoke draws).
"""
import argparse
import hashlib
import json
import os
import random
import statistics
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from newscrawler.core.comentions import is_initials_only
from newscrawler.core.entity_normalizer import EntityNormalizer
from newscrawler.core.entity_resolution import normalise_org, resolve as resolve_ticker
from newscrawler.core.extraction_provider import (
    OpenAICompatProvider,
    ProviderQuotaExhausted,
    ProviderTransientError,
)
from newscrawler.core.filter_rubric import TOPICS_FINANCE
from newscrawler.core.judge_panel import JUDGE_PRICE_PER_M
from newscrawler.core.knowledge_extractor import EVENT_TYPES, build_prompt, parse_extraction

MODEL = "glm-5.3-flash"
REASONING_EFFORT = "low"            # OPS-56: "none" causes runaway reasoning cuts on GLM; "low" bounds it
USAGE_API_NAME = f"eval:{MODEL}"
MAX_USD = 1.00
SMOKE_MAX_USD = 0.05
OUT_DIR = os.path.join(ROOT, "reports", "glm_extraction_eval")
ENTITY_TYPES = ("PERSON", "ORGANIZATION", "LOCATION")
SYS246_PROMPT_HASH = "0d7217b8"


def prompt_hash() -> str:
    """Short hash of production _PROMPT_TEMPLATE so prompt changes never overwrite SYS-246's cache."""
    from newscrawler.core.knowledge_extractor import _PROMPT_TEMPLATE
    return hashlib.sha256(_PROMPT_TEMPLATE.encode("utf-8")).hexdigest()[:8]


def cache_path_for(target_date: str, ph: Optional[str] = None) -> str:
    ph = ph or prompt_hash()
    if ph == SYS246_PROMPT_HASH:
        return os.path.join(OUT_DIR, f"{target_date}_cache.jsonl")
    return os.path.join(OUT_DIR, f"{target_date}_{ph}_cache.jsonl")

PRICE_IN_PER_M, PRICE_OUT_PER_M = JUDGE_PRICE_PER_M[MODEL]

# Go / No-Go bars frozen in SYS-246 (#531) AC3
BARS = {
    "parse_failure_rate": ("<=", 0.01),
    "cut_rate": ("<=", 0.005),
    "pooled_f1": (">=", 0.85),
    "finance_pooled_f1": (">=", 0.85),
    "ticker_f1": (">=", 0.90),
    "closed_event_type_rate": (">=", 0.99),
    "outlet_leakage_rate": ("<=", 0.01),
    "cost_per_1k_usd": ("<=", 0.16),
}

# Publishing outlets / news wires forbidden by _PROMPT_TEMPLATE (SYS-76)
_OUTLET_NAMES = frozenset({
    "kompas", "kompascom", "kompas com", "kontan", "kontan co id", "detik", "detikcom", "detik com",
    "detikfinance", "detiknews", "cnbc indonesia", "antara", "antaranews", "lkbn antara",
    "tribunnews", "tribunnews com", "liputan6", "liputan6 com", "beritasatu", "beritasatu com",
    "jpnn", "jpnn com", "bisnis com", "bisnis indonesia", "cnn indonesia", "tempo", "tempo co",
    "suara com", "merdeka com", "viva", "viva co id", "okezone", "okezone com", "sindonews",
    "media indonesia", "mediaindonesia", "pikiran rakyat", "tvonenews", "republika", "republika co id",
    "idn times", "katadata", "katadata co id", "kumparan", "tirto", "tirto id", "warta ekonomi",
    "idx channel", "idxchannel", "inews", "inews id", "bloomberg technoz", "investor id",
    "investor daily", "rm id", "jawapos", "jawa pos", "metrotvnews", "akurat co", "reuters", "afp",
})


def glm_cost_usd(input_tokens: int, output_tokens: int) -> float:
    return (input_tokens * PRICE_IN_PER_M + output_tokens * PRICE_OUT_PER_M) / 1_000_000


def build_glm_provider(api_key: Optional[str] = None, base_url: Optional[str] = None,
                       client=None) -> OpenAICompatProvider:
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL
    key = api_key if api_key is not None else (os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY)
    url = base_url if base_url is not None else (os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL)
    if client is None and not key:
        raise SystemExit("SYS-246 requires OPENAI_API_KEY for SumoPod")
    return OpenAICompatProvider(MODEL, key or "", url, client=client, reasoning_effort=REASONING_EFFORT)


# ── Read-only production-equivalent entity resolution ────────────────────────

class Resolver:
    """Read-only mirror of KnowledgeExtractor entity resolution (normalizer, aliases, org/ticker anchors)."""

    def __init__(self, alias_map: Dict[str, int], anchors: Dict[str, str], ticker_entities: Dict[str, int],
                 org_names: Dict[str, int], entities_by_type_norm: Dict[Tuple[str, str], int],
                 entity_tickers: Dict[int, str], entity_labels: Optional[Dict[int, str]] = None):
        self.normalizer = EntityNormalizer()
        self.alias_map = alias_map
        self.anchors = anchors
        self.ticker_entities = ticker_entities
        self.org_names = org_names
        self.entities_by_type_norm = entities_by_type_norm
        self.entity_tickers = entity_tickers
        self.entity_labels = entity_labels or {}

    def _person_key(self, name: str, full_names: List[str]) -> str:
        word = self.normalizer.normalize(name)
        if len(word.split()) == 1:
            holders = {self._resolve_person_one(full) for full in full_names
                       if word in self.normalizer.normalize(full).split()}
            if len(holders) == 1:
                return holders.pop()
        return self._resolve_person_one(name)

    def _resolve_person_one(self, name: str) -> str:
        eid = self.normalizer.resolve_alias(name, self.alias_map)
        if eid is not None:
            return f"id:{eid}"
        norm = self.normalizer.normalize(name)
        eid = self.entities_by_type_norm.get(("PERSON", norm))
        return f"id:{eid}" if eid is not None else f"name:{norm}"

    def _resolve_org_one(self, name: str, org: dict) -> Tuple[str, Optional[str]]:
        eid = self.normalizer.resolve_alias(name, self.alias_map)
        if eid is not None:
            tkr = self.entity_tickers.get(eid) or resolve_ticker(name, org.get("ticker"), self.anchors).ticker
            return f"id:{eid}", tkr
        tkr = resolve_ticker(name, org.get("ticker"), self.anchors).ticker
        key = normalise_org(name)
        eid = self.ticker_entities.get(tkr) if tkr else self.org_names.get(key)
        if eid is not None:
            return f"id:{eid}", tkr or self.entity_tickers.get(eid)
        norm = self.normalizer.normalize(name)
        eid = self.entities_by_type_norm.get(("ORGANIZATION", norm))
        if eid is not None:
            return f"id:{eid}", tkr or self.entity_tickers.get(eid)
        return f"org:{key or norm}", tkr

    def _resolve_loc_one(self, name: str) -> str:
        eid = self.normalizer.resolve_alias(name, self.alias_map)
        if eid is not None:
            return f"id:{eid}"
        norm = self.normalizer.normalize(name)
        eid = self.entities_by_type_norm.get(("LOCATION", norm))
        return f"id:{eid}" if eid is not None else f"name:{norm}"

    def resolve_extraction(self, parsed: dict) -> Tuple[Dict[str, Set[str]], Set[str], int]:
        """Return ({PERSON/ORGANIZATION/LOCATION: set of resolved keys}, set of IDX tickers, initials_skipped)."""
        out: Dict[str, Set[str]] = {t: set() for t in ENTITY_TYPES}
        tickers: Set[str] = set()
        initials = 0

        persons = [p for p in (parsed.get("persons") or []) if isinstance(p, dict)]
        p_names = [str(p.get("name") or "").strip() for p in persons]
        full_names = [n for n in p_names if len(self.normalizer.normalize(n).split()) > 1]
        for name in p_names:
            if not name:
                continue
            if is_initials_only(name):
                initials += 1
                continue
            out["PERSON"].add(self._person_key(name, full_names))

        for org in (parsed.get("organizations") or []):
            if not isinstance(org, dict):
                continue
            name = str(org.get("name") or "").strip()
            if not name:
                continue
            key, tkr = self._resolve_org_one(name, org)
            out["ORGANIZATION"].add(key)
            if tkr:
                tickers.add(tkr)

        for loc in (parsed.get("locations") or []):
            if not isinstance(loc, dict):
                continue
            name = str(loc.get("name") or "").strip()
            if not name:
                continue
            out["LOCATION"].add(self._resolve_loc_one(name))

        return out, tickers, initials

    def label_for(self, key: str) -> str:
        if key.startswith("id:"):
            eid = int(key[3:])
            return self.entity_labels.get(eid, key)
        return key.split(":", 1)[-1]


def load_day_data(db_client, target_date: str) -> Tuple[List[dict], Resolver]:
    """Load one day's DeepSeek-extracted articles, DB mentions, and resolution maps under READ ONLY."""
    from sqlalchemy import text
    posted_int = int(datetime.strptime(target_date, "%Y-%m-%d").strftime("%Y%m%d"))
    with db_client.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        article_rows = session.execute(text("""
            SELECT a.articles_id, a.sitemap_id, a.topic, s.sources, s.headline, a.extracted_text
            FROM articles a
            JOIN sitemaps s USING (sitemap_id)
            WHERE s.posted_at = :posted_at AND a.knowledge_extracted = 1
            ORDER BY a.articles_id ASC
        """), {"posted_at": posted_int}).fetchall()

        mention_rows = session.execute(text("""
            SELECT em.article_id, em.entity_id, e.entity_type, e.name, e.normalized_name,
                   e.ticker, e.subtype, em.event_type
            FROM entity_mentions em
            JOIN entities e ON e.entity_id = em.entity_id
            JOIN articles a ON a.articles_id = em.article_id
            JOIN sitemaps s ON s.sitemap_id = a.sitemap_id
            WHERE s.posted_at = :posted_at AND a.knowledge_extracted = 1
        """), {"posted_at": posted_int}).fetchall()

        alias_rows = session.execute(text("SELECT normalized_alias, entity_id FROM entity_aliases")).fetchall()
        anchor_rows = session.execute(text("SELECT normalized_alias, ticker FROM listed_company_aliases")).fetchall()
        ticker_rows = session.execute(text("""
            SELECT DISTINCT ON (ticker) ticker, entity_id FROM entities
            WHERE entity_type = 'ORGANIZATION' AND ticker IS NOT NULL
            ORDER BY ticker, mention_count DESC, entity_id
        """)).fetchall()
        entity_rows = session.execute(text("""
            SELECT entity_id, entity_type, name, normalized_name, ticker
            FROM entities
            ORDER BY entity_id ASC
        """)).fetchall()

    mentions_by_article: Dict[int, List[dict]] = {}
    for m in mention_rows:
        mentions_by_article.setdefault(m.article_id, []).append({
            "entity_id": m.entity_id,
            "entity_type": m.entity_type,
            "name": m.name,
            "normalized_name": m.normalized_name,
            "ticker": m.ticker,
            "subtype": m.subtype,
            "event_type": m.event_type,
        })

    articles = [{
        "article_id": r.articles_id,
        "sitemap_id": r.sitemap_id,
        "topic": r.topic or "unknown",
        "source": r.sources or "",
        "headline": r.headline or "",
        "extracted_text": r.extracted_text or "",
        "db_mentions": mentions_by_article.get(r.articles_id, []),
    } for r in article_rows]

    alias_map = {r.normalized_alias: r.entity_id for r in alias_rows}
    anchors = {r.normalized_alias: r.ticker for r in anchor_rows}
    ticker_entities = {r.ticker: r.entity_id for r in ticker_rows}
    org_names: Dict[str, int] = {}
    entities_by_type_norm: Dict[Tuple[str, str], int] = {}
    entity_tickers: Dict[int, str] = {}
    entity_labels: Dict[int, str] = {}
    for e in entity_rows:
        entity_labels[e.entity_id] = e.name
        if e.ticker:
            entity_tickers[e.entity_id] = e.ticker
        if e.normalized_name:
            entities_by_type_norm.setdefault((e.entity_type, e.normalized_name), e.entity_id)
        if e.entity_type == "ORGANIZATION" and e.name:
            k = normalise_org(e.name)
            if k:
                org_names.setdefault(k, e.entity_id)

    resolver = Resolver(alias_map, anchors, ticker_entities, org_names, entities_by_type_norm,
                        entity_tickers, entity_labels)
    return articles, resolver


def select_articles(articles: Sequence[dict], limit: int, seed: int = 246) -> List[dict]:
    """Full list when limit <= 0 or >= len; else deterministic topic-stratified sample."""
    if not limit or limit >= len(articles):
        return list(articles)
    by_topic: Dict[str, List[dict]] = {}
    for a in articles:
        by_topic.setdefault(a.get("topic") or "unknown", []).append(a)
    rng = random.Random(seed)
    pools = {t: rng.sample(rows, len(rows)) for t, rows in sorted(by_topic.items())}
    picked: List[dict] = []
    while len(picked) < limit and any(pools.values()):
        for t in list(pools):
            if pools[t] and len(picked) < limit:
                picked.append(pools[t].pop())
    return picked


# ── Cached live runner with hard spend cap ───────────────────────────────────

def load_cache(cache_path: str) -> Dict[int, dict]:
    cache: Dict[int, dict] = {}
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec.get("error_kind") is None:
                    cache[int(rec["article_id"])] = rec
    return cache


def run_eval(articles: Sequence[dict], provider, cache_path: str, max_usd: float,
             log_usage: Optional[Callable[[str, int, int, float], None]] = None,
             workers: int = 8, progress_every: int = 100) -> dict:
    """Run provider over uncached articles with resumable JSONL cache and hard `max_usd` cap."""
    cache = load_cache(cache_path)
    todo = [a for a in articles if int(a["article_id"]) not in cache]
    os.makedirs(os.path.dirname(os.path.abspath(cache_path)), exist_ok=True)

    lock = threading.Lock()
    state = {"new_spend": 0.0, "new_calls": 0, "stopped": None, "done": 0}
    results: Dict[int, dict] = {int(a["article_id"]): cache[int(a["article_id"])]
                                for a in articles if int(a["article_id"]) in cache}
    started_all = time.monotonic()

    def _one(article: dict) -> Optional[dict]:
        with lock:
            if state["stopped"] is not None:
                return None
            if state["new_spend"] >= max_usd:
                state["stopped"] = "budget_cap"
                return None
        t0 = time.monotonic()
        aid = int(article["article_id"])
        rec = {
            "article_id": aid,
            "topic": article.get("topic") or "unknown",
            "model": provider.name,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_usd": 0.0,
            "cut_at": None,
            "no_text": False,
            "parsed": None,
            "error": None,
            "error_kind": None,
            "latency_s": 0.0,
        }
        try:
            comp = provider.complete(build_prompt(article["extracted_text"]))
            rec["input_tokens"] = comp.input_tokens
            rec["output_tokens"] = comp.output_tokens
            rec["cost_usd"] = round(glm_cost_usd(comp.input_tokens, comp.output_tokens), 8)
            rec["cut_at"] = comp.cut_at
            rec["no_text"] = comp.text is None
            rec["parsed"] = parse_extraction(comp.text)
        except ProviderQuotaExhausted as e:
            rec["error"], rec["error_kind"] = str(e)[:300], "quota"
            with lock:
                state["stopped"] = "quota"
        except ProviderTransientError as e:
            rec["error"], rec["error_kind"] = str(e)[:300], "transient"
        rec["latency_s"] = round(time.monotonic() - t0, 3)

        with lock:
            if rec["error_kind"] is None:
                state["new_spend"] += rec["cost_usd"]
                state["new_calls"] += 1
                if log_usage is not None:
                    log_usage(USAGE_API_NAME, rec["input_tokens"], rec["output_tokens"], rec["cost_usd"])
                with open(cache_path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                if state["new_spend"] >= max_usd and state["stopped"] is None:
                    state["stopped"] = "budget_cap"
            results[aid] = rec
            state["done"] += 1
            if progress_every and (state["done"] % progress_every == 0 or state["done"] == len(todo)):
                print(f"  progress {state['done']}/{len(todo)} uncached "
                      f"(cached {len(articles) - len(todo)}, new_spend ${state['new_spend']:.4f}, "
                      f"wall {time.monotonic() - started_all:.0f}s)", flush=True)
        return rec

    if todo:
        if workers <= 1:
            for a in todo:
                if _one(a) is None and state["stopped"] is not None:
                    break
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futs = [pool.submit(_one, a) for a in todo]
                for fut in as_completed(futs):
                    fut.result()

    return {
        "records": results,
        "cached_hits": len(articles) - len(todo),
        "new_calls": state["new_calls"],
        "new_spend_usd": round(state["new_spend"], 6),
        "wall_s": round(time.monotonic() - started_all, 2),
        "stopped": state["stopped"],
    }


# ── Scoring & Go / No-Go evaluation ──────────────────────────────────────────

def _prf(tp: int, fp: int, fn: int) -> dict:
    if tp == 0 and fp == 0 and fn == 0:
        return {"tp": 0, "fp": 0, "fn": 0, "precision": 0.0, "recall": 0.0, "f1": 0.0}
    p = tp / (tp + fp) if (tp + fp) else 1.0
    r = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * p * r / (p + r)) if (p + r) else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4)}


def has_outlet_leakage(parsed: Optional[dict]) -> bool:
    if not parsed:
        return False
    norm = EntityNormalizer().normalize
    for field in ("organizations", "persons"):
        for item in (parsed.get(field) or []):
            if not isinstance(item, dict):
                continue
            n = norm(str(item.get("name") or "")).replace(".", " ")
            n = " ".join(n.split())
            if n in _OUTLET_NAMES:
                return True
    return False


def _raw_event_in_closed_list(parsed: Optional[dict]) -> bool:
    if not parsed:
        return False
    val = str(parsed.get("event_type") or "").strip().lower().replace(" ", "_").replace("-", "_")
    return val in EVENT_TYPES


def evaluate_gates(metrics: dict) -> dict:
    gates = {}
    all_ok = True
    for key, (op, bar) in BARS.items():
        val = metrics[key]
        passed = (val <= bar) if op == "<=" else (val >= bar)
        all_ok = all_ok and passed
        gates[key] = {"status": "PASS" if passed else "FAIL", "value": round(val, 4), "op": op, "bar": bar}
    gates["all_passed"] = all_ok
    return gates


def score_run(articles: Sequence[dict], records: Dict[int, dict], resolver: Resolver) -> dict:
    n_total = len(articles)
    answered, transient, quota, parse_fail, cuts, empties = 0, 0, 0, 0, 0, 0
    tin, tout, total_cost = 0, 0, 0.0
    latencies: List[float] = []

    overall_counts = {t: [0, 0, 0] for t in ENTITY_TYPES}
    finance_counts = {t: [0, 0, 0] for t in ENTITY_TYPES}
    topic_counts: Dict[str, List[int]] = {}
    ticker_counts = [0, 0, 0]

    closed_ev_ok, ev_agree, ev_compared = 0, 0, 0
    outlet_leaks, initials_skipped = 0, 0
    dropped_counter: Counter = Counter()
    added_counter: Counter = Counter()
    article_diffs: List[dict] = []

    for art in articles:
        aid = int(art["article_id"])
        rec = records.get(aid)
        if rec is None:
            continue
        ek = rec.get("error_kind")
        if ek == "transient":
            transient += 1
            continue
        if ek == "quota":
            quota += 1
            continue

        answered += 1
        tin += int(rec.get("input_tokens") or 0)
        tout += int(rec.get("output_tokens") or 0)
        total_cost += float(rec.get("cost_usd") or 0.0)
        latencies.append(float(rec.get("latency_s") or 0.0))
        if rec.get("cut_at") is not None:
            cuts += 1
        if rec.get("no_text"):
            empties += 1
        parsed = rec.get("parsed")
        if parsed is None:
            parse_fail += 1
            continue

        if has_outlet_leakage(parsed):
            outlet_leaks += 1
        if _raw_event_in_closed_list(parsed):
            closed_ev_ok += 1

        db_mentions = art.get("db_mentions") or []
        db_sets: Dict[str, Set[str]] = {t: set() for t in ENTITY_TYPES}
        db_tickers: Set[str] = set()
        db_ev = None
        for m in db_mentions:
            et = m.get("entity_type")
            if et in db_sets:
                db_sets[et].add(f"id:{m['entity_id']}")
            if et == "ORGANIZATION" and m.get("ticker"):
                db_tickers.add(m["ticker"])
            if not db_ev and m.get("event_type"):
                db_ev = m["event_type"]

        glm_sets, glm_tickers, init_n = resolver.resolve_extraction(parsed)
        initials_skipped += init_n

        if db_ev:
            ev_compared += 1
            glm_ev = str(parsed.get("event_type") or "").strip().lower().replace(" ", "_").replace("-", "_")
            ev_agree += int(glm_ev == db_ev)

        is_fin = (art.get("topic") or "") in TOPICS_FINANCE
        tc = topic_counts.setdefault(art.get("topic") or "unknown", [0, 0, 0])
        art_tp = art_fp = art_fn = 0
        art_drop, art_add = [], []

        for t in ENTITY_TYPES:
            ref_s, cand_s = db_sets[t], glm_sets[t]
            tp, fp, fn = len(ref_s & cand_s), len(cand_s - ref_s), len(ref_s - cand_s)
            overall_counts[t][0] += tp
            overall_counts[t][1] += fp
            overall_counts[t][2] += fn
            if is_fin:
                finance_counts[t][0] += tp
                finance_counts[t][1] += fp
                finance_counts[t][2] += fn
            tc[0] += tp
            tc[1] += fp
            tc[2] += fn
            art_tp += tp
            art_fp += fp
            art_fn += fn
            for k in ref_s - cand_s:
                lbl = f"{t}:{resolver.label_for(k)}"
                dropped_counter[lbl] += 1
                art_drop.append(lbl)
            for k in cand_s - ref_s:
                lbl = f"{t}:{resolver.label_for(k)}"
                added_counter[lbl] += 1
                art_add.append(lbl)

        ticker_counts[0] += len(db_tickers & glm_tickers)
        ticker_counts[1] += len(glm_tickers - db_tickers)
        ticker_counts[2] += len(db_tickers - glm_tickers)

        if art_fp or art_fn:
            af1 = _prf(art_tp, art_fp, art_fn)["f1"]
            article_diffs.append({
                "article_id": aid,
                "topic": art.get("topic"),
                "headline": (art.get("headline") or "")[:100],
                "f1": af1,
                "dropped": sorted(art_drop)[:8],
                "added": sorted(art_add)[:8],
            })

    parsed_ok = max(0, answered - parse_fail)
    overall = {t: _prf(*overall_counts[t]) for t in ENTITY_TYPES}
    overall["pooled"] = _prf(*(sum(overall_counts[t][i] for t in ENTITY_TYPES) for i in range(3)))
    finance = {t: _prf(*finance_counts[t]) for t in ENTITY_TYPES}
    finance["pooled"] = _prf(*(sum(finance_counts[t][i] for t in ENTITY_TYPES) for i in range(3)))
    tickers = _prf(*ticker_counts)

    lat_sorted = sorted(latencies) or [0.0]
    p50 = round(statistics.median(lat_sorted), 3)
    p95 = round(lat_sorted[int(0.95 * (len(lat_sorted) - 1))], 3)
    cost_per_1k = (total_cost / max(1, answered)) * 1000.0
    parse_rate = parse_fail / max(1, answered)
    cut_rate = cuts / max(1, answered)
    closed_rate = closed_ev_ok / max(1, parsed_ok)
    outlet_rate = outlet_leaks / max(1, parsed_ok)

    gates = evaluate_gates({
        "parse_failure_rate": parse_rate,
        "cut_rate": cut_rate,
        "pooled_f1": overall["pooled"]["f1"],
        "finance_pooled_f1": finance["pooled"]["f1"],
        "ticker_f1": tickers["f1"],
        "closed_event_type_rate": closed_rate,
        "outlet_leakage_rate": outlet_rate,
        "cost_per_1k_usd": cost_per_1k,
    })

    article_diffs.sort(key=lambda d: (d["f1"], -(len(d["dropped"]) + len(d["added"])), d["article_id"]))

    return {
        "counts": {
            "total": n_total,
            "answered": answered,
            "parsed_ok": parsed_ok,
            "parse_failures": parse_fail,
            "parse_failure_rate": round(parse_rate, 4),
            "cut_at_max_tokens": cuts,
            "cut_rate": round(cut_rate, 4),
            "empty_replies": empties,
            "transient_errors": transient,
            "quota_errors": quota,
            "initials_skipped": initials_skipped,
        },
        "tokens_and_cost": {
            "input_tokens": tin,
            "output_tokens": tout,
            "avg_input_tokens": round(tin / max(1, answered), 1),
            "avg_output_tokens": round(tout / max(1, answered), 1),
            "total_cost_usd": round(total_cost, 6),
            "cost_per_1k_usd": round(cost_per_1k, 4),
            "latency_p50_s": p50,
            "latency_p95_s": p95,
        },
        "overall": overall,
        "finance": finance,
        "by_topic": {t: _prf(*c) for t, c in sorted(topic_counts.items())},
        "tickers": tickers,
        "event_type": {
            "closed_list_ok": closed_ev_ok,
            "closed_list_rate": round(closed_rate, 4),
            "agreement_ok": ev_agree,
            "agreement_n": ev_compared,
            "agreement_rate": round(ev_agree / max(1, ev_compared), 4),
        },
        "outlet_leakage": {
            "count": outlet_leaks,
            "rate": round(outlet_rate, 4),
        },
        "top_dropped": dropped_counter.most_common(20),
        "top_added": added_counter.most_common(20),
        "worst_articles": article_diffs[:15],
        "gates": gates,
    }


def print_summary(target_date: str, limit: int, run_meta: dict, report: dict) -> None:
    c, tc, ov, fn, tk, ev, ol = (
        report["counts"], report["tokens_and_cost"], report["overall"], report["finance"],
        report["tickers"], report["event_type"], report["outlet_leakage"],
    )
    tag = f"smoke limit={limit}" if limit else "full day"
    print(f"\n=== SYS-246 GLM Extraction Replay ({target_date}, {tag}) ===")
    print(f"model: {MODEL} (reasoning_effort={REASONING_EFFORT})  cached={run_meta['cached_hits']}  "
          f"new_calls={run_meta['new_calls']}  new_spend=${run_meta['new_spend_usd']:.4f}  "
          f"stopped={run_meta['stopped']}")
    print(f"answered: {c['answered']}/{c['total']}  parse_fail={c['parse_failures']} ({c['parse_failure_rate']:.2%})  "
          f"cut={c['cut_at_max_tokens']} ({c['cut_rate']:.2%})  empty={c['empty_replies']}  "
          f"transient={c['transient_errors']}  quota={c['quota_errors']}  initials_skipped={c['initials_skipped']}")
    print(f"tokens: {tc['input_tokens']} in / {tc['output_tokens']} out  "
          f"(avg {tc['avg_input_tokens']:.0f} / {tc['avg_output_tokens']:.0f})  "
          f"latency p50={tc['latency_p50_s']:.2f}s p95={tc['latency_p95_s']:.2f}s")
    print(f"cost: total=${tc['total_cost_usd']:.4f}  per_1k=${tc['cost_per_1k_usd']:.4f}")
    print("\nResolved Entity F1 vs DB (DeepSeek):")
    print(f"  {'subset/type':<22}{'P':>8}{'R':>8}{'F1':>8}{'TP':>7}{'FP':>7}{'FN':>7}")
    for t in ENTITY_TYPES + ("pooled",):
        m = ov[t]
        print(f"  {t:<22}{m['precision']:>8.3f}{m['recall']:>8.3f}{m['f1']:>8.3f}{m['tp']:>7}{m['fp']:>7}{m['fn']:>7}")
    m = fn["pooled"]
    print(f"  {'finance:pooled':<22}{m['precision']:>8.3f}{m['recall']:>8.3f}{m['f1']:>8.3f}{m['tp']:>7}{m['fp']:>7}{m['fn']:>7}")
    print(f"  {'idx_tickers':<22}{tk['precision']:>8.3f}{tk['recall']:>8.3f}{tk['f1']:>8.3f}{tk['tp']:>7}{tk['fp']:>7}{tk['fn']:>7}")
    print(f"\nevent_type: closed_list={ev['closed_list_ok']}/{c['parsed_ok']} ({ev['closed_list_rate']:.2%})  "
          f"agreement={ev['agreement_ok']}/{ev['agreement_n']} ({ev['agreement_rate']:.2%})")
    print(f"outlet_leakage: {ol['count']}/{c['parsed_ok']} ({ol['rate']:.2%})")
    print("\n=== GO / NO-GO GATES ===")
    for k, g in report["gates"].items():
        if k == "all_passed":
            continue
        print(f"  {k:<24} {g['status']:<4}  (value={g['value']:.4f} {g['op']} {g['bar']})")
    print(f"  OVERALL: {'PASS' if report['gates']['all_passed'] else 'FAIL'}")


def main(argv=None) -> int:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default="2026-11-23", help="posted_at date YYYY-MM-DD (default: 2026-11-23)")
    ap.add_argument("--limit", type=int, default=0, help="stratified sample size (0 = all extracted articles)")
    ap.add_argument("--workers", type=int, default=10, help="concurrent SumoPod requests")
    ap.add_argument("--seed", type=int, default=246, help="seed for stratified sample when --limit > 0")
    ap.add_argument("--max-usd", type=float, default=None, help="hard spend cap (<= $1.00)")
    ap.add_argument("--no-log-usage", action="store_true", help="skip api_usage_log eval: write")
    args = ap.parse_args(argv)

    cap = args.max_usd if args.max_usd is not None else (SMOKE_MAX_USD if 0 < args.limit <= 50 else MAX_USD)
    if cap > MAX_USD:
        raise SystemExit(f"--max-usd {cap} exceeds hard cap MAX_USD={MAX_USD}")

    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    db = SQLAlchemyClient()
    all_articles, resolver = load_day_data(db, args.date)
    if not all_articles:
        raise SystemExit(f"no extracted articles found for {args.date}")
    articles = select_articles(all_articles, args.limit, args.seed)
    print(f"SYS-246: loaded {len(all_articles)} extracted articles for {args.date}; "
          f"selected {len(articles)} (cap ${cap:.2f}, workers={args.workers})", flush=True)

    provider = build_glm_provider()
    log_usage = None if args.no_log_usage else SQLAlchemyKnowledgeDataSource(db).increment_api_call_count
    ph = prompt_hash()
    cache_path = cache_path_for(args.date, ph)
    run_meta = run_eval(articles, provider, cache_path=cache_path, max_usd=cap,
                        log_usage=log_usage, workers=args.workers)
    report = score_run(articles, run_meta["records"], resolver)
    print_summary(args.date, args.limit, run_meta, report)

    os.makedirs(OUT_DIR, exist_ok=True)
    prefix = args.date if ph == SYS246_PROMPT_HASH else f"{args.date}_{ph}"
    fname = f"{prefix}_smoke_{args.limit}_summary.json" if args.limit else f"{prefix}_summary.json"
    out_path = os.path.join(OUT_DIR, fname)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"date": args.date, "limit": args.limit, "model": MODEL, "reasoning_effort": REASONING_EFFORT,
                   "run": {k: v for k, v in run_meta.items() if k != "records"}, "report": report},
                  f, ensure_ascii=False, indent=2)
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
