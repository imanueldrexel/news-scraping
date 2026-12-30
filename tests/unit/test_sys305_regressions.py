"""SYS-305 (#639): the real seams of scripts/drill_qdrant.py, which test_sys305_acceptance.py replaces,
and two paths its matrix does not reach, then the cross-vendor Interrogate findings F1-F7. No network,
database, container or subprocess."""
import copy
import importlib.util
import logging
import runpy
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from newscrawler.tools import crawl_windows, index_reconciler, run_lock

from . import test_sys305_acceptance as acc

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

_nothing_real = acc._nothing_real     # the frozen matrix's guard: no real docker, crawl or HTTP request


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


# ───────────────────────────────────── cross-vendor Interrogate, F1-F7 ─────────────────────────────────


@pytest.fixture
def world(tmp_path):
    return acc.World(tmp_path / "backups")


@pytest.fixture
def faked(drill, world, monkeypatch):
    """`drill` with every seam on the frozen matrix's fake world."""
    monkeypatch.setattr(index_reconciler, "build_qdrant_repository",
                        lambda url=None, encoder=None, collections=None: acc.FakeRepo(world, collections))
    monkeypatch.setattr(drill.backup_qdrant, "BACKUP_DIR", world.backup_dir)
    for name, fake in (("_docker", world.docker), ("_http", world.http), ("_sql", world.sql),
                       ("_spawn", world.spawn), ("_run", world.run), ("_retrieve", world.retrieve),
                       ("_now", world.clock), ("_monotonic", world.monotonic), ("_sleep", world.sleep)):
        monkeypatch.setattr(drill, name, fake)
    return drill


def _go(mod, capsys, *argv):
    code = mod.main(list(argv))
    return code, [line for line in capsys.readouterr().out.splitlines() if line.strip()]


def _restore(mod, capsys):
    return _go(mod, capsys, "--restore")


def _outage(mod, capsys, website=acc.SOURCE):
    return _go(mod, capsys, "--outage", "--website", website)


def _on_start(world, monkeypatch, mod, behave):
    """`docker start` runs behave(n, args) on its n-th call; the other verbs run as the world does."""
    calls = []

    def docker(args):
        if args[0] != "start":
            return world.docker(args)
        calls.append(list(args))
        return behave(len(calls), args)

    monkeypatch.setattr(mod, "_docker", docker)
    return calls


NO_DAEMON = SimpleNamespace(returncode=1, stdout="", stderr="transient daemon error")


# F1
@pytest.mark.parametrize("level", [1, 2])
def test_f1_a_failed_restore_drill_prints_the_elapsed_seconds(world, faked, capsys, level):
    world.upload_status[level] = 500
    code, out = _restore(faked, capsys)
    assert code == 1, out
    # 2 snapshot creates of 5 s and `level` uploads of 100 s, on the injected clock
    assert f" | elapsed={10 + 100 * level}.0s | l1: " in out[-1], out[-1]


# F2
def test_f2_a_docker_start_that_failed_in_the_step_is_retried_once(world, faked, capsys, monkeypatch):
    calls = _on_start(world, monkeypatch, faked, lambda n, args: NO_DAEMON if n == 1 else world.docker(args))
    code, out = _outage(faked, capsys)
    assert code == 1 and out[-1].startswith("OUTAGE DRILL: FAIL step=start_qdrant: "), out
    assert len(calls) == 2 and world.qdrant_up, out


def test_f2_a_docker_start_that_timed_out_but_started_qdrant_is_not_sent_again(world, faked, capsys, monkeypatch):
    def timed_out(n, args):
        world.docker(args)
        raise subprocess.TimeoutExpired(["docker", *args], 120)

    calls = _on_start(world, monkeypatch, faked, timed_out)
    code, out = _outage(faked, capsys)
    assert code == 1 and out[-1].startswith("OUTAGE DRILL: FAIL step=start_qdrant: TimeoutExpired"), out
    assert len(calls) == 1 and world.qdrant_up, out
    assert "cleanup: Qdrant is ready" in out


def test_f2_health_keeps_its_own_wait_after_a_slow_start(world, faked, capsys, monkeypatch):
    def slow(n, args):
        world.sleep(faked.START_WAIT_S + 20)      # the step's whole budget is gone before /readyz answers
        return world.docker(args)

    _on_start(world, monkeypatch, faked, slow)
    real, lagging = faked._dense, []

    def dense(http, web_url):
        value = real(http, web_url)
        if world.started and len(lagging) < 2:    # the web server notices Qdrant two polls later
            lagging.append(value)
            return "unavailable"
        return value

    monkeypatch.setattr(faked, "_dense", dense)
    code, out = _outage(faked, capsys)
    assert code == 0, out


