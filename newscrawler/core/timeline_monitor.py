"""SYS-263 (#553, ADR-036 build lane 5/5): weekly live monitor for production timeline moments.

Samples `SAMPLE_SIZE` (100) non-singleton shown moments from production using a reproducible seed (read-only),
grades them with the frozen `MOMENT` two-family panel (`judge_panel.MOMENT`, DeepSeek + GLM), reports each
judge's pure rate beside the strict AND and its one-sided 95% Wilson lower bound, writes a `crawl_log` row
(`task='timeline_monitor'`), and trips `timeline_off.flag` at the repo root when LB < `OFF_LB_THRESHOLD` (0.75).
"""
import logging
import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence

from sqlalchemy import text

from newscrawler.core import entity_central, event_card, judge_panel
from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
from newscrawler.core.extraction_provider import OpenAICompatProvider, ProviderQuotaExhausted

logger = logging.getLogger(__name__)

TASK = "timeline_monitor"
SAMPLE_SIZE = 100
OFF_LB_THRESHOLD = 0.75
MAX_SPEND_USD = 0.05
MAX_MEMBERS_IN_PROMPT = 8
PANEL_WORKERS = 4
JUDGE_RETRIES = 2
GLM_JUDGE = "glm-5.3-flash"
ROOT = Path(__file__).resolve().parents[2]
FLAG_PATH = ROOT / "timeline_off.flag"


class SampledMoment(NamedTuple):
    event_id: int
    entity_name: str
    item: dict
    key: str


class MonitorResult(NamedTuple):
    seed: int
    n: int
    strict_pure: int
    strict_rate: float
    wilson_lb: float
    judge_rates: Dict[str, float]
    spend_usd: float
    off_flag_written: bool
    line: str
    unjudged: int = 0


def wilson_lower(pure: int, n: int) -> float:
    """One-sided 95% Wilson lower bound of `pure / n`."""
    if n <= 0:
        return 0.0
    return 1.0 - judge_panel.wilson_upper(n - pure, n)


def default_seed(day: Optional[date] = None) -> int:
    """Deterministic ISO year-week seed (YYYYWW) when the caller passes none."""
    return int((day or date.today()).strftime("%G%V"))


def _short_judge_name(model: str) -> str:
    low = model.lower()
    if "deepseek" in low:
        return "deepseek"
    if "glm" in low:
        return "glm"
    return model


def sample_moments(session, n: int = SAMPLE_SIZE, seed: int = 20261204) -> List[SampledMoment]:
    """Reproducibly sample up to `n` non-singleton shown production moments; SELECT-only."""
    rows = session.execute(text(
        "SELECT DISTINCT ON (e.event_id) e.event_id, ent.name "
        "FROM entity_events ee "
        "JOIN events e ON e.event_id = ee.event_id "
        "JOIN entities ent ON ent.entity_id = ee.entity_id "
        "WHERE ee.shown AND e.status <> 'retired' AND e.n_canonical >= 2 "
        "  AND e.event_date IS NOT NULL AND ent.entity_type IN ('PERSON', 'ORGANIZATION') "
        "ORDER BY e.event_id ASC, ee.central_count DESC, ent.entity_id ASC"
    )).fetchall()
    candidates = sorted(((int(r[0]), str(r[1])) for r in rows), key=lambda r: r[0])
    if not candidates or n <= 0:
        return []
    picked = random.Random(seed).sample(candidates, min(n, len(candidates)))
    event_ids = [eid for eid, _ in picked]

    member_rows = session.execute(text(
        "SELECT DISTINCT ON (em.event_id, em.canonical_sitemap_id) "
        "       em.event_id, em.canonical_sitemap_id, s.sources, "
        "       COALESCE(s.published_at, to_timestamp(CAST(s.posted_at AS text) || ' +07', 'YYYYMMDD TZH')) AS pub_ts, "
        "       s.headline, a.extracted_text "
        "FROM event_members em "
        "JOIN sitemaps s ON s.sitemap_id = em.sitemap_id "
        "JOIN articles a ON a.sitemap_id = em.sitemap_id "
        "WHERE em.event_id = ANY(:ids) "
        "ORDER BY em.event_id ASC, em.canonical_sitemap_id ASC, "
        "         (em.sitemap_id <> em.canonical_sitemap_id), pub_ts ASC, s.sitemap_id ASC"
    ), {"ids": event_ids}).fetchall()

    by_event: Dict[int, list] = {}
    for eid, canon_sid, source, pub_ts, headline, body in member_rows:
        by_event.setdefault(int(eid), []).append((pub_ts, int(canon_sid), source, headline or "", body or ""))

    out: List[SampledMoment] = []
    for eid, entity_name in picked:
        arts = sorted(by_event.get(eid, ()), key=lambda x: (x[0], x[1]))[:MAX_MEMBERS_IN_PROMPT]
        if not arts:
            continue
        members = [{
            "date": pub_ts.strftime("%Y-%m-%d"),
            "source": source,
            "headline": headline,
            "lead": " ".join(entity_central.lead_of(body).split())[:event_card.LEAD_CHARS],
        } for pub_ts, _sid, source, headline, body in arts]
        out.append(SampledMoment(
            event_id=eid,
            entity_name=entity_name,
            item={"entity": entity_name, "members": members},
            key=f"monitor:{seed}:{eid}",
        ))
    return out


