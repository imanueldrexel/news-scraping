"""SRC-54 (#177): which articles the requeue selects. SYS-304 retired the vector half: the chunk rows' DELETE trigger
queues each point for removal from Qdrant."""
import importlib.util
import os

_SCRIPT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "scripts", "requeue_cascaded_articles.py",
)
_spec = importlib.util.spec_from_file_location("requeue_cascaded_articles", _SCRIPT)
rca = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rca)

A = "Paragraf pertama tentang laba bersih emiten naik tajam."
B = "Paragraf kedua tentang rencana dividen tahun depan."
C = "Paragraf ketiga menutup artikel dengan jadwal RUPS."
CASCADED = "\n\n".join([A + " " + B + " " + C, B + " " + C, C])
CLEAN = "\n\n".join([A, B, C])


def test_only_cascaded_bodies_are_selected():
    assert rca.select_cascaded([(3, CASCADED), (1, CLEAN), (2, None), (4, CASCADED)]) == [3, 4]


def test_the_script_no_longer_deletes_vectors_itself():
    for name in ("vector_ids_for", "VECTOR_DB_NAME_L1", "VECTOR_DB_NAME_L2", "faiss_dirs"):
        assert not hasattr(rca, name), name
