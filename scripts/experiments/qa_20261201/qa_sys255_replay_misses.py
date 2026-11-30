"""QA SYS-255: why does the AC4 replay stop on 'pair not in SYS-254's judge cache' today? Read-only; writes only to a scratch dir."""
import os, sys, json, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import timeline_r8_frames as r8
import timeline_eval as te, timeline_r3_atom_cut as r3, timeline_r5_gates as r5g, timeline_r7_search as r7
from dotenv import load_dotenv
load_dotenv(os.path.join(te.ROOT, ".env"))
from newscrawler.core import judge_panel as jp
import timeline_r5_search as r5s
encoder = json.load(open(r5g.R3_REPORT, encoding="utf-8"))["encoder"]
vecs = r3.load_vec_cache(encoder)
cache = r8._read_jsonl_by_key(os.path.join(te.OUT_DIR, r7.SEARCH_JUDGE_CACHE))
db = te.client()
rbe, rbi, et = r8.load_dev_dataset(db, te.dev_entities(), vecs)
print("articles loaded:", len(rbi), "entities:", len(rbe))
misses = []
base = r8.make_cached_pair_judge(cache)
def wrap(t, l):
    j, a, b = base(t, l)
    def judge(ca, cb):
        k = r8.pair_key(ca, cb)
        if k not in cache:
            misses.append((k, ca, cb))
        return j(ca, cb)
    return judge, a, b
def panels(tr, lg):
    m_raw, _ = te.panel(jp.MOMENT, db); return (r5s._BudgetPanel(m_raw, tr),)
out = tempfile.mkdtemp()
rep = r8.run_frames(rbe, rbi, et, vecs, out_dir=out, make_pair_judge=wrap, make_panels=panels,
                    frame_fn=lambda *a: (None, "qa", 0), log_usage=lambda *a: None)
print("misses:", len(misses))
for k, ca, cb in misses[:5]:
    print(k[:200])
# which cached keys share the same headline pair but differ in span/atom_count?
by_head = {}
for ck in cache:
    parts = ck.split("||")
    if len(parts) == 2:
        ha = parts[0].split("|", 5)[-1]; hb = parts[1].split("|", 2)[-1]
        by_head.setdefault((ha[-60:], hb[-60:]), []).append(ck)
near = 0
for k, ca, cb in misses:
    parts = k.split("||")
    ha = parts[0].split("|", 5)[-1]; hb = parts[1].split("|", 2)[-1]
    near += (ha[-60:], hb[-60:]) in by_head
print("misses with a cached pair of the same two headlines (span/atom_count moved):", near)
