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
from newscrawler.core.newsletter_generator import NewsletterGenerator, Story  # noqa: E402
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_newsletter_data_source import (  # noqa: E402,E501
    SQLAlchemyNewsletterDataSource,
)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

# AC4: the first edition built after SYS-229, SYS-230 and SYS-231 landed (11-23); from it, a stored edition's
# printed line is the code's own, checked against the rule like a replay's (c)
LANDED = date(2026, 11, 24)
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


def _stored_ids(client, day):
    """{story judul: terkait_ids} of the stored edition of day (newsletter_digests._edition.stories), or {}."""
    found = _read(client, "SELECT categories -> '_edition' -> 'stories' FROM newsletter_digests WHERE digest_date = :d",
                  {"d": day})
    return {s["judul"]: s["terkait_ids"] for s in (found[0][0] or [])} if found and found[0][0] else {}


class _AsBuilt:
    """The newsletter store as an edition built at `built_at` read it (OPS-62): a (sitemap, company) mention pair
    counts only when its first row was created by then, so a later extraction cannot change a stored line."""

    def __init__(self, ds, client, built_at):
        self._ds, self._client, self._built_at = ds, client, built_at

    def __getattr__(self, name):
        return getattr(self._ds, name)

    def get_group_news_rows(self, since, until):
        rows = self._ds.get_group_news_rows(since, until)
        first = _read(self._client, """
            SELECT sitemap_id, entity_id, min(created_at) FROM entity_mentions
            WHERE entity_id = ANY(:ids) AND posted_at BETWEEN :since AND :until
            GROUP BY sitemap_id, entity_id""", {"ids": sorted(rows["tickers"]), "since": since, "until": until})
        return {**rows, "mentions": [(s, e) for s, e, created in first if created <= self._built_at]}


def _group_news(gen, client, day, label):
    """The rule's inputs for `day`. A stored edition the code printed (from LANDED) reads them as of its
    newsletter_digests.generated_at (OPS-62); an older one never printed a line, so it keeps today's."""
    built = [] if label == "replay" or day < LANDED else _read(
        client, "SELECT generated_at FROM newsletter_digests WHERE digest_date = :d", {"d": day})
    if not built or built[0][0] is None:
        return gen._group_news(day)
    as_built = NewsletterGenerator.__new__(NewsletterGenerator)
    as_built.ds = _AsBuilt(gen.ds, client, built[0][0])
    return as_built._group_news(day)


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


def _named_in_text(client, member, names, ticker, since, until):
    """AC4 (b): a sitemap_id of a mention of `member` posted since..until whose article (headline or text) contains
    the member's name, one of its aliases or its ticker, as whole words; None when none does."""
    aliases = [r[0] for r in _read(client, "SELECT alias_name FROM entity_aliases WHERE entity_id = :m", {"m": member})]
    words = sorted({w.strip() for w in [names.get(member) or "", ticker, *aliases] if w and len(w.strip()) >= 2})
    pattern = r"\m(" + "|".join(re.sub(r"([\\.^$|?*+()\[\]{}-])", r"\\\1", w) for w in words) + r")\M"
    found = _read(client, """
        SELECT em.sitemap_id FROM entity_mentions em
        JOIN articles a ON a.sitemap_id = em.sitemap_id JOIN sitemaps s ON s.sitemap_id = em.sitemap_id
        WHERE em.entity_id = :m AND em.posted_at BETWEEN :since AND :until
          AND (s.headline ~* :p OR a.extracted_text ~* :p)
        LIMIT 1""", {"m": member, "since": since, "until": until, "p": pattern})
    return found[0][0] if found else None


