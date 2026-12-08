"""SYS-289 (#600): Measure cross-entity moment leaks and evaluate candidate attachment gates.

    venv\\Scripts\\python.exe scripts/experiments/entity_attachment_eval.py --dev --seed 20261206
    venv\\Scripts\\python.exe scripts/experiments/entity_attachment_eval.py --freeze-draw PATH [--out PATH]

Evaluates candidate attachment gates (baseline, min central_count/share, entity-scoped outlet salience,
roundup-bridge filter, and composites) on a frozen stratified prod draw scored by the frozen strict-AND
two-family judge panel (`deepseek-v4-flash` + `glm-5.3-flash`), with `PT Petrosea Tbk` / `event_id=11093`
always tracked as a sentinel.

Read-only on corpus database tables; logs LLM usage only as `eval:<model>` in `api_usage_log`.
"""
import argparse
import collections
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import sys
import threading
import time
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

import psycopg2
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
_THIS_DIR = Path(__file__).resolve().parent
for _p in (str(_THIS_DIR), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

load_dotenv(REPO_ROOT / ".env")

from newscrawler.core import entity_central, judge_panel as jp, moment_salience  # noqa: E402
from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL  # noqa: E402
from newscrawler.core.extraction_provider import (  # noqa: E402
    Completion,
    OpenAICompatProvider,
    ProviderQuotaExhausted,
    ProviderTransientError,
)
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (  # noqa: E402
    SQLAlchemyKnowledgeDataSource,
)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402


DEFAULT_SEED = 20261206
GLM_JUDGE = "glm-5.3-flash"
FROZEN_GUIDE_PATH = "data/timeline_eval/entity_attachment_guide.md"
FROZEN_GUIDE_SHA256 = "4b31ab932624b5cbb831d26fd4f1da1ac814f23a6c24b8ae0154aeea7ece298f"

DEFAULT_DRAW_PATH = REPO_ROOT / "data" / "timeline_eval" / "sys289_dev_draw_20261206.json"
OUT_DIR = REPO_ROOT / "reports" / "timeline_eval"
PANEL_CACHE_PATH = OUT_DIR / "sys289_panel_cache.jsonl"
SPEND_PATH = OUT_DIR / "sys289_spend.jsonl"
REPORT_PATH = OUT_DIR / "sys289_eval_20261206.json"

MAX_USD = 2.00
DEFAULT_WORKERS = 6
JUDGE_RETRIES = 4
WILSON_Z_TWO_SIDED = 1.96
LEAD_CHARS_EVENT = 220
LEAD_CHARS_CENTRAL = 260

SENTINEL_KEY: Tuple[int, int] = (3965, 11093)  # PT Petrosea Tbk on Bayan RUPSLB moment

STRATA_ORDER: Tuple[str, ...] = (
    "singleton",
    "small_2_4",
    "multi_cc1",
    "multi_low_share",
    "multi_high_share",
)
STRATA_TARGETS: Dict[str, int] = {
    "singleton": 40,
    "small_2_4": 60,
    "multi_cc1": 100,
    "multi_low_share": 60,
    "multi_high_share": 40,
}

ROUNDUP_HEADLINE_RE = re.compile(
    r"\b("
    r"jadwal\s+(?:rups\w*|dividen|emiten|cum\s+date|aksi\s+korporasi)"
    r"|agenda\s+(?:rups\w*|emiten|bursa|hari\s+ini)"
    r"|berita\s+populer|terpopuler|populer\s+sepekan|rangkuman|kilas\s+(?:berita|pasar|emiten)"
    r"|top\s+gainers?|top\s+losers?|rekomendasi\s+saham|saham\s+pilihan"
    r"|daftar\s+(?:saham|emiten|saham-saham)|sejumlah\s+emiten|aksi\s+korporasi\s+hari\s+ini"
    r"|(?:[3-9]|[1-9]\d+)\s+(?:emiten|saham|tokoh|berita|perusahaan|fakta)"
    r")\b",
    re.I,
)
TICKER_CODE_RE = re.compile(r"\b([A-Z]{4})\b")
NON_TICKER_UPPER_RE = frozenset({"RUPS", "IHSG", "IDX", "BEI", "KPK", "DPR", "MPR", "OJK", "BI", "AS", "RI", "PSSI"})


@dataclass(frozen=True)
class PoolRow:
    entity_id: int
    event_id: int
    n_articles: int
    central_count: int


@dataclass(frozen=True)
class CentralArticleInfo:
    sitemap_id: int
    canonical_sitemap_id: int
    source: str
    headline: str
    lead: str
    in_headline: bool
    n_central_entities: int
    n_unique_event_entities: int


@dataclass(frozen=True)
class AttachmentRecord:
    entity_id: int
    entity_name: str
    entity_type: str
    event_id: int
    event_date: date
    n_articles: int
    n_canonical: int
    n_outlets: int
    event_outlet_counts: Dict[str, int]
    central_count: int
    central_canonical: int
    central_outlets: int
    entity_outlet_counts: Dict[str, int]
    headline_central_count: int
    salience_baseline: float
    salience_entity_scoped: float
    shown_baseline: bool
    shown_entity_scoped: bool
    central_articles: Tuple[CentralArticleInfo, ...]
    stratum: str

    @property
    def key(self) -> Tuple[int, int]:
        return (self.entity_id, self.event_id)

    @property
    def key_str(self) -> str:
        return f"{self.entity_id}|{self.event_id}"

    @property
    def central_share(self) -> float:
        return self.central_count / max(1, self.n_articles)

    @property
    def salience_ratio(self) -> float:
        if self.salience_baseline <= 0.0:
            return 1.0 if self.salience_entity_scoped > 0.0 else 0.0
        return self.salience_entity_scoped / self.salience_baseline


# ---------------------------------------------------------------------------
# Pure strata & frozen draw helpers (AC1, AC2)
# ---------------------------------------------------------------------------


def assign_stratum(n_articles: int, central_count: int) -> str:
    """Assign deterministic stratum from event article count and entity central count."""
    if n_articles <= 1:
        return "singleton"
    if n_articles <= 4:
        return "small_2_4"
    if central_count <= 1:
        return "multi_cc1"
    if (central_count / n_articles) < 0.25:
        return "multi_low_share"
    return "multi_high_share"


def stratified_draw(
    pool: Sequence[PoolRow],
    seed: int,
    targets: Optional[Mapping[str, int]] = None,
    max_event_id: Optional[int] = None,
) -> dict:
    """Deterministically draw stratified `(entity_id, event_id)` keys capped at `max_event_id`."""
    resolved_targets = dict(STRATA_TARGETS if targets is None else targets)
    filtered = [
        r for r in pool
        if max_event_id is None or int(r.event_id) <= int(max_event_id)
    ]
    cap_eid = (
        max((int(r.event_id) for r in filtered), default=0)
        if max_event_id is None
        else int(max_event_id)
    )

    by_stratum: Dict[str, List[Tuple[int, int]]] = {s: [] for s in STRATA_ORDER}
    seen: Set[Tuple[int, int]] = set()
    for r in filtered:
        key = (int(r.entity_id), int(r.event_id))
        if key in seen:
            continue
        seen.add(key)
        s = assign_stratum(int(r.n_articles), int(r.central_count))
        by_stratum[s].append(key)

    rng = random.Random(seed)
    keys_out: List[dict] = []
    pop_counts: Dict[str, int] = {}
    for s in STRATA_ORDER:
        bucket = sorted(by_stratum[s])
        pop_counts[s] = len(bucket)
        k_target = int(resolved_targets.get(s, 0))
        if k_target <= 0:
            continue
        sampled = rng.sample(bucket, min(k_target, len(bucket)))
        for eid, evid in sorted(sampled):
            keys_out.append({"entity_id": eid, "event_id": evid, "stratum": s})

    return {
        "seed": int(seed),
        "max_event_id": cap_eid,
        "strata_targets": resolved_targets,
        "strata_population": pop_counts,
        "keys": keys_out,
    }


def check_draw_writable(path: Path, out: Optional[Path] = None) -> Path:
    """Refuse overwriting an existing draw file unless `--out` is explicitly provided."""
    target = Path(out) if out is not None else Path(path)
    if out is None and target.exists():
        print(
            f"SYS-289: refusing to overwrite existing draw file {target} without --out",
            file=sys.stderr,
            flush=True,
        )
        raise SystemExit(2)
    return target


def write_draw_file(
    path: Path,
    pool: Sequence[PoolRow],
    seed: int,
    *,
    targets: Optional[Mapping[str, int]] = None,
    out: Optional[Path] = None,
    max_event_id: Optional[int] = None,
) -> dict:
    """Write a frozen stratified draw JSON file, exiting 2 on overwrite without `--out`."""
    target = check_draw_writable(Path(path), out=out)
    payload = stratified_draw(pool, seed=seed, targets=targets, max_event_id=max_event_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def load_or_verify_draw(path: Path, pool: Sequence[PoolRow], seed: int) -> dict:
    """Load an existing frozen draw JSON and verify reproducibility against `pool` capped at `max_event_id`."""
    stored = json.loads(Path(path).read_text(encoding="utf-8"))
    if int(stored["seed"]) != int(seed):
        raise ValueError(f"draw seed {stored['seed']} != requested seed {seed}")
    recomputed = stratified_draw(
        pool,
        seed=int(stored["seed"]),
        targets=stored["strata_targets"],
        max_event_id=int(stored["max_event_id"]),
    )
    if recomputed["keys"] != stored["keys"]:
        raise ValueError(
            f"frozen draw {path} keys diverged when recomputed up to max_event_id={stored['max_event_id']}"
        )
    return stored


# ---------------------------------------------------------------------------
# Pure candidate gates (AC1, AC3)
# ---------------------------------------------------------------------------


def is_roundup_article(article: CentralArticleInfo, event_n_articles: int = 1) -> bool:
    """Detect whether a central article is a multi-entity roundup/schedule/listicle bridge."""
    head = article.headline or ""
    if ROUNDUP_HEADLINE_RE.search(head):
        return True
    codes = {c for c in TICKER_CODE_RE.findall(head) if c not in NON_TICKER_UPPER_RE}
    if len(codes) >= 3:
        return True
    if len(codes) >= 2 and (":" in head or "jadwal" in head.lower() or "rups" in head.lower()):
        return True
    if event_n_articles >= 5 and article.n_unique_event_entities >= 3 and article.n_central_entities >= 4:
        return True
    return False


def _gate_baseline(rec: AttachmentRecord) -> Tuple[bool, str]:
    keep = rec.central_count >= 1 and rec.shown_baseline
    return keep, "baseline_shown" if keep else "baseline_hidden"


def _gate_min_cc2_multi(rec: AttachmentRecord) -> Tuple[bool, str]:
    if rec.n_articles < 5:
        return True, "small_event_kept"
    keep = rec.central_count >= 2
    return keep, "cc>=2" if keep else f"dropped_cc1_in_multi(n={rec.n_articles})"


def _gate_min_share_10(rec: AttachmentRecord) -> Tuple[bool, str]:
    keep = rec.central_share >= 0.10
    return keep, f"share={rec.central_share:.2f}" if keep else f"dropped_share={rec.central_share:.2f}<0.10"


def _gate_min_share_15(rec: AttachmentRecord) -> Tuple[bool, str]:
    keep = rec.central_share >= 0.15
    return keep, f"share={rec.central_share:.2f}" if keep else f"dropped_share={rec.central_share:.2f}<0.15"


def _gate_min_cc2_and_share_10(rec: AttachmentRecord) -> Tuple[bool, str]:
    if rec.n_articles < 5:
        return True, "small_event_kept"
    keep = rec.central_count >= 2 and rec.central_share >= 0.10
    if keep:
        return True, f"cc={rec.central_count},share={rec.central_share:.2f}"
    return False, f"dropped_cc={rec.central_count},share={rec.central_share:.2f}"


def _gate_min_cc2_and_share_20(rec: AttachmentRecord) -> Tuple[bool, str]:
    if rec.n_articles < 5:
        return True, "small_event_kept"
    keep = rec.central_count >= 2 and rec.central_share >= 0.20
    if keep:
        return True, f"cc={rec.central_count},share={rec.central_share:.2f}"
    return False, f"dropped_cc={rec.central_count},share={rec.central_share:.2f}"


def _gate_min_cc2_and_outlets2_multi(rec: AttachmentRecord) -> Tuple[bool, str]:
    if rec.n_articles < 5:
        return True, "small_event_kept"
    ok_cc = rec.central_count >= 2
    ok_out = rec.n_outlets < 2 or rec.central_outlets >= 2
    keep = ok_cc and ok_out
    if keep:
        return True, f"cc={rec.central_count},outlets={rec.central_outlets}"
    return False, f"dropped_cc={rec.central_count},outlets={rec.central_outlets}/{rec.n_outlets}"


def _gate_entity_salience_rescore(rec: AttachmentRecord) -> Tuple[bool, str]:
    keep = rec.shown_entity_scoped
    return keep, f"entity_shown(sal={rec.salience_entity_scoped:.2f})" if keep else (
        f"dropped_rescore(sal={rec.salience_entity_scoped:.2f} vs {rec.salience_baseline:.2f})"
    )


def _gate_entity_salience_ratio_35(rec: AttachmentRecord) -> Tuple[bool, str]:
    if rec.n_articles <= 1:
        return True, "singleton_kept"
    keep = rec.shown_entity_scoped and rec.salience_ratio >= 0.35
    if keep:
        return True, f"sal_ratio={rec.salience_ratio:.2f}"
    return False, f"dropped_sal_ratio={rec.salience_ratio:.2f},shown={rec.shown_entity_scoped}"


def _gate_entity_salience_ratio_50(rec: AttachmentRecord) -> Tuple[bool, str]:
    if rec.n_articles <= 1:
        return True, "singleton_kept"
    keep = rec.shown_entity_scoped and rec.salience_ratio >= 0.50
    if keep:
        return True, f"sal_ratio={rec.salience_ratio:.2f}"
    return False, f"dropped_sal_ratio={rec.salience_ratio:.2f},shown={rec.shown_entity_scoped}"


def _non_roundup_central_count(rec: AttachmentRecord) -> int:
    if not rec.central_articles:
        return rec.central_count
    return sum(1 for a in rec.central_articles if not is_roundup_article(a, rec.n_articles))


def _gate_roundup_bridge_filter(rec: AttachmentRecord) -> Tuple[bool, str]:
    if rec.n_articles <= 1:
        return True, "singleton_kept"
    non_roundup = _non_roundup_central_count(rec)
    keep = non_roundup >= 1
    if keep:
        return True, f"non_roundup_central={non_roundup}"
    return False, "dropped_roundup_bridge_only"


def _gate_combo_cc2_share10_roundup(rec: AttachmentRecord) -> Tuple[bool, str]:
    if rec.n_articles <= 1:
        return True, "singleton_kept"
    non_roundup = _non_roundup_central_count(rec)
    if rec.n_articles < 5:
        keep = non_roundup >= 1
        return keep, f"small_non_roundup={non_roundup}" if keep else "dropped_small_roundup_only"
    keep = non_roundup >= 2 and rec.central_share >= 0.10
    if keep:
        return True, f"non_roundup={non_roundup},share={rec.central_share:.2f}"
    return False, f"dropped_non_roundup={non_roundup},share={rec.central_share:.2f}"


def _gate_combo_salience_ratio35_roundup(rec: AttachmentRecord) -> Tuple[bool, str]:
    ok_r, r_why = _gate_roundup_bridge_filter(rec)
    if not ok_r:
        return False, r_why
    return _gate_entity_salience_ratio_35(rec)


def _gate_combo_cc2_outlets2_roundup(rec: AttachmentRecord) -> Tuple[bool, str]:
    if rec.n_articles <= 1:
        return True, "singleton_kept"
    non_roundup = _non_roundup_central_count(rec)
    if rec.n_articles < 5:
        keep = non_roundup >= 1
        return keep, f"small_non_roundup={non_roundup}" if keep else "dropped_small_roundup_only"
    ok_out = rec.n_outlets < 2 or rec.central_outlets >= 2
    keep = non_roundup >= 2 and ok_out
    if keep:
        return True, f"non_roundup={non_roundup},outlets={rec.central_outlets}"
    return False, f"dropped_non_roundup={non_roundup},outlets={rec.central_outlets}/{rec.n_outlets}"


CANDIDATE_GATES: Dict[str, Callable[[AttachmentRecord], Tuple[bool, str]]] = {
    "baseline": _gate_baseline,
    "min_cc2_multi": _gate_min_cc2_multi,
    "min_share_10": _gate_min_share_10,
    "min_share_15": _gate_min_share_15,
    "min_cc2_and_share_10": _gate_min_cc2_and_share_10,
    "min_cc2_and_share_20": _gate_min_cc2_and_share_20,
    "min_cc2_and_outlets2_multi": _gate_min_cc2_and_outlets2_multi,
    "entity_salience_rescore": _gate_entity_salience_rescore,
    "entity_salience_ratio_35": _gate_entity_salience_ratio_35,
    "entity_salience_ratio_50": _gate_entity_salience_ratio_50,
    "roundup_bridge_filter": _gate_roundup_bridge_filter,
    "combo_cc2_share10_roundup": _gate_combo_cc2_share10_roundup,
    "combo_salience_ratio35_roundup": _gate_combo_salience_ratio35_roundup,
    "combo_cc2_outlets2_roundup": _gate_combo_cc2_outlets2_roundup,
}


def evaluate_arms(records: Sequence[AttachmentRecord]) -> Dict[str, dict]:
    """Deterministically apply every candidate gate to `records` and return kept/dropped summaries."""
    ordered = sorted(records, key=lambda r: (r.entity_id, r.event_id))
    out: Dict[str, dict] = {}
    for arm_name, gate_fn in CANDIDATE_GATES.items():
        kept_keys: List[Tuple[int, int]] = []
        dropped_keys: List[Tuple[int, int]] = []
        decisions: Dict[Tuple[int, int], Tuple[bool, str]] = {}
        for rec in ordered:
            keep, reason = gate_fn(rec)
            decisions[rec.key] = (bool(keep), reason)
            if keep:
                kept_keys.append(rec.key)
            else:
                dropped_keys.append(rec.key)
        out[arm_name] = {
            "total": len(ordered),
            "kept": len(kept_keys),
            "dropped": len(dropped_keys),
            "kept_keys": kept_keys,
            "dropped_keys": dropped_keys,
            "decisions": decisions,
        }
    return out


# ---------------------------------------------------------------------------
# Statistical estimators (Wilson intervals with Kish effective N)
# ---------------------------------------------------------------------------


def wilson_interval(k: float, n: float, z: float = WILSON_Z_TWO_SIDED) -> Tuple[float, float]:
    """Two-sided Wilson score interval at `z` (default 95%: z=1.96)."""
    if n <= 0.0:
        return 0.0, 0.0
    p = max(0.0, min(1.0, k / n))
    denom = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / denom
    spread = z * math.sqrt(max(0.0, p * (1.0 - p) / n + z * z / (4.0 * n * n))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)


def wilson_upper_effective(k: float, n: float, z: float = jp.Z_ONE_SIDED_95) -> float:
    """One-sided 95% Wilson upper bound supporting Kish effective sample size `n`."""
    if n <= 0.0:
        return 1.0
    p = max(0.0, min(1.0, k / n))
    denom = 1.0 + z * z / n
    centre = p + z * z / (2.0 * n)
    spread = z * math.sqrt(max(0.0, p * (1.0 - p) / n + z * z / (4.0 * n * n)))
    return min(1.0, (centre + spread) / denom)


def stratified_arm_metrics(
    records: Sequence[AttachmentRecord],
    verdicts: Mapping[str, jp.Verdict],
    decisions: Mapping[Tuple[int, int], Tuple[bool, str]],
    strata_population: Mapping[str, int],
    *,
    strata_subset: Optional[Iterable[str]] = None,
) -> dict:
    """Compute population-weighted false-attachment rate (Wilson 95% UB) and recall (95% Wilson CI)."""
    allowed = set(STRATA_ORDER if strata_subset is None else strata_subset)
    sub_records = [r for r in records if r.stratum in allowed]
    n_by_stratum = collections.Counter(r.stratum for r in sub_records)

    w_by_stratum: Dict[str, float] = {}
    for s, n_s in n_by_stratum.items():
        pop_s = float(strata_population.get(s, 0))
        w_by_stratum[s] = (pop_s / n_s) if (n_s > 0 and pop_s > 0) else 0.0

    kept_w = 0.0
    kept_w2 = 0.0
    kept_false_w = 0.0
    valid_w = 0.0
    valid_w2 = 0.0
    valid_kept_w = 0.0

    raw_kept = 0
    raw_kept_false = 0
    raw_valid = 0
    raw_valid_kept = 0

    for rec in sub_records:
        w = w_by_stratum.get(rec.stratum, 0.0)
        keep, _ = decisions[rec.key]
        is_valid = verdicts[rec.key_str].label == "valid"
        if keep:
            raw_kept += 1
            kept_w += w
            kept_w2 += w * w
            if not is_valid:
                raw_kept_false += 1
                kept_false_w += w
        if is_valid:
            raw_valid += 1
            valid_w += w
            valid_w2 += w * w
            if keep:
                raw_valid_kept += 1
                valid_kept_w += w

    far = (kept_false_w / kept_w) if kept_w > 0.0 else 0.0
    n_eff_far = (kept_w * kept_w / kept_w2) if kept_w2 > 0.0 else 0.0
    far_ub = wilson_upper_effective(far * n_eff_far, n_eff_far) if n_eff_far > 0.0 else 1.0

    recall = (valid_kept_w / valid_w) if valid_w > 0.0 else 0.0
    n_eff_rec = (valid_w * valid_w / valid_w2) if valid_w2 > 0.0 else 0.0
    rec_lo, rec_hi = wilson_interval(recall * n_eff_rec, n_eff_rec) if n_eff_rec > 0.0 else (0.0, 0.0)

    return {
        "n_records": len(sub_records),
        "raw_kept": raw_kept,
        "raw_dropped": len(sub_records) - raw_kept,
        "raw_kept_false": raw_kept_false,
        "raw_valid": raw_valid,
        "raw_valid_kept": raw_valid_kept,
        "est_pop_kept": kept_w,
        "far": far,
        "far_wilson_ub": far_ub,
        "n_eff_far": n_eff_far,
        "recall": recall,
        "recall_ci": (rec_lo, rec_hi),
        "n_eff_recall": n_eff_rec,
    }


# ---------------------------------------------------------------------------
# Database loading (read-only on corpus tables)
# ---------------------------------------------------------------------------


def _connect_readonly():
    con = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST"),
        port=os.getenv("POSTGRES_DB_PORT"),
        user=os.getenv("POSTGRES_DB_USER"),
        password=os.getenv("POSTGRES_DB_PASS"),
        dbname=os.getenv("POSTGRES_DB_NAME"),
    )
    con.set_session(readonly=True)
    return con


def load_prod_pool() -> List[PoolRow]:
    """Load all shown PERSON/ORGANIZATION `(entity_id, event_id)` rows from prod."""
    con = _connect_readonly()
    try:
        cur = con.cursor()
        cur.execute(
            """
            SELECT ee.entity_id, ee.event_id, e.n_articles, ee.central_count
            FROM entity_events ee
            JOIN events e ON e.event_id = ee.event_id
            JOIN entities ent ON ent.entity_id = ee.entity_id
            WHERE ee.shown = TRUE
              AND e.status <> 'retired'
              AND e.event_date IS NOT NULL
              AND ent.entity_type IN ('PERSON', 'ORGANIZATION')
            ORDER BY ee.entity_id, ee.event_id
            """
        )
        return [PoolRow(int(r[0]), int(r[1]), int(r[2]), int(r[3])) for r in cur.fetchall()]
    finally:
        con.close()


def _salience_base(outlet_counts: Mapping[str, int]) -> float:
    v = moment_salience.volume(outlet_counts)
    if v <= 0:
        return 0.0
    return math.log1p(v) * moment_salience.diversity_factor(outlet_counts)


def load_attachment_records(
    drawn_keys: Sequence[Tuple[int, int]],
    sentinel_key: Tuple[int, int] = SENTINEL_KEY,
) -> Tuple[List[AttachmentRecord], Dict[Tuple[int, int], dict]]:
    """Load full evidence and entity-scoped rescoring for drawn keys + sentinel from prod."""
    target_keys: List[Tuple[int, int]] = []
    seen_k: Set[Tuple[int, int]] = set()
    for k in list(drawn_keys) + [sentinel_key]:
        if k not in seen_k:
            seen_k.add(k)
            target_keys.append(k)
    target_set = set(target_keys)
    drawn_eids = sorted({eid for eid, _ in target_keys})

    con = _connect_readonly()
    try:
        cur = con.cursor()
        cur.execute(
            """
            SELECT ee.entity_id, ent.name, ent.entity_type, ee.event_id, ee.central_count,
                   ee.salience, ee.shown, e.event_date, e.n_articles, e.n_canonical,
                   e.n_outlets, e.label
            FROM entity_events ee
            JOIN events e ON e.event_id = ee.event_id
            JOIN entities ent ON ent.entity_id = ee.entity_id
            WHERE ee.entity_id = ANY(%s)
              AND e.status <> 'retired'
              AND e.event_date IS NOT NULL
            ORDER BY ee.entity_id, ee.event_id
            """,
            (drawn_eids,),
        )
        all_ee_rows = cur.fetchall()
        all_ev_ids = sorted({int(r[3]) for r in all_ee_rows})

        cur.execute(
            """
            SELECT em.event_id, em.sitemap_id, em.canonical_sitemap_id,
                   s.sources, s.posted_at, s.headline, a.extracted_text
            FROM event_members em
            JOIN sitemaps s ON s.sitemap_id = em.sitemap_id
            JOIN articles a ON a.sitemap_id = em.sitemap_id
            WHERE em.event_id = ANY(%s)
            ORDER BY em.event_id, em.sitemap_id
            """,
            (all_ev_ids,),
        )
        member_rows = cur.fetchall()

        all_sids = sorted({int(r[1]) for r in member_rows})
        mentioned: Dict[int, List[int]] = {}
        if all_sids:
            cur.execute(
                """
                SELECT DISTINCT m.sitemap_id, m.entity_id
                FROM entity_mentions m
                JOIN entities ent ON ent.entity_id = m.entity_id
                WHERE m.sitemap_id = ANY(%s)
                  AND ent.entity_type IN ('PERSON', 'ORGANIZATION')
                """,
                (all_sids,),
            )
            for sid, eid in cur.fetchall():
                mentioned.setdefault(int(sid), []).append(int(eid))

        # Fetch names/aliases for drawn entities + all entities mentioned in target events
        target_ev_ids = {evid for _, evid in target_keys}
        target_sids = {int(r[1]) for r in member_rows if int(r[0]) in target_ev_ids}
        pattern_eids: Set[int] = set(drawn_eids)
        for sid in target_sids:
            pattern_eids.update(mentioned.get(sid, ()))

        names_by_eid: Dict[int, List[str]] = {}
        if pattern_eids:
            cur.execute(
                """
                SELECT entity_id, name FROM entities WHERE entity_id = ANY(%s)
                UNION
                SELECT entity_id, alias_name FROM entity_aliases WHERE entity_id = ANY(%s)
                """,
                (sorted(pattern_eids), sorted(pattern_eids)),
            )
            for eid, nm in cur.fetchall():
                if nm and nm.strip():
                    names_by_eid.setdefault(int(eid), []).append(nm)
    finally:
        con.close()

    patterns = {
        eid: entity_central.names_pattern(nms)
        for eid, nms in names_by_eid.items()
    }

    # Build canonical sources, centrality caches, and per-article metadata
    canon_sources: Dict[int, Dict[int, str]] = {}
    members_by_event: Dict[int, List[Tuple[int, int, str, int, str, str]]] = {}
    article_central_drawn: Dict[int, Set[int]] = {}
    article_central_all_target: Dict[int, Set[int]] = {}
    article_in_headline_drawn: Dict[int, Set[int]] = {}

    for ev_id, sid, canon_sid, src, posted_at, head, body in member_rows:
        ev_id = int(ev_id)
        sid = int(sid)
        canon_sid = int(canon_sid)
        head = head or ""
        body = body or ""
        ev_canon = canon_sources.setdefault(ev_id, {})
        if sid == canon_sid or canon_sid not in ev_canon:
            ev_canon[canon_sid] = src
        members_by_event.setdefault(ev_id, []).append((sid, canon_sid, src, int(posted_at or 0), head, body))

        if sid not in article_central_drawn:
            lead = entity_central.lead_of(body)
            head_cf = head.casefold()
            lead_cf = lead.casefold()
            c_drawn: Set[int] = set()
            h_drawn: Set[int] = set()
            for eid in mentioned.get(sid, ()):
                pat = patterns.get(eid)
                if pat is None:
                    continue
                if eid in pattern_eids:
                    in_h = bool(pat.search(head_cf))
                    if in_h or pat.search(lead_cf):
                        if eid in drawn_eids:
                            c_drawn.add(eid)
                            if in_h:
                                h_drawn.add(eid)
                        if sid in target_sids:
                            article_central_all_target.setdefault(sid, set()).add(eid)
            article_central_drawn[sid] = c_drawn
            article_in_headline_drawn[sid] = h_drawn

    event_outlet_counts = {
        ev_id: dict(collections.Counter(srcs.values()))
        for ev_id, srcs in canon_sources.items()
    }

    # Compute entity-scoped outlet counts and salience for ALL events of drawn entities
    ee_meta: Dict[Tuple[int, int], tuple] = {}
    by_entity_cands: Dict[int, List[moment_salience.Candidate]] = {}
    scoped_sal_map: Dict[Tuple[int, int], float] = {}
    entity_outlets_map: Dict[Tuple[int, int], Dict[str, int]] = {}
    central_canon_count_map: Dict[Tuple[int, int], int] = {}
    headline_central_map: Dict[Tuple[int, int], int] = {}

    # Pre-index per (eid, ev_id): canonical sitemaps where eid is central, plus headline count
    central_canons_per_pair: Dict[Tuple[int, int], Set[int]] = {}
    for ev_id, mems in members_by_event.items():
        for sid, canon_sid, _src, _p, _h, _b in mems:
            for eid in article_central_drawn.get(sid, ()):
                central_canons_per_pair.setdefault((eid, ev_id), set()).add(canon_sid)
                if eid in article_in_headline_drawn.get(sid, ()):
                    headline_central_map[(eid, ev_id)] = headline_central_map.get((eid, ev_id), 0) + 1

    for row in all_ee_rows:
        eid, name, etype, ev_id, ccount, sal_base, shown_base, ev_date, n_art, n_can, n_out, label = row
        eid = int(eid)
        ev_id = int(ev_id)
        sal_base = float(sal_base)
        ee_meta[(eid, ev_id)] = row

        ev_oc = event_outlet_counts.get(ev_id, {})
        ev_canon = canon_sources.get(ev_id, {})
        c_canons = central_canons_per_pair.get((eid, ev_id), set())
        ent_oc = dict(collections.Counter(ev_canon[csid] for csid in c_canons if csid in ev_canon))
        entity_outlets_map[(eid, ev_id)] = ent_oc
        central_canon_count_map[(eid, ev_id)] = len(c_canons)

        b_ev = _salience_base(ev_oc)
        b_ent = _salience_base(ent_oc)
        sal_scoped = sal_base * (b_ent / b_ev) if b_ev > 0.0 else 0.0
        scoped_sal_map[(eid, ev_id)] = sal_scoped
        by_entity_cands.setdefault(eid, []).append(moment_salience.Candidate(ev_id, ev_date, sal_scoped))

    shown_scoped_by_eid: Dict[int, Set[int]] = {
        eid: moment_salience.select_shown(cands)
        for eid, cands in by_entity_cands.items()
    }

    records: List[AttachmentRecord] = []
    panel_items: Dict[Tuple[int, int], dict] = {}

    for eid, ev_id in target_keys:
        row = ee_meta.get((eid, ev_id))
        if row is None:
            raise RuntimeError(f"Target key {(eid, ev_id)} not found in prod entity_events")
        _, name, etype, _, ccount, sal_base, shown_base, ev_date, n_art, n_can, n_out, label = row
        ccount = int(ccount)
        n_art = int(n_art)
        n_can = int(n_can)
        n_out = int(n_out)
        sal_base = float(sal_base)
        shown_base = bool(shown_base)

        mems = members_by_event.get(ev_id, [])
        # Unique central entities across the whole event (for structural roundup detection)
        ev_central_eids: Set[int] = set()
        for sid, *_ in mems:
            ev_central_eids.update(article_central_all_target.get(sid, ()))

        central_arts: List[CentralArticleInfo] = []
        for sid, canon_sid, src, _posted, head, body in mems:
            if eid in article_central_drawn.get(sid, ()):
                lead_text = " ".join(entity_central.lead_of(body).split())[:LEAD_CHARS_CENTRAL]
                central_arts.append(
                    CentralArticleInfo(
                        sitemap_id=sid,
                        canonical_sitemap_id=canon_sid,
                        source=src,
                        headline=head,
                        lead=lead_text,
                        in_headline=eid in article_in_headline_drawn.get(sid, ()),
                        n_central_entities=len(article_central_all_target.get(sid, ())),
                        n_unique_event_entities=len(ev_central_eids),
                    )
                )

        ent_oc = entity_outlets_map.get((eid, ev_id), {})
        rec = AttachmentRecord(
            entity_id=eid,
            entity_name=name,
            entity_type=etype,
            event_id=ev_id,
            event_date=ev_date,
            n_articles=n_art,
            n_canonical=n_can,
            n_outlets=n_out,
            event_outlet_counts=event_outlet_counts.get(ev_id, {}),
            central_count=ccount,
            central_canonical=central_canon_count_map.get((eid, ev_id), 0),
            central_outlets=len(ent_oc),
            entity_outlet_counts=ent_oc,
            headline_central_count=headline_central_map.get((eid, ev_id), 0),
            salience_baseline=sal_base,
            salience_entity_scoped=scoped_sal_map.get((eid, ev_id), 0.0),
            shown_baseline=shown_base,
            shown_entity_scoped=ev_id in shown_scoped_by_eid.get(eid, set()),
            central_articles=tuple(central_arts),
            stratum=assign_stratum(n_art, ccount),
        )
        records.append(rec)

        # Build judge item: up to 5 representative canonical articles across outlets + up to 3 central articles
        canon_mems = [m for m in mems if m[0] == m[1]] or mems
        rep_arts = _pick_representative_articles(canon_mems, max_n=5)
        cen_pick = sorted(central_arts, key=lambda a: (0 if a.in_headline else 1, a.sitemap_id))[:3]

        panel_items[(eid, ev_id)] = {
            "entity_name": name,
            "entity_type": etype,
            "event_id": ev_id,
            "event_date": ev_date.isoformat(),
            "event_label": label or "(unlabelled)",
            "n_articles": n_art,
            "n_outlets": n_out,
            "central_count": ccount,
            "event_articles": [
                {
                    "date": _fmt_posted(p),
                    "source": src,
                    "headline": head,
                    "lead": " ".join(entity_central.lead_of(body).split())[:LEAD_CHARS_EVENT],
                }
                for _sid, _csid, src, p, head, body in rep_arts
            ],
            "central_articles": [
                {
                    "date": ev_date.isoformat(),
                    "source": a.source,
                    "headline": a.headline,
                    "lead": a.lead,
                }
                for a in cen_pick
            ],
        }

    return records, panel_items


def _fmt_posted(posted_at: int) -> str:
    if posted_at <= 0:
        return "unknown"
    return f"{posted_at // 10000:04d}-{(posted_at // 100) % 100:02d}-{posted_at % 100:02d}"


def _pick_representative_articles(
    mems: Sequence[Tuple[int, int, str, int, str, str]],
    max_n: int = 5,
) -> List[Tuple[int, int, str, int, str, str]]:
    """Pick up to `max_n` canonical articles spread across outlets."""
    picked: List[Tuple[int, int, str, int, str, str]] = []
    seen_outlets: Set[str] = set()
    seen_sids: Set[int] = set()
    for m in mems:
        if m[2] not in seen_outlets:
            picked.append(m)
            seen_outlets.add(m[2])
            seen_sids.add(m[0])
            if len(picked) >= max_n:
                return picked
    for m in mems:
        if m[0] not in seen_sids:
            picked.append(m)
            seen_sids.add(m[0])
            if len(picked) >= max_n:
                break
    return picked


# ---------------------------------------------------------------------------
# Strict-AND judge panel (AC3)
# ---------------------------------------------------------------------------


def _attachment_prompt(guide: str, item: dict) -> str:
    ev_lines = "\n".join(
        f"  {k}. [{a['date']}, {a['source']}] {a['headline']}\n     {a['lead']}"
        for k, a in enumerate(item["event_articles"], 1)
    ) or "  (none)"
    cen_lines = "\n".join(
        f"  {k}. [{a['source']}] {a['headline']}\n     {a['lead']}"
        for k, a in enumerate(item["central_articles"], 1)
    ) or "  (none)"
    return (
        f"{guide}\n\n"
        f"## Judge this (entity, event) timeline attachment\n"
        f"Entity: {item['entity_name']} ({item['entity_type']})\n"
        f"Event ID: {item['event_id']} | Date: {item['event_date']} | "
        f"Articles: {item['n_articles']} across {item['n_outlets']} outlets | "
        f"Central count for entity: {item['central_count']}\n"
        f"Event label: {item['event_label']}\n\n"
        f"Representative articles of the event:\n{ev_lines}\n\n"
        f"Article(s) where {item['entity_name']} is central (headline/lead):\n{cen_lines}\n\n"
        'Answer JSON only: {"label": "valid" (this event genuinely belongs on the entity timeline), '
        '"false_attachment" (roundup leak, peripheral commentator, passing mention, or wrong entity) '
        'or "unsure", "why": "<= 15 words"}'
    )


ATTACHMENT_TASK = jp.Task(
    "entity_attachment",
    ("valid", "false_attachment"),
    "false_attachment",
    FROZEN_GUIDE_PATH,
    _attachment_prompt,
)


def _load_frozen_guide() -> str:
    guide_abs = REPO_ROOT / FROZEN_GUIDE_PATH
    if not guide_abs.exists():
        raise SystemExit(f"SYS-289: missing frozen guide at {guide_abs}")
    raw = guide_abs.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != FROZEN_GUIDE_SHA256:
        raise SystemExit(f"SYS-289: {FROZEN_GUIDE_PATH} sha256 {sha} != frozen {FROZEN_GUIDE_SHA256}")
    return raw.decode("utf-8")


def _load_panel_cache(guide_sha256: str) -> Dict[Tuple[str, str], str]:
    cache: Dict[Tuple[str, str], str] = {}
    if not PANEL_CACHE_PATH.exists():
        return cache
    for line in PANEL_CACHE_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("guide_sha256") != guide_sha256:
            continue
        cache[(row["judge"], row["key"])] = row["reply"]
    return cache


def _read_prior_spend() -> float:
    if not SPEND_PATH.exists():
        return 0.0
    total = 0.0
    for line in SPEND_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            total += float(json.loads(line).get("usd", 0.0))
    return total


def _append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


class _RetryingJudge:
    """Wrap OpenAICompatProvider with bounded transient retries so SumoPod drops leave 0 unjudged items."""

    def __init__(self, inner: OpenAICompatProvider):
        self._inner = inner
        self.name = inner.name
        self.priced = inner.priced

    def complete(self, prompt: str) -> Completion:
        for attempt in range(JUDGE_RETRIES):
            try:
                return self._inner.complete(prompt)
            except ProviderTransientError:
                if attempt + 1 >= JUDGE_RETRIES:
                    raise
                time.sleep(min(4.0, 0.5 * (2 ** attempt)))


def _judge_records(
    records: Sequence[AttachmentRecord],
    panel_items: Mapping[Tuple[int, int], dict],
    guide_text: str,
    workers: int,
) -> Tuple[Dict[str, jp.Verdict], Dict[Tuple[str, str], Optional[str]], List[str], Optional[str], float, float]:
    """Run the frozen strict-AND two-family panel over `records` within MAX_USD ($2.00)."""
    if not OPENAI_API_KEY:
        raise SystemExit("SYS-289: OPENAI_API_KEY is required for the judge panel")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cache = _load_panel_cache(FROZEN_GUIDE_SHA256)
    prior_spend = _read_prior_spend()
    lock = threading.Lock()
    stop_event = threading.Event()
    stop_reason: List[str] = []
    session_usd = [0.0]

    judges = [
        _RetryingJudge(OpenAICompatProvider(OPENAI_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL)),
        _RetryingJudge(OpenAICompatProvider(GLM_JUDGE, OPENAI_API_KEY, OPENAI_BASE_URL, reasoning_effort="low")),
    ]

    uncached_needed = any(
        (j.name, rec.key_str) not in cache
        for rec in records
        for j in judges
    )
    if uncached_needed and prior_spend >= MAX_USD:
        return {}, {}, [r.key_str for r in records], f"spend cap ${MAX_USD:.2f} reached (${prior_spend:.4f})", 0.0, prior_spend

    usage_ds = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())

    def remember(judge_name: str, key: str, reply: str) -> None:
        with lock:
            cache[(judge_name, key)] = reply
            _append_jsonl(
                PANEL_CACHE_PATH,
                {
                    "judge": judge_name,
                    "key": key,
                    "guide_sha256": FROZEN_GUIDE_SHA256,
                    "reply": reply,
                },
            )

    def log_usage(api_name: str, in_tok: int, out_tok: int, usd: float) -> None:
        with lock:
            usage_ds.increment_api_call_count(api_name, in_tok, out_tok, usd)
            session_usd[0] += usd
            _append_jsonl(
                SPEND_PATH,
                {"api_name": api_name, "in": in_tok, "out": out_tok, "usd": usd},
            )
            if prior_spend + session_usd[0] >= MAX_USD and not stop_event.is_set():
                stop_reason.append(f"spend cap ${MAX_USD:.2f}")
                stop_event.set()

    def ask_one(judge: _RetryingJudge, key: str, prompt: str) -> Optional[str]:
        with lock:
            if (judge.name, key) in cache:
                return cache[(judge.name, key)]
        if stop_event.is_set():
            raise jp.NoAnswer("stopped before call")
        try:
            reply = judge.complete(prompt)
        except ProviderQuotaExhausted as e:
            with lock:
                if not stop_event.is_set():
                    stop_reason.append(f"quota ({e.quota})")
                    stop_event.set()
            raise jp.NoAnswer(f"quota ({e.quota})") from e
        except Exception as e:
            raise jp.NoAnswer(f"{judge.name}: {str(e)[:140]}") from e

        usd = jp._cost(judge.name, reply.input_tokens, reply.output_tokens) if judge.priced else 0.0
        log_usage(f"eval:{judge.name}", reply.input_tokens, reply.output_tokens, usd)
        if reply.cut_at is not None:
            raise jp.NoAnswer(f"{judge.name}: cut at max_tokens={reply.cut_at} for {key}")
        remember(judge.name, key, reply.text)
        return reply.text

    def judge_one(rec: AttachmentRecord) -> Tuple[str, Dict[str, Optional[str]], Optional[jp.Verdict]]:
        key = rec.key_str
        cached_only = all((j.name, key) in cache for j in judges)
        if not cached_only and stop_event.is_set():
            return key, {}, None
        prompt = ATTACHMENT_TASK.prompt(guide_text, panel_items[rec.key])
        answers: Dict[str, Optional[str]] = {}
        try:
            for j in judges:
                raw = ask_one(j, key, prompt)
                answers[j.name] = jp.parse_answer(ATTACHMENT_TASK, raw)
        except jp.NoAnswer:
            return key, answers, None
        return key, answers, jp.combine(ATTACHMENT_TASK, answers)

    verdicts: Dict[str, jp.Verdict] = {}
    raw_answers: Dict[Tuple[str, str], Optional[str]] = {}
    unjudged: List[str] = []

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = [pool.submit(judge_one, rec) for rec in records]
        for fut in as_completed(futs):
            k, ans, v = fut.result()
            for j_name, lbl in ans.items():
                raw_answers[(j_name, k)] = lbl
            if v is None:
                unjudged.append(k)
            else:
                verdicts[k] = v

    total_usd = prior_spend + session_usd[0]
    return verdicts, raw_answers, sorted(unjudged), (stop_reason[0] if stop_reason else None), session_usd[0], total_usd


