"""
Unit tests for scripts/check_store_consistency.py -- the pure divergence arithmetic
(compute_divergence), DB-free. SYS-304 retired the pickle-based FAISS docstore reader with the indexes.
"""
import importlib.util
import os
import sys
from types import SimpleNamespace


_SCRIPT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "scripts", "check_store_consistency.py",
)


def _load():
    spec = importlib.util.spec_from_file_location("check_store_consistency", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    saved = sys.argv
    sys.argv = ["check_store_consistency.py"]
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


csc = _load()


class TestComputeDivergence:
    """SYS-304 (D4): the FAISS checks (vectors with no article, l1_not_in_l2, duplicate vectors, chunks_not_in_faiss,
    the pair mismatch, the docstore reader) went with the indexes. What is left is the SQL arithmetic."""

    def test_everything_consistent_is_all_zero(self):
        counts = csc.compute_divergence(
            articles_ids={1, 2}, chunks_l1_ids=[1, 2], chunks_l2_ids=[1, 2], pending_embedding_count=0,
        )
        assert all(counts[k] == 0 for k in csc.CHECK_KEYS)
        assert set(counts) == set(csc.CHECK_KEYS) == {
            "articles_no_chunks", "l1_not_in_l2", "chunks_pending_embedding", "sitemaps_url_category",
            "l2_over_max_tokens"}

    def test_stored_url_categories_are_a_check(self):
        """SRC-53 (#173): 657 INEWS rows kept a sitemap URL as their category
        after the fleet's live branch keys were all names."""
        counts = csc.compute_divergence(set(), [], [], 0, url_category_rows=657)
        assert counts["sitemaps_url_category"] == 657
        assert csc.growing_checks(counts) == ["sitemaps_url_category"]
        assert csc.compute_divergence(set(), [], [], 0)["sitemaps_url_category"] == 0

    def test_oversized_l2_rows_are_a_check(self):
        """SYS-137 (#316): VIVA articles saved over their June 450-word chunks; the chunker never
        writes one, so any is growth."""
        counts = csc.compute_divergence(set(), [], [], 0, oversized_l2_rows=2012)
        assert counts["l2_over_max_tokens"] == 2012
        assert csc.growing_checks(counts) == ["l2_over_max_tokens"]
        assert csc.compute_divergence(set(), [], [], 0)["l2_over_max_tokens"] == 0

    def test_every_check_has_baseline_zero(self):
        """A baseline above the real count hides that much new damage (OPS-25)."""
        assert all(csc.BASELINE.get(k, 0) == 0 for k in csc.CHECK_KEYS)

    def test_articles_row_with_no_chunks_at_either_level(self):
        counts = csc.compute_divergence(
            articles_ids={1, 2}, chunks_l1_ids=[1], chunks_l2_ids=[], pending_embedding_count=0,
        )
        assert counts["articles_no_chunks"] == 1  # only sitemap 2 has no chunks at all

    def test_an_article_with_chunks_at_only_one_level_is_not_reported(self):
        counts = csc.compute_divergence(
            articles_ids={1, 2}, chunks_l1_ids=[1], chunks_l2_ids=[2], pending_embedding_count=0,
        )
        assert counts["articles_no_chunks"] == 0

    def test_a_sitemap_with_l1_chunks_and_no_l2_chunks_is_a_check(self):
        """SYS-304 (F5): the SQL half of the old `l1_not_in_l2` stays: both levels live in `chunks`."""
        counts = csc.compute_divergence(
            articles_ids={1, 2, 3}, chunks_l1_ids=[1, 2, 3], chunks_l2_ids=[1], pending_embedding_count=0,
        )
        assert counts["l1_not_in_l2"] == 2
        assert counts["articles_no_chunks"] == 0
        assert csc.growing_checks(counts) == ["l1_not_in_l2"]

    def test_l2_without_l1_is_not_l1_not_in_l2(self):
        counts = csc.compute_divergence(
            articles_ids={1}, chunks_l1_ids=[], chunks_l2_ids=[1], pending_embedding_count=0,
        )
        assert counts["l1_not_in_l2"] == 0

    def test_pending_embedding_passes_through_unchanged(self):
        counts = csc.compute_divergence(
            articles_ids=set(), chunks_l1_ids=[], chunks_l2_ids=[], pending_embedding_count=7,
        )
        assert counts["chunks_pending_embedding"] == 7
        assert csc.growing_checks(counts) == ["chunks_pending_embedding"]

    def test_pure_no_shared_mutable_state_between_calls(self):
        ids = [1, 2]
        csc.compute_divergence({1, 2}, ids, ids, 0)
        assert ids == [1, 2], "must not mutate its inputs"


class TestTheFaissReadersAreGone:
    def test_the_module_has_no_faiss_reader_and_no_vector_db_names(self):
        for name in ("_load_docstore_sitemap_ids", "_read_level", "VECTOR_DB_NAME_L1", "VECTOR_DB_NAME_L2",
                     "INFO_KEYS"):
            assert not hasattr(csc, name), name


class TestReportingHelpers:
    def _counts(self, **overrides):
        base = {k: 0 for k in csc.CHECK_KEYS}
        base.update(overrides)
        return base

    def test_summary_all_zero_is_ok(self):
        line = csc.summary_line(self._counts())
        assert line.startswith("Store consistency: OK")

    def test_summary_known_debris_within_baseline_is_not_flagged_as_growing(self, monkeypatch):
        monkeypatch.setitem(csc.BASELINE, "articles_no_chunks", 5)
        line = csc.summary_line(self._counts(articles_no_chunks=5))
        assert "nonzero" in line
        assert "GROWING" not in line

    def test_summary_exceeding_baseline_is_flagged_growing(self):
        line = csc.summary_line(self._counts(sitemaps_url_category=1))
        assert "GROWING" in line and "sitemaps_url_category" in line

    def test_render_table_has_header_and_status_column(self):
        table = csc.render_table(self._counts(articles_no_chunks=3))
        assert "CHECK" in table and "STATUS" in table
        assert "GROWING" in table  # articles_no_chunks baseline is 0, so any count exceeds it

    def test_write_report_produces_valid_json(self, tmp_path):
        path = csc.write_report(self._counts(), str(tmp_path))
        assert os.path.exists(path)
        import json
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
        assert payload["counts"]["articles_no_chunks"] == 0
        assert payload["summary"].startswith("Store consistency: OK")


class _Stores:
    """A stand-in for the five queries gather_counts() makes, over a model of
    the tables. Any other SQL fails the test, so a changed query (SRC-53's check
    turned into `WHERE false`, say) cannot quietly return a default."""

    def __init__(self, sitemap_categories):
        self.categories = sitemap_categories

    def get_session(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        q = " ".join(str(sql).split())
        if q == "SELECT DISTINCT sitemap_id FROM articles":
            return []
        if q.startswith("SELECT DISTINCT sitemap_id FROM chunks WHERE chunk_level = "):
            return []
        if q == "SELECT COUNT(*) FROM chunks WHERE chunk_status = 'pending_embedding'":
            return SimpleNamespace(scalar=lambda: 0)
        if q == "SELECT COUNT(*) FROM sitemaps WHERE category LIKE 'http%'":
            n = sum(1 for c in self.categories if c.startswith("http"))
            return SimpleNamespace(scalar=lambda: n)
        if q == "SELECT COUNT(*) FROM chunks WHERE chunk_level = 2 AND token_count > :m":
            assert params == {"m": 80}, "SYS-137: measured against CHUNK_MAX_TOKENS"
            return SimpleNamespace(scalar=lambda: 0)
        raise AssertionError("gather_counts sent SQL this model does not know: %s" % q)


class TestGatherCounts:
    """DBT-45 (#187): the I/O half. The integration twin
    (test_check_store_consistency_live.py) runs the same SQL on Postgres."""

    def test_a_stored_url_category_reaches_the_report(self, tmp_path, monkeypatch):
        import newscrawler.infrastructure.network.clients.sqlalchemy_client as sac
        stores = _Stores(["ekonomi", "https://www.inews.id/sitemap/news.xml", "nasional"])
        monkeypatch.setattr(sac, "SQLAlchemyClient", lambda: stores)
        counts = csc.gather_counts()
        assert counts["sitemaps_url_category"] == 1
        assert csc.growing_checks(counts) == ["sitemaps_url_category"]
