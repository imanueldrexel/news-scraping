"""SRC-109 (#782): news.detik.com/berita and /pilkada shared their branch keys with
oto.detik.com/berita and www.detik.com/pilkada, so the later index entry replaced the
national desk. Only colliding keys are qualified; every other key stays as it was."""
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import category_gate

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "detik-sitemap-index-2026-12-28.xml"


def _url(host_and_path):
    return f"https://{host_and_path}/sitemap_news.xml"


def _index(*links):
    body = "".join(f"<sitemap><loc>{link}</loc></sitemap>" for link in links)
    return BeautifulSoup(f'<sitemapindex>{body}</sitemapindex>', "xml")


PAIRS = [_url("news.detik.com/berita"), _url("oto.detik.com/berita"),
         _url("news.detik.com/pilkada"), _url("www.detik.com/pilkada")]


@pytest.mark.parametrize("links", [PAIRS, PAIRS[::-1]], ids=["news-first", "news-last"])
def test_ac1_news_desk_and_the_other_host_both_keep_a_key(links):
    assert CRAWLER_DICT["DETIK"]._get_branches(_index(*links)) == {
        "news/berita": _url("news.detik.com/berita"),
        "berita": _url("oto.detik.com/berita"),
        "news/pilkada": _url("news.detik.com/pilkada"),
        "pilkada": _url("www.detik.com/pilkada"),
    }


@pytest.mark.parametrize("hosts", [("finance", "inet"), ("inet", "finance")])
def test_ac2_any_other_collision_keeps_both_links(hosts):
    links = [_url(f"{host}.detik.com/pasar") for host in hosts]
    branches = CRAWLER_DICT["DETIK"]._get_branches(_index(*links))
    assert sorted(branches.values()) == sorted(links)
    # the later entry keeps the bare key, as before
    assert branches["pasar"] == links[-1]


def test_ac3_live_index_lists_all_links_and_keeps_current_keys():
    crawler = CRAWLER_DICT["DETIK"]
    soup = BeautifulSoup(FIXTURE.read_bytes(), "xml")

    # the path-only keying this ticket replaces, spelled out as the baseline
    links, current = [], {}
    for loc in soup.find_all("loc"):
        link = loc.get_text().strip()
        detik = re.match(r"https?://[a-z0-9-]+\.detik\.com/(.+)/sitemap_news\.xml$", link)
        english = re.match(r"https?://(?:www\.)?indonesianow\.co/(.+)/sitemap_news\.xml$", link)
        if detik or english:
            links.append(link)
            current[detik.group(1) if detik else f"indonesianow/{english.group(1)}"] = link
    assert (len(links), len(current)) == (250, 248)

    branches = crawler._get_branches(soup)

    assert sorted(branches.values()) == sorted(links)
    assert {key: branches[key] for key in current} == current
    kept_before = set(crawler.drop_soft_branches(current))
    assert len(kept_before) == 123
    assert set(crawler.drop_soft_branches(branches)) == kept_before | {"news/berita", "news/pilkada"}


def test_ac4_new_keys_are_gated_like_their_bare_names():
    assert category_gate("news/berita", "DETIK") is None
    assert category_gate("news/pilkada", "DETIK") == "allow"
