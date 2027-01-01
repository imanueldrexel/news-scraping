"""SYS-319 (#679): acceptance tests for persisting persons[].role into entity_mentions.role_text."""
import hashlib
import json
import os
import re
from datetime import date, datetime, timezone
from unittest.mock import MagicMock

from newscrawler.core.entity_normalizer import EntityNormalizer
from newscrawler.core.extraction_provider import Completion
from newscrawler.core.knowledge_extractor import KnowledgeExtractor, _PROMPT_TEMPLATE
from newscrawler.infrastructure.datasource.dataflow.model.entity_model import EntityMentionModel
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.knowledge_table import EntityMentionsTable
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
    SQLAlchemyKnowledgeDataSource,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class _CountingProvider:
    name = "gemini-test"
    priced = False

    def __init__(self, payload: dict):
        self.payload = payload
        self.calls = 0

    def complete(self, prompt: str) -> Completion:
        self.calls += 1
        return Completion(json.dumps(self.payload))


def _make_extractor(ds=None, provider=None):
    kx = KnowledgeExtractor.__new__(KnowledgeExtractor)
    kx.ds = ds or MagicMock()
    kx._provider = provider
    kx.model_name = "gemini-test"
    kx.daily_limit = 1400
    kx.batch_size = 50
    kx.allow_peak = True
    kx._now = lambda: datetime(2026, 10, 3, 12, 0, tzinfo=timezone.utc)
    kx.normalizer = EntityNormalizer()
    kx.alias_map = {}
    kx.anchors = {}
    kx.org_names = {}
    kx.ticker_entities = {}
    return kx


def _article_meta():
    return {
        "article_id": 101,
        "sitemap_id": 202,
        "posted_at": 20261219,
        "source": "KONTAN",
        "extracted_text": "Dian Ediana Rae dan Budi Santoso menghadiri rapat OJK di Jakarta.",
    }


class TestAC2PersonRolePersistence:
    def test_ac2_person_roles_persisted_trimmed_and_missing_or_empty_is_null(self):
        ds = MagicMock()
        ds.upsert_entity.side_effect = [10, 11, 12, 13, 14]
        ds.get_l1_chunk_id_for_article.return_value = None
        provider = MagicMock()
        kx = _make_extractor(ds=ds, provider=provider)
        extraction = {
            "persons": [
                {"name": "Dian Ediana Rae", "role": "  Kepala Eksekutif\t Pengawas   Perbankan OJK  "},
                {"name": "Budi Santoso", "role": ""},
                {"name": "Sri Mulyani"},
                {"name": "Perry Warjiyo", "role": "   \n\t  "},
                {"name": "Mahendra Siregar", "role": 12345},
            ],
            "event_type": "policy_announcement",
        }

        kx._process_extraction(extraction, _article_meta(), MagicMock())

        mentions = [c.args[0] for c in ds.insert_entity_mention.call_args_list]
        assert len(mentions) == 5
        assert mentions[0].role_text == "Kepala Eksekutif Pengawas Perbankan OJK"
        assert len(mentions[0].role_text) <= 200
        assert mentions[1].role_text is None
        assert mentions[2].role_text is None
        assert mentions[3].role_text is None
        assert mentions[4].role_text is None
        provider.complete.assert_not_called()

    def test_ac2_person_role_capped_at_200_chars(self):
        ds = MagicMock()
        ds.upsert_entity.side_effect = [20, 21]
        ds.get_l1_chunk_id_for_article.return_value = None
        kx = _make_extractor(ds=ds)
        long_role = "A" * 250
        boundary_role = ("B" * 199) + " " + ("C" * 30)
        extraction = {
            "persons": [
                {"name": "Dian Ediana Rae", "role": long_role},
                {"name": "Perry Warjiyo", "role": boundary_role},
            ],
        }

        kx._process_extraction(extraction, _article_meta(), MagicMock())

        mentions = [c.args[0] for c in ds.insert_entity_mention.call_args_list]
        assert mentions[0].role_text == "A" * 200
        assert len(mentions[0].role_text) == 200
        assert mentions[1].role_text == "B" * 199
        assert len(mentions[1].role_text) <= 200
        assert mentions[1].role_text == mentions[1].role_text.strip()

    def test_ac2_extract_all_zero_extra_provider_calls_and_prompt_unchanged(self):
        expected_sha256 = "753f6192b5ec68066583ab9ee9763d49b09d49e8e44631ad5b3a8574258e865b"
        assert hashlib.sha256(_PROMPT_TEMPLATE.encode("utf-8")).hexdigest() == expected_sha256

        ds = MagicMock()
        ds.get_today_api_call_count.return_value = 0
        ds.load_alias_map.return_value = {}
        ds.get_articles_pending_extraction.return_value = [_article_meta()]
        ds.upsert_entity.side_effect = [30, 31]
        ds.get_l1_chunk_id_for_article.return_value = None

        provider = _CountingProvider({
            "persons": [
                {"name": "Dian Ediana Rae", "role": "Kepala Eksekutif Pengawas Perbankan OJK"},
                {"name": "Budi Santoso", "role": ""},
            ],
            "organizations": [],
            "locations": [],
            "event_type": "policy_announcement",
        })
        kx = _make_extractor(ds=ds, provider=provider)

        assert kx.extract_all() == 1
        assert provider.calls == 1
        mentions = [c.args[0] for c in ds.insert_entity_mention.call_args_list]
        assert [m.role_text for m in mentions] == ["Kepala Eksekutif Pengawas Perbankan OJK", None]

    def test_ac2_datasource_insert_entity_mention_binds_role_text(self):
        client = MagicMock()
        shared_session = MagicMock()
        ds = SQLAlchemyKnowledgeDataSource(client)

        model = EntityMentionModel(
            entity_id=1,
            sitemap_id=2,
            article_id=3,
            posted_at=date(2026, 12, 19),
            source="KONTAN",
            role_text="Kepala Eksekutif Pengawas Perbankan OJK",
        )
        ds.insert_entity_mention(model, session=shared_session)

        sql_text = str(shared_session.execute.call_args[0][0])
        params = shared_session.execute.call_args[0][1]
        assert "role_text" in sql_text
        assert ":role_text" in sql_text
        assert params["role_text"] == "Kepala Eksekutif Pengawas Perbankan OJK"