def format_line(n: int, strict_pure: int, lb: float, judge_rates: Dict[str, float],
                spend_usd: float, off_flag_written: bool) -> str:
    """The CTO/AC1 summary line printed and sent to Telegram."""
    strict_rate = strict_pure / n if n else 0.0
    cmp_op = "<" if lb < OFF_LB_THRESHOLD else ">="
    ordered_judges = sorted(
        judge_rates.items(),
        key=lambda kv: (0 if "deepseek" in kv[0].lower() else (1 if "glm" in kv[0].lower() else 2), kv[0]),
    )
    judges_part = " · ".join(f"{_short_judge_name(name)}={rate:.3f}" for name, rate in ordered_judges)
    status = "OFF (timeline_off.flag written)" if off_flag_written else "ok"
    return (f"Timeline monitor: n={n} strict-AND={strict_rate:.3f} ({strict_pure}/{n}, "
            f"LB={lb:.3f} {cmp_op} {OFF_LB_THRESHOLD:.2f}) · {judges_part} · "
            f"spend=${spend_usd:.4f} · {status}")


def write_off_flag(flag_path: Path, reason: str) -> None:
    """Atomically write `timeline_off.flag` when strict-AND LB falls below OFF_LB_THRESHOLD."""
    flag_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = flag_path.with_suffix(".flag.tmp")
    tmp.write_text(reason.rstrip() + "\n", encoding="utf-8")
    os.replace(tmp, flag_path)


def default_panel(client) -> judge_panel.Panel:
    """Frozen two-family `MOMENT` panel logging `eval:<model>` usage."""
    if not OPENAI_API_KEY:
        raise RuntimeError("timeline_monitor needs OPENAI_API_KEY (SumoPod); none is configured")
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    usage = SQLAlchemyKnowledgeDataSource(client)
    usage_lock = threading.Lock()

    def locked_usage(model_key: str, input_tokens: int, output_tokens: int, usd: float) -> None:
        with usage_lock:
            usage.increment_api_call_count(model_key, input_tokens, output_tokens, usd)

    guide_text = (ROOT / judge_panel.MOMENT.guide).read_text(encoding="utf-8")
    judges = [
        OpenAICompatProvider(OPENAI_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL),
        OpenAICompatProvider(GLM_JUDGE, OPENAI_API_KEY, OPENAI_BASE_URL, reasoning_effort="low"),
    ]
    return judge_panel.Panel(judge_panel.MOMENT, judges, locked_usage, guide_text)


def _start_log(client) -> int:
    with client.get_session() as session:
        log_id = session.execute(text(
            "INSERT INTO crawl_log (website, task, status, started_at) "
            "VALUES ('ALL', :t, 'started', NOW()) RETURNING log_id"
        ), {"t": TASK}).scalar()
        session.commit()
    return int(log_id)


def _finish_log(client, log_id: int, status: str, count: Optional[int], note: Optional[str]) -> None:
    with client.get_session() as session:
        session.execute(text(
            "UPDATE crawl_log SET status = :s, article_count = :c, error_msg = :e, "
            "finished_at = NOW() WHERE log_id = :i"
        ), {"s": status, "c": count, "e": note, "i": log_id})
        session.commit()


