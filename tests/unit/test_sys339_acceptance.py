"""SYS-339 (#705, ADR-052) frozen unit acceptance tests (AC1)."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import List
from unittest.mock import MagicMock

import pytest

from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES, GraphNode


def _make_hit(sid: int, title: str, text_content: str, semantic: float = 0.72, keyword: float = 0.65):
    return {
        "chunk_id": sid * 10,
        "sitemap_id": sid,
        "title": title,
        "text_content": text_content,
        "semantic_score": semantic,
        "keyword_score": keyword,
        "source": "KONTAN",
        "posted_at": 20261215,
        "posted_date": date(2026, 12, 15),
        "link": f"https://example.test/news/{sid}",
        "topic": "ekonomi",
        "l1_text": text_content,
        "l1_embedding_id": None,
        "origin": "both",
    }


def _build_sample_hippo_graph():
    from newscrawler.core.hippo_graph import ComentionEdge, HippoGraph, KseiEdge, WeffEdge

    nodes = [
        GraphNode(1, "Danantara Asset Management", "ORGANIZATION", None),
        GraphNode(2, "PT Bank Mandiri (Persero) Tbk", "ORGANIZATION", "BMRI"),
        GraphNode(3, "PT Bank Syariah Indonesia Tbk", "ORGANIZATION", "BRIS"),
        GraphNode(4, "PT Bank Central Asia Tbk", "ORGANIZATION", "BBCA"),
        GraphNode(5, "Prabowo Subianto", "PERSON", None),
        GraphNode(6, "Jakarta", "LOCATION", None),  # must be filtered out by CLEAN_ENTITY_TYPES
        GraphNode(7, "Citibank N.A. Nominees", "ORGANIZATION", None),  # custodian edge must be dropped
    ]
    # Add 25 peripheral nodes connected to Prabowo (id=5) to make him a high-degree star-hub
    for i in range(100, 125):
        nodes.append(GraphNode(i, f"PT Hub Neighbor {i}", "ORGANIZATION", None))

    ksei_edges = [
        KseiEdge(holder_id=1, target_id=2, stake_pct=52.0, holder_kind="controller"),
        KseiEdge(holder_id=2, target_id=3, stake_pct=51.47, holder_kind="controller"),
        KseiEdge(holder_id=7, target_id=4, stake_pct=9.5, holder_kind="custodian"),
    ]
    weff_edges = [
        WeffEdge(holder_id=1, target_id=3, direct_pct=0.0, effective_pct=26.76, hop_count=2, path=(1, 2, 3)),
    ]
    comention_edges = [
        # Connect Danantara (1) to star-hub Prabowo (5) with moderate npmi
        ComentionEdge(entity_a=1, entity_b=5, npmi=0.35, n_articles=12),
        # Low-npmi noise edge that must be filtered out (< 0.2)
        ComentionEdge(entity_a=1, entity_b=4, npmi=0.10, n_articles=10),
        # Low-article noise edge that must be filtered out (< 3)
        ComentionEdge(entity_a=2, entity_b=4, npmi=0.55, n_articles=2),
    ] + [ComentionEdge(entity_a=5, entity_b=i, npmi=0.40, n_articles=8) for i in range(100, 125)]

    return HippoGraph.build(nodes, ksei_edges, comention_edges, weff_edges=weff_edges)


class _DummyDense:
    pushes_filters = False

    def __init__(self, hits: List[dict], sim_by_chunk: dict):
        self._hits = hits
        self._sim_by_chunk = sim_by_chunk

    def search_l2(self, query_text: str, k: int = 10):
        return [dict(h) for h in self._hits[:k]]

    def similarity(self, query_text: str, texts: List[str], embedding_ids=None, chunk_ids=None):
        if chunk_ids:
            return [float(self._sim_by_chunk.get(cid, 0.0)) for cid in chunk_ids]
        return [float(self._sim_by_chunk.get(t, 0.0)) for t in texts]

    def opening_similarity(self, queries, titles, l1_texts, l1_embedding_ids=None, sitemap_ids=None):
        return [0.75] * len(titles)


class _DummySession:
    def __init__(self, rows_by_sid: dict, bridge_rows: list):
        self._rows_by_sid = rows_by_sid
        self._bridge_rows = bridge_rows

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        sql_str = str(sql)
        res = MagicMock()
        if "FROM entity_mentions" in sql_str and "JOIN chunks" in sql_str:
            eids = set((params or {}).get("entity_ids") or ())
            matched = [r for r in self._bridge_rows if r.entity_id in eids]
            res.fetchall.return_value = matched
            return res
        if "FROM sitemaps s" in sql_str and "JOIN articles a" in sql_str:
            ids = (params or {}).get("ids") or []
            res.fetchall.return_value = [self._rows_by_sid[i] for i in ids if i in self._rows_by_sid]
            return res
        res.fetchall.return_value = []
        return res


class _DummyDBClient:
    def __init__(self, rows_by_sid: dict, bridge_rows: list):
        self._rows_by_sid = rows_by_sid
        self._bridge_rows = bridge_rows

    def get_session(self):
        return _DummySession(self._rows_by_sid, self._bridge_rows)


def _meta_row(sid: int, title: str, text_content: str):
    row = MagicMock()
    row.sitemap_id = sid
    row.headline = title
    row.link = f"https://example.test/news/{sid}"
    row.sources = "KONTAN"
    row.posted_at = 20261215
    row.topic = "ekonomi"
    row.l1_text = text_content
    row.l1_embedding_id = None
    return row


def _bridge_row(entity_id: int, chunk_id: int, sid: int, title: str, text_content: str):
    row = MagicMock()
    row.entity_id = entity_id
    row.chunk_id = chunk_id
    row.sitemap_id = sid
    row.text_content = text_content
    row.embedding_id = None
    row.headline = title
    row.link = f"https://example.test/news/{sid}"
    row.sources = "KONTAN"
    row.posted_at = 20261215
    row.topic = "ekonomi"
    row.l1_text = text_content
    row.l1_embedding_id = None
    return row


class TestAC1TriggerGatePprAndPathBlock:
    """AC1 [unit]: trigger gate, 10-step node-specificity PPR, cosine>=0.45 bridge gate, deterministic path block."""

    def test_clean_graph_and_ten_step_node_specificity_ppr_suppresses_hub(self):
        graph = _build_sample_hippo_graph()

        assert CLEAN_ENTITY_TYPES == ("PERSON", "ORGANIZATION")
        # LOCATION (id=6) must not enter graph
        assert 6 not in graph.id_to_idx
        # Custodian edge (7 -> 4) must not enter graph
        assert 7 not in graph.id_to_idx

        # Node specificity must strictly penalize star-hub Prabowo (id=5) vs specific bridge BMRI (id=2)
        spec_hub = graph.node_specificity[graph.id_to_idx[5]]
        spec_bridge = graph.node_specificity[graph.id_to_idx[2]]
        assert spec_bridge > spec_hub

        # 10-step PPR seeded on Danantara (id=1) must surface BMRI (2) and BRIS (3) above star-hub Prabowo (5)
        ranked = graph.ppr([1], steps=10, top_k=5)
        ranked_ids = [eid for eid, _ in ranked]
        assert 2 in ranked_ids
        assert 3 in ranked_ids
        if 5 in ranked_ids:
            assert ranked_ids.index(2) < ranked_ids.index(5)
            assert ranked_ids.index(3) < ranked_ids.index(5)

    def test_trigger_gate_single_hop_bypass_vs_multihop_trigger(self):
        from newscrawler.core.hippo_graph import has_multihop_cue, might_trigger_hipporag

        graph = _build_sample_hippo_graph()

        # Single-hop factual query: 1 entity, no relation cue -> MUST bypass
        q_single = "Berapa laba bersih BBCA tahun ini?"
        assert not has_multihop_cue(q_single)
        assert not might_trigger_hipporag(q_single)
        triggered, _ = graph.should_trigger(q_single)
        assert triggered is False

        # Multi-hop via relation cue (1 entity + ownership cue) -> MUST trigger
        q_cue = "Bank syariah mana yang dikendalikan secara tidak langsung oleh Danantara Asset Management?"
        assert has_multihop_cue(q_cue)
        assert might_trigger_hipporag(q_cue)
        triggered_cue, seeds_cue = graph.should_trigger(q_cue)
        assert triggered_cue is True
        assert 1 in seeds_cue

        # Multi-hop via >= 2 canonical entities (even without explicit relation cue) -> MUST trigger
        q_two = "Bandingkan strategi Danantara Asset Management dan BRIS di pasar perbankan"
        assert might_trigger_hipporag(q_two)
        triggered_two, seeds_two = graph.should_trigger(q_two)
        assert triggered_two is True
        assert 1 in seeds_two and 3 in seeds_two

    def test_single_hop_zero_overhead_and_exact_top5_overlap_with_baseline(self, monkeypatch):
        from newscrawler.web.query_processor import QueryProcessor

        base_hits = [
            _make_hit(10 + i, f"Laba BBCA kuartal {i}", f"PT Bank Central Asia Tbk mencatat pertumbuhan kredit solid pada kuartal {i} tahun ini dengan margin stabil.")
            for i in range(5)
        ]
        meta = {h["sitemap_id"]: _meta_row(h["sitemap_id"], h["title"], h["text_content"]) for h in base_hits}
        dense = _DummyDense(base_hits, {})
        db = _DummyDBClient(meta, [])

        graph = _build_sample_hippo_graph()
        ppr_spy = MagicMock(wraps=graph.ppr)
        monkeypatch.setattr(graph, "ppr", ppr_spy)

        qp_base = QueryProcessor(dense, db, summarizer=None, usage=MagicMock(), rewriter=None, hippo_graph=None)
        qp_hippo = QueryProcessor(dense, db, summarizer=None, usage=MagicMock(), rewriter=None, hippo_graph=graph)
        monkeypatch.setattr(qp_base, "_keyword_query", lambda *a, **kw: None)
        monkeypatch.setattr(qp_hippo, "_keyword_query", lambda *a, **kw: None)
        monkeypatch.setattr(qp_base, "_attach_entities", lambda hits: None)
        monkeypatch.setattr(qp_hippo, "_attach_entities", lambda hits: None)

        res_base = qp_base.retrieve("Berapa laba bersih BBCA tahun ini?", today=date(2026, 12, 20))
        res_hippo = qp_hippo.retrieve("Berapa laba bersih BBCA tahun ini?", today=date(2026, 12, 20))

        # Single-hop MUST NOT invoke PPR at all
        assert ppr_spy.call_count == 0
        base_ids = [h["sitemap_id"] for h in res_base[:5]]
        hippo_ids = [h["sitemap_id"] for h in res_hippo[:5]]
        overlap = len(set(base_ids) & set(hippo_ids)) / max(1, len(base_ids))
        assert overlap >= 0.98
        assert base_ids == hippo_ids

    def test_bridge_cosine_gate_045_filters_offtopic_and_keeps_verified_bridge(self, monkeypatch):
        from newscrawler.web.query_processor import QueryProcessor

        base_hits = [
            _make_hit(101, "Danantara Asset Management gelar rapat", "Danantara Asset Management menggelar rapat koordinasi internal di Jakarta bersama jajaran manajemen pekan ini.", semantic=0.68),
            _make_hit(102, "Profil Danantara", "Danantara Asset Management dibentuk untuk mengelola aset BUMN strategis nasional dalam jangka panjang.", semantic=0.64),
        ]
        # Two candidate bridge chunks for BRIS (entity_id=3):
        # - chunk 9001: cosine 0.62 >= 0.45 -> MUST be kept and merged
        # - chunk 9002: cosine 0.31 < 0.45 -> MUST be rejected!
        bridge_rows = [
            _bridge_row(
                entity_id=3,
                chunk_id=9001,
                sid=901,
                title="Kinerja BRIS tumbuh pesat di segmen pembiayaan syariah",
                text_content="PT Bank Syariah Indonesia Tbk atau BRIS membukukan pertumbuhan aset pembiayaan syariah yang kuat setelah konsolidasi bank BUMN.",
            ),
            _bridge_row(
                entity_id=3,
                chunk_id=9002,
                sid=902,
                title="Promo kartu debit BRIS di kedai kopi",
                text_content="PT Bank Syariah Indonesia Tbk menghadirkan promo diskon minuman kopi akhir pekan bagi nasabah kartu debit di mal.",
            ),
        ]
        meta = {h["sitemap_id"]: _meta_row(h["sitemap_id"], h["title"], h["text_content"]) for h in base_hits}
        meta[901] = _meta_row(901, bridge_rows[0].headline, bridge_rows[0].text_content)
        meta[902] = _meta_row(902, bridge_rows[1].headline, bridge_rows[1].text_content)

        dense = _DummyDense(base_hits, sim_by_chunk={9001: 0.62, 9002: 0.31})
        db = _DummyDBClient(meta, bridge_rows)
        graph = _build_sample_hippo_graph()

        qp = QueryProcessor(dense, db, summarizer=None, usage=MagicMock(), rewriter=None, hippo_graph=graph)
        monkeypatch.setattr(qp, "_keyword_query", lambda *a, **kw: None)
        monkeypatch.setattr(qp, "_attach_entities", lambda hits: None)

        hits = qp.retrieve(
            "Bagaimana kinerja anak usaha bank syariah yang dikendalikan tidak langsung oleh Danantara Asset Management?",
            today=date(2026, 12, 20),
        )
        sids = [h["sitemap_id"] for h in hits]
        assert 901 in sids, "Verified bridge chunk (cosine 0.62 >= 0.45) must enter retrieved hits"
        assert 902 not in sids, "Off-topic bridge chunk (cosine 0.31 < 0.45) must be rejected"

    def test_deterministic_non_llm_graph_path_block_zero_extra_llm_cost(self):
        from newscrawler.web import answer as answer_mod
        from newscrawler.web.query_processor import QueryProcessor

        graph = _build_sample_hippo_graph()
        paths = graph.extract_paths(seed_entity_ids=[1], bridge_entity_ids=[2, 3], max_paths=3)
        assert paths, "Expected verified KSEI path Danantara -> BMRI -> BRIS"
        assert any("Danantara" in p["text"] and ("BRIS" in p["text"] or "Bank Syariah Indonesia" in p["text"]) for p in paths)

        block = answer_mod.format_graph_path_block(paths)
        assert block is not None
        assert block.kind == "graph_path"
        assert len(block.items) >= 1
        # Deterministic: calling twice yields identical block
        assert block == answer_mod.format_graph_path_block(paths)

        # Answer with a mocked summarizer: summarizer.complete must be called ONCE (zero extra LLM calls for path block)
        fake_reply = MagicMock(text="BRIS mencatat pertumbuhan kuat [1].", input_tokens=100, output_tokens=20)
        summarizer = MagicMock(name="mock-llm", priced=False)
        summarizer.name = "mock-llm"
        summarizer.complete.return_value = fake_reply
        usage = MagicMock()
        usage.get_today_api_usage.return_value = MagicMock(cost_usd=0.0)

        hits = [_make_hit(901, "Kinerja BRIS", "PT Bank Syariah Indonesia Tbk tumbuh kuat tahun ini.")]
        hits[0]["_hippo_paths"] = paths

        qp = QueryProcessor(_DummyDense([], {}), _DummyDBClient({}, []), summarizer=summarizer, usage=usage, rewriter=None, hippo_graph=None)
        res = qp.answer("Bagaimana kepemilikan tidak langsung Danantara ke BRIS?", hits, [], today=date(2026, 12, 20))

        assert res.status == "ok"
        assert summarizer.complete.call_count == 1
        assert res.cost_usd == 0.0
        assert res.graph_paths == paths
        assert any(b.kind == "graph_path" for b in res.blocks)

    def test_graceful_bypass_when_npz_absent(self, tmp_path: Path, monkeypatch):
        from newscrawler.core.hippo_graph import HippoGraph
        from newscrawler.web.query_processor import QueryProcessor

        missing = tmp_path / "does_not_exist.npz"
        assert HippoGraph.load(missing) is None

        base_hits = [_make_hit(101, "Danantara", "Danantara Asset Management mengelola aset BUMN strategis nasional dengan tata kelola yang baik dan terukur secara berkelanjutan setiap tahun.")]
        meta = {101: _meta_row(101, base_hits[0]["title"], base_hits[0]["text_content"])}
        qp = QueryProcessor(
            _DummyDense(base_hits, {}),
            _DummyDBClient(meta, []),
            summarizer=None,
            usage=MagicMock(),
            rewriter=None,
            hippo_graph_path=missing,
        )
        monkeypatch.setattr(qp, "_keyword_query", lambda *a, **kw: None)
        monkeypatch.setattr(qp, "_attach_entities", lambda hits: None)

        hits = qp.retrieve("Siapa pengendali tidak langsung anak usaha Danantara Asset Management?", today=date(2026, 12, 20))
        assert [h["sitemap_id"] for h in hits] == [101]