class TestAC3NonPersonRoleIsNull:
    def test_ac3_organization_and_location_mentions_store_null_role_text(self):
        ds = MagicMock()
        ds.upsert_entity.side_effect = [40, 41, 42]
        ds.get_l1_chunk_id_for_article.return_value = None
        kx = _make_extractor(ds=ds)
        extraction = {
            "persons": [{"name": "Dian Ediana Rae", "role": "Kepala Eksekutif Pengawas Perbankan OJK"}],
            "organizations": [{"name": "Otoritas Jasa Keuangan", "type": "regulator", "role": "Regulator"}],
            "locations": [{"name": "Jakarta", "type": "city", "role": "Capital"}],
            "event_type": "regulation_law",
        }

        kx._process_extraction(extraction, _article_meta(), MagicMock())

        mentions = [c.args[0] for c in ds.insert_entity_mention.call_args_list]
        assert len(mentions) == 3
        assert mentions[0].role_text == "Kepala Eksekutif Pengawas Perbankan OJK"
        assert mentions[1].role_text is None
        assert mentions[2].role_text is None


class TestAC1MigrationAndOrmMetadata:
    def test_ac1_migration_sql_is_idempotent_registered_and_in_orm(self):
        sql_path = os.path.join(REPO_ROOT, "scripts", "migrate_entity_mentions_role_text.sql")
        assert os.path.exists(sql_path), "scripts/migrate_entity_mentions_role_text.sql is missing"
        sql = open(sql_path, encoding="utf-8").read()
        assert re.search(
            r"ALTER\s+TABLE\s+entity_mentions\s+ADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\s+role_text\s+TEXT",
            sql,
            flags=re.IGNORECASE,
        )

        migrate_src = open(os.path.join(REPO_ROOT, "scripts", "migrate.py"), encoding="utf-8").read()
        assert '"migrate_entity_mentions_role_text.sql"' in migrate_src

        assert "role_text" in EntityMentionsTable.__table__.columns
        assert EntityMentionsTable.__table__.columns["role_text"].nullable is True
