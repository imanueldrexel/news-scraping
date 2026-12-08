"""QA 2026-11-21: one mutant per fixed behaviour, applied in a scratch copy of HEAD (never the live tree).

    venv\\Scripts\\python.exe scripts/experiments/qa_20261121/qa_mutants.py <scratch tree> [ticket ...]

Same method as qa_20261120/qa_mutants.py: each mutant replaces one exact string in one file of the copy, runs
the named acceptance tests there with the main venv, records red/green and restores the file. A mutant whose old
string is not found is reported STALE, never as killed.

SYS-221's AC1 test reads the test DB's schema, so its SQL mutants only show when A2 is re-applied: before each
one, A2 is rolled back on newsaggregator_test (columns, index, schema_migrations row; NEVER the production DB)
and the copy's integration session fixture applies the mutated file. At the end A2 is rolled back once more and
the live tree's real file is applied."""
import importlib.util
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
PY = os.path.join(REPO, "venv", "Scripts", "python.exe")
TEST_DB = {"host": "localhost", "port": 5431, "user": "postgres", "password": "postgres",
           "dbname": "newsaggregator_test"}

U216 = "tests/unit/test_sys216_acceptance.py"
I216 = "tests/integration/test_sys216_acceptance.py"
U217 = "tests/unit/test_sys217_acceptance.py"
U219 = "tests/unit/test_sys219_acceptance.py"
I219 = "tests/integration/test_sys219_acceptance.py"
I220 = "tests/integration/test_sys220_acceptance.py"
I221 = "tests/integration/test_sys221_acceptance.py"
U221 = "tests/unit/test_migrate.py::test_ac2_migration_a2_is_last_in_migrate_py_and_in_claude_md"


def _prefix(rev, path):
    return subprocess.run(["git", "show", f"{rev}:{path}"], cwd=REPO, capture_output=True, text=True,
                          check=True, encoding="utf-8").stdout


MUTANTS = {
    "SYS-216": [
        ("AC2 no column check", "scripts/load_listed_sectors.py", "        if missing:\n", "        if False:\n", [U216]),
        ("AC2 unknown ticker not checked", "scripts/load_listed_sectors.py",
         '        elif r["ticker"] not in listed:', "        elif False:", [U216]),
        ("AC2 no validation at all", "scripts/load_listed_sectors.py",
         "            validate(rows, {t for (t,) in cur.fetchall()})", "            cur.fetchall()", [U216]),
        ("AC3 every row rewritten (no IS DISTINCT)", "scripts/load_listed_sectors.py",
         '"WHERE ticker = %s AND sector IS DISTINCT FROM %s RETURNING ticker"',
         '"WHERE ticker = %s AND %s IS NOT NULL RETURNING ticker"', [I216]),
        ("AC3 unnamed companies cleared", "scripts/load_listed_sectors.py",
         "            for r in rows:\n",
         '            cur.execute("UPDATE listed_companies SET sector = NULL")\n            for r in rows:\n', [I216]),
    ],
    "SYS-217": [
        ("AC1 JAMPIDSUS pattern removed", "newscrawler/core/ksei_ownership.py",
         '    r"\\bJAKSA AGUNG MUDA BIDANG TINDAK PIDANA KHUSUS\\b",', "", [U217]),
        ("AC2 pattern overreaches (GOVERNMENT|PERSERO)", "newscrawler/core/ksei_ownership.py",
         'r"\\bJAKSA AGUNG MUDA BIDANG TINDAK PIDANA KHUSUS\\b"',
         'r"\\bJAKSA AGUNG\\b|\\bGOVERNMENT\\b|\\bPERSERO\\b|\\bDANANTARA\\b"', [U217]),
    ],
    "SYS-219": [
        ("AC1 'perusahaan perseroan' kept", "newscrawler/core/entity_resolution.py",
         r"(?:perusahaan\s+perseroan|pt|", "(?:pt|", [U219]),
        ("AC1 RELI full-name alias dropped", "newscrawler/core/reference/listed_company_aliases.csv",
         "Reliance Sekuritas Indonesia Tbk,RELI,legal\n", "", [U219]),
        ("AC2 holder never earns a ticker", "scripts/ingest_ksei_ownership.py",
         "            ticker = holder_ticker(h.holder, self.anchors, self.compact)", "            ticker = None",
         [I219]),
        ("AC2 pre-fix ingest (resolve on the raw name)", "scripts/ingest_ksei_ownership.py", None,
         ("edf59bd", "scripts/ingest_ksei_ownership.py"), [I219]),
        ("extra: stale pairs kept on re-load", "scripts/ingest_ksei_ownership.py",
         "if (s, o) not in pairs]", "if False]", [I219]),
    ],
    "SYS-220": [
        ("AC1 empty cell overwrites (pre-fix)", "scripts/load_listed_companies.py",
         "sector = COALESCE(EXCLUDED.sector, listed_companies.sector), ", "sector = EXCLUDED.sector, ", [I220]),
        ("AC2 new company gets a made-up sector", "scripts/load_listed_companies.py",
         "                    [c[k] for k in COMPANY_FIELDS])",
         '                    [c[k] if k != "sector" else (c[k] or "X") for k in COMPANY_FIELDS])', [I220]),
    ],
    "SYS-221": [
        ("AC1 links_extracted defaults true", "scripts/migrate_entity_links_a2.sql",
         "links_extracted BOOLEAN NOT NULL DEFAULT false", "links_extracted BOOLEAN NOT NULL DEFAULT true", [I221]),
        ("AC1 attempts nullable", "scripts/migrate_entity_links_a2.sql",
         "links_extract_attempts INT NOT NULL DEFAULT 0", "links_extract_attempts INT DEFAULT 0", [I221]),
        ("AC1 last_link_error varchar", "scripts/migrate_entity_links_a2.sql",
         "last_link_error TEXT;", "last_link_error VARCHAR(200);", [I221]),
        ("AC2 A2 not registered", "scripts/migrate.py", '    "migrate_entity_links_a2.sql",\n', "", [U221]),
    ],
}

