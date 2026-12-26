"""SYS-362 (#748): GET /api/health sends no exception text to the caller. No DB, no network."""
import logging

from fastapi.testclient import TestClient

import newscrawler.web.app as app
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_newsletter_data_source import (
    SQLAlchemyNewsletterDataSource,
)

SECRET = "zebra-mustard-credential"


class ZebraOutage(RuntimeError):
    pass


class _Result:
    def scalar(self):
        return 7


class _Session:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, statement, *a, **kw):
        if "newsletter_digests" in str(statement):
            raise ZebraOutage(SECRET)
        return _Result()


class _Client:
    def get_session(self):
        return _Session()


def test_ac1_a_raising_check_gives_503_without_message_or_class(monkeypatch, caplog):
    def boom():
        raise ZebraOutage(SECRET)

    monkeypatch.setattr(app, "_get_stats_ds", boom)
    with caplog.at_level(logging.WARNING):
        response = TestClient(app.app).get("/api/health")
    assert response.status_code == 503 and response.json()["status"] == "degraded"
    assert SECRET not in response.text and "ZebraOutage" not in response.text
    # the operator still learns what failed, and where, without the message (SYS-361)
    assert "ZebraOutage" in caplog.text and " in boom" in caplog.text
    assert SECRET not in caplog.text


def test_ac2_a_failed_metric_is_named_without_error_text(monkeypatch):
    monkeypatch.setattr(app, "_get_stats_ds", lambda: SQLAlchemyNewsletterDataSource(_Client()))
    response = TestClient(app.app).get("/api/health")
    body = response.json()
    assert response.status_code == 503 and "digests_generated" in body["errors"]
    assert SECRET not in response.text and "ZebraOutage" not in response.text
    assert body["articles_indexed"] == 7
