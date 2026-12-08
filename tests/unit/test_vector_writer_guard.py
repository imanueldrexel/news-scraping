"""ADR-040 Decision 2 (SYS-292): one writer to the vector index, the reconciler.

Every module under newscrawler/ and scripts/ is read. A module fails when it
  - calls a write method of the ChunkSearchRepository port (`upsert`, `delete`,
    `set_payload`) on the port, an adapter, or a receiver named after them, or
  - imports qdrant_client and calls one of its point-write methods,
unless it is the reconciler (RECONCILER_MODULE) or the Qdrant adapter, which
implements those writes. Every other writer enqueues instead.

This replaces DBT-43's FAISS-symbol scan (test_run_lock.py) once the FAISS
writers retire; until then both run.
"""
import ast
import os
import warnings
from typing import List

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# The only module allowed to call the port's writes (ADR-040 P1-c builds it here).
RECONCILER_MODULE = "newscrawler/tools/index_reconciler.py"
# The port's Qdrant implementation: its write methods are the writes.
ADAPTER_MODULE = "newscrawler/infrastructure/repositories/chunk_search/qdrant_chunk_search_repository.py"
ALLOWED = {RECONCILER_MODULE, ADAPTER_MODULE}

PORT_WRITES = {"upsert", "delete", "set_payload"}
QDRANT_WRITES = {
    "upsert", "upload_points", "upload_collection", "upload_records", "delete", "delete_vectors",
    "update_vectors", "set_payload", "overwrite_payload", "delete_payload", "clear_payload",
    "batch_update_points",
}
PORT_NAMES = ("chunk_search", "chunksearch", "qdrant")


def _imports(tree) -> List[str]:
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names += [node.module or ""] + [f"{node.module}.{a.name}" for a in node.names]
    return names


def violations(relpath: str, source: str) -> List[str]:
    """The vector-index writes in `source` (the module at repo-relative `relpath`) that only
    the reconciler may make."""
    relpath = relpath.replace("\\", "/")
    if relpath in ALLOWED:
        return []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # old scripts' invalid escape sequences
        tree = ast.parse(source)
    imports = [n.lower() for n in _imports(tree)]
    uses_port = any("chunk_search" in n for n in imports)
    uses_qdrant = any(n.split(".")[0] == "qdrant_client" for n in imports)
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        method = node.func.attr
        receiver = ast.unparse(node.func.value).lower().replace("_", "")
        named_port = any(n.replace("_", "") in receiver for n in PORT_NAMES)
        if method in PORT_WRITES and (uses_port or named_port):
            found.append(f"{relpath}:{node.lineno}: port write .{method}()")
        elif method in QDRANT_WRITES and uses_qdrant:
            found.append(f"{relpath}:{node.lineno}: qdrant_client write .{method}()")
    return found


def _modules():
    for top in ("newscrawler", "scripts"):
        for root, dirs, files in os.walk(os.path.join(REPO, top)):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in files:
                if f.endswith(".py"):
                    path = os.path.join(root, f)
                    yield os.path.relpath(path, REPO).replace("\\", "/"), path


def test_no_module_but_the_reconciler_writes_the_vector_index():
    found, scanned = [], 0
    for rel, path in _modules():
        with open(path, encoding="utf-8") as fh:
            found += violations(rel, fh.read())
        scanned += 1
    assert scanned > 100, f"scanned only {scanned} modules"
    assert not found, "only the reconciler writes the vector index (ADR-040); enqueue instead:\n" + "\n".join(found)


def test_the_adapter_exemption_names_a_real_module():
    assert os.path.exists(os.path.join(REPO, ADAPTER_MODULE))


def test_a_foreign_port_or_qdrant_write_is_caught():
    assert violations("scripts/x.py", "from newscrawler.domain.repositories.chunk_search_repository import "
                                      "ChunkSearchRepository\nrepo.delete(2, [1])\n")
    assert violations("newscrawler/core/x.py", "def f(self):\n    self.chunk_search.set_payload(2, [])\n")
    assert violations("scripts/x.py", "import qdrant_client\nqdrant_client.QdrantClient().upsert('c', [])\n")
    assert not violations("scripts/x.py", "import qdrant_client\nqdrant_client.QdrantClient().query_points('c')\n")
    assert not violations("scripts/x.py", "session.delete(row)\n")
    assert not violations(RECONCILER_MODULE, "self.chunk_search.upsert(2, [])\n")
