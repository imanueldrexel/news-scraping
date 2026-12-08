"""SYS-295 (#608, ADR-037 E4): story-grouping merge precision and duplicate-collapse recall on the Nov 2026 dev window.

    venv\\Scripts\\python.exe scripts/experiments/ticker_e4_stories.py --dev --seed 20261207

Items are the production tagger's `clear_A` (article, ticker) pairs of the 8 fast-lane sources, posted
2026-11-01..2026-11-30 ($0: the verifier's ambiguous band is left out). Two items of one ticker published within
24 h merge when their bodies' MinHash Jaccard is >= core.syndication.JACCARD (0.80) or their stripped titles'
word Jaccard is >= title_tau. The sweep is title_tau in TITLE_TAUS plus MinHash-only (title_tau None).

Draw (frozen to data/ticker_eval/e4_dev_20261207.json; a rerun reuses it, exit 2 rather than overwrite it):
- precision: 200 pairs merged by the loosest config (M; every config's merges are a subset of it);
- recall: 200 of the other within-24 h same-ticker pairs (N).
The strict-AND `ticker_story` panel (frozen guide) judges both. Per config: merge precision with its one-sided
95% Wilson lower bound on the drawn pairs it merges, and recall = merged same-story pairs / all same-story pairs,
weighted by stratum (|M|/200, |N|/200) with a Kish-n_eff Wilson interval. Selected: the highest-recall config with
precision LB >= 0.90 and recall >= 0.70 -> E4 VERDICT: PASS (tau=...) and data/ticker_eval/e4_t4_frozen.json, else
E4 VERDICT: FAIL. Spend (`eval:`) <= $0.50. Read-only on corpus tables; writes only `api_usage_log` rows.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import random
import re
import sys
import threading
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
_THIS_DIR = Path(__file__).resolve().parent
for _p in (str(_THIS_DIR), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ticker_e1 as e1  # noqa: E402  (loads .env)
from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core import syndication  # noqa: E402
from newscrawler.core import ticker_tagger as tg  # noqa: E402
from newscrawler.core.ticker_story_anchors import panel_item  # noqa: E402

WIB = timezone(timedelta(hours=7))
DEV_START, DEV_END = 20261101, 20261130
TITLE_TAUS = (0.30, 0.35, 0.40, 0.45, 0.50, 0.55)
CONFIGS = TITLE_TAUS + (None,)          # None: MinHash-only
MERGE_JACCARD = syndication.JACCARD
MERGE_WINDOW = timedelta(hours=24)      # ADR-037 §3.3
PRECISION_N, RECALL_N = 200, 200
LB_BAR, RECALL_BAR = 0.90, 0.70         # owner, ADR-037 rev 3 V8
MAX_USD = 0.50
DEFAULT_WORKERS = 8

DATA_DIR = REPO_ROOT / "data" / "ticker_eval"
DRAW_PATH = DATA_DIR / "e4_dev_20261207.json"
T4_FROZEN_PATH = DATA_DIR / "e4_t4_frozen.json"
GUIDE_PATH = DATA_DIR / "ticker_story_guide.md"
GUIDE_SHA256 = "ff3c0f3b1eeac75ad659af21eddd8bf6a2227ee4a2a9a33c2a29ccf62506733f"
OUT_DIR = REPO_ROOT / "reports" / "ticker_eval"
CACHE_PATH = OUT_DIR / "e4_dev_cache.jsonl"
SPEND_PATH = OUT_DIR / "e4_dev_spend.jsonl"

STOPWORDS = frozenset("""
yang dan di ke dari untuk pada dengan ini itu akan jadi menjadi dalam atau juga oleh karena sebagai telah sudah
bisa dapat ada tak tidak belum per hingga sampai usai saat kini lagi makin kian masih para terhadap setelah sebelum
jelang bagi soal begini apa kenapa mengapa bagaimana bakal kata se nya pun lho kok sih vs via atas bawah antara
sejak demi agar namun tapi tetapi serta maupun hanya cuma mulai baru segera resmi siap usung kembali
""".split())
BOILERPLATE = frozenset("""
rp rupiah idr usd us dolar dollar triliun miliar juta ribu t m persen pct kuartal kuartalan semester q1 q2 q3 q4
i ii iii iv tahun tahunan bulan pekan minggu hari senin selasa rabu kamis jumat sabtu januari februari maret april mei juni juli agustus september
oktober november desember jan feb mar apr jun jul agu agt sep okt nov des yoy ytd qoq mom tbk pt persero
""".split())
_WORD = re.compile(r"\w+")

Key = Tuple[str, int, int]              # (ticker, earlier sitemap_id, later sitemap_id)


class StoryItem(NamedTuple):
    sitemap_id: int
    source: str
    ticker: str
    published_at: datetime
    headline: str
    body: str
    aliases: Tuple[str, ...] = ()
    company: str = ""


def strip_title_tokens(headline: str, ticker: str, aliases: Sequence[str]) -> Set[str]:
    """The headline's content words: no Indonesian stopword, 4-letter ticker code, company alias, number or
    currency/period word."""
    codes = {c.lower() for c in tg.CODE_RE.findall(headline or "")} | {ticker.lower()}
    text = " " + " ".join(_WORD.findall((headline or "").lower())) + " "
    for alias in sorted({" ".join(_WORD.findall(a.lower())) for a in aliases if a}, key=len, reverse=True):
        if alias:
            text = text.replace(f" {alias} ", " ")
    return {w for w in text.split()
            if w not in codes and w not in STOPWORDS and w not in BOILERPLATE and not any(ch.isdigit() for ch in w)}


def title_jaccard(a: Set[str], b: Set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


_SIGNATURES: Dict[Tuple[int, int], object] = {}
_TOKENS: Dict[Tuple[int, str, int], Set[str]] = {}


def _signature(item: StoryItem):
    key = (item.sitemap_id, hash(item.body))
    if key not in _SIGNATURES:
        _SIGNATURES[key] = syndication._minhash(item.body)
    return _SIGNATURES[key]


def _tokens(item: StoryItem) -> Set[str]:
    key = (item.sitemap_id, item.ticker, hash(item.headline))
    if key not in _TOKENS:
        _TOKENS[key] = strip_title_tokens(item.headline, item.ticker, item.aliases)
    return _TOKENS[key]


def pair_scores(a: StoryItem, b: StoryItem) -> Tuple[float, float]:
    """(body MinHash Jaccard, stripped-title Jaccard)."""
    return _signature(a).jaccard(_signature(b)), title_jaccard(_tokens(a), _tokens(b))


def merges(scores: Tuple[float, float], title_tau: Optional[float]) -> bool:
    body_j, title_j = scores
    return body_j >= MERGE_JACCARD or (title_tau is not None and title_j >= title_tau)


def should_merge(a: StoryItem, b: StoryItem, title_tau: Optional[float]) -> bool:
    """Whether two items of one ticker are one story; never when published more than 24 h apart."""
    if abs(a.published_at - b.published_at) > MERGE_WINDOW:
        return False
    return merges(pair_scores(a, b), title_tau)


def in_dev_window(posted_at: int) -> bool:
    return DEV_START <= int(posted_at) <= DEV_END


# ── draw ──────────────────────────────────────────────────────────────────────

def _draw(pool: Sequence[Key], n: int, seed: int, max_sitemap_id: int) -> List[Key]:
    ordered = sorted({(str(t), int(a), int(b)) for t, a, b in pool if int(b) <= max_sitemap_id})
    return random.Random(seed).sample(ordered, min(n, len(ordered)))


def build_e4_draw(merged_pool: Sequence[Key], unmerged_pool: Sequence[Key], seed: int, max_sitemap_id: int) -> dict:
    p_keys = _draw(merged_pool, PRECISION_N, seed, max_sitemap_id)
    r_keys = _draw(unmerged_pool, RECALL_N, seed + 1, max_sitemap_id)
    return {
        "ticket": "SYS-295", "seed": seed, "window": [DEV_START, DEV_END], "max_sitemap_id": int(max_sitemap_id),
        "configs": [c for c in CONFIGS],
        "precision": {"n": len(p_keys), "pool_size": len({k for k in merged_pool if int(k[2]) <= max_sitemap_id}),
                      "keys": [list(k) for k in p_keys]},
        "recall": {"n": len(r_keys), "pool_size": len({k for k in unmerged_pool if int(k[2]) <= max_sitemap_id}),
                   "keys": [list(k) for k in r_keys]},
    }


def freeze_e4_draw(path: Path, merged_pool, unmerged_pool, seed: int, max_sitemap_id: int,
                   out: Optional[Path] = None) -> dict:
    """Write the frozen draw; exit 2 rather than overwrite `path` unless `out` names the target."""
    target = Path(out) if out is not None else Path(path)
    if out is None and target.exists():
        print(f"SYS-295: refusing to overwrite frozen E4 draw {target} without --out", file=sys.stderr)
        raise SystemExit(2)
    payload = build_e4_draw(merged_pool, unmerged_pool, seed, max_sitemap_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(payload, indent=2) + "\n")
    return payload


def write_t4_frozen(path: Path, selection: dict, meta: dict, out: Optional[Path] = None) -> dict:
    """Freeze the selected config for T4; exit 2 rather than overwrite `path` unless `out` names the target."""
    target = Path(out) if out is not None else Path(path)
    if out is None and target.exists():
        print(f"SYS-295: refusing to overwrite {target} without --out", file=sys.stderr)
        raise SystemExit(2)
    payload = dict(meta, ticket="SYS-295", title_tau=selection["tau"], merge_jaccard=MERGE_JACCARD,
                   window_hours=MERGE_WINDOW.total_seconds() / 3600, stopwords=sorted(STOPWORDS),
                   boilerplate=sorted(BOILERPLATE), result=selection)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(payload, indent=2) + "\n")
    return payload


# ── scoring ───────────────────────────────────────────────────────────────────

def score_config(precision_keys: Sequence[Key], recall_keys: Sequence[Key], merged: Set[Key],
                 verdicts: Dict[Key, str], pop_merged: int, pop_unmerged: int) -> dict:
    """Merge precision on the drawn merged pairs this config merges, and stratum-weighted recall."""
    judged = [k for k in precision_keys if k in merged]
    failures = sum(verdicts[k] != "same" for k in judged)
    n = len(judged)
    precision = (n - failures) / n if n else 0.0
    w_m = pop_merged / len(precision_keys) if precision_keys else 0.0
    w_n = pop_unmerged / len(recall_keys) if recall_keys else 0.0
    same_m = [k for k in precision_keys if verdicts[k] == "same"]
    caught = sum(k in merged for k in same_m)
    missed_m = len(same_m) - caught
    same_n = sum(verdicts[k] == "same" for k in recall_keys)
    est_caught, est_all = caught * w_m, (caught + missed_m) * w_m + same_n * w_n
    recall = est_caught / est_all if est_all else 0.0
    sum_w2 = len(same_m) * w_m ** 2 + same_n * w_n ** 2
    n_eff = est_all ** 2 / sum_w2 if sum_w2 else 0.0
    ci = e1.wilson_interval(recall * n_eff, n_eff)
    return {"n": n, "failures": failures, "precision": precision, "wilson_lb": e1.precision_wilson_lb(failures, n),
            "recall": recall, "recall_ci": list(ci), "n_eff": n_eff, "same_merged_stratum": len(same_m),
            "same_unmerged_stratum": same_n}


def select_threshold(results: Sequence[dict]) -> Optional[dict]:
    """The highest-recall result meeting both bars (ties: the higher precision LB), or None."""
    ok = [r for r in results if r["wilson_lb"] >= LB_BAR and r["recall"] >= RECALL_BAR]
    return max(ok, key=lambda r: (r["recall"], r["wilson_lb"])) if ok else None


def config_name(tau: Optional[float]) -> str:
    return "minhash-only" if tau is None else f"tau={tau:.2f}"


# ── live run ──────────────────────────────────────────────────────────────────

def _published(posted_at: int, published_at: Optional[datetime]) -> datetime:
    """When the article went out: sitemaps.published_at, or its posted_at day at 00:00 WIB when none is stored."""
    if published_at is not None:
        return published_at if published_at.tzinfo else published_at.replace(tzinfo=timezone.utc)
    p = int(posted_at)
    return datetime(p // 10000, (p // 100) % 100, p % 100, tzinfo=WIB)


def load_tier_a_items(start: int, end: int, max_sitemap_id: Optional[int] = None):
    """The production tagger's clear_A (article, ticker) items of the fast-lane sources posted start..end,
    and how many of them had no stored published_at."""
    from newscrawler.core.ticker_reference import load_reference_universe
    u = load_reference_universe()
    short_by_ticker: Dict[str, List[str]] = {}
    for word, t in u.short_aliases.items():
        short_by_ticker.setdefault(t, []).append(word)
    con = e1._connect_readonly()
    try:
        cur = con.cursor()
        sql = ("SELECT s.sitemap_id, s.sources, s.posted_at, s.published_at, s.headline, a.extracted_text "
               "FROM sitemaps s JOIN articles a USING (sitemap_id) "
               "WHERE s.posted_at BETWEEN %s AND %s AND s.sources = ANY(%s)")
        params: list = [start, end, list(e1.tagger.FASTLANE_SOURCES)]
        if max_sitemap_id is not None:
            sql += " AND s.sitemap_id <= %s"
            params.append(int(max_sitemap_id))
        cur.execute(sql + " ORDER BY s.sitemap_id", tuple(params))
        rows = cur.fetchall()
    finally:
        con.close()
    items, undated = [], 0
    for sid, src, posted_at, published_at, head, body in rows:
        head, body = head or "", body or ""
        tags = tg.tag_article(head, body, u)
        for t in sorted(t for t, band in tags.items() if band == "clear_A"):
            company = u.company_names.get(t, t)
            aliases = tuple(sorted(set(u.aliases.get(t, ())) | {tg.norm(company)} | set(short_by_ticker.get(t, ()))))
            items.append(StoryItem(int(sid), src, t, _published(posted_at, published_at), head, body, aliases,
                                   company))
            undated += published_at is None
    return items, undated



def candidate_pairs(items: Sequence[StoryItem]) -> Dict[Key, Tuple[StoryItem, StoryItem, Tuple[float, float]]]:
    """Every pair of one ticker's items published within 24 h, with its scores."""
    by_ticker: Dict[str, List[StoryItem]] = {}
    for it in sorted(items, key=lambda x: (x.ticker, x.published_at, x.sitemap_id)):
        by_ticker.setdefault(it.ticker, []).append(it)
    out = {}
    for t, its in by_ticker.items():
        for i, a in enumerate(its):
            for b in its[i + 1:]:
                if b.published_at - a.published_at > MERGE_WINDOW:
                    break
                if a.sitemap_id == b.sitemap_id:
                    continue
                x, y = (a, b) if a.sitemap_id < b.sitemap_id else (b, a)
                out[(t, x.sitemap_id, y.sitemap_id)] = (x, y, pair_scores(x, y))
    return out


