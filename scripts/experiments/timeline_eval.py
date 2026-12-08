"""SYS-240 (#520, ADR-036 R1-R3): what the entity-timeline research scripts share -- the R0 dev draw's articles, the
stored MiniLM L1 vectors, the judge panel, and the pure measures (syndication rate, hard-negative AUC with a
bootstrap CI, ADR-036's encoder rule, per-veto shares, the loosest safe atom cut).

The window is the last WINDOW_DAYS days by `posted_at`. `published_at` exists only from 2026-11-16 (SYS-114, no
backfill), so an older row is placed at the WIB midnight of its posted_at date, as OPS-57's anchors do; a 48 h pair
window on such rows is a 2-3 calendar-day window. Read-only on the database except the panel's `eval:` usage rows.
"""
import contextlib
import importlib.util
import json
import os
import random
import re
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, NamedTuple, Sequence, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

DEV_ENTITIES = os.path.join(ROOT, "reports", "timeline_eval", "dev_entities.json")     # SYS-243's R0 draw
OUT_DIR = os.path.join(ROOT, "reports", "timeline_eval")
WINDOW_DAYS = 60
LEAD_PARAGRAPHS = 2             # an article's lead: its first two paragraphs (what NEWS_L1 embeds)
VETOES = ("conflicting_date", "conflicting_number", "disjoint_entities")
_WORD = re.compile(r"\w+")


class Row(NamedTuple):
    sitemap_id: int
    source: str
    published_at: object        # tz-aware datetime
    title: str
    body: str
    lead: str
    entities: Dict[int, str]    # entity_id -> name, every entity the article mentions


# ---------------------------------------------------------------------------------------------- pure measures

def lead_of(body: str) -> str:
    paragraphs = [p.strip() for p in (body or "").split("\n") if p.strip()]
    return " ".join(paragraphs[:LEAD_PARAGRAPHS])


def title_words(title: str) -> set:
    return set(_WORD.findall((title or "").lower()))


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def syndication_stats(groups) -> Tuple[int, int, int, float]:
    """(groups, articles, groups of >= 2 articles, syndication rate): the share of articles that are a copy of an
    earlier one, (articles - groups) / articles."""
    n_articles = sum(g.n_articles for g in groups)
    n_multi = sum(g.n_articles >= 2 for g in groups)
    return len(groups), n_articles, n_multi, (n_articles - len(groups)) / n_articles if n_articles else 0.0


def sample_multi_groups(groups_by_entity: Dict[Tuple[int, str], Sequence], n: int, seed: int):
    """`n` seeded (entity_id, name, group) of the groups with >= 2 articles, or all of them when fewer."""
    pool = [(eid, name, g) for (eid, name), groups in sorted(groups_by_entity.items())
            for g in sorted(groups, key=lambda g: g.canonical.sitemap_id) if g.n_articles >= 2]
    return random.Random(seed).sample(pool, min(n, len(pool)))


def auc(pos: Sequence[float], neg: Sequence[float]) -> float:
    """P(a positive scores above a negative), ties half: the Mann-Whitney U over the two samples."""
    from scipy.stats import rankdata
    pos, neg = np.asarray(pos, dtype=float), np.asarray(neg, dtype=float)
    if not len(pos) or not len(neg):
        raise ValueError(f"AUC needs both samples, got {len(pos)} positives and {len(neg)} negatives")
    ranks = rankdata(np.concatenate([pos, neg]))
    u = ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2
    return float(u / (len(pos) * len(neg)))


def _resamples(n_pos: int, n_neg: int, seed: int, n_boot: int):
    rng = np.random.default_rng(seed)
    for _ in range(n_boot):
        yield rng.integers(0, n_pos, n_pos), rng.integers(0, n_neg, n_neg)


def auc_ci(pos, neg, seed: int = 20261124, n_boot: int = 2000) -> Tuple[float, float]:
    """The 95% percentile-bootstrap CI of the AUC (positives and negatives resampled separately)."""
    pos, neg = np.asarray(pos, dtype=float), np.asarray(neg, dtype=float)
    boots = [auc(pos[i], neg[j]) for i, j in _resamples(len(pos), len(neg), seed, n_boot)]
    return float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


