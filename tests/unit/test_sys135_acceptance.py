"""SYS-135 (#312): a top story whose `terkait` articles name a listed company in a KSEI owner group carries one
"Terkait" line naming at most 3 other listed members of that group in this week's news, by ticker, most
mentioned this week first. Groups come from link_graph.build_groups; no model call."""
from datetime import date

import newscrawler.core.newsletter_copy as copy
import newscrawler.core.newsletter_edition as ne
from newscrawler.core.newsletter_generator import Story
from newscrawler.core.story_summary import StorySummary

D = date(2026, 11, 20)

# one owner group: an unlisted holder and six listed issuers; ADRO is the company the story names
GROUP = frozenset({"holder", "adro", "aadi", "mdka", "srtg", "tapg", "dsng"})
TICKERS = {"adro": "ADRO", "aadi": "AADI", "mdka": "MDKA", "srtg": "SRTG", "tapg": "TAPG", "dsng": "DSNG",
           "bbca": "BBCA"}


def _cluster(name, portals, ids=(), inti_words=0):
    inti = f"Inti {name}." + (" kata" * inti_words)
    story = StorySummary(f"Judul {name}", inti, [f"Poin {name}."], "", f"Sekilas {name}.", [0], [])
    articles = [{"sitemap_id": i, "source": "KONTAN"} for i in ids]
    return Story(summary=story, outlets=[f"S{k}" for k in range(portals)], headline=f"Portal {name}",
                 links=[{"source": "KONTAN", "link": f"http://x/{name}", "headline": name}],
                 source_text=name, articles=articles, related=articles)


def _sections(inti_words=0):
    """m1 (sitemap 101) is the day's largest story, so it is always a top story. At inti_words=214 the
    edition is just over the 1,200-word budget with Sekilas lines left to trim."""
    markets = [_cluster("m1", 20, ids=(101,), inti_words=inti_words), _cluster("m2", 9, ids=(102,))]
    other = [_cluster(f"x{k}", 8 - (k % 5), ids=(200 + k,), inti_words=inti_words) for k in range(8)]
    return [{"topic": "markets", "clusters": markets},
            {"topic": "corporate", "clusters": other[:3]},
            {"topic": "politics_government", "clusters": other[3:6]},
            {"topic": "law_crime", "clusters": other[6:]}]


def _news(named, week, groups=(GROUP,)):
    assert hasattr(ne, "GroupNews"), "SYS-135: newsletter_edition.GroupNews does not exist"
    return ne.GroupNews(named=named, groups=list(groups), week=week, tickers=TICKERS)


def _build(sections, news=None):
    if news is None:
        return ne.build(None, sections, D, 40, 10)
    return ne.build(None, sections, D, 40, 10, group_news=news)


def _block(markdown, judul):
    """The top story's lines, from its ### heading to the next heading."""
    lines = markdown.split("\n")
    start = next(k for k, line in enumerate(lines) if line.startswith("### ") and judul in line)
    end = next((k for k in range(start + 1, len(lines)) if lines[k].startswith("#")), len(lines))
    return lines[start:end]


def _terkait_lines(block):
    assert hasattr(copy, "GROUP_TERKAIT"), "SYS-135: newsletter_copy.GROUP_TERKAIT does not exist"
    return [line for line in block if line.startswith(f"**{copy.GROUP_TERKAIT}**")]


def test_ac1_two_members_in_this_weeks_news_are_named_most_mentioned_first():
    news = _news(named={101: {"adro"}}, week={"adro": 30, "aadi": 4, "mdka": 9})
    edition = _build(_sections(), news)
    lines = _terkait_lines(_block(edition.markdown, "Judul m1"))
    assert lines == [f"**{copy.GROUP_TERKAIT}** MDKA, AADI"]


def test_ac1_at_most_three_members_by_ticker():
    news = _news(named={101: {"adro"}}, week={"adro": 30, "aadi": 4, "mdka": 9, "srtg": 2, "tapg": 6, "dsng": 1})
    edition = _build(_sections(), news)
    lines = _terkait_lines(_block(edition.markdown, "Judul m1"))
    assert lines == [f"**{copy.GROUP_TERKAIT}** MDKA, TAPG, AADI"]
    assert "holder" not in edition.markdown


def test_ac2_no_line_without_a_grouped_company_or_another_member_in_the_news():
    ungrouped = _news(named={101: {"bbca"}}, week={"bbca": 12, "aadi": 4, "mdka": 9})
    alone = _news(named={101: {"adro"}}, week={"adro": 30})
    nothing = _news(named={}, week={"aadi": 4, "mdka": 9})
    for news in (ungrouped, alone, nothing):
        edition = _build(_sections(), news)
        assert _terkait_lines(_block(edition.markdown, "Judul m1")) == []
        assert f"**{copy.GROUP_TERKAIT}**" not in edition.markdown


def test_ac3_line_words_come_from_copy_and_count_toward_the_budget():
    news = _news(named={101: {"adro"}}, week={"adro": 30, "aadi": 4, "mdka": 9})
    without, with_line = _build(_sections()), _build(_sections(), news)
    line = f"**{copy.GROUP_TERKAIT}** MDKA, AADI"
    assert line in with_line.markdown
    assert with_line.words == ne.reader_words(with_line.markdown)
    assert with_line.words == without.words + ne.reader_words(line)


def test_ac3_over_budget_still_trims_only_sekilas():
    sections = _sections(inti_words=214)
    news = _news(named={101: {"adro"}}, week={"adro": 30, "aadi": 4, "mdka": 9})
    without, with_line = _build(sections), _build(sections, news)
    untrimmed = len(ne._sekilas(with_line.trace["candidates"], with_line.trace["choice"])[0])
    assert 0 < with_line.sekilas < untrimmed, "the fixture must be over budget with Sekilas lines left"
    assert with_line.words <= ne.WORD_BUDGET
    assert with_line.utama == without.utama
    assert with_line.sekilas <= without.sekilas
    assert _terkait_lines(_block(with_line.markdown, "Judul m1")) == [f"**{copy.GROUP_TERKAIT}** MDKA, AADI"]
