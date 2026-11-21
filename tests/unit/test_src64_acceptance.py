"""SRC-64 (#492): IDXCHANNEL's `idxc-live` feed lists the same video-player pages whose `video` branch SRC-45
dropped, so the branch is dropped and a `video` category is denied for IDXCHANNEL; `foto` stays kept."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import category_gate

# IDXCHANNEL's sections as stored in sitemaps.category (2026-11), plus the medium-named and soft ones it lists.
SECTIONS = ["news", "market-news", "economics", "banking", "technology", "foto", "infografis", "syariah",
            "milenomic", "inspirator", "idxc-live", "video", "lifestyle", "sport"]
INDEX = ('<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
         + "".join(f"<sitemap><loc>https://www.idxchannel.com/{s}/sitemap.xml</loc></sitemap>" for s in SECTIONS)
         + "</sitemapindex>")
KEPT_BEFORE = {"news", "market-news", "economics", "banking", "technology", "foto", "infografis", "syariah",
               "milenomic", "inspirator", "idxc-live"}


def test_ac1_idxc_live_is_dropped_and_every_other_kept_branch_is_unchanged():
    crawler = CRAWLER_DICT["IDXCHANNEL"]
    kept = crawler.drop_soft_branches(crawler._get_branches(BeautifulSoup(INDEX, "xml")))
    assert "idxc-live" not in kept
    assert set(kept) == KEPT_BEFORE - {"idxc-live"}
    assert "foto" in kept


def test_ac2_video_is_denied_for_idxchannel_only():
    assert category_gate("video", "IDXCHANNEL") == "deny"
    assert category_gate("foto", "IDXCHANNEL") != "deny"
    assert category_gate("video", "DETIK") is None      # its value before SRC-64