def _collect(client, gen, ctx, folder, label, log_dir, check):
    """The rows (one per Terkait line) of the editions in `folder`, newest first."""
    stake, adjacency, names = ctx
    rows, lines_by_day = [], {}
    # oldest first: with --check, an edition's line is hidden when one of the 7 days before showed it (SYS-231)
    for ringkas in sorted(glob.glob(os.path.join(folder, "????-??-??-ringkas.md"))):
        day = date.fromisoformat(os.path.basename(ringkas)[:10])
        full = ringkas.replace("-ringkas", "")
        if not os.path.exists(full):
            continue
        blocks = open(full, encoding="utf-8").read().split("\n### ")
        news = _group_news(gen, client, day, label)
        if news is None:
            continue
        if check:
            news = news._replace(shown=list(news.shown) + [
                frozenset(t) for d, ts in lines_by_day.items() if 1 <= (day - d).days <= ne.GROUP_TERKAIT_MEMORY_DAYS
                for t in ts])
        logged = _terkait_ids(log_dir, day)
        own = check and label != "replay" and day >= LANDED
        if own:
            logged = _stored_ids(client, day)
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
            cand = ne.Candidate(1, "markets", Story(articles=[{"sitemap_id": i} for i in ids]))
            line = ne.group_members(cand, news)
            if line:
                lines_by_day.setdefault(day, []).append(line)
            if not line and not printed:
                continue
            named = set().union(*(news.named.get(i, ()) for i in ids))
            by_ticker = {news.tickers[m]: m for m in news.tickers}
            members = []
            for ticker in line:
                m = by_ticker[ticker]
                group = next((g for g in news.groups if m in g and g & named), None)
                via = sorted((n for n in named if n in (group or ())), key=lambda n: news.tickers.get(n, ""))
                path = _path(adjacency, via[0], m, group) if via else None
                hops = []
                for a, b in zip(path or (), (path or ())[1:]):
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
                member = {"ticker": ticker, "name": names.get(m), "via": news.tickers.get(via[0]) if via else None,
                          "path": hops, "week_mentions": news.week.get(m, 0), "example": example}
                if check:
                    # AC4 (a) in the story company's KSEI group on the latest as_of, (b) named in a mention's text
                    member["in_group"] = path is not None
                    member["named_in"] = _named_in_text(client, m, names, ticker, day - timedelta(days=6), day)
                members.append(member)
            row = {"date": day.isoformat(), "source": label, "headline": headline, "lead": lead,
                   "terkait_from": "edition" if headline in logged else "digest",
                   "story_tickers": sorted(news.tickers[n] for n in named if n in news.tickers),
                   "line": line, "printed": printed, "mismatch": printed is not None and printed != line,
                   "members": members}
            if check:
                # AC4 (c): a replay's printed line equals the recomputed one
                row["recomputed_ok"] = not (label == "replay" or own) or (printed or []) == line
                row["code_printed"] = own and printed is not None
                row["holds"] = bool(line) and row["recomputed_ok"] and all(
                    x["in_group"] and x["named_in"] is not None for x in members)
            rows.append(row)
    return sorted(rows, key=lambda r: r["date"], reverse=True) if check else rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dir", required=True, help="folder of <date>-ringkas.md + <date>.md")
    parser.add_argument("--label", required=True, help="stored | replay, written on every row")
    parser.add_argument("--out", required=True)
    parser.add_argument("--log-dir", help="folder of replay_<date>.log (the edition's own terkait_ids)")
    parser.add_argument("--check", metavar="N|all",
                        help="AC4: check N lines (--dir's, newest first; then, with --log-dir, the replays in "
                             "--replay-dir), or every line of --dir with `all`, and print PASS when >= 90%% of "
                             "them hold (a), (b) and (c)")
    parser.add_argument("--min-printed", type=int, default=0, metavar="K",
                        help="with --check: PASS also needs >= K lines printed by the code (stored editions "
                             "from %s, read from their own stories)" % LANDED.isoformat())
    parser.add_argument("--replay-dir", default=os.path.join("digests", "preview", "sys135"),
                        help="with --check and --log-dir: the replayed editions' folder")
    args = parser.parse_args()
    if args.check is not None and args.check != "all" and not args.check.isdigit():
        parser.error("--check takes a line count or `all`")
    every = args.check == "all"
    want = None if every or args.check is None else int(args.check)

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
    ctx = (stake, adjacency, names)

    if not args.check:
        rows = _collect(client, gen, ctx, args.dir, args.label, args.log_dir, check=False)
    else:
        # a stored edition's line is the rule's on its shown articles; a replay's printed line must equal it (c)
        rows = [r for r in _collect(client, gen, ctx, args.dir, args.label, None, check=True)
                if r["line"] or (r["printed"] and r["date"] >= LANDED.isoformat())]
        # `all` checks every line of --dir as it is; the old replays predate SYS-229/230 and are left out
        if not every and len(rows) < want and args.log_dir:
            stored_days = {r["date"] for r in rows}
            rows += [r for r in _collect(client, gen, ctx, args.replay_dir, "replay", args.log_dir, check=True)
                     if r["date"] not in stored_days]
        if not every:
            rows = rows[:want]
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    days = len({r["date"] for r in rows})
    print(f"{len(rows)} lines from {days} editions ({sum(r['mismatch'] for r in rows)} printed != rule) -> {args.out}")
    if not args.check:
        return 0
    for r in rows:
        c = "ok" if r["recomputed_ok"] else f"printed {', '.join(r['printed'] or []) or '-'}"
        print(f"{r['date']} {r['source']:<6} {'ok  ' if r['holds'] else 'FAIL'} {', '.join(r['line']) or '-':<20} "
              f"(c) {c}  {r['headline'][:60]}")
        for x in r["members"]:
            b = f"sitemap {x['named_in']}" if x["named_in"] is not None else "NOT NAMED IN A MENTION"
            print(f"      {x['ticker']:<5} (a) {'ok' if x['in_group'] else 'NOT IN GROUP'}  (b) {b}")
    total = len(rows) if every else want
    held, need = sum(r["holds"] for r in rows), -(-total * 9 // 10)
    printed = sum(r["code_printed"] for r in rows)
    print(f"{held} of {len(rows)} lines hold (a), (b) and (c); need >= {need} of {total}")
    print(f"{printed} lines printed by the code (editions from {LANDED.isoformat()}); need >= {args.min_printed}")
    if len(rows) < total or not rows:
        print(f"FAIL: only {len(rows)} lines (need {total or 1})")
        return 1
    if printed < args.min_printed:
        print(f"FAIL: only {printed} lines printed by the code (need {args.min_printed})")
        return 1
    print("PASS" if held >= need else "FAIL")
    return 0 if held >= need else 1


if __name__ == "__main__":
    sys.exit(main())
