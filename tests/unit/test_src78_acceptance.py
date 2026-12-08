"""SRC-78 (#579): IDNTIMES `science` is soft on every title read (10 live + 5 gold,
owner 2026-12-03), so it is denied at branch level and, for IDNTIMES only, at
category level."""
import hashlib
import json
import os
import sys

from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import category_gate

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "scripts"))
from label_filter_gold import GOLD_PATH, SAMPLE_PATH, assign_stratum, frozen_has_body, read_jsonl  # noqa: E402

WWW = "https://www.idntimes.com"
SECTIONS = ["business", "news", "science"]
INDEX = (
    '<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    + "".join(f"<sitemap><loc>{WWW}/{s}/sitemap-{k}.xml</loc></sitemap>"
              for s in SECTIONS for k in ("news", "web", "image"))
    + "</sitemapindex>"
)
SCIENCE_IDS = {104201, 104203, 104209, 104234, 104240}
# sha256 over every row (sorted keys, sorted by sitemap_id) with the 5 science rows'
# stratum read as the red-commit value `mixed_bucket`: any other change moves it.
RED_DIGEST = {
    "sample": "2f4a695f096fafd2c0051ab4773930188e4642650202b394fd46bc040305147d",
    "gold": "252c19c890e7e2b2663760f9db1b1c73e53f37dcde75a4c2d109c0151e23d352",
}


def _digest(rows):
    norm = []
    for r in sorted(rows, key=lambda r: r["sitemap_id"]):
        r = dict(r)
        if r["sitemap_id"] in SCIENCE_IDS:
            r["stratum"] = "mixed_bucket"
        norm.append(json.dumps(r, sort_keys=True, ensure_ascii=False))
    return hashlib.sha256("\n".join(norm).encode("utf-8")).hexdigest()


def test_ac1_science_is_not_listed_and_is_denied_for_idntimes_only():
    branches = CRAWLER_DICT["IDNTIMES"]._get_branches(BeautifulSoup(INDEX, "xml"))
    assert "science" not in branches
    assert set(branches) == {"business", "news"}
    assert category_gate("science", "IDNTIMES") == "deny"
    assert category_gate("science", "KOMPAS") is None


def test_ac2_science_rows_restratified_and_no_other_row_changed():
    sample, gold = read_jsonl(SAMPLE_PATH), read_jsonl(GOLD_PATH)
    for rows in (sample, gold):
        science = [r for r in rows if r["source"] == "IDNTIMES" and r["category"] == "science"]
        assert {r["sitemap_id"] for r in science} == SCIENCE_IDS
    for r in (r for r in sample if r["sitemap_id"] in SCIENCE_IDS):
        expected = assign_stratum(r["source"], r["category"], r["crawl_status"], frozen_has_body(r), r["headline"])
        assert expected != "mixed_bucket"
        assert r["stratum"] == expected
    by_id = {r["sitemap_id"]: r["stratum"] for r in sample}
    assert all(g["stratum"] == by_id[g["sitemap_id"]] for g in gold if g["sitemap_id"] in SCIENCE_IDS)
    assert _digest(sample) == RED_DIGEST["sample"]
    assert _digest(gold) == RED_DIGEST["gold"]
