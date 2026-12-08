"""QA SRC-66 (#547): run scripts/repair_detik_published_at.py --apply against newsaggregator_test on seeded rows.
Never touches `newsaggregator`. Cleans up the rows it seeded."""
import io, os, sys, contextlib
os.environ.update(POSTGRES_DB_NAME="newsaggregator_test", POSTGRES_TEST_DB_NAME="newsaggregator_test",
                  POSTGRES_DB_PASS="postgres", POSTGRES_DB_PORT="5431", POSTGRES_DB_HOST="localhost",
                  POSTGRES_DB_USER="postgres")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "scripts"))
import psycopg2
import importlib.util
spec = importlib.util.spec_from_file_location("repair", sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "scripts", "repair_detik_published_at.py"))
repair = importlib.util.module_from_spec(spec); spec.loader.exec_module(repair)

IDS = (500001, 500002, 500003, 500004, 516773)
conn = psycopg2.connect(host="localhost", port=5431, user="postgres", password="postgres", dbname="newsaggregator_test")
conn.autocommit = True
cur = conn.cursor()
assert cur.execute("select current_database()") or cur.fetchone()[0] == "newsaggregator_test"
def run(args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = repair.main(args)
    return rc, buf.getvalue()
def snap():
    cur.execute("select sitemap_id, published_at, posted_at from sitemaps where sitemap_id = any(%s) order by 1", (list(IDS),))
    s = cur.fetchall()
    cur.execute("select sitemap_id, (meta_data->>'posted_at')::int from articles where sitemap_id = any(%s) order by 1", (list(IDS),))
    return s, cur.fetchall()
try:
    cur.execute("delete from articles where sitemap_id = any(%s)", (list(IDS),))
    cur.execute("delete from sitemaps where sitemap_id = any(%s)", (list(IDS),))
    cur.execute("delete from crawl_log where task='repair_published_at'")
    rows = [(500001, "DETIK", "2026-11-29T22:04:00+00", 20261130),   # mislabelled, evening -> next-day posted_at
            (500002, "KOMPAS", "2026-11-29T22:04:00+00", 20261130),  # other source: untouched
            (500003, "DETIK", None, 20261129),                       # no published_at: untouched
            (500004, "DETIK", "2026-11-29T05:00:00+00", 20261129),   # morning: shifted, posted_at unchanged
            (516773, "DETIK", "2026-11-29T15:04:00+00", 20261129)]    # past the cutoff: already right
    for sid, src, pub, posted in rows:
        cur.execute("insert into sitemaps (sitemap_id, headline, link, sources, posted_at, published_at, crawl_status, fetch_failures, last_crawl_attempt) "
                    "values (%s,'h',%s,%s,%s,%s,'saved',0, '2026-11-30 01:00:00')", (sid, f"https://qa.test/{sid}", src, posted, pub))
    for sid, posted in ((500001, 20261130), (500004, 20261129), (516773, 20261129)):
        cur.execute("insert into articles (sitemap_id, extracted_text, meta_data) values (%s,'t', %s::jsonb)", (sid, '{"posted_at": %d}' % posted))
    before = snap()
    rc, out = run([])
    print("DRY rc", rc); print(out)
    assert snap() == before, "dry run wrote"
    cur.execute("select count(*) from crawl_log where task='repair_published_at'"); assert cur.fetchone()[0] == 0
    rc, out = run(["--apply"]); print("APPLY rc", rc); print(out)
    s, a = snap(); print("AFTER sitemaps:", s); print("AFTER articles:", a)
    from datetime import datetime, timezone
    U = lambda *x: datetime(*x, tzinfo=timezone.utc)
    want_s = [(500001, U(2026, 11, 29, 15, 4), 20261129), (500002, U(2026, 11, 29, 22, 4), 20261130), (500003, None, 20261129),
              (500004, U(2026, 11, 28, 22, 0), 20261129), (516473 + 300, U(2026, 11, 29, 15, 4), 20261129)]
    want_a = [(500001, 20261129), (500004, 20261129), (516773, 20261129)]
    assert s == want_s, f"sitemaps differ from expected: {s}"
    assert a == want_a, f"articles differ from expected: {a}"
    print("EXPECTED STATE OK")
    rc, out = run([]); print("RERUN rc", rc, "->", out.strip())
    rc, out = run(["--apply"]); print("RERUN --apply rc", rc, "->", out.strip())
    assert snap() == (s, a), "re-run changed rows"
    cur.execute("select count(*) from crawl_log where task='repair_published_at'"); print("crawl_log repair rows:", cur.fetchone()[0])
finally:
    cur.execute("delete from articles where sitemap_id = any(%s)", (list(IDS),))
    cur.execute("delete from sitemaps where sitemap_id = any(%s)", (list(IDS),))
    cur.execute("delete from crawl_log where task='repair_published_at'")
    cur.execute("select (select count(*) from sitemaps where sitemap_id = any(%s)), (select count(*) from crawl_log where task='repair_published_at')", (list(IDS),))
    print("cleanup leftover:", cur.fetchone())