def run_monitor(client, *, seed: Optional[int] = None, sample_size: int = SAMPLE_SIZE,
                panel: Optional[judge_panel.Panel] = None, flag_path: Optional[Path] = None,
                notify: Optional[Callable[[str], None]] = None,
                moments: Optional[Sequence[SampledMoment]] = None,
                max_spend_usd: float = MAX_SPEND_USD, workers: int = PANEL_WORKERS) -> MonitorResult:
    """Sample `sample_size` moments, grade them with `MOMENT`, log `crawl_log`, and trip `timeline_off.flag` if LB < 0.75."""
    run_seed = default_seed() if seed is None else seed
    flag = Path(flag_path) if flag_path is not None else FLAG_PATH
    log_id = _start_log(client)
    try:
        if moments is None:
            with client.get_session() as session:
                session.execute(text("SET LOCAL transaction_read_only = on"))
                sampled = sample_moments(session, n=sample_size, seed=run_seed)
        else:
            sampled = list(moments)
        if not sampled:
            raise RuntimeError("no eligible non-singleton production moments to grade")

        panel = panel or default_panel(client)
        spend_lock = threading.Lock()
        spent_total = [float(panel.spent)]
        orig_log_usage = panel.log_usage

        def tracked_usage(model_key: str, input_tokens: int, output_tokens: int, usd: float) -> None:
            orig_log_usage(model_key, input_tokens, output_tokens, usd)
            with spend_lock:
                spent_total[0] += usd

        panel.log_usage = tracked_usage

        def grade_one(m: SampledMoment):
            with spend_lock:
                if spent_total[0] >= max_spend_usd:
                    return m, None, "spend_cap"
            for attempt in range(JUDGE_RETRIES + 1):
                try:
                    return m, panel.judge(m.item, key=m.key), None
                except ProviderQuotaExhausted:
                    return m, None, "quota"
                except judge_panel.NoAnswer:
                    if attempt == JUDGE_RETRIES:
                        return m, None, "no_answer"
                    time.sleep(1.0 * 2 ** attempt)
            return m, None, "no_answer"

        if workers <= 1:
            outcomes = [grade_one(m) for m in sampled]
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                outcomes = list(pool.map(grade_one, sampled))

        graded = [(m, verdict) for m, verdict, err in outcomes if verdict is not None and err is None]
        unjudged = len(outcomes) - len(graded)
        n = len(graded)
        if n == 0:
            raise RuntimeError("0 moments graded")

        strict_pure = sum(verdict.label == "pure" for _, verdict in graded)
        strict_rate = strict_pure / n
        lb = wilson_lower(strict_pure, n)
        judge_rates = {
            j.name: sum(judge_panel.parse_answer(panel.task, panel.cache.get((j.name, m.key))) == "pure"
                        for m, _ in graded) / n
            for j in panel.judges
        }

        off_written = lb < OFF_LB_THRESHOLD
        if off_written:
            write_off_flag(flag, f"lb={lb:.4f} < {OFF_LB_THRESHOLD:.2f} pure={strict_pure}/{n} seed={run_seed}")

        spend_usd = round(spent_total[0], 6)
        line = format_line(n, strict_pure, lb, judge_rates, spend_usd, off_written)
        judge_kv = " ".join(f"{_short_judge_name(k)}={v:.3f}" for k, v in judge_rates.items())
        note = (f"n={n} pure={strict_pure} lb={lb:.4f} strict={strict_rate:.3f} {judge_kv} "
                f"spend_usd={spend_usd:.4f} off_flag={int(off_written)} unjudged={unjudged} seed={run_seed}")
        _finish_log(client, log_id, "completed", n, note)
    except Exception as e:
        _finish_log(client, log_id, "failed", None, f"{type(e).__name__}: {e}"[:500])
        raise

    if notify is not None:
        try:
            notify(line)
        except Exception as e:  # noqa: BLE001 -- notification failure must not change monitor exit status
            logger.warning("timeline monitor notification failed: %s: %s", type(e).__name__, e)

    return MonitorResult(
        seed=run_seed,
        n=n,
        strict_pure=strict_pure,
        strict_rate=strict_rate,
        wilson_lb=lb,
        judge_rates=judge_rates,
        spend_usd=spend_usd,
        off_flag_written=off_written,
        line=line,
        unjudged=unjudged,
    )