def _inter_judge_stats(
    records: Sequence[AttachmentRecord],
    raw_answers: Mapping[Tuple[str, str], Optional[str]],
    verdicts: Mapping[str, jp.Verdict],
) -> dict:
    j1, j2 = OPENAI_MODEL, GLM_JUDGE
    pairs: List[Tuple[str, str]] = []
    for rec in records:
        a1 = raw_answers.get((j1, rec.key_str)) or "invalid"
        a2 = raw_answers.get((j2, rec.key_str)) or "invalid"
        pairs.append((a1, a2))
    n = len(pairs)
    agree = sum(1 for a1, a2 in pairs if a1 == a2)
    p0 = agree / n if n else 0.0
    labels = sorted({x for p in pairs for x in p})
    pe = sum(
        (sum(1 for a1, _ in pairs if a1 == lab) / n) * (sum(1 for _, a2 in pairs if a2 == lab) / n)
        for lab in labels
    ) if n else 0.0
    kappa = None if pe >= 1.0 else (p0 - pe) / (1.0 - pe)
    return {
        "n": n,
        "agree": agree,
        "agreement": p0,
        "kappa": kappa,
        f"{j1}_valid": sum(1 for a1, _ in pairs if a1 == "valid"),
        f"{j2}_valid": sum(1 for _, a2 in pairs if a2 == "valid"),
        "strict_and_valid": sum(1 for r in records if verdicts.get(r.key_str) and verdicts[r.key_str].label == "valid"),
    }


