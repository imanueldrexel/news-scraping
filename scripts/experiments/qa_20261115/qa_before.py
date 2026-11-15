import sys, runpy
sys.path.insert(0, r"C:\Users\bdrex\Documents\Personal\news-scraping 2")
from newscrawler.web import abbreviations
abbreviations.expand = lambda t: t     # baseline: no expansion
sys.argv = ["probe_rag_rank_breakdown.py", "--replay", "--followups", "--detail", "5"]
runpy.run_path(r"C:\Users\bdrex\Documents\Personal\news-scraping 2\scripts\experiments\probe_rag_rank_breakdown.py", run_name="__main__")
