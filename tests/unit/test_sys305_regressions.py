"""SYS-305 (#639): the real seams of scripts/drill_qdrant.py, which test_sys305_acceptance.py replaces,
and two paths its matrix does not reach. No network, database, container or subprocess."""
import importlib.util
import logging
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


@pytest.fixture
def drill():
    spec = importlib.util.spec_from_file_location("drill_qdrant_sys305_reg", SCRIPTS / "drill_qdrant.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _processor(lines, cards):
    def retrieve(question):
        log = logging.getLogger("newscrawler.web.query_processor")
        for line in lines:
            log.info(line)
        return cards

    return SimpleNamespace(retrieve=retrieve)


@pytest.mark.parametrize("tail,status", [
    (" dense=unavailable dense_reason=health_unavailable dense_ms=3 dense_calls=0", "unavailable"),
    (" dense=ok dense_ms=12 dense_calls=4", "ok"),
    ("", None),
])
def test_retrieve_reads_the_dense_status_off_the_log_line(drill, monkeypatch, tail, status):
    from newscrawler.web import app as web_app

    cards = [{"origin": "keyword"}]
    line = "rag retrieve ms=5 semantic=0 fts=1 articles=1 kept=1 keyword_only=1 filters=none" + tail
    monkeypatch.setattr(web_app, "_get_processor", lambda: _processor(["other dense=ok", line], cards))
    log = logging.getLogger("newscrawler.web.query_processor")
    handlers, level = list(log.handlers), log.level
    log.setLevel(logging.ERROR)     # a quieter setup must not hide the line
    try:
        assert drill._retrieve("harga emas") == (cards, status)
        assert log.handlers == handlers and log.level == logging.ERROR
    finally:
        log.setLevel(level)


def test_retrieve_builds_on_the_web_servers_own_processor(drill):
    from newscrawler.web import app as web_app

    assert callable(web_app._get_processor)


def test_docker_and_the_crawl_are_started_as_argv_lists(drill, monkeypatch):
    seen = []
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: seen.append(("run", argv, kw)))
    monkeypatch.setattr(subprocess, "Popen", lambda argv, **kw: seen.append(("popen", argv, kw)))
    drill._docker(["stop", drill.CONTAINER])
    drill._spawn(["python", "x.py"])
    drill._run(["python", "y.py"], timeout=7)
    assert [s[1] for s in seen] == [["docker", "stop", "newsaggregator-qdrant"], ["python", "x.py"],
                                    ["python", "y.py"]]
    assert seen[0][2]["timeout"] > 10                     # longer than docker stop's grace period
    assert seen[1][2]["cwd"] == drill.REPO_ROOT and "stdout" not in seen[1][2]
    assert seen[1][2]["creationflags"] == getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    assert seen[2][2]["timeout"] == 7 and seen[2][2]["capture_output"]


def test_a_restart_that_fails_prints_the_recovery_command(drill, monkeypatch, capsys):
    monkeypatch.setattr(drill, "_docker", lambda args: SimpleNamespace(returncode=1, stdout="", stderr="no daemon"))
    outage = drill.OutageDrill(SimpleNamespace(website="ANTARANEWS"))
    outage.stop_sent = True
    assert outage.cleanup() == ("start_qdrant", "Qdrant did not come back")
    assert "docker compose -f docker/docker-compose.yaml up -d qdrant" in capsys.readouterr().out


def test_restore_into_marks_nothing_as_created_when_the_precheck_cannot_answer(tmp_path):
    import backup_qdrant

    class Down:
        def get(self, url, **kw):
            raise requests.ConnectionError("refused")

        def post(self, url, **kw):
            raise AssertionError("no upload")

    snap = tmp_path / "news_l1_20261215T060000Z.snapshot"
    snap.write_bytes(b"x")
    sent = []
    with pytest.raises(backup_qdrant.QdrantBackupError):
        backup_qdrant.restore_into(snap, "sys305_drill_l1_20261215t060000z", http=Down(),
                                   before_post=lambda: sent.append(1))
    assert sent == []
