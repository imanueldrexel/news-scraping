"""SYS-286 (#597): Ticker news E1 method search -- Arm A (two-sided rules) vs Arm B (rules + verifier).

    venv\\Scripts\\python.exe scripts/experiments/ticker_e1_search.py --dev --seed 20261205

Evaluates both arms on frozen Nov 2026 dev draws (8 fast-lane sources, guide sha256
`dc825c39...6a51a6d` unchanged, strict-AND panel verdicts; 150 Tier-A pairs per arm,
and SYS-277's stratified recall estimator on the frozen 200-pair recall draw).
"""
import argparse
import collections
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import re
import sys
import threading
from typing import Dict, List, Optional, Sequence, Set, Tuple

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
_THIS_DIR = Path(__file__).resolve().parent
for _p in (str(_THIS_DIR), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

load_dotenv(REPO_ROOT / ".env")

import ticker_e1 as e1  # noqa: E402
import ticker_e1_arms as arms  # noqa: E402
import ticker_tagger_e1 as tt  # noqa: E402
from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL  # noqa: E402
from newscrawler.core.extraction_provider import (  # noqa: E402
    Completion,
    OpenAICompatProvider,
    ProviderQuotaExhausted,
    ProviderTransientError,
)
from newscrawler.core.summarizer import QuotaExhausted, SummarizerError, call_guarded  # noqa: E402
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (  # noqa: E402
    SQLAlchemyKnowledgeDataSource,
)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402


DEFAULT_VERIFIER_MODEL = "qwen3.8-flash"
DEV_MAX_USD = 2.50
B_PRIME_MAX_USD = 0.25
DEFAULT_WORKERS = 24
VERIFY_TIMEOUT_S = 30.0
VERIFY_MAX_TOKENS = 200

DATA_DIR = REPO_ROOT / "data" / "ticker_eval"
OUT_DIR = REPO_ROOT / "reports" / "ticker_eval"
VERIFY_CACHE_PATH = OUT_DIR / "e1_search_verify_cache.jsonl"
PANEL_CACHE_PATH = OUT_DIR / "e1_search_panel_cache.jsonl"
SPEND_PATH = OUT_DIR / "e1_search_spend.jsonl"
B_PRIME_SPEND_PATH = OUT_DIR / "e1_b_prime_spend.jsonl"
T2_FREEZE_PATH = DATA_DIR / "e1_t2_frozen.json"

validate_verifier_model = arms.validate_verifier_model


class SumoPodVerifierClient:
    """Standard OpenAI-compatible JSON completion client for non-deepseek/glm verifier models."""

    def __init__(
        self,
        model: str,
        api_key: str,
        base_url: Optional[str] = None,
        timeout_s: float = VERIFY_TIMEOUT_S,
        max_tokens: int = VERIFY_MAX_TOKENS,
    ):
        from openai import OpenAI

        self.model = validate_verifier_model(model)
        self._max_tokens = max_tokens
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_s)

    def complete(self, prompt: str) -> Completion:
        extra = {"enable_thinking": False} if self.model.lower().startswith("qwen") else None
        try:
            response = call_guarded(
                lambda: self._client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0,
                    max_tokens=self._max_tokens,
                    response_format={"type": "json_object"},
                    **({"extra_body": extra} if extra is not None else {}),
                )
            )
        except QuotaExhausted as e:
            raise ProviderQuotaExhausted(str(e), e.quota) from e
        except SummarizerError as e:
            raise ProviderTransientError(str(e)) from e

        usage = getattr(response, "usage", None)
        choices = getattr(response, "choices", None) or []
        text = choices[0].message.content if choices else None
        cut_at = None
        if choices and getattr(choices[0], "finish_reason", None) == "length":
            cut_at = self._max_tokens
        in_tok = max(0, int(getattr(usage, "prompt_tokens", 0) or 0))
        out_tok = max(0, int(getattr(usage, "completion_tokens", 0) or 0))
        return Completion(text, in_tok, out_tok, cut_at)