def _load_guide() -> str:
    raw = GUIDE_PATH.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != GUIDE_SHA256:
        raise SystemExit(f"SYS-295: {GUIDE_PATH} sha256 {sha} != frozen {GUIDE_SHA256}")
    return raw.decode("utf-8")


def _prior_spend() -> float:
    if not SPEND_PATH.exists():
        return 0.0
    return sum(float(json.loads(ln).get("usd", 0.0)) for ln in SPEND_PATH.read_text(encoding="utf-8").splitlines()
               if ln.strip())


def judge_pairs(pairs: Dict[Key, tuple], keys: Sequence[Key], guide: str, workers: int):
    """Strict-AND `ticker_story` verdicts for `keys`, cached by guide sha, stopping at the spend cap."""
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
    from newscrawler.core.extraction_provider import OpenAICompatProvider, ProviderQuotaExhausted
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cache: Dict[Tuple[str, str], str] = {}
    if CACHE_PATH.exists():
        for ln in CACHE_PATH.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                row = json.loads(ln)
                if row.get("guide_sha256") == GUIDE_SHA256:
                    cache[(row["judge"], row["key"])] = row["reply"]
    prior = _prior_spend()
    usage = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())
    lock = threading.Lock()
    session = [0.0]
    stopped: List[str] = []

    def log_usage(api_name, in_tok, out_tok, usd):
        with lock:
            usage.increment_api_call_count(api_name, in_tok, out_tok, usd)
            session[0] += usd
            with open(SPEND_PATH, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"api_name": api_name, "in": in_tok, "out": out_tok, "usd": usd}) + "\n")

    def remember(judge, key, reply):
        with lock:
            with open(CACHE_PATH, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"judge": judge, "key": key, "guide_sha256": GUIDE_SHA256, "reply": reply},
                                   ensure_ascii=False) + "\n")

    if not OPENAI_API_KEY:
        raise SystemExit("SYS-295: OPENAI_API_KEY is required for the judge panel")
    judges = [OpenAICompatProvider(OPENAI_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL),
              OpenAICompatProvider(e1.GLM_JUDGE, OPENAI_API_KEY, OPENAI_BASE_URL, reasoning_effort="low")]
    panel = jp.Panel(jp.TICKER_STORY, judges, log_usage, guide, cache, remember)

    def one(key: Key):
        if prior + session[0] >= MAX_USD:
            with lock:
                if not stopped:
                    stopped.append(f"spend cap ${MAX_USD:.2f}")
            return key, None
        a, b, _ = pairs[key]
        try:
            return key, panel.judge(panel_item(key[0], a.company, a, b), "|".join(map(str, key)))
        except jp.NoAnswer:
            return key, None
        except ProviderQuotaExhausted as e:
            with lock:
                stopped.append(f"quota ({e.quota})")
            return key, None

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(one, list(dict.fromkeys(keys))))
    verdicts = {k: v.label for k, v in results if v is not None}
    unjudged = [k for k, v in results if v is None]
    return verdicts, unjudged, (stopped[0] if stopped else None), session[0], prior + session[0]