# F3
def test_f3_the_verdict_line_keeps_a_failed_restart(world, faked, capsys, monkeypatch):
    world.cards = []
    _on_start(world, monkeypatch, faked, lambda n, args: NO_DAEMON)
    code, out = _outage(faked, capsys)
    assert code == 1 and out[-1].startswith("OUTAGE DRILL: FAIL step=retrieve_fts_only: "), out
    assert out[-1].endswith("; cleanup start_qdrant: Qdrant did not come back"), out[-1]


def test_f3_the_verdict_line_keeps_a_leftover_collection(world, faked, capsys):
    world.upload_status[1] = 500
    world.delete_status = 500
    code, out = _restore(faked, capsys)
    assert code == 1 and out[-1].startswith("RESTORE DRILL: FAIL step=restore_l1: "), out
    assert f"; cleanup drop: collection(s) left behind: {acc.NAMES[1]} | " in out[-1], out[-1]


# F4
def test_f4_a_source_the_scheduled_crawl_excludes_is_refused_before_the_stop(world, faked, capsys, monkeypatch):
    import run_scheduled_crawl

    monkeypatch.setattr(run_scheduled_crawl, "DEFAULT_EXCLUDED", {"KOMPAS": "SRC-00 (#0) example"})
    for website in run_scheduled_crawl.DEFAULT_EXCLUDED:
        code, out = _outage(faked, capsys, website.lower())
        assert code == 2, out
        assert out[-1].startswith(f"OUTAGE DRILL: REFUSED ({website} is excluded"), out[-1]
    assert not world.log, "nothing is called"


# F5
@pytest.mark.parametrize("minutes", [0, -5, -30])
def test_f5_an_empty_interval_conflicts_with_nothing(minutes):
    for hour in (0, 7, 8, 12):
        assert crawl_windows.next_conflict(acc.at(hour, 10), minutes) is None, hour


@pytest.mark.parametrize("minutes", [1441, 1e8, 1e12, float("inf")])
def test_f5_a_huge_budget_finds_the_next_window_without_scanning_the_days(minutes, monkeypatch):
    days = []

    class Counted(datetime):
        @classmethod
        def combine(cls, day, at, tzinfo=None):
            days.append(day)
            assert len(set(days)) <= 2, "scans more than today and tomorrow"
            return datetime.combine(day, at, tzinfo)

    monkeypatch.setattr(crawl_windows, "datetime", Counted)
    assert crawl_windows.next_conflict(acc.at(13), minutes).startswith("19:00 crawl window")


# F6
@pytest.mark.parametrize("env", ["http://127.0.0.1:2", ""])
def test_f6_the_cli_uses_the_qdrant_url_the_crawl_and_search_use(monkeypatch, capsys, env):
    import backup_qdrant

    default = backup_qdrant.QDRANT_URL
    monkeypatch.setattr(backup_qdrant, "QDRANT_URL", default)
    monkeypatch.setenv("QDRANT_URL", env)
    monkeypatch.setattr(sys, "argv", ["drill_qdrant.py", "--restore", "--max-minutes", "0"])  # calls nothing
    with pytest.raises(SystemExit) as e:
        runpy.run_path(str(SCRIPTS / "drill_qdrant.py"), run_name="__main__")
    assert e.value.code == 2
    assert backup_qdrant.QDRANT_URL == (env or default)


# F7
@pytest.mark.parametrize("digits", ["٠١٢٣٤٥٦٧٨٩", "０１２３４５６７８９"], ids=["arabic-indic", "fullwidth"])
def test_f7_a_throwaway_stamp_is_ascii_digits(digits):
    import backup_qdrant

    name = "sys305_drill_l1_" + "20261215t060000z".translate(str.maketrans("0123456789", digits))
    with pytest.raises(backup_qdrant.QdrantBackupError):
        backup_qdrant.assert_throwaway(name)


def test_f7_a_throwaway_name_is_a_str():
    import backup_qdrant

    class Name:
        def __str__(self):
            return acc.NAMES[1]

    with pytest.raises(backup_qdrant.QdrantBackupError):
        backup_qdrant.assert_throwaway(Name())


def test_f7_a_web_url_with_a_trailing_slash_reaches_health(drill):
    seen = []

    def get(url, timeout):
        seen.append(url)
        return SimpleNamespace(json=lambda: {"dense": "ok"})

    assert drill._dense(SimpleNamespace(get=get), "http://127.0.0.1:8000/") == "ok"
    assert seen == ["http://127.0.0.1:8000/api/health"]


