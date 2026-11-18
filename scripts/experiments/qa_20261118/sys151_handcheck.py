import sys,os; sys.path.insert(0, os.getcwd())
import csv,re,sys
from dotenv import load_dotenv; load_dotenv(".env")
from sqlalchemy import text
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
D="digests/preview/arcs-sys151-gibran-r3/"
rows=list(csv.DictReader(open(D+"handcheck.csv",encoding="utf-8")))
c=SQLAlchemyClient()
def num(s): return set(re.findall(r"\d[\d.,]*\d|\d",s))
def norm(n): return n.replace(".","").replace(",",".")
with c.get_session() as s:
    story=None; alur=[]; arcs=[]
    cur=None
    for r in rows:
        if r["kind"]=="arc":
            cur={"date":r["date"],"story":r["story"],"text":r["text"],"alur":[]}; arcs.append(cur)
        else:
            cur["alur"].append(r)
    for a in arcs:
        texts=[]
        # headline + alur articles, by title
        titles=[a["story"]]+[x["text"] for x in a["alur"]]
        for t in titles:
            q=s.execute(text("select a.extracted_text, sm.headline from sitemaps sm join articles a on a.sitemap_id=sm.sitemap_id where sm.headline=:t limit 3"),{"t":t}).fetchall()
            for r in q: texts.append(r[0] or "")
        blob=" ".join(texts)
        bn={norm(x) for x in num(blob)}
        print("==",a["date"],a["story"][:60],"| articles found:",len(texts),"/",len(titles))
        for sent in re.split(r"(?<=[.!?])\s+",a["text"]):
            ns=[x for x in num(sent) if not re.fullmatch(r"20\d\d",x)]
            miss=[x for x in ns if norm(x) not in bn]
            print("  ", "MISSING%s"%miss if miss else "ok", "|", sent[:110])
