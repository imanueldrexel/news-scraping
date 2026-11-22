"""SYS-135 (#312) AC4: the Terkait lines of real editions, with what the owner needs to check each one.

For every edition in --dir (`<date>-ringkas.md` beside its full digest `<date>.md`), each top story's
`terkait` articles are read from the full digest, and SYS-135's own rule (`group_members` over
`NewsletterGenerator._group_news(date)`) gives its line. An edition built by code with the line
(a replay) prints it; the printed line is kept beside the recomputed one and a mismatch is flagged.
Stored editions predate SYS-135, so their line is the one the rule gives for the same stories.

Per member: the story's listed company it is grouped with, the shortest KSEI path between them on
the latest `as_of` (group edges only), and its mentions in the week ending the edition date with
one headline. Read-only (one read-only transaction per query); no LLM, no HTTP.

The full digest shows at most a few of a story's `terkait` articles. With --log-dir (the
preview_newsletter.py output saved as `replay_<date>.log`), a story's `terkait_ids` come from the
run's own edition summary instead, so a replayed line is recomputed from the same articles.

    venv\\Scripts\\python.exe scripts\\experiments\\sys135_terkait_lines.py --dir digests --label stored ^
        --out reports\\sys135_terkait_stored.jsonl
"""
import argparse
import ast
import glob
import json
import os
import re
import sys
from collections import deque
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.core import newsletter_copy as copy  # noqa: E402
from newscrawler.core import newsletter_edition as ne  # noqa: E402
from newscrawler.core.link_graph import Edge, is_group_edge  # noqa: E402
from newscrawler.core.newsletter_generator import NewsletterGenerator  # noqa: E402
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_newsletter_data_source import (  # noqa: E402,E501
    SQLAlchemyNewsletterDataSource,
)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

LINK = re.compile(r"\]\((https?://[^)]+)\)")
LEAD = re.compile(r"^### \[(.+)\]\((https?://[^)]+)\)")


def _read(client, sql, params):
    with client.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        return session.execute(text(sql), params).fetchall()


def _stories(ringkas_path):
    """(headline, lead link, printed Terkait tickers or None) per top story of an edition."""
    stories, current = [], None
    for line in open(ringkas_path, encoding="utf-8"):
        lead = LEAD.match(line)
        if lead:
            current = [lead.group(1), lead.group(2), None]
            stories.append(current)
        elif current and line.startswith(f"**{copy.GROUP_TERKAIT}**"):
            current[2] = [t.strip() for t in line.split("**", 2)[2].split(",") if t.strip()]
        elif line.startswith("## ") and current:
            current = None          # Sekilas and later sections are not top stories
    return stories


def _terkait_ids(log_dir, day):
    """{story headline: terkait_ids} from a preview run's edition summary line, or {} without a log."""
    path = os.path.join(log_dir or "", f"replay_{day.isoformat()}.log")
    if not log_dir or not os.path.exists(path):
        return {}
    found = re.search(r"edition (\{'built'.*\})\n", open(path, encoding="utf-8", errors="replace").read())
    return {s["judul"]: s["terkait_ids"] for s in ast.literal_eval(found.group(1))["stories"]} if found else {}


