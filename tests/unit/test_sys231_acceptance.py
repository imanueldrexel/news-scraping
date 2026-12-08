"""SYS-231 (#504): a Terkait line is not shown again when an edition of the last 7 days showed the same set of
tickers. The past lines are read from the stored editions (`newsletter_digests._edition.stories`, through
`get_recent_editions`), so each test stores an earlier edition by building it, the way the newsletter does."""
from datetime import date, timedelta

import newscrawler.core.newsletter_copy as copy
import newscrawler.core.newsletter_edition as ne
from newscrawler.core.newsletter_generator import NewsletterGenerator, Story
from newscrawler.core.story_summary import StorySummary

D = date(2026, 11, 20)
TICKERS = {"adro": "ADRO", "aadi": "AADI", "mdka": "MDKA", "tapg": "TAPG"}
LINE = f"**{copy.GROUP_TERKAIT}**"


class FakeDs:
    """The newsletter datasource's SYS-135/SYS-151 reads. `week_by_day[until]` is the companies other than ADRO
    named that week, with their article counts; ADRO (the story's company) is named in sitemap 101."""

    def __init__(self, week_by_day):
        self.week_by_day = week_by_day
        self.editions = []          # {"day", "stories"}, as get_recent_editions returns them

    def get_group_news_rows(self, since, until):
        mentions = [(101, "adro")]
        sid = 500
        for company, n in self.week_by_day[until].items():
            for _ in range(n):
                mentions.append((sid, company))
                sid += 1
        edges = [("holder", c, 30.0, "holder", "PT Induk") for c in ("adro", "aadi", "mdka", "tapg")]
        return {"edges": edges, "tickers": dict(TICKERS), "mentions": mentions}

    def get_recent_editions(self, before, days):
        return sorted((e for e in self.editions if before - timedelta(days=days) <= e["day"] < before),
                      key=lambda e: e["day"], reverse=True)


def _cluster(name, portals, ids):
    story = StorySummary(f"Judul {name}", f"Inti {name}.", [f"Poin {name}."], "", f"Sekilas {name}.", [0], [])
    articles = [{"sitemap_id": i, "source": "KONTAN"} for i in ids]
    return Story(summary=story, outlets=[f"S{k}" for k in range(portals)], headline=f"Portal {name}",
                 links=[{"source": "KONTAN", "link": f"http://x/{name}", "headline": name}],
                 source_text=name, articles=articles, related=articles)


def _sections():
    """m1 (sitemap 101, naming ADRO) is the day's largest story, so it is always a top story."""
    other = [_cluster(f"x{k}", 8 - (k % 5), ids=(200 + k,)) for k in range(8)]
    return [{"topic": "markets", "clusters": [_cluster("m1", 20, ids=(101,)), _cluster("m2", 9, ids=(102,))]},
            {"topic": "corporate", "clusters": other[:3]},
            {"topic": "politics_government", "clusters": other[3:6]},
            {"topic": "law_crime", "clusters": other[6:]}]


def _arcs():
    return ne.ArcInputs(search=lambda vector, k: [], lookup=lambda ids: {}, centroid=lambda articles: [0.0])


def _edition(ds, day, arcs=None):
    news = NewsletterGenerator(ds, summarizer=None)._group_news(day)
    return ne.build(None, _sections(), day, 40, 10, arcs=arcs, group_news=news)


def _store(ds, day):
    """Build the edition of `day` as production does (story arcs on) and store its stories."""
    edition = _edition(ds, day, _arcs())
    ds.editions.append({"day": day, "stories": edition.stats()["stories"]})
    return edition


def _lines(edition):
    return [line for line in edition.markdown.split("\n") if line.startswith(LINE)]


def test_ac1_the_same_set_shown_1_to_7_days_before_in_any_order_is_not_shown_again():
    for days_before in range(1, 8):
        earlier = D - timedelta(days=days_before)
        # earlier week: AADI ahead of MDKA; this week: MDKA ahead (the same set in the other order)
        ds = FakeDs({earlier: {"aadi": 5, "mdka": 2}, D: {"aadi": 2, "mdka": 5}})
        assert _lines(_store(ds, earlier)) == [f"{LINE} AADI, MDKA"]

        assert _lines(_edition(ds, D)) == [], f"shown again {days_before} days later"


def test_ac2_shown_8_days_before_or_a_different_set_within_7_days_is_shown():
    eight = D - timedelta(days=8)
    ds = FakeDs({eight: {"aadi": 5, "mdka": 2}, D: {"aadi": 2, "mdka": 5}})
    _store(ds, eight)
    assert _lines(_edition(ds, D)) == [f"{LINE} MDKA, AADI"]

    yesterday = D - timedelta(days=1)
    ds = FakeDs({yesterday: {"aadi": 5, "mdka": 2, "tapg": 1}, D: {"aadi": 2, "mdka": 5}})
    assert _lines(_store(ds, yesterday)) == [f"{LINE} AADI, MDKA, TAPG"]
    assert _lines(_edition(ds, D)) == [f"{LINE} MDKA, AADI"]


def test_ac3_the_line_is_stored_with_the_editions_stories_for_the_next_editions():
    yesterday = D - timedelta(days=1)
    ds = FakeDs({yesterday: {"aadi": 5, "mdka": 2}, D: {"aadi": 5, "mdka": 2}})
    stored = _store(ds, yesterday)
    assert _lines(stored) == [f"{LINE} AADI, MDKA"]
    m1 = next(s for s in stored.stats()["stories"] if s["judul"] == "Judul m1")
    assert sorted(t for value in m1.values() if isinstance(value, list) for t in value if isinstance(t, str)) \
        == ["AADI", "MDKA"]

    assert _lines(_edition(ds, D, _arcs())) == []


def test_b1_arcs_off_edition_with_a_terkait_line_stores_its_tickers():
    """QA round 1, B1 (#511): with story arcs off (NEWSLETTER_ARCS=0) the line is shown and stored too."""
    yesterday = D - timedelta(days=1)
    ds = FakeDs({yesterday: {"aadi": 5, "mdka": 2}, D: {"aadi": 5, "mdka": 2}})
    stored = _edition(ds, yesterday)
    assert _lines(stored) == [f"{LINE} AADI, MDKA"]
    stories = stored.stats().get("stories")
    assert stories, f"no stories stored with the edition: {stories!r}"
    assert any(s.get("terkait_tickers") == ["AADI", "MDKA"] for s in stories)

    ds.editions.append({"day": yesterday, "stories": stories})
    assert _lines(_edition(ds, D)) == []


def test_b1_arc_memory_skips_a_stored_arcs_off_story():
    """SYS-151's memory reads a story without latar (an arcs-off edition's) as no told story: the newest
    edition that told it as an arc still gives the latar."""
    from types import SimpleNamespace
    yesterday = D - timedelta(days=1)
    off = _edition(FakeDs({yesterday: {"aadi": 5, "mdka": 2}}), yesterday).stats()["stories"]
    m1 = next(s for s in off if s["judul"] == "Judul m1")
    assert m1["latar"] == "" and m1["arc"] is False and m1["cluster_ids"] == [101]
    told = {"judul": "Judul m1", "terkait_ids": [101], "cluster_ids": [101], "latar": "Latar lama.", "arc": True}
    past = [{"day": yesterday, "stories": off}, {"day": D - timedelta(days=3), "stories": [told]}]
    timeline = [SimpleNamespace(sitemap_id=101)]
    assert ne.match_previous(timeline, past) == (D - timedelta(days=3), "Latar lama.")
    assert ne.match_previous(timeline, past[:1]) is None
