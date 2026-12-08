"""SYS-291 (#603): T2 held-out confirm of the production ticker tagger (frozen Arm B') on December data.

    venv\\Scripts\\python.exe scripts/experiments/ticker_t2_heldout.py --seed 20261207

Fresh window: the 8 fast-lane sources, `posted_at` (and `published_at`, when stored) after
2026-11-30. Production `ticker_tagger` routes every headline+lead candidate pair; the production
`ticker_verifier` (`qwen3.8-flash`) settles the ambiguous band. The draw (300 tier-A pairs + 200
recall pairs, keys + `max_sitemap_id`) is frozen to `data/ticker_eval/t2_heldout_20261207.json`
and reused on a rerun. The strict-AND `ticker` panel (frozen guide `dc825c39...`) grades it.
T2 HELDOUT: PASS iff Wilson LB >= 0.95 and recall >= 0.75; spend (verifier + `eval:`) <= $0.50.
Read-only on corpus tables; writes only `api_usage_log` rows.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import random
import sys
import threading
from typing import Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
_THIS_DIR = Path(__file__).resolve().parent
for _p in (str(_THIS_DIR), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ticker_e1 as e1  # noqa: E402  (loads .env)
import ticker_e1_search as search  # noqa: E402
from newscrawler.core import ticker_tagger as tg  # noqa: E402
from newscrawler.core import ticker_verifier as tv  # noqa: E402
from newscrawler.core.ticker_reference import load_reference_universe  # noqa: E402


WIB = timezone(timedelta(hours=7))
WINDOW_AFTER = 20261130
WINDOW_START_TS = datetime(2026, 12, 1, tzinfo=WIB)
PRECISION_N = 300
RECALL_N = 200
LB_BAR = 0.95
RECALL_BAR = 0.75
MAX_USD = 0.50
DEFAULT_WORKERS = 12

DATA_DIR = REPO_ROOT / "data" / "ticker_eval"
FROZEN_T2_PATH = DATA_DIR / "e1_t2_frozen.json"
HELDOUT_PATH = DATA_DIR / "t2_heldout_20261207.json"
OUT_DIR = REPO_ROOT / "reports" / "ticker_eval"
SPEND_PATH = OUT_DIR / "t2_heldout_spend.jsonl"
VERIFY_CACHE_PATH = OUT_DIR / "t2_heldout_verify_cache.jsonl"

Key = Tuple[int, str]


def in_heldout_window(posted_at: int, published_at: Optional[datetime]) -> bool:
    """True only for an article posted, and (when stored) published, after 2026-11-30 WIB."""
    if int(posted_at) <= WINDOW_AFTER:
        return False
    return published_at is None or published_at >= WINDOW_START_TS


def heldout_gate(wilson_lb: float, recall: float) -> str:
    return "PASS" if wilson_lb >= LB_BAR and recall >= RECALL_BAR else "FAIL"


def _draw(pool: Sequence[Key], n: int, seed: int, max_sitemap_id: int) -> List[Key]:
    ordered = sorted({(int(s), str(t)) for s, t in pool if int(s) <= max_sitemap_id})
    return random.Random(seed).sample(ordered, min(n, len(ordered)))


def build_heldout(precision_pool, recall_pool, seed: int, max_sitemap_id: int) -> dict:
    p_keys = _draw(precision_pool, PRECISION_N, seed, max_sitemap_id)
    r_keys = _draw(recall_pool, RECALL_N, seed + 1, max_sitemap_id)
    return {
        "ticket": "SYS-291",
        "seed": seed,
        "window_after": WINDOW_AFTER,
        "max_sitemap_id": int(max_sitemap_id),
        "precision": {"n": len(p_keys), "pool_size": len({k for k in precision_pool if k[0] <= max_sitemap_id}),
                      "keys": [[s, t] for s, t in p_keys]},
        "recall": {"n": len(r_keys), "pool_size": len({k for k in recall_pool if k[0] <= max_sitemap_id}),
                   "keys": [[s, t] for s, t in r_keys]},
    }


def freeze_heldout(path: Path, precision_pool, recall_pool, seed: int, max_sitemap_id: int,
                   out: Optional[Path] = None) -> dict:
    """Write the frozen draw; exit 2 rather than overwrite `path` unless `out` names the target."""
    target = Path(out) if out is not None else Path(path)
    if out is None and target.exists():
        print(f"SYS-291: refusing to overwrite frozen held-out draw {target} without --out", file=sys.stderr)
        raise SystemExit(2)
    payload = build_heldout(precision_pool, recall_pool, seed, max_sitemap_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(payload, indent=2) + "\n")
    return payload


def _check_frozen_arm(guide: str) -> dict:
    frozen = json.loads(FROZEN_T2_PATH.read_text(encoding="utf-8"))
    problems = []
    if frozen.get("arm") != "B'" or frozen.get("rules") != tg.RULE_SET:
        problems.append("production RULE_SET is not the frozen Arm B' rules")
    if frozen.get("verifier_model") != tv.VERIFIER_MODEL:
        problems.append(f"verifier {tv.VERIFIER_MODEL} != frozen {frozen.get('verifier_model')}")
    if tv.prompt_sha256(guide) != frozen.get("verifier_prompt_sha256"):
        problems.append("verifier prompt sha256 != frozen")
    if problems:
        raise SystemExit("SYS-291: " + "; ".join(problems))
    return frozen


def _load_corpus(max_sitemap_id: Optional[int]):
    con = e1._connect_readonly()
    try:
        cur = con.cursor()
        sql = """
            SELECT s.sitemap_id, s.sources, s.posted_at, s.published_at, s.headline, a.extracted_text
            FROM sitemaps s JOIN articles a USING (sitemap_id)
            WHERE s.posted_at > %s AND s.sources = ANY(%s)
        """
        params: list = [WINDOW_AFTER, list(search.tt.FASTLANE_SOURCES)]
        if max_sitemap_id is not None:
            sql += " AND s.sitemap_id <= %s"
            params.append(int(max_sitemap_id))
        cur.execute(sql + " ORDER BY s.sitemap_id", tuple(params))
        rows = cur.fetchall()
    finally:
        con.close()
    return [r for r in rows if in_heldout_window(r[2], r[3])]


def _candidates(head: str, body: str, u: tg.Universe) -> set:
    """Every listed code or alias in headline + lead (SYS-277's recall universe), plus headline short aliases."""
    lead = tg.lead_text(body)
    ctx = bool(tg.CTX_RE.search(head)) or bool(tg.CTX_RE.search(body))
    codes = {t for t in tg.CODE_RE.findall(head + "\n" + lead) if t in u.valid_tickers}
    short = tg.find_short_aliases(head, u) if ctx else set()
    return codes | tg.find_aliases(head, u) | tg.find_aliases(lead, u) | short


def _append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _run_verifier(ambiguous, articles, u, guide, workers, prior_usd, usage_ds, lock):
    """Production verifier over the ambiguous band; cached replies are reused at $0."""
    cache: Dict[str, str] = {}
    if VERIFY_CACHE_PATH.exists():
        for line in VERIFY_CACHE_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                cache[row["prompt_sha256"]] = row["reply"]
    session = [0.0]
    client = [None]

    def complete(prompt: str):
        sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        if sha in cache:
            return tv.Completion(cache[sha], 0, 0)
        with lock:
            if client[0] is None:
                if not search.OPENAI_API_KEY:
                    raise SystemExit("SYS-291: OPENAI_API_KEY is required for uncached verifier calls")
                client[0] = tv.SumoPodVerifierClient(tv.VERIFIER_MODEL, search.OPENAI_API_KEY, search.OPENAI_BASE_URL)
        reply = client[0].complete(prompt)
        if reply.cut_at is None and reply.text is not None:
            with lock:
                cache[sha] = reply.text
                _append(VERIFY_CACHE_PATH, {"prompt_sha256": sha, "reply": reply.text})
        return reply

    def log_usage(api_name: str, in_tok: int, out_tok: int, usd: float) -> None:
        if in_tok == 0 and out_tok == 0:
            return
        with lock:
            usage_ds.increment_api_call_count(api_name, in_tok, out_tok, usd)
            session[0] += usd
            _append(SPEND_PATH, {"stage": "verifier", "api_name": api_name, "in": in_tok, "out": out_tok, "usd": usd})

    verifier = tv.TickerVerifier(
        tv.VERIFIER_MODEL, guide, complete, log_usage,
        get_daily_spend=lambda api_name: prior_usd + session[0], daily_cap_usd=MAX_USD, universe=u,
    )

    def one(it: e1.PairItem):
        _, _, _, head, body, _ = articles[it.sitemap_id]
        return it, verifier.decide(head, body, it.ticker, company=it.company, source=it.source, date_str=it.date_str)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        decisions = list(pool.map(one, ambiguous))
    return decisions, session[0]


def _load_or_freeze(target: Path, out: Optional[Path], pool_a, pool_u, seed: int, max_sid: int) -> dict:
    if target.exists():
        stored = json.loads(target.read_text(encoding="utf-8"))
        redrawn = build_heldout(pool_a, pool_u, int(stored["seed"]), int(stored["max_sitemap_id"]))
        for part in ("precision", "recall"):
            if redrawn[part]["keys"] != stored[part]["keys"]:
                raise SystemExit(f"SYS-291: frozen {part} draw in {target} does not redraw identically")
        return stored
    return freeze_heldout(target, pool_a, pool_u, seed, max_sid, out=out)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seed", type=int, default=20261207)
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    ap.add_argument("--out", type=Path, default=None, help="explicit draw path instead of the frozen default")
    args = ap.parse_args(argv)

    guide = e1._load_frozen_guide()
    _check_frozen_arm(guide)
    u = load_reference_universe()
    target = args.out if args.out is not None else HELDOUT_PATH
    frozen_max = int(json.loads(target.read_text(encoding="utf-8"))["max_sitemap_id"]) if target.exists() else None

    rows = _load_corpus(frozen_max)
    if not rows:
        raise SystemExit("SYS-291: no fast-lane articles after 2026-11-30")
    articles: Dict[int, tuple] = {}
    pairs: Dict[Key, e1.PairItem] = {}
    for sid, src, posted_at, published_at, head, body in rows:
        sid, head, body = int(sid), head or "", body or ""
        lead = " ".join(body.split())[: e1.LEAD_CHARS]
        articles[sid] = (src, int(posted_at), published_at, head, body, lead)
        for t in sorted(_candidates(head, body, u)):
            pairs[(sid, t)] = e1.PairItem(sid, src, int(posted_at), t, u.company_names.get(t, t), head, lead, "none")
    max_sid = frozen_max if frozen_max is not None else max(articles)

    bands: Dict[str, int] = {}
    clear_a, ambiguous = set(), []
    for (sid, t), it in sorted(pairs.items()):
        band = tg.route(articles[sid][3], articles[sid][4], t, u)
        bands[str(band)] = bands.get(str(band), 0) + 1
        if band == "clear_A":
            clear_a.add((sid, t))
        elif band == "ambiguous":
            ambiguous.append(it)

    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    usage_ds = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())
    lock = threading.Lock()
    prior_usd = search._load_search_spend(SPEND_PATH)
    decisions, verify_usd = _run_verifier(ambiguous, articles, u, guide, args.workers, prior_usd, usage_ds, lock)
    failed = [d for _, d in decisions if any(":fail_closed:" in e for e in d.evidence)]
    if failed:
        print(f"INCOMPLETE (verifier): {len(failed)}/{len(decisions)} failed closed "
              f"(e.g. {failed[0].evidence[-1]}); spend so far ${prior_usd + verify_usd:.4f}; rerun resumes from cache")
        return 2
    verified_a = {(it.sitemap_id, it.ticker) for it, d in decisions if d.tier == "A"}
    pool_a = sorted(clear_a | verified_a)
    pool_u = sorted(pairs)
    if len(pool_a) < PRECISION_N:
        print(f"INSUFFICIENT: tier-A pool {len(pool_a)} < {PRECISION_N} on {len(articles)} articles after "
              f"{WINDOW_AFTER}; nothing frozen")
        return 2

    heldout = _load_or_freeze(target, args.out, pool_a, pool_u, args.seed, max_sid)
    p_keys = [(int(s), str(t)) for s, t in heldout["precision"]["keys"]]
    r_keys = [(int(s), str(t)) for s, t in heldout["recall"]["keys"]]
    union = [pairs[k] for k in dict.fromkeys(p_keys + r_keys)]
    verdicts, unjudged, stopped, panel_usd = search._judge_union(
        union, guide, args.workers, prior_usd + verify_usd, usage_ds, lock, spend_path=SPEND_PATH, max_usd=MAX_USD,
    )
    total_usd = prior_usd + verify_usd + panel_usd
    if stopped or unjudged:
        print(f"INCOMPLETE (panel): {len(verdicts)}/{len(union)} judged{', stopped: ' + stopped if stopped else ''}; "
              f"spend ${total_usd:.4f}; rerun resumes from cache")
        return 2

    res = search._score_arm("B'", p_keys, set(pool_a), r_keys, pairs, verdicts)
    verdict = heldout_gate(res["wilson_lb"], res["recall"])
    ci_lo, ci_hi = res["recall_ci"]
    print(f"guide: {e1.FROZEN_GUIDE_PATH} sha256={e1.FROZEN_GUIDE_SHA256}; arm B' (verifier {tv.VERIFIER_MODEL})")
    print(f"held-out window: posted_at > {WINDOW_AFTER} (max_sitemap_id={heldout['max_sitemap_id']}, "
          f"{len(articles)} articles, U={len(pool_u)}, bands={bands}, ambiguous={len(ambiguous)}, "
          f"verified_about={len(verified_a)})")
    print(f"precision: {res['failures']}/{res['n_a']} not_about of pool_A={res['pool_a']}, "
          f"precision={res['precision']:.4f}, Wilson LB={res['wilson_lb']:.4f} (bar >= {LB_BAR:.2f})")
    print(f"recall={res['recall']:.4f} 95% CI [{ci_lo:.4f}, {ci_hi:.4f}] (Kish n_eff={res['n_eff']:.1f}; "
          f"other about {res['other_about']}/{res['n_other']}; bar >= {RECALL_BAR:.2f})")
    for f in res["failure_items"]:
        print(f"  not_about: {f['sitemap_id']} {f['source']} {f['ticker']}: {f['headline'][:90]} [{f['reason']}]")
    print(f"T2 HELDOUT: {verdict}")
    print(f"spend: verifier ${verify_usd:.4f} + panel (eval:) ${panel_usd:.4f}; cumulative ${total_usd:.4f} "
          f"(cap <= ${MAX_USD:.2f})")
    report = {"seed": heldout["seed"], "draw": str(target), "bands": bands, "ambiguous": len(ambiguous),
              "verified_about": len(verified_a), "result": res, "verdict": verdict,
              "spend": {"verifier_usd": verify_usd, "panel_usd": panel_usd, "cumulative_usd": total_usd}}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"t2_heldout_{heldout['seed']}.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0 if verdict == "PASS" and total_usd <= MAX_USD else 1


if __name__ == "__main__":
    sys.exit(main())
