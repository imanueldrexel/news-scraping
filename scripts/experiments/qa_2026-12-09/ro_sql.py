"""QA read-only SQL runner (2026-12-09). Usage: python ro_sql.py "<sql>" [...]
Opens a READ ONLY transaction on the prod DB from .env; never writes."""
import os, sys
from dotenv import load_dotenv
import psycopg2

load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".env"))
conn = psycopg2.connect(host=os.environ["POSTGRES_DB_HOST"], port=os.environ["POSTGRES_DB_PORT"],
                        user=os.environ["POSTGRES_DB_USER"], password=os.environ["POSTGRES_DB_PASS"],
                        dbname=os.environ["POSTGRES_DB_NAME"])
conn.set_session(readonly=True, autocommit=False)
cur = conn.cursor()
for sql in sys.argv[1:]:
    print(">>>", sql)
    cur.execute(sql)
    cols = [d[0] for d in cur.description]
    print(" | ".join(cols))
    for row in cur.fetchall():
        print(" | ".join(str(v) for v in row))
conn.rollback(); conn.close()
