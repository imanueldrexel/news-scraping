"""QA SYS-293 (#606), 2026-12-08: the chunk save on a DB that has not had
migrate_chunk_index_queue.sql applied (prod today: to_regclass('chunk_index_queue') IS NULL,
the migration waits on the owner for AC5).

Runs against newsaggregator_test only. Each case builds a private schema holding a copy of
`chunks` (LIKE public.chunks INCLUDING ALL), points the session's search_path at it and calls
the production SQLAlchemyChunkDataSource.save_chunks:
  - premig: no chunk_index_queue in the schema (prod before the owner-approved migration);
  - control: the same schema plus a chunk_index_queue copy (after the migration).

    venv\\Scripts\\python.exe -m pytest tests/qa/test_qa_sys293_premigration.py -q
"""
import os
import uuid
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

for _k, _v in {"POSTGRES_DB_NAME": "newsaggregator_test", "POSTGRES_DB_PASS": "postgres",
               "POSTGRES_DB_PORT": "5431", "POSTGRES_DB_HOST": "localhost",
               "POSTGRES_DB_USER": "postgres"}.items():
    os.environ[_k] = _v

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import (  # noqa: E402
    SQLAlchemyChunkDataSource,
)

URI = "postgresql+psycopg2://postgres:postgres@localhost:5431/newsaggregator_test"


class _SchemaClient:
    def __init__(self, schema):
        engine = create_engine(URI, connect_args={"options": f"-csearch_path={schema}"})
        self.Session = sessionmaker(bind=engine)

    @contextmanager
    def get_session(self):
        s = self.Session()
        try:
            yield s
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()


@pytest.fixture
def schema(request):
    name = f"qa_sys293_{uuid.uuid4().hex[:8]}"
    admin = create_engine(URI)
    with admin.begin() as c:
        c.execute(text(f"CREATE SCHEMA {name}"))
        c.execute(text(f"CREATE TABLE {name}.chunks (LIKE public.chunks INCLUDING ALL)"))
        if request.param == "control":
            c.execute(text(f"CREATE TABLE {name}.chunk_index_queue (LIKE public.chunk_index_queue INCLUDING ALL)"))
    yield name
    with admin.begin() as c:
        c.execute(text(f"DROP SCHEMA {name} CASCADE"))


def _chunk(i):
    return SimpleNamespace(sitemap_id=999000001, chunk_level=2, chunk_index=i, chunk_total=2,
                           is_first_chunk=i == 0, is_last_chunk=i == 1, text_content=f"qa sys293 {i}",
                           token_count=3, embedding_id=None, chunk_status="pending_embedding")


@pytest.mark.parametrize("schema", ["premig", "control"], indirect=True)
def test_qa_save_chunks_commits_rows_whether_or_not_the_queue_migration_ran(schema):
    ds = SQLAlchemyChunkDataSource(_SchemaClient(schema))
    ds.save_chunks([_chunk(0), _chunk(1)])
    with _SchemaClient(schema).get_session() as s:
        n = s.execute(text("SELECT count(*) FROM chunks WHERE sitemap_id = 999000001")).scalar()
    assert n == 2, f"{n} chunk rows committed in schema {schema}"
