"""OPS-83 (#647) AC3, on newsaggregator_test and an in-memory Qdrant: requeue the stale extra point, drain with the
reconciler, and the Qdrant check reports extra=0 and the queue is empty.
Run with QDRANT_URL=http://127.0.0.1:1 (tests/integration/test_sys292_qdrant_adapter.py writes to :6333)."""
import importlib.util
import os

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STALE_ID = 2_000_000_083


@pytest.fixture
def client():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    c = SQLAlchemyClient()
    try:
        with c.get_session() as s:
            assert s.execute(text("SELECT current_database()")).scalar() == "newsaggregator_test"
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    yield c
    with c.get_session() as s:
        s.execute(text("DELETE FROM chunk_index_queue WHERE chunk_id = :c"), {"c": STALE_ID})
        s.commit()


def test_ac3_requeued_extra_point_is_removed_by_the_reconciler(client):
    from qdrant_client import QdrantClient

    from newscrawler.domain.repositories.chunk_search_repository import ChunkPoint, EncoderRecord
    from newscrawler.infrastructure.repositories.chunk_search.qdrant_chunk_search_repository import (
        QdrantChunkSearchRepository,
    )
    from newscrawler.tools.index_consistency import gather_qdrant_counts
    from newscrawler.tools.index_reconciler import IndexReconciler

    spec = importlib.util.spec_from_file_location("requeue_qdrant_mismatches_ops83i",
                                                  os.path.join(REPO, "scripts", "requeue_qdrant_mismatches.py"))
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)

    port = QdrantChunkSearchRepository(QdrantClient(":memory:"),
                                       EncoderRecord(model="m", revision="r", runtime="pytorch", precision="fp32"))
    port.ensure_collections()
    port.upsert(2, [ChunkPoint(chunk_id=STALE_ID, sitemap_id=1, posted_at=20261201, topic="x", source="S",
                               vector=[0.1] * 384)])
    script._sources = lambda: (client, port)

    assert script.main(["--apply"]) == 0
    with client.get_session() as s:
        assert s.execute(text("SELECT COUNT(*) FROM chunk_index_queue WHERE chunk_id = :c AND chunk_level = 2"),
                         {"c": STALE_ID}).scalar() == 1

    res = IndexReconciler(client, port, lambda texts: [[0.0] * 384] * len(texts)).reconcile()
    assert res.error is None, res

    diffs, queued, _ = gather_qdrant_counts(client, port)
    assert next(d for d in diffs if d.level == 2).extra == 0
    assert queued == 0