def _load_corpus(
    max_sitemap_id: Optional[int] = None,
    start: int = e1.DEV_START,
    end: int = e1.DEV_END,
):
    """Load Nov 2026 fast-lane articles (capped at `max_sitemap_id`) and candidate pool `U`."""
    con = e1._connect_readonly()
    try:
        cur = con.cursor()
        universe = tt.load_universe(cur)
        short_map = arms.load_short_aliases_db(cur, universe.valid_tickers)
        short_re = arms.compile_short_regex(short_map)
        sql = """
            SELECT s.sitemap_id, s.sources, s.posted_at, s.headline, a.extracted_text
            FROM sitemaps s
            JOIN articles a USING (sitemap_id)
            WHERE s.posted_at BETWEEN %s AND %s
              AND s.sources = ANY(%s)
        """
        params: list = [start, end, list(tt.FASTLANE_SOURCES)]
        if max_sitemap_id is not None:
            sql += " AND s.sitemap_id <= %s"
            params.append(int(max_sitemap_id))
        sql += " ORDER BY s.sitemap_id"
        cur.execute(sql, tuple(params))
        rows = cur.fetchall()
    finally:
        con.close()

    articles: Dict[int, Tuple[str, int, str, str, str]] = {}
    pairs: Dict[Tuple[int, str], e1.PairItem] = {}

    for sid, src, posted_at, head, body in rows:
        sid = int(sid)
        head, body = head or "", body or ""
        lead = " ".join(body.split())[: e1.LEAD_CHARS]
        articles[sid] = (src, int(posted_at), head, body, lead)

        base_tiers, _ = tt._analyze(head, body, universe)
        ctx = bool(tt.CTX_RE.search(head)) or bool(tt.CTX_RE.search(body))
        head_sw = arms.find_short_aliases(head, short_map, short_re) if ctx else set()
        cands = tt.headline_lead_candidates(head, body, universe) | head_sw | {t for t, tr in base_tiers.items() if tr == "A"}
        for t in sorted(cands):
            pairs[(sid, t)] = e1.PairItem(
                sitemap_id=sid,
                source=src,
                posted_at=int(posted_at),
                ticker=t,
                company=universe.company_names.get(t, t),
                headline=head,
                lead=lead,
                tier="none",
                l_reason=None,
            )
    return universe, short_map, short_re, articles, pairs


