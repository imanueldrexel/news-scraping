"""DBT-95 (#669): Edition-first newsletter summarization & api_usage_log token/cost tracking.

Frozen acceptance tests:
- AC1: Default NEWSLETTER_SUMMARIZE_ALL=0 summarizes only edition_eligible() clusters
  (32 of 90 across 12 sections) while rendering YYYY-MM-DD.md and EditionDoc without error.
- AC2: Opt-in NEWSLETTER_SUMMARIZE_ALL=1 summarizes all 90 clustered sections as before.
- AC3: OpenAICompatSummarizer.summarize() records input_tokens, output_tokens, and peak_hours
  cost_usd in usage.increment_api_call_count() under newsletter:<model>.
"""
import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import newscrawler.core.newsletter_edition as ne
import newscrawler.core.newsletter_generator as ng
from newscrawler.core import newsletter_relevance as relevance
from newscrawler.core import peak_hours
from newscrawler.core.newsletter_schema import EditionDoc
from newscrawler.core.summarizer import OpenAICompatSummarizer
from tests.unit.newsletter_fakes import FakeNewsroom

D = date(2026, 12, 11)


def _make_cluster(cid: int, topic: str, headline: str, sources: tuple) -> ng.Story:
    articles = [
        {
            "sitemap_id": cid * 10 + idx + 1,
            "headline": headline if idx == 0 else f"{headline} ({src})",
            "source": src,
            "category": "news",
            "link": f"https://{src.lower()}.example/{cid}/{idx}",
            "posted_at": 20261211,
            "topic": topic,
            "l1_text": f"{headline}. Dilaporkan oleh {src} pada 11 Desember 2026.",
        }
        for idx, src in enumerate(sources)
    ]
    return ng.Story(
        articles=articles,
        headline=headline,
        outlets=list(sources),
        links=[
            {"source": a["source"], "link": a["link"], "headline": a["headline"]}
            for a in articles[:3]
        ],
    )


def _fixture_day_plan() -> ng.DayPlan:
    """90 clusters across all 12 SECTION_ORDER topics where exactly 32 pass edition_eligible().

    - 8 core topics x 8 clusters = 64 clusters (4 eligible + 4 PR-fluff ineligible per topic = 32 eligible).
    - 4 secondary topics (7 + 7 + 6 + 6 = 26 clusters), each with 2 portals and no national anchor = 0 eligible.
    """
    secondary_counts = {
        "law_crime": 7,
        "disaster_accident": 7,
        "health_education": 6,
        "other_news": 6,
    }
    sections = []
    all_articles = []
    cid = 1
    for topic in ng.SECTION_ORDER:
        clusters = []
        if topic in relevance.EDITION_TOPICS_CORE:
            for k in range(4):
                hl = f"Emiten sektor {topic} catat ekspansi investasi Rp{10 + k} triliun di klaster {cid}"
                clusters.append(_make_cluster(cid, topic, hl, ("BISNIS", "KONTAN", "KOMPAS")))
                cid += 1
            for k in range(4):
                hl = f"Perusahaan {topic} {k} raih penghargaan Most Trusted Brand Award 2026"
                clusters.append(_make_cluster(cid, topic, hl, ("BISNIS", "KONTAN", "KOMPAS")))
                cid += 1
        else:
            for k in range(secondary_counts[topic]):
                hl = f"Peristiwa lokal {topic} ke-{k} di daerah klaster {cid}"
                clusters.append(_make_cluster(cid, topic, hl, ("DETIK", "KOMPAS")))
                cid += 1
        section_articles = [a for c in clusters for a in c.articles]
        all_articles.extend(section_articles)
        sections.append(
            {
                "topic": topic,
                "article_count": len(section_articles),
                "cluster_count": len(clusters),
                "clusters": list(clusters),
                "ranked": list(clusters),
                "unclustered": 0,
                "more": 0,
            }
        )

    assert len(sections) == 12
    assert sum(len(s["clusters"]) for s in sections) == 90
    assert (
        sum(
            1
            for s in sections
            for c in s["clusters"]
            if relevance.edition_eligible(ne.Candidate(0, s["topic"], c))
        )
        == 32
    )
    return ng.DayPlan(
        date=D,
        articles=all_articles,
        vectors=[[0.0, 1.0]] * len(all_articles),
        sections=sections,
        stats=ng.SummaryStats(),
    )