def auc_diff_ci(pos_a, neg_a, pos_b, neg_b, seed: int = 20261124, n_boot: int = 2000) -> Tuple[float, float]:
    """The 95% CI of AUC(a) - AUC(b) on the same pairs, both arms resampled with the same indices."""
    pos_a, neg_a, pos_b, neg_b = (np.asarray(x, dtype=float) for x in (pos_a, neg_a, pos_b, neg_b))
    if len(pos_a) != len(pos_b) or len(neg_a) != len(neg_b):
        raise ValueError("a paired AUC difference needs both arms scored on the same pairs")
    boots = [auc(pos_a[i], neg_a[j]) - auc(pos_b[i], neg_b[j]) for i, j in
             _resamples(len(pos_a), len(neg_a), seed, n_boot)]
    return float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


def choose_encoder(scores: Dict[str, Tuple[Sequence[float], Sequence[float]]], candidate: str,
                   incumbents: Sequence[str], seed: int = 20261124) -> Tuple[str, str]:
    """ADR-036 R2: adopt `candidate` only if it beats every incumbent beyond the dev CI (the paired AUC-difference
    CI lies above 0); otherwise the incumbent with the higher AUC, the first listed on a tie. (choice, why)."""
    lows = {inc: auc_diff_ci(*scores[candidate], *scores[inc], seed=seed)[0] for inc in incumbents}
    if all(lo > 0 for lo in lows.values()):
        return candidate, "beats " + ", ".join(f"{inc} (diff CI low {lo:+.3f})" for inc, lo in lows.items())
    best = max(incumbents, key=lambda inc: (auc(*scores[inc]), -incumbents.index(inc)))
    held = [f"{inc} (diff CI low {lo:+.3f})" for inc, lo in lows.items() if lo <= 0]
    return best, f"{candidate} does not beat " + ", ".join(held) + f"; {best} has the higher incumbent AUC"


def veto_kinds(card_a, card_b, target_id: int) -> set:
    """Every branch veto that would refuse the two cards on its own kind of fact (event_card.veto returns only the
    first one)."""
    from newscrawler.core import event_card
    only = {"conflicting_date": dict(numbers=[], entities=[]),
            "conflicting_number": dict(dates=[], entities=[]),
            "disjoint_entities": dict(dates=[], numbers=[])}
    return {kind for kind, blank in only.items()
            if event_card.veto(card_a._replace(**blank), card_b._replace(**blank), target_id) == kind}


def loosest_cut(grid: Sequence[float], hard_negative_distances: Sequence[float]):
    """The largest cut of `grid` below every hard negative's cophenetic distance (complete linkage puts two articles
    in one atom iff that distance is <= the cut), or None when even the tightest grid cut merges one."""
    floor = min(hard_negative_distances) if hard_negative_distances else float("inf")
    safe = [c for c in grid if c < floor]
    return max(safe) if safe else None


def size_distribution(sizes: Sequence[int]) -> Dict[str, float]:
    sizes = np.asarray(sizes)
    return {"atoms": int(len(sizes)), "singleton_share": float((sizes == 1).mean()) if len(sizes) else 0.0,
            "p50": float(np.percentile(sizes, 50)), "p90": float(np.percentile(sizes, 90)), "max": int(sizes.max())}


# ---------------------------------------------------------------------------------------------- data and models

def dev_entities() -> List[dict]:
    if not os.path.exists(DEV_ENTITIES):
        raise SystemExit(f"no dev draw at {DEV_ENTITIES}: run scripts/experiments/timeline_r0_draws.py (SYS-243)")
    with open(DEV_ENTITIES, encoding="utf-8") as f:
        return json.load(f)["entities"]


def client():
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    return SQLAlchemyClient()


