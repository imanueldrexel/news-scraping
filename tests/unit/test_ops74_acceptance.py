"""OPS-74 (#625): the guard rails OPS-72 deleted from CLAUDE.md are held by checks."""
import ast
import importlib
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _script(name):
    spec = importlib.util.spec_from_file_location(f"ops74_{name}", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _conn(dbname):
    conn = MagicMock()
    conn.get_dsn_parameters.return_value = {"dbname": dbname}
    conn.cursor.side_effect = AssertionError("a refused migration must not touch the database")
    return conn


# ---------------------------------------------------------------- AC1: production migration


def test_ac1_apply_pending_refuses_production_without_prod():
    migrate = _script("migrate")
    with pytest.raises(SystemExit) as exc:
        migrate.apply_pending(_conn("newsaggregator"))
    assert "DBT-22" in str(exc.value)


@pytest.mark.parametrize("argv", [["migrate.py"], ["migrate.py", "--seed-existing"]])
def test_ac1_main_refuses_production_without_prod(argv):
    migrate = _script("migrate")
    with patch.object(migrate, "_connect", return_value=_conn("newsaggregator")), patch("sys.argv", argv):
        with pytest.raises(SystemExit) as exc:
            migrate.main()
    assert exc.value.code != 0 and "DBT-22" in str(exc.value)


@pytest.mark.parametrize("age", [None, 7.0])
def test_ac1_prod_needs_a_dump_newer_than_six_hours(age):
    migrate = _script("migrate")
    with patch.object(migrate, "_connect", return_value=_conn("newsaggregator")), \
            patch.object(migrate, "newest_backup_age_hours", return_value=age), \
            patch("sys.argv", ["migrate.py", "--prod"]):
        with pytest.raises(SystemExit) as exc:
            migrate.main()
    assert exc.value.code != 0 and "DBT-22" in str(exc.value) and "backup_db.py" in str(exc.value)


def test_ac1_prod_with_a_fresh_dump_proceeds_and_the_test_db_needs_nothing():
    migrate = _script("migrate")
    assert migrate.prod_refusal("newsaggregator", prod=True, backup_age_hours=1.0) is None
    assert migrate.prod_refusal("newsaggregator_test", prod=False, backup_age_hours=None) is None


# ---------------------------------------------------------------- AC2: a migration commit quotes tests/integration


def _msg(tmp_path, text):
    f = tmp_path / "COMMIT_EDITMSG"
    f.write_text(text, encoding="utf-8")
    return f


def test_ac2_new_migration_without_an_integration_run_is_refused(tmp_path, capsys):
    ticket = _script("ticket")
    f = _msg(tmp_path, "feat(db): [DBT-99] add a column\n\nRefs #9\n")
    with patch.object(ticket, "_staged_changes", return_value=[("A", "scripts/migrate_new_col.sql")]):
        assert ticket.check_commit_msg(f) == 1
    assert "DBT-22" in capsys.readouterr().err


def test_ac2_new_migration_quoting_an_integration_run_passes(tmp_path):
    ticket = _script("ticket")
    f = _msg(tmp_path, "feat(db): [DBT-99] add a column\n\ntests/integration: 291 passed, 1 skipped\n\nRefs #9\n")
    with patch.object(ticket, "_staged_changes", return_value=[("A", "scripts/migrate_new_col.sql")]):
        assert ticket.check_commit_msg(f) == 0


# ---------------------------------------------------------------- AC3: one uvicorn worker


@pytest.mark.parametrize("argv, env, n", [
    (["uvicorn", "newscrawler.web.app:app", "--port", "8000"], {}, 1),
    (["uvicorn", "newscrawler.web.app:app", "--workers", "2"], {}, 2),
    (["uvicorn", "newscrawler.web.app:app", "--workers=4"], {}, 4),
    (["uvicorn", "newscrawler.web.app:app"], {"WEB_CONCURRENCY": "3"}, 3),
])
def test_ac3_worker_count_reads_the_flag_and_the_env(argv, env, n):
    single = importlib.import_module("newscrawler.web.single_worker")
    assert single.worker_count(argv, env) == n


def test_ac3_more_than_one_worker_is_refused_and_one_is_not():
    single = importlib.import_module("newscrawler.web.single_worker")
    reason = single.extra_worker_refusal(["uvicorn", "x:app", "--workers", "2"], {})
    assert reason and "sessions" in reason and "memory" in reason
    assert single.extra_worker_refusal(["uvicorn", "x:app"], {}) is None


def test_ac3_the_app_checks_before_it_builds():
    tree = ast.parse((ROOT / "newscrawler" / "web" / "app.py").read_text(encoding="utf-8"))
    calls = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call)
             and getattr(n.func, "id", getattr(n.func, "attr", None)) == "refuse_extra_workers"]
    builds = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "FastAPI"]
    assert calls and builds and min(calls) < min(builds)


