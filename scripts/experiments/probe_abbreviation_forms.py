"""SYS-207 (#471): which spelling of an expanded abbreviation keeps the top 5 on topic?

Runs `QueryProcessor.candidates` on the questions that hold a listed abbreviation under four forms of
`abbreviations.expand` (none / "BI (Bank Indonesia)" / "Bank Indonesia" / "BI Bank Indonesia") and prints each
form's top 5 titles per question, so the forms can be compared by eye. Read-only, production DB + FAISS.

    venv\Scripts\python.exe scripts/experiments/probe_abbreviation_forms.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))

from datetime import date  # noqa: E402

from newscrawler.infrastructure.datasource.dataflow.write.faiss.chunk_faiss_data_source import (  # noqa: E402
    ChunkFAISSDatasource,
)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402
from newscrawler.web import abbreviations  # noqa: E402
from newscrawler.web.filters import Filters  # noqa: E402
from newscrawler.web.query_processor import QueryProcessor  # noqa: E402

QUESTIONS = ["Apa keputusan BI terbaru soal suku bunga?", "Bagaimana kinerja IHSG pekan ini?",
             "Apa kata OJK soal kredit perbankan?", "Apa perkembangan kasus korupsi yang ditangani KPK minggu ini?",
             "Apa yang dilakukan BI?"]
LONG = abbreviations.LONG_FORMS
PATTERN = abbreviations._ABBREVIATION
FORMS = {"none": lambda t: t,
         "paren": lambda t: PATTERN.sub(lambda m: f"{m.group(1)} ({LONG[m.group(1)]})", t),
         "replace": lambda t: PATTERN.sub(lambda m: LONG[m.group(1)], t),
         "append": lambda t: PATTERN.sub(lambda m: f"{m.group(1)} {LONG[m.group(1)]}", t)}

qp = QueryProcessor(ChunkFAISSDatasource(), SQLAlchemyClient(), summarizer=None, usage=None)
for q in QUESTIONS:
    print("==", q)
    for name, form in FORMS.items():
        abbreviations.expand = form
        ranked, _ = qp.candidates(q, Filters(), date.today(), [])
        print(f"  [{name}]")
        for h in ranked[:5]:
            print(f"     {h.get('posted_at')} {str(h.get('source'))[:10]:10} {str(h.get('title'))[:90]}")