def load_rows(session, entity_id: int) -> List[Row]:
    """The entity's central articles of the window -- named in the headline or the lead, /entitas's rule (owner
    decision 5, SYS-250) -- earliest first, each with every entity it mentions."""
    from sqlalchemy import text
    from newscrawler.web.entity_pages import _names_pattern
    rows = session.execute(text(
        "SELECT DISTINCT s.sitemap_id, s.sources, COALESCE(s.published_at, to_timestamp(CAST(s.posted_at AS text) "
        "|| ' +07', 'YYYYMMDD TZH')) AS published_at, s.headline, a.extracted_text FROM entity_mentions m "
        "JOIN sitemaps s ON s.sitemap_id = m.sitemap_id JOIN articles a ON a.sitemap_id = s.sitemap_id "
        "WHERE m.entity_id = :e AND s.posted_at >= CAST(to_char(now() - make_interval(days => :d), 'YYYYMMDD') "
        "AS integer)"), {"e": entity_id, "d": WINDOW_DAYS}).fetchall()
    if rows:        # an empty window has nothing unfiltered to leak
        pattern = _names_pattern([r[0] for r in session.execute(text(
            "SELECT name FROM entities WHERE entity_id = :e "
            "UNION SELECT alias_name FROM entity_aliases WHERE entity_id = :e"), {"e": entity_id})])
        if pattern is None:
            raise ValueError(f"entity {entity_id} has no name or alias to tell a central article by")
        rows = [r for r in rows if pattern.search((r.headline or "").casefold())
                or pattern.search(lead_of(r.extracted_text).casefold())]
    ids = [r.sitemap_id for r in rows]
    entities: Dict[int, Dict[int, str]] = {}
    if ids:
        for sid, eid, name in session.execute(text(
                "SELECT DISTINCT m.sitemap_id, m.entity_id, e.name FROM entity_mentions m "
                "JOIN entities e USING (entity_id) WHERE m.sitemap_id = ANY(:ids)"), {"ids": ids}):
            entities.setdefault(sid, {})[eid] = name
    out = [Row(r.sitemap_id, r.sources, r.published_at, r.headline or "", r.extracted_text or "",
               lead_of(r.extracted_text), entities.get(r.sitemap_id, {})) for r in rows]
    return sorted(out, key=lambda r: (r.published_at, r.sitemap_id))


def syndication_article(row: Row, embedding=None):
    from newscrawler.core import syndication
    return syndication.Article(row.sitemap_id, row.source, row.published_at, row.title, row.body, embedding)


def card_article(row: Row):
    from newscrawler.core import event_card
    return event_card.Article(row.sitemap_id, row.published_at, row.title, row.lead, row.entities)


def l1_vectors() -> Dict[int, np.ndarray]:
    """sitemap_id -> its stored NEWS_L1 vector (the MiniLM the FAISS store uses), read-only."""
    from langchain_community.embeddings import HuggingFaceEmbeddings
    from newscrawler.core.constants import EMBEDDING_MODEL_HF, VECTOR_DB_NAME_L1
    from newscrawler.core.utils.hf_cache import resolve_model
    from newscrawler.infrastructure.datasource.dataflow.write.faiss.index_generation import load_index
    emb = HuggingFaceEmbeddings(model_name=resolve_model(EMBEDDING_MODEL_HF),
                                encode_kwargs={"normalize_embeddings": True})
    vs = load_index(os.path.join(ROOT, VECTOR_DB_NAME_L1), emb)
    out = {}
    for pos, doc_id in vs.index_to_docstore_id.items():
        sid = vs.docstore.search(doc_id).metadata.get("sitemap_id")
        if sid is not None:
            out[int(sid)] = vs.index.reconstruct(int(pos))
    return out


def read_jsonl(path: str) -> Tuple[List[dict], List[int]]:
    """(rows, numbers of the lines that are not whole JSON). Two processes appending to one file tear a line
    (SYS-269 B2); the caller names the skipped lines, never drops them silently."""
    rows, torn = [], []
    with open(path, encoding="utf-8") as f:
        for number, line in enumerate(f, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    torn.append(number)
    return rows, torn


def warn_torn(path: str, torn: Sequence[int]) -> None:
    if torn:
        print(f"WARNING {path}: skipped {len(torn)} torn lines {list(torn)[:10]}", file=sys.stderr, flush=True)


@contextlib.contextmanager
def exclusive_run(name: str, directory: str = ""):
    """Exit 2 while another process holds `name`: two --dev-b runs appended to one ledger and cache (SYS-269 B2)."""
    handle = open(os.path.join(directory or tempfile.gettempdir(), f"newsagg_{name}.lock"), "a+")
    try:
        handle.seek(0)
        if sys.platform == "win32":
            import msvcrt
            lock = lambda: msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)  # noqa: E731
            unlock = lambda: msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)  # noqa: E731
        else:
            import fcntl
            lock = lambda: fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)  # noqa: E731
            unlock = lambda: fcntl.flock(handle, fcntl.LOCK_UN)  # noqa: E731
        try:
            lock()
        except OSError:
            print(f"{name} is already running in another process; two runs would tear its ledger and caches",
                  file=sys.stderr, flush=True)
            raise SystemExit(2)
        try:
            yield
        finally:
            handle.seek(0)
            unlock()
    finally:
        handle.close()