def _path(adjacency, start, goal, group):
    """The shortest node path from `start` to `goal` inside `group` over group edges."""
    seen, queue = {start: None}, deque([start])
    while queue:
        node = queue.popleft()
        if node == goal:
            out = []
            while node is not None:
                out.append(node)
                node = seen[node]
            return out[::-1]
        for nxt in adjacency.get(node, ()):
            if nxt in group and nxt not in seen:
                seen[nxt] = node
                queue.append(nxt)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dir", required=True, help="folder of <date>-ringkas.md + <date>.md")
    parser.add_argument("--label", required=True, help="stored | replay, written on every row")
    parser.add_argument("--out", required=True)
    parser.add_argument("--log-dir", help="folder of replay_<date>.log (the edition's own terkait_ids)")
    args = parser.parse_args()

    client = SQLAlchemyClient()
    ds = SQLAlchemyNewsletterDataSource(client)
    gen = NewsletterGenerator.__new__(NewsletterGenerator)
    gen.ds = ds
    edges = [Edge(*e) for e in ds.get_group_news_rows(date(2000, 1, 1), date(2000, 1, 1))["edges"]]
    stake, adjacency = {}, {}
    for e in edges:
        if is_group_edge(e):
            stake[(e.holder, e.issuer)] = e
            adjacency.setdefault(e.holder, set()).add(e.issuer)
            adjacency.setdefault(e.issuer, set()).add(e.holder)
    names = dict(_read(client, "SELECT entity_id, name FROM entities WHERE entity_id = ANY(:ids)",
                       {"ids": sorted({n for e in edges for n in (e.holder, e.issuer)})}))

    rows = []
    for ringkas in sorted(glob.glob(os.path.join(args.dir, "????-??-??-ringkas.md"))):
        day = date.fromisoformat(os.path.basename(ringkas)[:10])
        full = ringkas.replace("-ringkas", "")
        if not os.path.exists(full):
            continue
        blocks = open(full, encoding="utf-8").read().split("\n### ")
        news = gen._group_news(day)
        if news is None:
            continue
        logged = _terkait_ids(args.log_dir, day)
        for headline, lead, printed in _stories(ringkas):
            block = next((b for b in blocks if lead in b), None)
            if block is None:
                print(f"{day}: no full-digest block for {lead}", file=sys.stderr)
                continue
            ids = logged.get(headline)
            if ids is None:
                terkait = block.split("**Artikel terkait:**", 1)[-1]
                links = LINK.findall(terkait) or LINK.findall(block)
                ids = [r[0] for r in _read(client, "SELECT sitemap_id FROM sitemaps WHERE link = ANY(:l)",
                                           {"l": links})]
            cand = ne.Candidate(1, "markets", {"articles": [{"sitemap_id": i} for i in ids]})
            line = ne.group_members(cand, news)
            if not line and not printed:
                continue
            named = set().union(*(news.named.get(i, ()) for i in ids))
            by_ticker = {news.tickers[m]: m for m in news.tickers}
            members = []
            for ticker in line:
                m = by_ticker[ticker]
                group = next(g for g in news.groups if m in g and g & named)
                via = sorted((n for n in named if n in group), key=lambda n: news.tickers.get(n, ""))[0]
                path = _path(adjacency, via, m, group)
                hops = []
                for a, b in zip(path, path[1:]):
                    e = stake.get((a, b)) or stake.get((b, a))
                    hops.append(f"{names.get(e.holder, e.holder)} -> {news.tickers.get(e.issuer, names.get(e.issuer))}"
                                f" ({e.stake_pct:g}% {e.holder_kind})")
                week = [r[0] for r in _read(client, """
                    SELECT s.headline FROM entity_mentions em JOIN sitemaps s ON s.sitemap_id = em.sitemap_id
                    WHERE em.entity_id = :m AND em.posted_at BETWEEN :since AND :until
                    ORDER BY s.sitemap_id DESC LIMIT 50""", {"m": m, "since": day - timedelta(days=6), "until": day})]
                # a headline that names the member is quicker to check than the latest mention
                words = {ticker.lower()} | {w for w in str(names.get(m, "")).lower().split() if len(w) > 3
                                            and w not in ("bank", "persero", "indonesia")}
                example = next((h for h in week if words & set(re.findall(r"\w+", h.lower()))), week[0] if week else None)
                members.append({"ticker": ticker, "name": names.get(m), "via": news.tickers.get(via), "path": hops,
                                "week_mentions": news.week.get(m, 0), "example": example})
            rows.append({"date": day.isoformat(), "source": args.label, "headline": headline, "lead": lead,
                         "terkait_from": "edition" if headline in logged else "digest",
                         "story_tickers": sorted(news.tickers[n] for n in named if n in news.tickers),
                         "line": line, "printed": printed, "mismatch": printed is not None and printed != line,
                         "members": members})
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    days = len({r["date"] for r in rows})
    print(f"{len(rows)} lines from {days} editions ({sum(r['mismatch'] for r in rows)} printed != rule) -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