def _make_generator(summarizer) -> ng.NewsletterGenerator:
    ds = MagicMock()
    ds.get_group_news_rows.return_value = {"edges": [], "tickers": {}, "mentions": []}
    ds.get_recent_editions.return_value = []
    return ng.NewsletterGenerator(ds, summarizer=summarizer, embed_documents=lambda t: [[0.0, 1.0]] * len(t))


def test_ac1_default_summarizes_only_edition_eligible_clusters(monkeypatch, tmp_path):
    monkeypatch.delenv("NEWSLETTER_SUMMARIZE_ALL", raising=False)
    monkeypatch.setattr(ng, "NEWSLETTER_MAX_CLUSTERS_PER_STORY", 0)
    monkeypatch.setattr(ng, "NEWSLETTER_ARCS", False)

    plan = _fixture_day_plan()
    summarizer = FakeNewsroom()
    gen = _make_generator(summarizer)

    stats = gen._summarize_sections(plan.sections, digest_date=plan.date)
    plan.stats = stats

    assert len(summarizer.prompts["story"]) == 32
    assert stats.total == 32
    assert stats.summarized == 32
    assert stats.fallback == 0

    for sec in plan.sections:
        for cluster in sec["clusters"]:
            is_elig = relevance.edition_eligible(ne.Candidate(0, sec["topic"], cluster))
            if is_elig:
                assert cluster.summary is not None
            else:
                assert cluster.summary is None
                assert cluster.fallback

    md = gen._render_markdown(plan.date, plan.sections, plan.articles, plan.stats)
    digest_file = tmp_path / "2026-12-11.md"
    digest_file.write_text(md, encoding="utf-8")
    assert digest_file.exists()
    assert "hanya ditampilkan judulnya" not in md
    for topic in ng.SECTION_ORDER:
        assert f"## {ng.SECTION_TITLES[topic]}" in md

    edition = gen.build_edition(plan, arcs=False)
    assert edition is not None
    assert isinstance(edition.doc, EditionDoc)
    parsed = json.loads(edition.doc.to_json())
    assert len(parsed["lead_stories"]) >= 1


def test_ac2_summarize_all_opt_in_summarizes_all_clusters(monkeypatch):
    monkeypatch.setenv("NEWSLETTER_SUMMARIZE_ALL", "1")
    monkeypatch.setattr(ng, "NEWSLETTER_MAX_CLUSTERS_PER_STORY", 0)

    plan = _fixture_day_plan()
    summarizer = FakeNewsroom()
    gen = _make_generator(summarizer)

    stats = gen._summarize_sections(plan.sections, digest_date=plan.date)

    assert len(summarizer.prompts["story"]) == 90
    assert stats.total == 90
    assert stats.summarized == 90
    assert all(c.summary is not None for s in plan.sections for c in s["clusters"])


def test_ac3_openai_summarizer_records_tokens_and_peak_hours_cost():
    client = MagicMock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Ringkasan singkat"))],
        usage=SimpleNamespace(prompt_tokens=1200, completion_tokens=300),
    )
    usage = MagicMock()
    model = "deepseek-v4-flash"
    summarizer = OpenAICompatSummarizer(
        model, "test-key", usage=usage, client=client, sleep=lambda _: None
    )

    peak_before = peak_hours.is_peak()
    result = summarizer.summarize("Ringkas berita ini")
    peak_after = peak_hours.is_peak()

    assert result == "Ringkasan singkat"
    usage.increment_api_call_count.assert_called_once()
    args, kwargs = usage.increment_api_call_count.call_args
    assert args == (f"newsletter:{model}",)
    assert kwargs["input_tokens"] == 1200
    assert kwargs["output_tokens"] == 300
    expected_costs = {
        peak_hours.cost_usd(1200, 300, peak=peak_before, model=model),
        peak_hours.cost_usd(1200, 300, peak=peak_after, model=model),
    }
    assert kwargs["cost_usd"] > 0
    assert any(kwargs["cost_usd"] == pytest.approx(c) for c in expected_costs)
