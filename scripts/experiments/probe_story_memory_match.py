"""SYS-151 (#341): why story memory finds no previous edition on a running story. No LLM call.

For each date, rebuild the day's sections (the generator's own clustering, no summaries), take the
story's cluster (the one holding the edition's lead link, --lead DATE=URL), then run thread_finder
from its centroid as the arcs do. The memory signal (`match_previous`) needs today's timeline to hold
one of the previous edition's `terkait_ids`, which are a subset of `pick_articles(cluster)` (at most
story_summary.MAX_ARTICLES). Per date it prints, for the previous date's story:

    timeline item of that day | in the previous cluster? | in its pick_articles (terkait upper bound)?

Read-only: SELECTs and NEWS_L1 through load_index (never saved).

    venv\\Scripts\\python.exe scripts\\experiments\\probe_story_memory_match.py --lead 2026-11-10=https://... ...
"""
import argparse
import os
import sys
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))


def _bare(link: str) -> str:
    return link.split("?")[0].rstrip("/")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--lead", nargs="+", required=True, help="DATE=URL: the story's lead link in that day's edition")
    args = ap.parse_args(argv)
    leads = {date.fromisoformat(d): _bare(u) for d, u in (x.split("=", 1) for x in args.lead)}

    import numpy as np

    from newscrawler.application.newsletter_app import build_newsletter_service
    from newscrawler.core import story_summary
    from newscrawler.core.thread_finder import find_thread

    generator = build_newsletter_service(summarizer=None).generator
    story = {}
    for day in sorted(leads):
        articles = generator.ds.get_articles_for_date(int(day.strftime("%Y%m%d")))
        vectors = generator._encode([a["l1_text"] for a in articles])
        clusters = [c for s in generator.build_sections(articles, vectors) for c in s["clusters"]]
        hit = [c for c in clusters if any(_bare(a["link"]) == leads[day] for a in c.articles)]
        if not hit:
            print(f"{day}: lead link in no shown cluster")
            continue
        cluster = hit[0].articles
        shown = story_summary.pick_articles(cluster)
        rows = {id(a): k for k, a in enumerate(articles)}
        v = np.asarray(vectors, dtype=float)[[rows[id(a)] for a in shown]].mean(axis=0)
        centroid = (v / np.linalg.norm(v)).tolist()
        search = generator._search_l1
        search = search.for_day(day) if hasattr(search, "for_day") else search     # SYS-303: the port's
        timeline = find_thread(centroid, day, [a["sitemap_id"] for a in cluster],
                               search, generator.ds.get_timeline_rows)
        story[day] = {"cluster": {a["sitemap_id"] for a in cluster}, "shown": {a["sitemap_id"] for a in shown}}
        print(f"{day}: cluster {len(cluster)} articles, pick_articles {len(shown)}, timeline {len(timeline)} days")
        prev = story.get(day - timedelta(days=1))
        if prev is None:
            print("  no previous-day story to match")
            continue
        items = [t for t in timeline if t.day == day - timedelta(days=1)]
        if not items:
            print("  timeline has no item from the previous day")
        for t in items:
            print(f"  previous-day item {t.sitemap_id} ({t.source}, cos {t.cosine}): "
                  f"in previous cluster {t.sitemap_id in prev['cluster']}, "
                  f"in its pick_articles {t.sitemap_id in prev['shown']} -- {t.headline[:70]}")
        print(f"  any previous pick_articles id anywhere in the timeline: "
              f"{bool(prev['shown'] & {t.sitemap_id for t in timeline})}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