RESET_A2 = ("DROP INDEX IF EXISTS idx_articles_links_queue; "
            "ALTER TABLE articles DROP COLUMN IF EXISTS links_extracted, DROP COLUMN IF EXISTS links_extract_attempts, "
            "DROP COLUMN IF EXISTS last_link_error; "
            "DELETE FROM schema_migrations WHERE name = 'migrate_entity_links_a2.sql'")


def _test_db():
    import psycopg2
    conn = psycopg2.connect(**TEST_DB)
    with conn.cursor() as cur:
        cur.execute("SELECT current_database()")
        assert cur.fetchone()[0] == "newsaggregator_test"
    return conn


def reset_a2():
    conn = _test_db()
    with conn.cursor() as cur:
        cur.execute(RESET_A2)
    conn.commit()
    conn.close()


def restore_a2():
    """Roll A2 back and apply the live tree's real file, through the live scripts/migrate.py."""
    reset_a2()
    spec = importlib.util.spec_from_file_location("migrate_restore", os.path.join(REPO, "scripts", "migrate.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    conn = _test_db()
    print("restore A2 on newsaggregator_test:", module.apply_pending(conn), flush=True)
    conn.close()


def run(tree, tickets):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    results = []
    for ticket in tickets:
        for name, rel, old, new, tests in MUTANTS[ticket]:
            path = os.path.join(tree, rel)
            with open(path, encoding="utf-8", newline="") as f:
                original = f.read()
            if old is not None and "\r\n" in original:     # git archive on Windows writes CRLF
                old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
            if old is None:
                mutated = _prefix(*new)
            elif original.count(old) != 1:
                results.append((ticket, name, "STALE", "found %d times" % original.count(old)))
                print("%-8s %-46s %-9s %s" % results[-1], flush=True)
                continue
            else:
                mutated = original.replace(old, new, 1)
            try:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(mutated)
                if rel.endswith(".sql"):
                    reset_a2()
                p = subprocess.run([PY, "-m", "pytest", *tests, "-q", "-p", "no:cacheprovider", "-x"], cwd=tree,
                                   env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
                last = (p.stdout.strip().splitlines() or [""])[-1]
                results.append((ticket, name, "KILLED" if p.returncode else "SURVIVED", last))
            finally:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(original)
            print("%-8s %-46s %-9s %s" % results[-1], flush=True)
    if "SYS-221" in tickets:
        restore_a2()
    return results


if __name__ == "__main__":
    tree = sys.argv[1]
    run(tree, sys.argv[2:] or list(MUTANTS))
