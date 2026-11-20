"""QA 2026-11-20: read-only connection to the production DB (session is readonly)."""
import os
import sys

import psycopg2
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".env"))


def connect():
    c = psycopg2.connect(host=os.environ.get("POSTGRES_DB_HOST", "localhost"),
                         port=int(os.environ.get("POSTGRES_DB_PORT", 5431)),
                         user=os.environ["POSTGRES_DB_USER"], password=os.environ["POSTGRES_DB_PASS"],
                         dbname=os.environ.get("POSTGRES_DB_NAME", "newsaggregator"))
    c.set_session(readonly=True)
    return c


def q(sql, args=None):
    with connect() as c, c.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall() if cur.description else None


if __name__ == "__main__":
    for row in q(sys.argv[1]):
        print(row)