# ---------------------------------------------------------------- AC4: the abandoned prototype


def _rules():
    return importlib.import_module("newscrawler.tools.repo_rules")


def _tree(tmp_path, files):
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    return tmp_path


def test_ac4_live_code_importing_the_prototype_is_reported(tmp_path):
    root = _tree(tmp_path, {"services/a.py": "x = 1\n", "newscrawler/b.py": "from shared.db import x\n",
                            "scripts/c.py": "import model_inference\n",
                            "newscrawler/ok.py": "from newscrawler.domain.services import y\n"})
    rules = _rules()
    found = rules.prototype_violations(root, digest=rules.prototype_digest(root))
    assert sorted(k[1] for k, _ in found) == ["newscrawler/b.py", "scripts/c.py"]
    assert all("abandoned prototype" in m for _, m in found)


@pytest.mark.parametrize("change", [("services/a.py", "x = 2\n"), ("shared/new.py", "y = 1\n"),
                                    (".env.example", "A=1\n"), ("docker-compose.yml", "v: 2\n")])
def test_ac4_any_change_to_the_prototype_is_reported(tmp_path, change):
    root = _tree(tmp_path, {"services/a.py": "x = 1\n", ".env.example": "A=0\n", "docker-compose.yml": "v: 1\n"})
    rules = _rules()
    frozen = rules.prototype_digest(root)
    assert rules.prototype_violations(root, digest=frozen) == []
    _tree(root, dict([change]))
    found = rules.prototype_violations(root, digest=frozen)
    assert found and "abandoned prototype" in found[0][1]


def test_ac4_the_real_tree_is_clean():
    assert _rules().prototype_violations(ROOT) == []


# ---------------------------------------------------------------- AC5: the QA queue cap


def _ledgers(root, statuses):
    (root / "tickets").mkdir(exist_ok=True)
    for i, status in enumerate(statuses):
        (root / "tickets" / f"SYS-{900 + i}.md").write_text(f"# SYS-{900 + i} (#{i}) -- t\nStatus: {status}\n")


RED = "test(OPS-99): acceptance tests (red)\n\nRefs #99\n"


def test_ac5_red_commit_refused_at_six_awaiting_review(tmp_path, capsys):
    ticket = _script("ticket")
    _ledgers(tmp_path, ["in-qa"] * 6 + ["in-qa (HELD AC3 -- 2026-12-09)", "qa-passed"])
    with patch.object(ticket, "_staged_changes", return_value=[]):
        assert ticket.check_commit_msg(_msg(tmp_path, RED), root=tmp_path) == 1
    err = capsys.readouterr().err
    assert "6" in err and "SYS-900" in err and "Queue-cap: owner" in err


def test_ac5_held_tickets_do_not_count_and_the_owner_trailer_overrides(tmp_path):
    ticket = _script("ticket")
    _ledgers(tmp_path, ["in-qa"] * 5 + ["in-qa (HELD AC5 -- 2026-12-08)"] * 3)
    with patch.object(ticket, "_staged_changes", return_value=[]):
        assert ticket.check_commit_msg(_msg(tmp_path, RED), root=tmp_path) == 0
        _ledgers(tmp_path, ["in-qa"] * 7)
        assert ticket.check_commit_msg(_msg(tmp_path, RED + "Queue-cap: owner\n"), root=tmp_path) == 0
        assert ticket.check_commit_msg(_msg(tmp_path, "fix(x): [OPS-99] y\n\nRefs #99\n"), root=tmp_path) == 0


def test_path_scoped_rules_name_only_paths_that_exist():
    """The scraper judgement moved out of CLAUDE.md into .claude/rules/ (OPS-74); its paths must not go stale."""
    rules = _rules()
    files = sorted((ROOT / ".claude" / "rules").glob("*.md"))
    assert files and all(rules.doc_path_violations(f, ROOT) == [] for f in files)