def _load_search_spend(spend_path: Path = SPEND_PATH) -> float:
    total = 0.0
    if spend_path.exists():
        with open(spend_path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    total += float(json.loads(line).get("usd", 0.0))
    return total


def _load_verify_cache(model: str) -> Dict[str, str]:
    cache: Dict[str, str] = {}
    if VERIFY_CACHE_PATH.exists():
        with open(VERIFY_CACHE_PATH, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("model") == model and row.get("guide_sha256") == e1.FROZEN_GUIDE_SHA256:
                    cache[row["key"]] = row["reply"]
    return cache


def _load_panel_cache() -> Dict[Tuple[str, str], str]:
    cache: Dict[Tuple[str, str], str] = {}
    for path in (e1.CACHE_PATH, PANEL_CACHE_PATH):
        if path.exists():
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    if row.get("guide_sha256") != e1.FROZEN_GUIDE_SHA256:
                        continue
                    cache[(row["judge"], row["key"])] = row["reply"]
    return cache


def _run_verifier_band(
    ambiguous_items: Sequence[e1.PairItem],
    guide: str,
    model: str,
    workers: int,
    prior_spend: float,
    usage_ds: SQLAlchemyKnowledgeDataSource,
    lock: threading.Lock,
    *,
    spend_path: Path = SPEND_PATH,
    max_usd: float = DEV_MAX_USD,
) -> Tuple[Dict[str, str], Optional[str], float]:
    """Run out-of-family verifier on Arm B's ambiguous band with caching and budget cap."""
    cache = _load_verify_cache(model)
    uncached = [it for it in ambiguous_items if it.key not in cache]
    if uncached and not OPENAI_API_KEY:
        raise SystemExit("SYS-286: OPENAI_API_KEY is required for uncached verifier calls")

    session_usd = [0.0]
    stop_event = threading.Event()
    stop_reason: List[str] = []
    if uncached and prior_spend >= max_usd:
        return {}, f"spend cap ${max_usd:.2f} reached (${prior_spend:.4f})", 0.0

    client = SumoPodVerifierClient(model, OPENAI_API_KEY, OPENAI_BASE_URL) if uncached else None

    def verify_one(it: e1.PairItem) -> Tuple[str, Optional[str]]:
        if it.key in cache:
            return it.key, jp.parse_answer(jp.TICKER, cache[it.key])
        if stop_event.is_set():
            return it.key, None
        prompt = jp.TICKER.prompt(guide, it.to_panel_item())
        try:
            reply = client.complete(prompt)
        except ProviderQuotaExhausted as e:
            with lock:
                if not stop_event.is_set():
                    stop_reason.append(f"verifier quota ({e.quota})")
                    stop_event.set()
            return it.key, None
        except Exception as e:
            with lock:
                if not stop_event.is_set():
                    stop_reason.append(f"verifier error ({str(e)[:120]})")
            return it.key, None

        usd = arms.verifier_cost_usd(model, reply.input_tokens, reply.output_tokens)
        with lock:
            usage_ds.increment_api_call_count(f"ticker-verify:{model}", reply.input_tokens, reply.output_tokens, usd)
            session_usd[0] += usd
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            with open(spend_path, "a", encoding="utf-8", newline="\n") as sf:
                sf.write(json.dumps({"stage": "verifier", "api_name": f"ticker-verify:{model}", "in": reply.input_tokens, "out": reply.output_tokens, "usd": usd}) + "\n")
            if prior_spend + session_usd[0] >= max_usd and not stop_event.is_set():
                stop_reason.append(f"spend cap ${max_usd:.2f}")
                stop_event.set()
            if reply.cut_at is None and reply.text is not None:
                cache[it.key] = reply.text
                with open(VERIFY_CACHE_PATH, "a", encoding="utf-8", newline="\n") as cf:
                    cf.write(
                        json.dumps(
                            {
                                "model": model,
                                "key": it.key,
                                "guide_sha256": e1.FROZEN_GUIDE_SHA256,
                                "reply": reply.text,
                                "in_tok": reply.input_tokens,
                                "out_tok": reply.output_tokens,
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
        if reply.cut_at is not None:
            return it.key, None
        return it.key, jp.parse_answer(jp.TICKER, reply.text)

    labels: Dict[str, str] = {}
    if uncached:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futs = [pool.submit(verify_one, it) for it in ambiguous_items if it.key not in cache]
            for fut in as_completed(futs):
                k, lab = fut.result()
                if lab is not None:
                    labels[k] = lab

    for it in ambiguous_items:
        if it.key not in labels and it.key in cache:
            lab = jp.parse_answer(jp.TICKER, cache[it.key])
            if lab is not None:
                labels[it.key] = lab

    if len(labels) < len(ambiguous_items) and not stop_reason:
        stop_reason.append(f"{len(ambiguous_items) - len(labels)} ambiguous items unverified")
    return labels, (stop_reason[0] if stop_reason else None), session_usd[0]


def _judge_union(
    items: Sequence[e1.PairItem],
    guide: str,
    workers: int,
    prior_spend: float,
    usage_ds: SQLAlchemyKnowledgeDataSource,
    lock: threading.Lock,
    *,
    spend_path: Path = SPEND_PATH,
    max_usd: float = DEV_MAX_USD,
) -> Tuple[Dict[str, jp.Verdict], List[str], Optional[str], float]:
    """Judge unique PairItems under strict-AND `ticker` panel, reusing e1_dev + search caches."""
    cache = _load_panel_cache()
    judges = [
        OpenAICompatProvider(OPENAI_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL),
        OpenAICompatProvider(e1.GLM_JUDGE, OPENAI_API_KEY, OPENAI_BASE_URL, reasoning_effort="low"),
    ]
    unique_items = {it.key: it for it in items}
    need_api = any((j.name, k) not in cache for k in unique_items for j in judges)
    if need_api and not OPENAI_API_KEY:
        raise SystemExit("SYS-286: OPENAI_API_KEY is required for uncached panel calls")
    if need_api and prior_spend >= max_usd:
        return {}, sorted(unique_items), f"spend cap ${max_usd:.2f} reached (${prior_spend:.4f})", 0.0

    session_usd = [0.0]
    stop_event = threading.Event()
    stop_reason: List[str] = []

    def ask_one(judge, item: e1.PairItem, prompt: str) -> str:
        ck = (judge.name, item.key)
        with lock:
            if ck in cache:
                return cache[ck]
        if stop_event.is_set():
            raise jp.NoAnswer("stopped before call")
        try:
            reply = judge.complete(prompt)
        except ProviderQuotaExhausted as e:
            with lock:
                if not stop_event.is_set():
                    stop_reason.append(f"panel quota ({e.quota})")
                    stop_event.set()
            raise jp.NoAnswer(str(e)) from e
        except Exception as e:
            raise jp.NoAnswer(f"{judge.name}: {str(e)[:120]}") from e

        usd = jp._cost(judge.name, reply.input_tokens, reply.output_tokens) if judge.priced else 0.0
        with lock:
            usage_ds.increment_api_call_count(f"eval:{judge.name}", reply.input_tokens, reply.output_tokens, usd)
            session_usd[0] += usd
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            with open(spend_path, "a", encoding="utf-8", newline="\n") as sf:
                sf.write(json.dumps({"stage": "panel", "api_name": f"eval:{judge.name}", "in": reply.input_tokens, "out": reply.output_tokens, "usd": usd}) + "\n")
            if prior_spend + session_usd[0] >= max_usd and not stop_event.is_set():
                stop_reason.append(f"spend cap ${max_usd:.2f}")
                stop_event.set()
        if reply.cut_at is not None:
            raise jp.NoAnswer(f"{judge.name}: cut at max_tokens={reply.cut_at}")
        with lock:
            cache[ck] = reply.text
            with open(PANEL_CACHE_PATH, "a", encoding="utf-8", newline="\n") as cf:
                cf.write(
                    json.dumps(
                        {"judge": judge.name, "key": item.key, "guide_sha256": e1.FROZEN_GUIDE_SHA256, "reply": reply.text},
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        return reply.text

    def eval_one(item: e1.PairItem) -> Tuple[str, Optional[jp.Verdict]]:
        if stop_event.is_set():
            return item.key, None
        prompt = jp.TICKER.prompt(guide, item.to_panel_item())
        answers: Dict[str, Optional[str]] = {}
        try:
            for j in judges:
                answers[j.name] = jp.parse_answer(jp.TICKER, ask_one(j, item, prompt))
        except jp.NoAnswer:
            return item.key, None
        return item.key, jp.combine(jp.TICKER, answers)

    verdicts: Dict[str, jp.Verdict] = {}
    unjudged: List[str] = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = [pool.submit(eval_one, it) for it in unique_items.values()]
        for fut in as_completed(futs):
            k, v = fut.result()
            if v is None:
                unjudged.append(k)
            else:
                verdicts[k] = v

    return verdicts, sorted(unjudged), (stop_reason[0] if stop_reason else None), session_usd[0]


def _select_or_verify_arm_draw(
    draw_path: Path,
    arm_pool_keys: Set[Tuple[int, str]],
    perm_order: Sequence[Tuple[int, str]],
    max_sid: int,
    seed: int,
    n: int = e1.PRECISION_N,
) -> List[Tuple[int, str]]:
    """Load an existing frozen arm draw or materialize it from the frozen permutation order."""
    if draw_path.exists():
        payload = json.loads(draw_path.read_text(encoding="utf-8"))
        if int(payload["max_sitemap_id"]) != max_sid:
            raise ValueError(f"{draw_path} max_sitemap_id {payload['max_sitemap_id']} != {max_sid}")
        return [(int(s), str(t)) for s, t in payload["keys"]]

    selected = [k for k in perm_order if k in arm_pool_keys][:n]
    payload = {
        "seed": seed,
        "window": [e1.DEV_START, e1.DEV_END],
        "max_sitemap_id": max_sid,
        "n": len(selected),
        "pool_size": len(arm_pool_keys),
        "keys": [[sid, t] for sid, t in selected],
    }
    draw_path.parent.mkdir(parents=True, exist_ok=True)
    draw_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return selected


def _score_arm(
    name: str,
    sample_a_keys: Sequence[Tuple[int, str]],
    pool_a_keys: Set[Tuple[int, str]],
    recall_200_keys: Sequence[Tuple[int, str]],
    all_pairs: Dict[Tuple[int, str], e1.PairItem],
    verdicts: Dict[str, jp.Verdict],
) -> dict:
    sample_a = [all_pairs[k] for k in sample_a_keys]
    n_a = len(sample_a)
    not_about = [it for it in sample_a if verdicts[it.key].label == "not_about"]
    k_fail = len(not_about)
    a_about_in_a = n_a - k_fail
    prec = a_about_in_a / n_a if n_a else 0.0
    lb = e1.precision_wilson_lb(k_fail, n_a)

    pop_a = len(pool_a_keys)
    pop_o = len(all_pairs) - pop_a
    sample_o = [all_pairs[k] for k in recall_200_keys if k not in pool_a_keys]
    n_o = len(sample_o)
    a_about_in_o = sum(1 for it in sample_o if verdicts[it.key].label == "about")
    recall, rec_lb, rec_ub, n_eff = e1.stratified_recall(a_about_in_a, n_a, pop_a, a_about_in_o, n_o, pop_o)

    return {
        "name": name,
        "pool_a": pop_a,
        "pool_other": pop_o,
        "n_a": n_a,
        "about_a": a_about_in_a,
        "failures": k_fail,
        "precision": prec,
        "wilson_lb": lb,
        "n_other": n_o,
        "other_about": a_about_in_o,
        "recall": recall,
        "recall_ci": [rec_lb, rec_ub],
        "n_eff": n_eff,
        "failure_items": [
            {
                "sitemap_id": it.sitemap_id,
                "source": it.source,
                "ticker": it.ticker,
                "headline": it.headline,
                "reason": verdicts[it.key].reason,
            }
            for it in not_about
        ],
    }


def _route_arm_b_pool(
    articles: Dict[int, Tuple[str, int, str, str, str]],
    all_pairs: Dict[Tuple[int, str], e1.PairItem],
    universe: tt.Universe,
    short_map: Dict[str, str],
    short_re: Optional[re.Pattern],
    *,
    b_prime: bool = False,
) -> Tuple[collections.Counter, Set[Tuple[int, str]], List[e1.PairItem]]:
    bands: collections.Counter = collections.Counter()
    clear_a: Set[Tuple[int, str]] = set()
    ambiguous: List[e1.PairItem] = []
    for (sid, t), it in sorted(all_pairs.items()):
        _, _, head, body, _ = articles[sid]
        band = arms.arm_b_route(head, body, t, universe, short_map, short_re, b_prime=b_prime)
        bands[band] += 1
        if band == "clear_A":
            clear_a.add((sid, t))
        elif band == "ambiguous":
            ambiguous.append(it)
    return bands, clear_a, ambiguous


def _run_dev_b_prime(args: argparse.Namespace, freeze_path: Optional[Path] = None) -> int:
    verifier_model = validate_verifier_model(args.verifier_model)
    guide = e1._load_frozen_guide()

    recall_path = DATA_DIR / f"e1_dev_{args.seed}_recall.json"
    arm_b_path = DATA_DIR / f"e1_dev_{args.seed}_arm_b.json"
    arm_b_prime_path = DATA_DIR / f"e1_dev_{args.seed}_arm_b_prime.json"
    if not recall_path.exists() or not arm_b_path.exists():
        raise SystemExit(f"SYS-287: missing SYS-286 frozen draw files ({recall_path}, {arm_b_path})")

    recall_meta = json.loads(recall_path.read_text(encoding="utf-8"))
    arm_b_meta = json.loads(arm_b_path.read_text(encoding="utf-8"))
    max_sid = int(recall_meta["max_sitemap_id"])
    if int(arm_b_meta["max_sitemap_id"]) != max_sid:
        raise SystemExit(f"SYS-287: {arm_b_path} max_sitemap_id {arm_b_meta['max_sitemap_id']} != {max_sid}")
    sample_b_keys = [(int(s), str(t)) for s, t in arm_b_meta["keys"]]

    universe, short_map, short_re, articles, all_pairs = _load_corpus(max_sitemap_id=max_sid)
    recall_200_keys = arms.load_or_verify_draw(recall_path, list(all_pairs.keys()), seed=args.seed)

    _, b_clear_a, b_amb = _route_arm_b_pool(articles, all_pairs, universe, short_map, short_re, b_prime=False)
    bp_bands, bp_clear_a, bp_amb = _route_arm_b_pool(articles, all_pairs, universe, short_map, short_re, b_prime=True)

    verify_union = list({it.key: it for it in (b_amb + bp_amb)}.values())
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sql_client = SQLAlchemyClient()
    usage_ds = SQLAlchemyKnowledgeDataSource(sql_client)
    lock = threading.Lock()
    prior_spend = _load_search_spend(B_PRIME_SPEND_PATH)

    verify_labels, v_stopped, verify_usd = _run_verifier_band(
        verify_union,
        guide,
        verifier_model,
        args.workers,
        prior_spend,
        usage_ds,
        lock,
        spend_path=B_PRIME_SPEND_PATH,
        max_usd=B_PRIME_MAX_USD,
    )
    if v_stopped:
        total_now = prior_spend + verify_usd
        print(
            f"INCOMPLETE (verifier): {len(verify_labels)}/{len(verify_union)} verified; "
            f"stopped: {v_stopped}; session ${verify_usd:.4f}, cumulative ${total_now:.4f}"
        )
        return 2

    b_verified_a = {(it.sitemap_id, it.ticker) for it in b_amb if verify_labels.get(it.key) == "about"}
    bp_verified_a = {(it.sitemap_id, it.ticker) for it in bp_amb if verify_labels.get(it.key) == "about"}
    arm_b_pool = b_clear_a | b_verified_a
    arm_b_prime_pool = bp_clear_a | bp_verified_a

    if arm_b_prime_path.exists():
        sample_b_prime_keys = arms.load_or_verify_draw(
            arm_b_prime_path, sorted(arm_b_prime_pool), seed=args.seed, exclude=sample_b_keys
        )
    else:
        bp_draw = arms.write_draw_file(
            arm_b_prime_path,
            sorted(arm_b_prime_pool),
            n=e1.PRECISION_N,
            seed=args.seed,
            max_sitemap_id=max_sid,
            exclude=sample_b_keys,
        )
        sample_b_prime_keys = [(int(s), str(t)) for s, t in bp_draw["keys"]]

    union_keys = list(dict.fromkeys(list(sample_b_keys) + list(sample_b_prime_keys) + list(recall_200_keys)))
    union_items = [all_pairs[k] for k in union_keys]

    verdicts, unjudged, p_stopped, panel_usd = _judge_union(
        union_items,
        guide,
        args.workers,
        prior_spend + verify_usd,
        usage_ds,
        lock,
        spend_path=B_PRIME_SPEND_PATH,
        max_usd=B_PRIME_MAX_USD,
    )
    session_usd = verify_usd + panel_usd
    total_usd = prior_spend + session_usd
    if p_stopped or unjudged:
        print(
            f"INCOMPLETE (panel): {len(verdicts)}/{len(union_items)} judged, {len(unjudged)} unjudged"
            f"{', stopped: ' + p_stopped if p_stopped else ''}; "
            f"session ${session_usd:.4f}, cumulative ${total_usd:.4f}"
        )
        return 2

    res_b = _score_arm("B", sample_b_keys, arm_b_pool, recall_200_keys, all_pairs, verdicts)
    res_b_prime = _score_arm("B'", sample_b_prime_keys, arm_b_prime_pool, recall_200_keys, all_pairs, verdicts)
    dev_bar = (
        "MET"
        if (res_b_prime["wilson_lb"] >= arms.WIN_LB_BAR and res_b_prime["recall"] >= arms.WIN_RECALL_BAR)
        else "MISSED"
    )
    frozen_arm = arms.pick_t2_arm(
        res_b["wilson_lb"], res_b["recall"], res_b_prime["wilson_lb"], res_b_prime["recall"]
    )

    dev_results = {
        "seed": args.seed,
        "max_sitemap_id": max_sid,
        "dev_bar": dev_bar,
        "arm_b": {
            "draw_path": str(arm_b_path.relative_to(REPO_ROOT)).replace("\\", "/"),
            "failures": res_b["failures"],
            "n_a": res_b["n_a"],
            "precision": res_b["precision"],
            "wilson_lb": res_b["wilson_lb"],
            "recall": res_b["recall"],
            "recall_ci": res_b["recall_ci"],
        },
        "arm_b_prime": {
            "draw_path": str(arm_b_prime_path.relative_to(REPO_ROOT)).replace("\\", "/"),
            "failures": res_b_prime["failures"],
            "n_a": res_b_prime["n_a"],
            "precision": res_b_prime["precision"],
            "wilson_lb": res_b_prime["wilson_lb"],
            "recall": res_b_prime["recall"],
            "recall_ci": res_b_prime["recall_ci"],
        },
    }
    target_freeze = freeze_path or T2_FREEZE_PATH
    expected_freeze = arms.build_t2_freeze_payload(
        arm=frozen_arm,
        verifier_model=verifier_model,
        guide_text=guide,
        guide_path=e1.FROZEN_GUIDE_PATH,
        dev_results=dev_results,
    )
    if target_freeze.exists():
        arms.verify_t2_freeze_file(target_freeze, expected_freeze)
    else:
        arms.write_t2_freeze_file(
            target_freeze,
            arm=frozen_arm,
            verifier_model=verifier_model,
            guide_text=guide,
            guide_path=e1.FROZEN_GUIDE_PATH,
            dev_results=dev_results,
        )

    print(f"guide: {e1.FROZEN_GUIDE_PATH} sha256={e1.FROZEN_GUIDE_SHA256}")
    print(
        f"frozen dev window {e1.DEV_START}..{e1.DEV_END} (max_sitemap_id={max_sid}, "
        f"{len(articles)} articles, U={len(all_pairs)}, recall_draw={len(recall_200_keys)})"
    )
    for res in (res_b, res_b_prime):
        ci_lo, ci_hi = res["recall_ci"]
        print(
            f"Arm {res['name']}: pool_A={res['pool_a']}, failures={res['failures']}/{res['n_a']}, "
            f"precision={res['precision']:.4f}, Wilson LB={res['wilson_lb']:.4f}, "
            f"recall={res['recall']:.4f} [{ci_lo:.4f}, {ci_hi:.4f}] (Kish n_eff={res['n_eff']:.1f}; "
            f"other about {res['other_about']}/{res['n_other']})"
        )
    print(
        f"Arm B' verifier ({verifier_model}): bands={dict(bp_bands)}, "
        f"ambiguous={len(bp_amb)}, verified_about={len(bp_verified_a)}"
    )
    print(f"DEV BAR: {dev_bar}")
    print(f"FROZEN FOR T2: {frozen_arm}")
    print(
        f"spend: session ${session_usd:.4f} (verifier ${verify_usd:.4f}, panel ${panel_usd:.4f}), "
        f"cumulative ${total_usd:.4f} (cap <= ${B_PRIME_MAX_USD:.2f})"
    )

    report = {
        "seed": args.seed,
        "guide_path": e1.FROZEN_GUIDE_PATH,
        "guide_sha256": e1.FROZEN_GUIDE_SHA256,
        "verifier_prompt_sha256": expected_freeze["verifier_prompt_sha256"],
        "max_sitemap_id": max_sid,
        "n_articles": len(articles),
        "candidate_pool_size": len(all_pairs),
        "verifier_model": verifier_model,
        "arm_b_prime_bands": dict(bp_bands),
        "arm_b_prime_ambiguous": len(bp_amb),
        "arm_b_prime_verified_about": len(bp_verified_a),
        "arm_b": res_b,
        "arm_b_prime": res_b_prime,
        "dev_bar": dev_bar,
        "frozen_for_t2": frozen_arm,
        "freeze_path": str(target_freeze.relative_to(REPO_ROOT)).replace("\\", "/") if target_freeze.is_relative_to(REPO_ROOT) else str(target_freeze),
        "spend": {
            "verifier_session_usd": verify_usd,
            "panel_session_usd": panel_usd,
            "session_usd": session_usd,
            "cumulative_usd": total_usd,
            "cap_usd": B_PRIME_MAX_USD,
        },
    }
    report_path = OUT_DIR / f"e1_b_prime_{args.seed}.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {report_path.relative_to(REPO_ROOT)}")
    return 0 if total_usd <= B_PRIME_MAX_USD else 2


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dev", action="store_true", help="run method search on frozen Nov 2026 dev draws")
    ap.add_argument("--dev-b-prime", action="store_true", help="run B' round on fresh disjoint Nov draw and freeze B or B' for T2")
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--verifier-model", default=DEFAULT_VERIFIER_MODEL)
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    ap.add_argument("--freeze-draw", type=Path, default=None, help="freeze a 200-pair recall draw to this path")
    ap.add_argument("--freeze-b-prime-draw", type=Path, default=None, help="freeze a disjoint B' 150-pair draw to this path")
    ap.add_argument("--freeze-t2", type=Path, default=None, help="write the T2 freeze file to this path (exits 2 if present)")
    ap.add_argument("--out", type=Path, default=None, help="explicit output path when overwriting a frozen draw")
    args = ap.parse_args(argv)

    if args.freeze_draw is not None:
        arms.check_draw_writable(args.freeze_draw, out=args.out)
        _, _, _, _, pairs = _load_corpus()
        payload = arms.write_draw_file(args.freeze_draw, list(pairs.keys()), n=e1.RECALL_OTHER_N, seed=args.seed, out=args.out)
        print(f"froze {payload['n']} keys (max_sitemap_id={payload['max_sitemap_id']}) to {args.out or args.freeze_draw}")
        return 0

    if args.freeze_b_prime_draw is not None:
        arms.check_draw_writable(args.freeze_b_prime_draw, out=args.out)
        arm_b_path = DATA_DIR / f"e1_dev_{args.seed}_arm_b.json"
        arm_b_meta = json.loads(arm_b_path.read_text(encoding="utf-8"))
        max_sid = int(arm_b_meta["max_sitemap_id"])
        sample_b_keys = [(int(s), str(t)) for s, t in arm_b_meta["keys"]]
        universe, short_map, short_re, articles, all_pairs = _load_corpus(max_sitemap_id=max_sid)
        _, bp_clear_a, bp_amb = _route_arm_b_pool(articles, all_pairs, universe, short_map, short_re, b_prime=True)
        guide = e1._load_frozen_guide()
        verifier_model = validate_verifier_model(args.verifier_model)
        sql_client = SQLAlchemyClient()
        usage_ds = SQLAlchemyKnowledgeDataSource(sql_client)
        verify_labels, v_stopped, _ = _run_verifier_band(
            bp_amb, guide, verifier_model, args.workers, _load_search_spend(B_PRIME_SPEND_PATH), usage_ds, threading.Lock(),
            spend_path=B_PRIME_SPEND_PATH, max_usd=B_PRIME_MAX_USD,
        )
        if v_stopped:
            raise SystemExit(2)
        bp_pool = bp_clear_a | {(it.sitemap_id, it.ticker) for it in bp_amb if verify_labels.get(it.key) == "about"}
        payload = arms.write_draw_file(
            args.freeze_b_prime_draw, sorted(bp_pool), n=e1.PRECISION_N, seed=args.seed,
            out=args.out, max_sitemap_id=max_sid, exclude=sample_b_keys,
        )
        print(f"froze {payload['n']} B' keys (max_sitemap_id={payload['max_sitemap_id']}) to {args.out or args.freeze_b_prime_draw}")
        return 0

    if args.freeze_t2 is not None:
        if Path(args.freeze_t2).exists():
            print(f"SYS-287: refusing to overwrite existing freeze file {args.freeze_t2}", file=sys.stderr)
            raise SystemExit(2)
        return _run_dev_b_prime(args, freeze_path=args.freeze_t2)

    if args.dev_b_prime:
        return _run_dev_b_prime(args)

    if not args.dev:
        ap.error("--dev or --dev-b-prime is required unless --freeze-draw / --freeze-b-prime-draw / --freeze-t2 is given")

    verifier_model = validate_verifier_model(args.verifier_model)
    guide = e1._load_frozen_guide()

    recall_path = DATA_DIR / f"e1_dev_{args.seed}_recall.json"
    perm_path = DATA_DIR / f"e1_dev_{args.seed}_precision_order.json"
    arm_a_path = DATA_DIR / f"e1_dev_{args.seed}_arm_a.json"
    arm_b_path = DATA_DIR / f"e1_dev_{args.seed}_arm_b.json"
    if not recall_path.exists() or not perm_path.exists():
        raise SystemExit(f"SYS-286: missing frozen draw files ({recall_path}, {perm_path})")

    recall_meta = json.loads(recall_path.read_text(encoding="utf-8"))
    max_sid = int(recall_meta["max_sitemap_id"])

    universe, short_map, short_re, articles, all_pairs = _load_corpus(max_sitemap_id=max_sid)
    recall_200_keys = arms.load_or_verify_draw(recall_path, list(all_pairs.keys()), seed=args.seed)
    perm_order = arms.load_or_verify_draw(perm_path, list(all_pairs.keys()), seed=args.seed)

    # Arm A tagging across all articles in the frozen dev window
    arm_a_pool: Set[Tuple[int, str]] = set()
    for sid, (src, posted_at, head, body, lead) in articles.items():
        tiers, _ = arms.arm_a_analyze(head, body, universe, short_map, short_re)
        for t, tr in tiers.items():
            if tr == "A" and (sid, t) in all_pairs:
                arm_a_pool.add((sid, t))

    # Arm B clear routing + ambiguous band
    arm_b_bands: collections.Counter = collections.Counter()
    arm_b_clear_a: Set[Tuple[int, str]] = set()
    ambiguous_items: List[e1.PairItem] = []
    for (sid, t), it in sorted(all_pairs.items()):
        _, _, head, body, _ = articles[sid]
        band = arms.arm_b_route(head, body, t, universe, short_map, short_re)
        arm_b_bands[band] += 1
        if band == "clear_A":
            arm_b_clear_a.add((sid, t))
        elif band == "ambiguous":
            ambiguous_items.append(it)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sql_client = SQLAlchemyClient()
    usage_ds = SQLAlchemyKnowledgeDataSource(sql_client)
    lock = threading.Lock()
    prior_spend = _load_search_spend()

    verify_labels, v_stopped, verify_usd = _run_verifier_band(
        ambiguous_items, guide, verifier_model, args.workers, prior_spend, usage_ds, lock
    )
    if v_stopped:
        total_now = prior_spend + verify_usd
        print(
            f"INCOMPLETE (verifier): {len(verify_labels)}/{len(ambiguous_items)} verified; "
            f"stopped: {v_stopped}; session ${verify_usd:.4f}, cumulative ${total_now:.4f}"
        )
        return 2

    arm_b_verified_a = {
        (it.sitemap_id, it.ticker)
        for it in ambiguous_items
        if verify_labels.get(it.key) == "about"
    }
    arm_b_pool = arm_b_clear_a | arm_b_verified_a

    sample_a_keys = _select_or_verify_arm_draw(arm_a_path, arm_a_pool, perm_order, max_sid, args.seed)
    sample_b_keys = _select_or_verify_arm_draw(arm_b_path, arm_b_pool, perm_order, max_sid, args.seed)

    union_keys = list(dict.fromkeys(list(sample_a_keys) + list(sample_b_keys) + list(recall_200_keys)))
    union_items = [all_pairs[k] for k in union_keys]

    verdicts, unjudged, p_stopped, panel_usd = _judge_union(
        union_items, guide, args.workers, prior_spend + verify_usd, usage_ds, lock
    )
    session_usd = verify_usd + panel_usd
    total_usd = prior_spend + session_usd
    if p_stopped or unjudged:
        print(
            f"INCOMPLETE (panel): {len(verdicts)}/{len(union_items)} judged, {len(unjudged)} unjudged"
            f"{', stopped: ' + p_stopped if p_stopped else ''}; "
            f"session ${session_usd:.4f}, cumulative ${total_usd:.4f}"
        )
        return 2

    res_a = _score_arm("A", sample_a_keys, arm_a_pool, recall_200_keys, all_pairs, verdicts)
    res_b = _score_arm("B", sample_b_keys, arm_b_pool, recall_200_keys, all_pairs, verdicts)
    winner = arms.pick_winner(res_a["wilson_lb"], res_a["recall"], res_b["wilson_lb"], res_b["recall"])

    print(f"guide: {e1.FROZEN_GUIDE_PATH} sha256={e1.FROZEN_GUIDE_SHA256}")
    print(
        f"frozen dev window {e1.DEV_START}..{e1.DEV_END} (max_sitemap_id={max_sid}, "
        f"{len(articles)} articles, U={len(all_pairs)}, recall_draw={len(recall_200_keys)})"
    )
    for res in (res_a, res_b):
        ci_lo, ci_hi = res["recall_ci"]
        print(
            f"Arm {res['name']}: pool_A={res['pool_a']}, failures={res['failures']}/{res['n_a']}, "
            f"precision={res['precision']:.4f}, Wilson LB={res['wilson_lb']:.4f}, "
            f"recall={res['recall']:.4f} [{ci_lo:.4f}, {ci_hi:.4f}] (Kish n_eff={res['n_eff']:.1f}; "
            f"other about {res['other_about']}/{res['n_other']})"
        )
    print(
        f"Arm B verifier ({verifier_model}): bands={dict(arm_b_bands)}, "
        f"ambiguous={len(ambiguous_items)}, verified_about={len(arm_b_verified_a)}"
    )
    print(f"WINNER: {winner}")
    print(
        f"spend: session ${session_usd:.4f} (verifier ${verify_usd:.4f}, panel ${panel_usd:.4f}), "
        f"cumulative ${total_usd:.4f} (cap <= ${DEV_MAX_USD:.2f})"
    )

    report = {
        "seed": args.seed,
        "guide_path": e1.FROZEN_GUIDE_PATH,
        "guide_sha256": e1.FROZEN_GUIDE_SHA256,
        "max_sitemap_id": max_sid,
        "n_articles": len(articles),
        "candidate_pool_size": len(all_pairs),
        "verifier_model": verifier_model,
        "arm_b_bands": dict(arm_b_bands),
        "arm_b_ambiguous": len(ambiguous_items),
        "arm_b_verified_about": len(arm_b_verified_a),
        "arm_a": res_a,
        "arm_b": res_b,
        "winner": winner,
        "spend": {
            "verifier_session_usd": verify_usd,
            "panel_session_usd": panel_usd,
            "session_usd": session_usd,
            "cumulative_usd": total_usd,
            "cap_usd": DEV_MAX_USD,
        },
    }
    report_path = OUT_DIR / f"e1_search_{args.seed}.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {report_path.relative_to(REPO_ROOT)}")

    return 0 if total_usd <= DEV_MAX_USD else 2


if __name__ == "__main__":
    sys.exit(main())
