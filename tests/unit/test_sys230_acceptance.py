"""SYS-230 (#503): a top story whose `terkait` articles name more than 5 distinct listed companies (a market wrap)
carries no Terkait line; at 5 it keeps the line SYS-135 gives it."""
from datetime import date

import newscrawler.core.newsletter_copy as copy
import newscrawler.core.newsletter_edition as ne
from newscrawler.core.newsletter_generator import Story
from newscrawler.core.story_summary import StorySummary

D = date(2026, 11, 20)
GROUP = frozenset({"holder", "adro", "aadi", "mdka"})
TICKERS = {"adro": "ADRO", "aadi": "AADI", "mdka": "MDKA", "bbca": "BBCA",
           "c1": "CCCA", "c2": "CCCB", "c3": "CCCC", "c4": "CCCD"}
WEEK = {"adro": 30, "aadi": 4, "mdka": 9, "bbca": 50, "c1": 3, "c2": 3, "c3": 3, "c4": 3}


def _cluster(name, portals, ids):
    story = StorySummary(f"Judul {name}", f"Inti {name}.", [f"Poin {name}."], "", f"Sekilas {name}.", [0], [])
    articles = [{"sitemap_id": i, "source": "KONTAN"} for i in ids]
    return Story(summary=story, outlets=[f"S{k}" for k in range(portals)], headline=f"Portal {name}",
                 links=[{"source": "KONTAN", "link": f"http://x/{name}", "headline": name}],
                 source_text=name, articles=articles, related=articles)


def _sections():
    """m1 (sitemaps 101 and 103) is the day's largest story, so it is always a top story."""
    other = [_cluster(f"x{k}", 8 - (k % 5), ids=(200 + k,)) for k in range(8)]
    return [{"topic": "markets", "clusters": [_cluster("m1", 20, ids=(101, 103)), _cluster("m2", 9, ids=(102,))]},
            {"topic": "corporate", "clusters": other[:3]},
            {"topic": "politics_government", "clusters": other[3:6]},
            {"topic": "law_crime", "clusters": other[6:]}]


def _terkait_lines(named):
    news = ne.GroupNews(named=named, groups=[GROUP], week=WEEK, tickers=TICKERS)
    markdown = ne.build(None, _sections(), D, 40, 10, group_news=news).markdown
    lines = markdown.split("\n")
    start = next(k for k, line in enumerate(lines) if line.startswith("### ") and "Judul m1" in line)
    end = next((k for k in range(start + 1, len(lines)) if lines[k].startswith("#")), len(lines))
    return [line for line in lines[start:end] if line.startswith(f"**{copy.GROUP_TERKAIT}**")]


def test_ac1_six_distinct_listed_companies_get_no_terkait_line():
    # 101 and 103 share BBCA: six distinct listed companies over the two articles, ADRO among them
    assert _terkait_lines({101: {"adro", "bbca", "c1"}, 103: {"bbca", "c2", "c3", "c4"}}) == []


def test_ac2_five_distinct_listed_companies_keep_the_sys135_line():
    assert _terkait_lines({101: {"adro", "bbca", "c1"}, 103: {"bbca", "c2", "c3"}}) == \
        [f"**{copy.GROUP_TERKAIT}** MDKA, AADI"]
