"""QA of SYS-270: which usage keys did the two live runs write today? Read-only."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import timeline_eval as te
from sqlalchemy import text
db = te.client()
with db.get_session() as s:
    s.execute(text("SET TRANSACTION READ ONLY"))
    cols = [r[0] for r in s.execute(text("select column_name from information_schema.columns where table_name='api_usage_log'"))]
    print(cols)
    key = "api_name"
    day = "log_date"
    for r in s.execute(text(f"select {key}, sum(call_count), sum(cost_usd) from api_usage_log where {day} >= current_date - 1 group by 1 order by 1")):
        print(tuple(r))
