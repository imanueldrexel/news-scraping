#!/usr/bin/env python3
"""Read-only 10-day multi-profile briefing replay on prod newsaggregator (SYS-337 #701, ADR-050).

Strictly read-only (transaction_read_only = on, zero writes to prod DB).
Keeps summary cache in memory and renders artifacts into a temporary directory.
"""
import argparse
from datetime import date, datetime, timezone
import json
import logging
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(REPO_ROOT / ".env")
except Exception:
    pass

import psycopg2

from newscrawler.core.briefing_compiler import (
    PROMPT_VERSION,
    BriefingEvent,
    BriefingProfile,
    FlashAlert,
    InMemorySummaryCache,
    SumoPodEventSummarizer,
    compile_flash_card,
    compile_profile_briefing,
    write_profile_artifacts,
)
from newscrawler.core.peak_hours import cost_usd as calc_cost_usd
from newscrawler.core.peak_hours import is_peak
from scripts.compile_briefings import load_events_for_entities, load_optional_idx_disclosures, table_exists

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

PERSONA_WATCH_SEEDS: Tuple[Tuple[str, str, str, Tuple[str, ...]], ...] = (
    (
        "owner_corpsec_ir",
        "Owner Internal CorpSec & IR",
        "corpsec_ir",
        ("Pertamina", "Aneka Tambang", "Bank Rakyat Indonesia", "Bank Mandiri", "Telkom Indonesia", "Otoritas Jasa Keuangan"),
    ),
    (
        "owner_equity_fund",
        "Owner Internal Equity Fund",
        "equity_fund",
        ("Otoritas Jasa Keuangan", "Bank Indonesia", "Bursa Efek Indonesia", "Bank Central Asia", "Bank Rakyat Indonesia", "Aneka Tambang"),
    ),
    (
        "owner_ministry_reg",
        "Owner Internal Ministry & Policy",
        "ministry_reg",
        ("Otoritas Jasa Keuangan", "Bank Indonesia", "Kementerian Keuangan", "DPR RI", "Bursa Efek Indonesia"),
    ),
)

EST_INPUT_TOKENS_PER_EVENT = 520
EST_OUTPUT_TOKENS_PER_EVENT = 110


def connect_readonly_prod():
    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname="newsaggregator",
    )
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SELECT current_database()")
        db_name = cur.fetchone()[0]
        cur.execute("SHOW transaction_read_only")
        ro = cur.fetchone()[0]
    if db_name != "newsaggregator" or str(ro).lower() != "on":
        conn.close()
        raise RuntimeError(f"Expected read-only newsaggregator, got db={db_name!r}, read_only={ro!r}")
    return conn


def resolve_entity_ids(conn: Any, names: Sequence[str]) -> List[int]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT entity_id, name
            FROM entities
            WHERE entity_type = 'ORGANIZATION'
              AND lower(name) = ANY(%s)
            ORDER BY mention_count DESC
            """,
            ([n.lower() for n in names],),
        )
        return [int(r[0]) for r in cur.fetchall()]


def load_recent_event_dates(conn: Any, days: int) -> List[date]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT event_date
            FROM events
            WHERE event_date IS NOT NULL AND status IN ('active', 'frozen')
            GROUP BY event_date
            HAVING COUNT(*) >= 10
            ORDER BY event_date DESC
            LIMIT %s
            """,
            (days,),
        )
        return sorted([r[0] for r in cur.fetchall()])


class _BudgetCappedSummarizer:
    def __init__(self, inner: SumoPodEventSummarizer, max_spend_usd: float) -> None:
        self._inner = inner
        self._max_spend_usd = max_spend_usd
        self.total_spend_usd = 0.0
        self.calls = 0

    def summarize_event(self, event: BriefingEvent, prompt_version: str) -> Tuple[str, float]:
        if self.total_spend_usd >= self._max_spend_usd:
            raise RuntimeError(
                f"Hard spend cap reached: ${self.total_spend_usd:.6f} >= ${self._max_spend_usd:.4f}"
            )
        summary, cost = self._inner.summarize_event(event, prompt_version)
        self.total_spend_usd += cost
        self.calls += 1
        return summary, cost


class _ForbiddenSummarizer:
    def summarize_event(self, event: BriefingEvent, prompt_version: str) -> Tuple[str, float]:
        raise AssertionError("Commercial headline_link_only profile must never invoke LLM summarizer")


