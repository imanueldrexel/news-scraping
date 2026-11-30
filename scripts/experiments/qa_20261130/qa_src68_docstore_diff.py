"""QA SRC-68 (#556): compare the FAISS docstore in the dev's backup with the live one, read-only.
Reports: documents added/removed, id-map changes, documents whose page_content or any metadata key other than
posted_at differs, and the posted_at changes by source (and whether each new value equals sitemaps.posted_at)."""
import gc, hashlib, os, pickle, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv; load_dotenv(os.path.join(ROOT, ".env"))
import psycopg2
from collections import Counter

def digest(path):
    with open(path, "rb") as f:
        docstore, id_map = pickle.load(f)
    out = {}
    for doc_id, doc in docstore._dict.items():
        md = dict(doc.metadata)
        posted = md.pop("posted_at", None)
        out[doc_id] = (hashlib.md5(doc.page_content.encode("utf-8", "ignore")).hexdigest(),
                       repr(sorted((k, repr(v)) for k, v in md.items())), posted, doc.metadata.get("sitemap_id"),
                       doc.metadata.get("source"))
    ids = dict(id_map)
    del docstore, id_map; gc.collect()
    return out, ids

conn = psycopg2.connect(host=os.environ.get("POSTGRES_DB_HOST", "localhost"), port=int(os.environ.get("POSTGRES_DB_PORT", 5431)),
                        user=os.environ.get("POSTGRES_DB_USER", "postgres"), password=os.environ.get("POSTGRES_DB_PASS", "postgres"),
                        dbname=os.environ.get("POSTGRES_DB_NAME", "newsaggregator"))
cur = conn.cursor()
cur.execute("select sitemap_id, posted_at from sitemaps")
stored = {s: str(p) for s, p in cur.fetchall()}
BK = "backups/sys91_ALL_20261130T153743Z"
for L in ("NEWS_L1", "NEWS_L2"):
    old, old_ids = digest(os.path.join(BK, L, "index.pkl"))
    new, new_ids = digest(os.path.join(L, "index.pkl"))
    print(f"{L}: docs backup {len(old)} / live {len(new)}; id map equal: {old_ids == new_ids}; only-in-backup {len(old.keys() - new.keys())}; only-in-live {len(new.keys() - old.keys())}")
    other = Counter(); changed = Counter(); right = Counter(); wrong = Counter(); live_mismatch = Counter()
    for k in old.keys() & new.keys():
        o, n = old[k], new[k]
        if o[0] != n[0] or o[1] != n[1] or o[3] != n[3]:
            other[n[4]] += 1
        if o[2] != n[2]:
            changed[n[4]] += 1
            (right if str(n[2]) == stored.get(int(n[3])) else wrong)[n[4]] += 1
    for k, n in new.items():
        if n[3] is not None and str(n[2]) != stored.get(int(n[3])):
            live_mismatch[n[4]] += 1
    print(f"  content/other-metadata differences: {dict(other)}")
    print(f"  posted_at changed by source: {dict(changed)}; new value == sitemaps.posted_at: {dict(right)}; not equal: {dict(wrong)}")
    print(f"  live docs whose posted_at != sitemaps.posted_at (all sources): {dict(live_mismatch)}")
    del old, new; gc.collect()
