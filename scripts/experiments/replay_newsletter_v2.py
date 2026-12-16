"""SYS-311 (#666): 5-day offline v1 vs v2 newsletter edition replay over DayPlan (zero DB writes).

Compares `NEWSLETTER_FORMAT=v1` against `NEWSLETTER_FORMAT=v2` on the same `DayPlan`
(word counts, `"bisa keliru"` disclaimer count, multi-source link counts, editor fallback/rejections,
and optional per-day cost tracking) without writing anything to the database.

Usage (owner AC4 review):
    venv\\Scripts\\python.exe scripts\\experiments\\replay_newsletter_v2.py \\
        --dates 2026-12-12 2026-12-13 2026-12-14 2026-12-15 2026-12-16
"""
import argparse
import json
import logging
import os
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
SCRIPTS_DIR = os.path.join(ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import newscrawler.core.newsletter_edition as ne  # noqa: E402
import newscrawler.core.newsletter_generator as ng  # noqa: E402

logger = logging.getLogger(__name__)


def _edition_metrics(edition: Optional[ne.Edition]) -> dict:
    if edition is None:
        return {
            "built": False,
            "words": 0,
            "utama": 0,
            "sekilas": 0,
            "has_bisa_keliru": False,
            "editor_fallback": True,
            "editor_rejections": [],
            "sources_per_lead": [],
            "within_word_budget": True,
            "hook": "",
            "stat_of_day": "",
        }
    doc = edition.doc
    sources_per_lead = [len(s.sources) for s in doc.lead_stories] if doc is not None else []
    words = ne.reader_words(edition.markdown)
    return {
        "built": True,
        "words": words,
        "utama": edition.utama,
        "sekilas": edition.sekilas,
        "has_bisa_keliru": "bisa keliru" in edition.markdown.lower(),
        "editor_fallback": edition.editor_fallback,
        "editor_rejections": list(edition.editor_rejections),
        "sources_per_lead": sources_per_lead,
        "within_word_budget": words <= ne.WORD_BUDGET,
        "hook": doc.hook if doc is not None else "",
        "stat_of_day": doc.stat_of_day if doc is not None else "",
    }


def replay_day(
    plan: ng.DayPlan,
    summarizer_v1,
    summarizer_v2=None,
    *,
    arcs_v1: Optional[ne.ArcInputs] = None,
    arcs_v2: Optional[ne.ArcInputs] = None,
    out_dir: Optional[str] = None,
    cost_usd: float = 0.0,
) -> dict:
    """Compare v1 vs v2 editions on a single DayPlan with zero database writes."""
    article_count = len(plan.articles)
    outlet_count = len({a["source"] for a in plan.articles if a.get("source")})

    ed_v1 = ne.build(
        summarizer_v1,
        plan.sections,
        plan.date,
        article_count,
        outlet_count,
        arcs=arcs_v1,
        fmt="v1",
    )
    ed_v2 = ne.build(
        summarizer_v2 if summarizer_v2 is not None else summarizer_v1,
        plan.sections,
        plan.date,
        article_count,
        outlet_count,
        arcs=arcs_v2,
        fmt="v2",
    )

    if out_dir:
        out_path = Path(out_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        day_str = plan.date.isoformat()
        if ed_v1 is not None:
            (out_path / f"{day_str}-v1.md").write_text(ed_v1.markdown, encoding="utf-8")
        if ed_v2 is not None:
            (out_path / f"{day_str}-v2.md").write_text(ed_v2.markdown, encoding="utf-8")
            if ed_v2.doc is not None:
                (out_path / f"{day_str}-v2-edition.json").write_text(
                    ed_v2.doc.to_json(), encoding="utf-8"
                )

    return {
        "date": plan.date.isoformat(),
        "article_count": article_count,
        "outlet_count": outlet_count,
        "v1": _edition_metrics(ed_v1),
        "v2": _edition_metrics(ed_v2),
        "cost_usd": round(float(cost_usd), 6),
    }


def replay_days(
    plans: Sequence[ng.DayPlan],
    summarizer_v1,
    summarizer_v2=None,
    *,
    out_dir: Optional[str] = None,
) -> dict:
    """Run offline v1 vs v2 replay across multiple DayPlans (default 5 days for AC4)."""
    days = [
        replay_day(plan, summarizer_v1, summarizer_v2, out_dir=out_dir)
        for plan in plans
    ]
    v1_words = [d["v1"]["words"] for d in days if d["v1"]["built"]]
    v2_words = [d["v2"]["words"] for d in days if d["v2"]["built"]]
    return {
        "days": days,
        "v1_avg_words": round(sum(v1_words) / len(v1_words), 1) if v1_words else 0.0,
        "v2_avg_words": round(sum(v2_words) / len(v2_words), 1) if v2_words else 0.0,
        "v2_max_words": max(v2_words) if v2_words else 0,
        "v2_all_within_budget": all(d["v2"]["within_word_budget"] for d in days),
        "v2_bisa_keliru_count": sum(1 for d in days if d["v2"]["has_bisa_keliru"]),
        "total_cost_usd": round(sum(d["cost_usd"] for d in days), 6),
    }


def _default_dates(count: int = 5) -> list:
    today = date.today()
    return [(today - timedelta(days=offset)).isoformat() for offset in range(count, 0, -1)]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--dates",
        nargs="+",
        default=_default_dates(5),
        help="YYYY-MM-DD dates to replay (default: 5 recent dates)",
    )
    parser.add_argument(
        "--out-dir",
        default=os.path.join(ROOT, "digests", "preview", "replay_v2"),
        help="Output directory for v1/v2 comparison files",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    from dotenv import load_dotenv
    from preview_newsletter import ReadOnlyNewsletterDataSource
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    load_dotenv(os.path.join(ROOT, ".env"))
    ds = ReadOnlyNewsletterDataSource(SQLAlchemyClient())
    generator = ng.NewsletterGenerator(ds)
    plans = [generator.plan(date.fromisoformat(d)) for d in args.dates]
    summary = replay_days(plans, generator.summarizer, generator.summarizer, out_dir=args.out_dir)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