def run_replay(
    days: int = 10,
    owner_internal_personas: int = 3,
    events_per_profile_day: int = 5,
    dry_run: bool = False,
    max_spend_usd: float = 0.25,
) -> Dict[str, Any]:
    if owner_internal_personas < 1 or owner_internal_personas > len(PERSONA_WATCH_SEEDS):
        raise ValueError(f"--owner-internal-personas must be in 1..{len(PERSONA_WATCH_SEEDS)}")

    conn = connect_readonly_prod()
    try:
        event_dates = load_recent_event_dates(conn, days=days)
        idx_table_present = table_exists(conn, "idx_disclosures")

        profiles_with_entities: List[Tuple[BriefingProfile, List[int]]] = []
        for idx, (pid, name, persona, seed_names) in enumerate(PERSONA_WATCH_SEEDS[:owner_internal_personas], start=1):
            eids = resolve_entity_ids(conn, seed_names)
            profile = BriefingProfile(
                profile_id=pid,
                name=name,
                watch_id=idx,
                persona=persona,
                delivery_mode="private_internal_summary",
                is_owner_internal=True,
                legal_clearance_ref=None,
                schedule_cron="30 6 * * *",
                channels=("daily_html", "daily_pdf", "telegram_digest"),
                output_dir=f"data/briefings/{pid}",
            )
            profiles_with_entities.append((profile, eids))

        commercial_profile = BriefingProfile(
            profile_id="commercial_headline_control",
            name="Commercial Headline-Link Control",
            watch_id=99,
            persona="equity_fund",
            delivery_mode="headline_link_only",
            is_owner_internal=False,
            legal_clearance_ref=None,
            schedule_cron="30 6 * * *",
            channels=("daily_html", "telegram_digest"),
            output_dir="data/briefings/commercial_headline_control",
        )
        commercial_eids = profiles_with_entities[min(1, len(profiles_with_entities) - 1)][1]

        # Pre-load events across all days & profiles
        schedule_plan: List[Tuple[date, BriefingProfile, List[BriefingEvent]]] = []
        unique_internal_event_ids = set()
        total_internal_slots = 0

        for d in event_dates:
            for profile, eids in profiles_with_entities:
                evs = load_events_for_entities(conn, eids, d, limit=events_per_profile_day)
                schedule_plan.append((d, profile, evs))
                total_internal_slots += len(evs)
                for ev in evs:
                    unique_internal_event_ids.add(ev.event_id)

        commercial_plan: List[Tuple[date, List[BriefingEvent]]] = []
        for d in event_dates:
            evs = load_events_for_entities(conn, commercial_eids, d, limit=events_per_profile_day)
            commercial_plan.append((d, evs))

        model_name = os.getenv("OPENAI_MODEL", "deepseek-v4-flash")
        est_cost_per_event = calc_cost_usd(
            EST_INPUT_TOKENS_PER_EVENT,
            EST_OUTPUT_TOKENS_PER_EVENT,
            peak=is_peak(),
            model=model_name,
        )
        est_total_cost = len(unique_internal_event_ids) * est_cost_per_event
        profile_days = max(1, owner_internal_personas * len(event_dates))

        if dry_run:
            return {
                "mode": "dry_run",
                "database": "newsaggregator",
                "transaction_read_only": "on",
                "writes_to_prod": 0,
                "model": model_name,
                "days": len(event_dates),
                "date_range": [event_dates[0].isoformat(), event_dates[-1].isoformat()] if event_dates else [],
                "owner_internal_personas": owner_internal_personas,
                "events_per_profile_day": events_per_profile_day,
                "total_internal_profile_event_slots": total_internal_slots,
                "unique_internal_events": len(unique_internal_event_ids),
                "dedup_cache_hit_slots": max(0, total_internal_slots - len(unique_internal_event_ids)),
                "estimated_total_cost_usd": round(est_total_cost, 6),
                "estimated_marginal_cost_per_profile_day_usd": round(est_total_cost / profile_days, 6),
                "max_spend_usd": max_spend_usd,
                "actual_spend_usd": 0.0,
                "idx_disclosures_table_present": idx_table_present,
            }

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set in environment/.env")

        inner_summarizer = SumoPodEventSummarizer(
            model_name=model_name,
            api_key=api_key,
            base_url=os.getenv("OPENAI_BASE_URL", "https://ai.sumopod.com/v1"),
        )
        budget_summarizer = _BudgetCappedSummarizer(inner_summarizer, max_spend_usd=max_spend_usd)
        cache = InMemorySummaryCache()

        internal_llm_calls = 0
        internal_llm_cost = 0.0
        internal_cache_hits = 0
        internal_vetoed = 0
        unsupported_numbers_emitted = 0
        actionable_pasal93_emitted = 0
        flash_cards_compiled = 0
        flash_card_llm_calls = 0

        commercial_llm_calls = 0
        commercial_llm_cost = 0.0
        commercial_body_leaks = 0

        with tempfile.TemporaryDirectory(prefix="sys337_replay_") as tmp_dir:
            tmp_base = Path(tmp_dir)
            for d, profile, evs in schedule_plan:
                disclosures = load_optional_idx_disclosures(conn, [], d)
                compiled = compile_profile_briefing(
                    profile=profile,
                    digest_date=d,
                    events=evs,
                    summary_cache=cache,
                    summarizer=budget_summarizer,
                    idx_disclosures=disclosures,
                    prompt_version=PROMPT_VERSION,
                )
                write_profile_artifacts(compiled, base_output_dir=tmp_base, write_pdf=False, write_html=True)
                internal_llm_calls += compiled.llm_calls
                internal_llm_cost += compiled.llm_cost_usd
                internal_cache_hits += compiled.cache_hits
                internal_vetoed += compiled.vetoed_summaries
                unsupported_numbers_emitted += compiled.unsupported_numbers_emitted
                actionable_pasal93_emitted += compiled.actionable_pasal93_emitted

                if evs:
                    top_ev = evs[0]
                    lead_art = top_ev.articles[0] if top_ev.articles else None
                    card = compile_flash_card(
                        FlashAlert(
                            kind="EWS",
                            entity_name=profile.name,
                            headline=top_ev.label,
                            outlet=lead_art.outlet if lead_art else "Portal",
                            url=lead_art.url if lead_art else "",
                            detected_at=datetime.now(timezone.utc),
                            tier="WATCH",
                            metadata={"event_id": top_ev.event_id},
                        ),
                        profile=profile,
                    )
                    flash_cards_compiled += 1
                    flash_card_llm_calls += card.llm_calls

            forbidden = _ForbiddenSummarizer()
            for d, evs in commercial_plan:
                compiled_c = compile_profile_briefing(
                    profile=commercial_profile,
                    digest_date=d,
                    events=evs,
                    summary_cache=InMemorySummaryCache(),
                    summarizer=forbidden,
                    idx_disclosures=None,
                    prompt_version=PROMPT_VERSION,
                )
                commercial_llm_calls += compiled_c.llm_calls
                commercial_llm_cost += compiled_c.llm_cost_usd
                if compiled_c.edition_doc.market_strip:
                    commercial_body_leaks += 1
                for st in compiled_c.edition_doc.lead_stories:
                    if st.prose or st.poin or st.mengapa_penting:
                        commercial_body_leaks += 1

        # Breakdown of cache entries
        cache_entries = list(cache._store.values())
        vetoed_numbers = sum(1 for c in cache_entries if not c.numbers_verified)
        vetoed_pasal93 = sum(1 for c in cache_entries if not c.pasal93_clean)
        verified_cached = sum(1 for c in cache_entries if c.numbers_verified and c.pasal93_clean)

        marginal_cost = internal_llm_cost / profile_days
        bars = {
            "unsupported_numbers_zero": unsupported_numbers_emitted == 0,
            "actionable_pasal93_zero": actionable_pasal93_emitted == 0,
            "internal_marginal_cost_under_0_005": marginal_cost < 0.005,
            "commercial_llm_cost_zero": commercial_llm_cost == 0.0 and commercial_llm_calls == 0,
            "commercial_body_leaks_zero": commercial_body_leaks == 0,
            "flash_card_llm_calls_zero": flash_card_llm_calls == 0,
            "total_spend_within_cap": internal_llm_cost <= max_spend_usd,
        }
        all_passed = all(bars.values())

        return {
            "mode": "live",
            "database": "newsaggregator",
            "transaction_read_only": "on",
            "writes_to_prod": 0,
            "model": model_name,
            "days": len(event_dates),
            "date_range": [event_dates[0].isoformat(), event_dates[-1].isoformat()] if event_dates else [],
            "owner_internal_personas": owner_internal_personas,
            "profile_days": profile_days,
            "total_internal_profile_event_slots": total_internal_slots,
            "unique_events_summarized": internal_llm_calls,
            "cache_hits": internal_cache_hits,
            "verified_cached_summaries": verified_cached,
            "vetoed_cached_numbers": vetoed_numbers,
            "vetoed_cached_pasal93": vetoed_pasal93,
            "vetoed_emissions_fallback_to_headline": internal_vetoed,
            "unsupported_numbers_emitted": unsupported_numbers_emitted,
            "actionable_pasal93_emitted": actionable_pasal93_emitted,
            "internal_total_llm_cost_usd": round(internal_llm_cost, 6),
            "internal_marginal_cost_per_profile_day_usd": round(marginal_cost, 6),
            "commercial_llm_calls": commercial_llm_calls,
            "commercial_llm_cost_usd": round(commercial_llm_cost, 6),
            "commercial_body_leaks": commercial_body_leaks,
            "flash_cards_compiled": flash_cards_compiled,
            "flash_card_llm_calls": flash_card_llm_calls,
            "idx_disclosures_table_present": idx_table_present,
            "bars": bars,
            "all_passed": all_passed,
        }
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=10)
    parser.add_argument("--owner-internal-personas", type=int, default=3)
    parser.add_argument("--events-per-profile-day", type=int, default=5)
    parser.add_argument("--max-spend", type=float, default=0.25)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report-json", default="")
    args = parser.parse_args()

    report = run_replay(
        days=args.days,
        owner_internal_personas=args.owner_internal_personas,
        events_per_profile_day=args.events_per_profile_day,
        dry_run=args.dry_run,
        max_spend_usd=args.max_spend,
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.report_json:
        out_path = Path(args.report_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if args.dry_run:
        return 0
    return 0 if report.get("all_passed") else 1


if __name__ == "__main__":
    sys.exit(main())