def panel_script():
    """scripts/judge_panel.py as a module: its judges (DeepSeek + GLM through SumoPod) and judge_all."""
    spec = importlib.util.spec_from_file_location("judge_panel_script", os.path.join(ROOT, "scripts", "judge_panel.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def panel(task, db_client):
    """The frozen two-family panel on `task`, its replies cached in reports/judge_panel/<task>_cache.jsonl (shared
    with scripts/judge_panel.py), usage logged as eval:<model>."""
    from newscrawler.core import judge_panel as jp
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    script = panel_script()
    cache_path = os.path.join(ROOT, "reports", "judge_panel", f"{task.name}_cache.jsonl")
    cache = {}
    if os.path.exists(cache_path):
        rows, torn = read_jsonl(cache_path)
        warn_torn(cache_path, torn)
        for row in rows:
            cache[(row["judge"], row["key"])] = row["reply"]
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)

    cache_lock = threading.Lock()

    def remember(judge, key, reply):
        with cache_lock:
            with open(cache_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"judge": judge, "key": key, "reply": reply}, ensure_ascii=False) + "\n")

    guide = open(os.path.join(ROOT, task.guide), encoding="utf-8").read()
    usage = SQLAlchemyKnowledgeDataSource(db_client)

    def log_usage(model_key, inp, out, usd):
        with cache_lock:
            usage.increment_api_call_count(model_key, inp, out, usd)

    p = jp.Panel(task, script.judges(), log_usage, guide, cache, remember)
    p._lock = cache_lock
    return p, script


def judge_all_parallel(panel, items: dict, max_usd: float, workers: int = 8, retries: int = 1):
    """Concurrent drop-in for scripts/judge_panel.py::judge_all with progress logging and transient retry."""
    from newscrawler.core import judge_panel as jp
    from newscrawler.core.extraction_provider import ProviderQuotaExhausted

    lock = getattr(panel, "_lock", None) or threading.Lock()
    verdicts, unjudged, stopped = {}, [], None
    stop_flag = threading.Event()
    total = len(items)
    done = 0

    def _one(item_id, item):
        nonlocal stopped
        if stop_flag.is_set():
            return item_id, None, None
        with lock:
            if panel.spent >= max_usd:
                stopped = f"budget (${panel.spent:.4f} of ${max_usd:.2f})"
                stop_flag.set()
                return item_id, None, None
        for attempt in range(retries + 1):
            if stop_flag.is_set():
                return item_id, None, None
            try:
                return item_id, panel.judge(item, key=item_id), None
            except jp.NoAnswer as e:
                if attempt == retries:
                    return item_id, None, str(e)
            except ProviderQuotaExhausted as e:
                with lock:
                    stopped = f"quota ({e.quota})"
                stop_flag.set()
                return item_id, None, None
        return item_id, None, "no answer"

    # Judge cached items inline first, then fan out uncached network calls across workers
    jnames = [j.name for j in panel.judges]
    uncached = []
    for k, item in items.items():
        if all((jn, k) in panel.cache for jn in jnames):
            verdicts[k] = panel.judge(item, key=k)
            done += 1
        else:
            uncached.append((k, item))
    if uncached:
        print(f"judging {len(uncached)} uncached of {total} items ({workers} workers)...", flush=True)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(_one, k, item) for k, item in uncached]
            for fut in as_completed(futs):
                item_id, verdict, err = fut.result()
                done += 1
                if verdict is not None:
                    verdicts[item_id] = verdict
                elif not stop_flag.is_set():
                    if err:
                        print(err, file=sys.stderr, flush=True)
                    unjudged.append(item_id)
                if done % 100 == 0 or done == total:
                    print(f"  progress: {done}/{total} ({len(verdicts)} judged, {len(unjudged)} unjudged, "
                          f"spend ${panel.spent:.4f})", flush=True)
    return verdicts, unjudged, stopped


def panel_article(row: Row) -> dict:
    from newscrawler.core.event_card import LEAD_CHARS
    return {"date": row.published_at.strftime("%Y-%m-%d"), "source": row.source, "headline": row.title,
            "lead": " ".join(row.lead.split())[:LEAD_CHARS]}


def write_report(name: str, data: dict) -> str:
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, name)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
        f.write("\n")
    return path
