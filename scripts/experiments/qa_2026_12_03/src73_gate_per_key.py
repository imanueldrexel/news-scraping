"""QA of SRC-73: category_gate verdict for every live IDNTIMES key, and the stored category a key yields."""
from dotenv import load_dotenv
load_dotenv()
from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import category_gate

keys = ["automotive", "business", "health", "tech", "science", "news"] + [
    f"{r}/news" for r in ("bali", "banten", "jabar", "jateng", "jatim", "jogja", "kaltim", "lampung", "ntb",
                          "sulsel", "sumsel", "sumut")]
c = CRAWLER_DICT["IDNTIMES"]
for k in keys:
    print(f"{k:14} gate={category_gate(k, 'IDNTIMES')!s:6} soft_branch={c.is_soft_branch(k)}")
