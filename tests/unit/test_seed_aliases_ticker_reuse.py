"""SYS-248: seed_aliases reuses existing entity_id when a ticker is already held."""
from unittest.mock import MagicMock, call, patch

from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
    SQLAlchemyKnowledgeDataSource,
)


def test_seed_aliases_reuses_existing_ticker_entity_and_upserts_others():
    ds = SQLAlchemyKnowledgeDataSource(MagicMock())
    seed_data = [
        {
            "canonical_name": "Bank Rakyat Indonesia",
            "entity_type": "ORGANIZATION",
            "subtype": "emiten",
            "ticker": "BBRI",
            "aliases": ["BRI", "Bank BRI", "BBRI"],
        },
        {
            "canonical_name": "Amerika Serikat",
            "entity_type": "LOCATION",
            "subtype": "country",
            "ticker": None,
            "aliases": ["United States", "US"],
        },
    ]

    with (
        patch.object(
            ds,
            "find_entity_id_by_ticker",
            side_effect=lambda ticker: 659 if ticker == "BBRI" else None,
        ) as mock_find,
        patch.object(ds, "upsert_entity", return_value=9001) as mock_upsert,
        patch.object(ds, "insert_alias") as mock_insert_alias,
    ):
        ds.seed_aliases(seed_data)

    mock_find.assert_called_once_with("BBRI")
    mock_upsert.assert_called_once()
    upserted_model = mock_upsert.call_args[0][0]
    assert upserted_model.name == "Amerika Serikat"
    assert upserted_model.entity_type == "LOCATION"
    assert upserted_model.ticker is None

    mock_insert_alias.assert_has_calls(
        [
            call("BRI", "bri", 659),
            call("Bank BRI", "bank bri", 659),
            call("BBRI", "bbri", 659),
            call("United States", "united states", 9001),
            call("US", "us", 9001),
        ]
    )


def test_find_entity_id_by_ticker_returns_id_or_none():
    client = MagicMock()
    session = MagicMock()
    client.get_session.return_value.__enter__.return_value = session
    client.get_session.return_value.__exit__.return_value = False
    ds = SQLAlchemyKnowledgeDataSource(client)

    session.execute.return_value.fetchone.return_value = MagicMock(entity_id=659)
    assert ds.find_entity_id_by_ticker("BBRI") == 659
    assert session.execute.call_args[0][1] == {"ticker": "BBRI"}

    session.execute.return_value.fetchone.return_value = None
    assert ds.find_entity_id_by_ticker("NONE") is None
