"""QA SRC-67 (#555): run repair_detik_mention_dates.py (dry run, --apply, re-run) against newsaggregator_test on seeded
rows. Usage: python qa_src67_apply_on_test_db.py [path-to-script]. Never touches `newsaggregator`; cleans up."""
import contextlib, importlib.util, io, os, sys
os.environ.update(POSTGRES_DB_NAME="newsaggregator_test", POSTGRES_TEST_DB_NAME="newsaggregator_test",
                  POSTGRES_DB_PASS="postgres", POSTGRES_DB_PORT="5431", POSTGRES_DB_HOST="localhost",
                  POSTGRES_DB_USER="postgres")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "scripts", "repair_detik_mention_dates.py")
spec = importlib.util.spec_from_file_location("repair_mentions", path)
repair = importlib.util.module_from_spec(spec); spec.loader.exec_module(repair)
import psycopg2
conn = psycopg2.connect(host="localhost", port=5431, user="postgres", password="postgres", dbname="newsaggregator_test")
conn.autocommit = True
cur = conn.cursor()
cur.execute("select current_database()"); assert cur.fetchone()[0] == "newsaggregator_test"
SIDS = [600001, 600002, 600003, 600004]
def run(args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = repair.main(args)
    return rc, buf.getvalue().strip()
def snap():
    cur.execute("select m.sitemap_id, m.posted_at from entity_mentions m where m.sitemap_id = any(%s) order by 1", (SIDS,))
    return [(a, str(b)) for a, b in cur.fetchall()]
def clean():
    cur.execute("delete from entity_mentions where sitemap_id = any(%s)", (SIDS,))
    cur.execute("delete from articles where sitemap_id = any(%s)", (SIDS,))
    cur.execute("delete from sitemaps where sitemap_id = any(%s)", (SIDS,))
    cur.execute("delete from entities where normalized_name = 'qa src67 entity'")
try:
    clean()
    cur.execute("insert into entities (name, normalized_name, entity_type) values ('QA SRC67 Entity','qa src67 entity','PERSON') returning entity_id")
    eid = cur.fetchone()[0]
    seed = [(600001, "DETIK", 20261130, "2026-12-01"),   # stale: moves to 2026-11-30
            (600002, "KOMPAS", 20261130, "2026-12-01"),  # another source: untouched
            (600003, "DETIK", 20261130, "2026-11-30"),   # already right: untouched
            (600004, "DETIK", 20261201, "2026-11-30")]   # stale the other way: moves to 2026-12-01
    for sid, src, posted, mdate in seed:
        cur.execute("insert into sitemaps (sitemap_id, headline, link, sources, posted_at, crawl_status, fetch_failures) values (%s,'h',%s,%s,%s,'saved',0)", (sid, f"https://qa.test/{sid}", src, posted))
        cur.execute("insert into articles (sitemap_id, extracted_text, meta_data) values (%s,'t','{}'::jsonb) returning articles_id", (sid,))
        aid = cur.fetchone()[0]
        cur.execute("insert into entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) values (%s,%s,%s,%s,%s)", (eid, sid, aid, mdate, src))
    before = snap(); print("BEFORE", before)
    rc, out = run([]); print("DRY rc", rc, "|", out.replace("\n", " | "))
    assert snap() == before, "dry run wrote"
    rc, out = run(["--apply"]); print("APPLY rc", rc, "|", out.replace("\n", " | "))
    after = snap(); print("AFTER ", after)
    rc, out = run([]); print("RERUN rc", rc, "|", out.replace("\n", " | "))
    assert snap() == after
finally:
    clean()
    cur.execute("select (select count(*) from entity_mentions where sitemap_id = any(%s)), (select count(*) from sitemaps where sitemap_id = any(%s)), (select count(*) from entities where normalized_name='qa src67 entity')", (SIDS, SIDS))
    print("cleanup leftover:", cur.fetchone())