# ---------------------------------------------------------------------------
# CLI & reporting (AC3)
# ---------------------------------------------------------------------------


def _run_dev(args: argparse.Namespace) -> int:
    guide_text = _load_frozen_guide()
    draw_path = Path(args.draw_path)
    pool = load_prod_pool()

    if draw_path.exists():
        draw_payload = load_or_verify_draw(draw_path, pool, seed=args.seed)
        print(
            f"Loaded frozen draw {draw_path} (seed={draw_payload['seed']}, "
            f"max_event_id={draw_payload['max_event_id']}, n={len(draw_payload['keys'])})"
        )
    else:
        draw_payload = write_draw_file(draw_path, pool, seed=args.seed, targets=STRATA_TARGETS)
        print(
            f"Wrote new frozen draw {draw_path} (seed={draw_payload['seed']}, "
            f"max_event_id={draw_payload['max_event_id']}, n={len(draw_payload['keys'])})"
        )

    drawn_keys = [(int(k["entity_id"]), int(k["event_id"])) for k in draw_payload["keys"]]
    all_records, panel_items = load_attachment_records(drawn_keys, sentinel_key=SENTINEL_KEY)
    records_by_key = {r.key: r for r in all_records}
    strat_records = [records_by_key[k] for k in drawn_keys]
    sentinel_rec = records_by_key[SENTINEL_KEY]
    records_to_judge = list(strat_records)
    if SENTINEL_KEY not in set(drawn_keys):
        records_to_judge.append(sentinel_rec)

    verdicts, raw_answers, unjudged, stop_msg, session_usd, total_usd = _judge_records(
        records_to_judge,
        panel_items,
        guide_text,
        workers=args.workers,
    )
    if stop_msg or unjudged:
        print(
            f"INCOMPLETE: unjudged={len(unjudged)} stop={stop_msg} "
            f"session=${session_usd:.4f} total=${total_usd:.4f}",
            file=sys.stderr,
        )
        return 1

    arm_evals = evaluate_arms(all_records)
    strata_pop = draw_payload["strata_population"]
    ij = _inter_judge_stats(strat_records, raw_answers, verdicts)

    print(
        f"\nPanel ({OPENAI_MODEL} + {GLM_JUDGE}, strict AND): "
        f"agree={ij['agree']}/{ij['n']} ({ij['agreement']:.3f}), "
        f"kappa={jp.kappa_text(ij['kappa'])}, "
        f"{OPENAI_MODEL}_valid={ij[f'{OPENAI_MODEL}_valid']}, "
        f"{GLM_JUDGE}_valid={ij[f'{GLM_JUDGE}_valid']}, "
        f"strict_valid={ij['strict_and_valid']}"
    )

    print("\nBaseline per-stratum breakdown:")
    for s in STRATA_ORDER:
        s_recs = [r for r in strat_records if r.stratum == s]
        s_valid = sum(1 for r in s_recs if verdicts[r.key_str].label == "valid")
        s_false = len(s_recs) - s_valid
        far_s = s_false / len(s_recs) if s_recs else 0.0
        ub_s = jp.wilson_upper(s_false, len(s_recs)) if s_recs else 1.0
        print(
            f"  {s:18s} | pop={strata_pop.get(s, 0):6d} | n={len(s_recs):3d} | "
            f"valid={s_valid:3d} | false={s_false:3d} | FAR={far_s:.3f} (95% UB {ub_s:.3f})"
        )

    print("\nCandidate arms (ALL SHOWN population-weighted):")
    header = (
        f"  {'Arm':28s} | {'Kept/Drop':9s} | {'FAR (95% UB)':16s} | "
        f"{'Recall [95% CI]':22s} | {'PTRO/11093':22s}"
    )
    print(header)
    print("  " + "-" * (len(header) - 2))

    report_arms: Dict[str, dict] = {}
    for arm_name in CANDIDATE_GATES:
        dec = arm_evals[arm_name]["decisions"]
        m_all = stratified_arm_metrics(strat_records, verdicts, dec, strata_pop)
        m_multi = stratified_arm_metrics(
            strat_records,
            verdicts,
            dec,
            strata_pop,
            strata_subset=("multi_cc1", "multi_low_share", "multi_high_share"),
        )
        s_keep, s_why = dec[SENTINEL_KEY]
        s_status = f"{'KEPT' if s_keep else 'DROPPED'} ({s_why})"
        kept_cnt = sum(1 for r in strat_records if dec[r.key][0])
        drop_cnt = len(strat_records) - kept_cnt
        print(
            f"  {arm_name:28s} | {kept_cnt:3d}/{drop_cnt:<5d} | "
            f"{m_all['far']:.3f} ({m_all['far_wilson_ub']:.3f})  | "
            f"{m_all['recall']:.3f} [{m_all['recall_ci'][0]:.3f},{m_all['recall_ci'][1]:.3f}] | "
            f"{s_status}"
        )
        report_arms[arm_name] = {
            "kept_draw": kept_cnt,
            "dropped_draw": drop_cnt,
            "all_shown": m_all,
            "multi_5p": m_multi,
            "sentinel_11093": {
                "kept": s_keep,
                "reason": s_why,
                "verdict": verdicts[sentinel_rec.key_str].label,
                "salience_baseline": sentinel_rec.salience_baseline,
                "salience_entity_scoped": sentinel_rec.salience_entity_scoped,
                "shown_baseline": sentinel_rec.shown_baseline,
                "shown_entity_scoped": sentinel_rec.shown_entity_scoped,
            },
        }

    print("\nCandidate arms (n_articles >= 5 population-weighted):")
    print(f"  {'Arm':28s} | {'Kept/Drop':9s} | {'FAR (95% UB)':16s} | {'Recall [95% CI]':22s}")
    print("  " + "-" * 83)
    for arm_name in CANDIDATE_GATES:
        m_multi = report_arms[arm_name]["multi_5p"]
        print(
            f"  {arm_name:28s} | {m_multi['raw_kept']:3d}/{m_multi['raw_dropped']:<5d} | "
            f"{m_multi['far']:.3f} ({m_multi['far_wilson_ub']:.3f})  | "
            f"{m_multi['recall']:.3f} [{m_multi['recall_ci'][0]:.3f},{m_multi['recall_ci'][1]:.3f}]"
        )

    print(
        f"\nSentinel PT Petrosea Tbk (3965) / event_id=11093: "
        f"panel={verdicts[sentinel_rec.key_str].label}, "
        f"central_count={sentinel_rec.central_count}/{sentinel_rec.n_articles}, "
        f"salience_baseline={sentinel_rec.salience_baseline:.4f} (shown={sentinel_rec.shown_baseline}), "
        f"salience_entity_scoped={sentinel_rec.salience_entity_scoped:.4f} "
        f"(ratio={sentinel_rec.salience_ratio:.3f}, shown_scoped={sentinel_rec.shown_entity_scoped})"
    )
    print(f"Spend: session=${session_usd:.4f}, cumulative=${total_usd:.4f} (cap=${MAX_USD:.2f})")

    if total_usd > MAX_USD:
        print(f"FAIL: cumulative spend ${total_usd:.4f} exceeds cap ${MAX_USD:.2f}", file=sys.stderr)
        return 1

    # Persist detailed JSON artifact for error analysis and EXPERIMENTS.md reporting
    scored_items = []
    for rec in records_to_judge:
        v = verdicts[rec.key_str]
        scored_items.append(
            {
                "entity_id": rec.entity_id,
                "entity_name": rec.entity_name,
                "entity_type": rec.entity_type,
                "event_id": rec.event_id,
                "event_date": rec.event_date.isoformat(),
                "stratum": rec.stratum,
                "n_articles": rec.n_articles,
                "n_outlets": rec.n_outlets,
                "central_count": rec.central_count,
                "central_outlets": rec.central_outlets,
                "central_share": rec.central_share,
                "salience_baseline": rec.salience_baseline,
                "salience_entity_scoped": rec.salience_entity_scoped,
                "salience_ratio": rec.salience_ratio,
                "shown_baseline": rec.shown_baseline,
                "shown_entity_scoped": rec.shown_entity_scoped,
                "event_label": panel_items[rec.key]["event_label"],
                "verdict": v.label,
                "verdict_reason": v.reason,
                "deepseek_label": raw_answers.get((OPENAI_MODEL, rec.key_str)),
                "glm_label": raw_answers.get((GLM_JUDGE, rec.key_str)),
                "central_headlines": [a.headline for a in rec.central_articles[:3]],
            }
        )

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        json.dumps(
            {
                "seed": args.seed,
                "draw_path": str(draw_path.relative_to(REPO_ROOT)),
                "draw_sha256": hashlib.sha256(draw_path.read_bytes()).hexdigest(),
                "max_event_id": draw_payload["max_event_id"],
                "guide_sha256": FROZEN_GUIDE_SHA256,
                "inter_judge": ij,
                "strata_population": strata_pop,
                "spend_session_usd": session_usd,
                "spend_cumulative_usd": total_usd,
                "arms": report_arms,
                "items": scored_items,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="SYS-289 entity-event attachment evaluator.")
    parser.add_argument("--dev", action="store_true", help="Run evaluation on frozen stratified prod draw.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"Draw seed (default {DEFAULT_SEED}).")
    parser.add_argument("--draw-path", default=str(DEFAULT_DRAW_PATH), help="Path to frozen stratified draw JSON.")
    parser.add_argument("--freeze-draw", help="Write a frozen stratified draw to PATH and exit.")
    parser.add_argument("--out", help="Optional alternate output path for --freeze-draw.")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="Concurrent panel workers.")
    args = parser.parse_args(argv)

    if args.freeze_draw:
        target = check_draw_writable(Path(args.freeze_draw), out=Path(args.out) if args.out else None)
        pool = load_prod_pool()
        payload = write_draw_file(
            Path(args.freeze_draw),
            pool,
            seed=args.seed,
            targets=STRATA_TARGETS,
            out=Path(args.out) if args.out else None,
        )
        print(
            f"Wrote frozen draw {target} (seed={payload['seed']}, "
            f"max_event_id={payload['max_event_id']}, n={len(payload['keys'])})"
        )
        return 0

    if args.dev:
        return _run_dev(args)

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