def _load_or_freeze(target: Path, out: Optional[Path], merged_pool, unmerged_pool, seed: int, max_sid: int) -> dict:
    if target.exists():
        stored = json.loads(target.read_text(encoding="utf-8"))
        redrawn = build_e4_draw(merged_pool, unmerged_pool, int(stored["seed"]), int(stored["max_sitemap_id"]))
        for part in ("precision", "recall"):
            if redrawn[part]["keys"] != stored[part]["keys"]:
                raise SystemExit(f"SYS-295: frozen {part} draw in {target} does not redraw identically")
        return stored
    return freeze_e4_draw(target, merged_pool, unmerged_pool, seed, max_sid, out=out)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dev", action="store_true", required=True, help="the Nov 2026 dev window (the only one)")
    ap.add_argument("--seed", type=int, default=20261207)
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    ap.add_argument("--out", type=Path, default=None, help="explicit draw path instead of the frozen default")
    args = ap.parse_args(argv)

    guide = _load_guide()
    target = args.out if args.out is not None else DRAW_PATH
    frozen_max = int(json.loads(target.read_text(encoding="utf-8"))["max_sitemap_id"]) if target.exists() else None
    items, undated = load_tier_a_items(DEV_START, DEV_END, frozen_max)
    if not items:
        raise SystemExit("SYS-295: no clear_A items in the dev window")
    max_sid = frozen_max if frozen_max is not None else max(it.sitemap_id for it in items)
    pairs = candidate_pairs(items)
    loosest = min(t for t in TITLE_TAUS)
    # the loosest title_tau merges every pair a stricter config or MinHash-only merges
    merged_pool = sorted(k for k, (_, _, s) in pairs.items() if merges(s, loosest))
    unmerged_pool = sorted(set(pairs) - set(merged_pool))
    draw = _load_or_freeze(target, args.out, merged_pool, unmerged_pool, args.seed, max_sid)
    p_keys = [(str(t), int(a), int(b)) for t, a, b in draw["precision"]["keys"]]
    r_keys = [(str(t), int(a), int(b)) for t, a, b in draw["recall"]["keys"]]
    pop_m, pop_n = int(draw["precision"]["pool_size"]), int(draw["recall"]["pool_size"])

    verdicts, unjudged, stopped, session_usd, total_usd = judge_pairs(pairs, p_keys + r_keys, guide, args.workers)
    print(f"guide: {GUIDE_PATH.relative_to(REPO_ROOT).as_posix()} sha256={GUIDE_SHA256}")
    print(f"dev window {DEV_START}..{DEV_END} (max_sitemap_id={draw['max_sitemap_id']}): {len(items)} clear_A items "
          f"({undated} without published_at, dated 00:00 WIB), {len(pairs)} within-24h pairs, "
          f"|M|={pop_m} merged at {config_name(loosest)} or MinHash, |N|={pop_n}")
    if stopped or unjudged:
        print(f"INCOMPLETE (panel): {len(verdicts)}/{len(set(p_keys + r_keys))} judged"
              f"{', stopped: ' + stopped if stopped else ''}; spend ${total_usd:.4f}; rerun resumes from cache")
        return 2

    results = []
    for tau in CONFIGS:
        merged = {k for k in p_keys if merges(pairs[k][2], tau)}
        res = dict(score_config(p_keys, r_keys, merged, verdicts, pop_m, pop_n), tau=tau)
        results.append(res)
        lo, hi = res["recall_ci"]
        print(f"{config_name(tau):<13} precision {res['n'] - res['failures']}/{res['n']} = {res['precision']:.4f}, "
              f"Wilson LB {res['wilson_lb']:.4f} (bar >= {LB_BAR:.2f}); recall {res['recall']:.4f} "
              f"95% CI [{lo:.4f}, {hi:.4f}] (n_eff {res['n_eff']:.1f}; bar >= {RECALL_BAR:.2f})")
    print(f"same-story pairs judged: {results[0]['same_merged_stratum']}/{len(p_keys)} in M, "
          f"{results[0]['same_unmerged_stratum']}/{len(r_keys)} in N")
    for k in p_keys:
        if verdicts[k] != "same" and merges(pairs[k][2], loosest):
            a, b, (bj, tj) = pairs[k]
            print(f"  wrong merge {k[0]} {a.sitemap_id}/{b.sitemap_id} body {bj:.2f} title {tj:.2f}: "
                  f"{a.headline[:70]} || {b.headline[:70]}")
    chosen = select_threshold(results)
    if chosen is None:
        print("E4 VERDICT: FAIL")
    else:
        print(f"E4 VERDICT: PASS ({config_name(chosen['tau'])})")
        write_t4_frozen(T4_FROZEN_PATH, chosen, {"seed": draw["seed"], "draw": DRAW_PATH.name,
                                                 "guide_sha256": GUIDE_SHA256})
    print(f"spend: panel (eval:) ${session_usd:.4f} this run; cumulative ${total_usd:.4f} (cap <= ${MAX_USD:.2f})")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"e4_dev_{draw['seed']}.json").write_text(json.dumps(
        {"draw": str(target), "items": len(items), "undated": undated, "pairs": len(pairs), "results": results,
         "verdict": "FAIL" if chosen is None else f"PASS ({config_name(chosen['tau'])})",
         "spend_usd": total_usd}, indent=2) + "\n", encoding="utf-8")
    return 0 if total_usd <= MAX_USD else 1


if __name__ == "__main__":
    sys.exit(main())