def _reconcile(world, mod, monkeypatch, rc, stdout, stderr=""):
    def run(argv, timeout=None):
        world.queue.clear()
        return SimpleNamespace(returncode=rc, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(mod, "_run", run)


def test_f7_a_queue_someone_else_drained_is_not_a_pass(world, faked, capsys, monkeypatch):
    _reconcile(world, faked, monkeypatch, 0, "reconcile_index: upserted=0 drained=0 batches=0 remaining=0\n")
    code, out = _outage(faked, capsys)
    assert code == 1 and out[-1].startswith("OUTAGE DRILL: FAIL step=reconcile_drained: "), out
    assert "drained=0" in out[-1], out[-1]


def test_f7_blank_stdout_does_not_hide_the_reconciler_s_error(world, faked, capsys, monkeypatch):
    _reconcile(world, faked, monkeypatch, 1, "\n", "RuntimeError: encoder mismatch")
    code, out = _outage(faked, capsys)
    assert code == 1 and out[-1].endswith("rc=1: RuntimeError: encoder mismatch"), out


def _upload_raises(world, mod, monkeypatch, error):
    class Http(acc.FakeHttp):
        def post(self, url, **kw):
            if url.endswith("/snapshots/upload"):
                raise error
            return super().post(url, **kw)

    monkeypatch.setattr(mod, "_http", lambda: Http(world))


def _hints(out):
    return [line for line in out if "check again" in line]


def test_f7_an_upload_that_timed_out_says_to_check_again(world, faked, capsys, monkeypatch):
    _upload_raises(world, faked, monkeypatch, requests.ReadTimeout("read timed out"))
    code, out = _restore(faked, capsys)
    assert code == 1, out
    assert len(_hints(out)) == 1 and f"{acc.Q}/collections/{acc.NAMES[1]}" in _hints(out)[0], out


def test_f7_an_interrupted_upload_says_to_check_again(world, faked, capsys, monkeypatch):
    _upload_raises(world, faked, monkeypatch, KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        faked.main(["--restore"])
    out = capsys.readouterr().out.splitlines()
    assert len(_hints(out)) == 1 and acc.NAMES[1] in _hints(out)[0], out


def test_f7_an_upload_qdrant_answered_needs_no_second_look(world, faked, capsys):
    world.upload_status[1] = 500
    code, out = _restore(faked, capsys)
    assert code == 1 and not _hints(out), out


def test_f7_a_ctrl_c_as_the_lock_is_taken_still_releases_it(world, faked, capsys, monkeypatch):
    enter = run_lock.RunLock.__enter__

    def interrupted(lock):
        enter(lock)
        raise KeyboardInterrupt

    monkeypatch.setattr(run_lock.RunLock, "__enter__", interrupted)
    with pytest.raises(KeyboardInterrupt):
        faked.main(["--restore"])
    assert run_lock.holder() is None


@pytest.mark.parametrize("stdout", ["", "no such table\n"], ids=["empty", "malformed"])
def test_f7_df_output_without_a_free_figure_is_a_named_failure(world, faked, capsys, monkeypatch, stdout):
    def docker(args):
        done = world.docker(args)
        if args[0] == "exec":
            done.stdout = stdout
        return done

    monkeypatch.setattr(faked, "_docker", docker)
    code, out = _restore(faked, capsys)
    assert code == 1, out
    assert out[-1].startswith("RESTORE DRILL: FAIL step=preflight_vm_disk: df in newsaggregator-qdrant"), out[-1]
    assert not world.uploads


def test_f7_each_column_is_compared_with_a_clock_of_its_own_type(world, faked, capsys, monkeypatch):
    naive, aware = datetime(2026, 12, 15, 13, 0), datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
    since = {}

    class Clocks(acc.FakeSQL):
        def execute(self, statement, params=None):
            sql = " ".join(str(statement).split())
            if "SELECT NOW()" in sql:
                return acc._Result(scalar=naive if "::timestamp" in sql else aware)
            for table, key in (("FROM crawl_log", "crawl_log"), ("JOIN sitemaps", "chunk_index_queue")):
                if table in sql:
                    since[key] = copy.copy(params["since"])
            return super().execute(statement, params)

    monkeypatch.setattr(faked, "_sql", lambda: Clocks(world))
    code, out = _outage(faked, capsys)
    assert code == 0, out
    assert since == {"crawl_log": naive, "chunk_index_queue": aware}
