"""OPS-71: repo rules that used to be CLAUDE.md prose, checked statically (AST, no imports).

`check_all(root)` is run by tests/unit/test_ops71_acceptance.py; `session_refusal` by
tests/conftest.py. Stdlib only: this module is loaded before load_dotenv and before
any newscrawler module reads its settings.
"""
import ast
import hashlib
import re
from pathlib import Path

EXTRACTION = "newscrawler/domain/entities/extraction/"

# Frozen at OPS-71 (2026-12-08): what HEAD already does. Shrink these; never grow them.
FROZEN_DOTENV = {"scripts/seed_entity_aliases.py", "scripts/check_entity_central_parity.py"}  # DBT-92 (#623)
FROZEN_REGISTRY = {"URL has REQNEWS", "WEB_URL_DICT lacks ERAID"}  # DBT-91 (#622)
FROZEN_LAYERS = {
    ("newscrawler/domain/repositories/data_flow_repository/data_flow_repository.py",
     "newscrawler.infrastructure.datasource.dataflow.model.news_information_model"),
    ("newscrawler/domain/services/crawler_service.py",
     "newscrawler.infrastructure.datasource.dataflow.model.news_information_model"),
    ("newscrawler/domain/services/crawler_service_impl.py", "newscrawler.infrastructure.datasource.scrapers.crawler"),
    ("newscrawler/domain/services/crawler_service_impl.py", "newscrawler.application.links_app"),
    ("newscrawler/domain/services/crawler_service_impl.py", "newscrawler.application.newsletter_app"),
    # core, frozen at #626 (2026-12-08)
    ("newscrawler/core/event_judge.py",
     "newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source"),
    ("newscrawler/core/knowledge_extractor.py", "newscrawler.infrastructure.datasource.dataflow.model.entity_model"),
    ("newscrawler/core/moment_label.py",
     "newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source"),
    ("newscrawler/core/timeline_monitor.py",
     "newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source"),
}
# The scraper registry is the one composition root: CRAWLER_DICT imports every scraper by design.
SCRAPER_REGISTRY = ("newscrawler/core/crawler_dict_list.py", "newscrawler.infrastructure.datasource.scrapers.")
# A writer loads through index_generation.load_index (SYS-53 generation check), never FAISS.load_local.
FROZEN_LOAD_LOCAL = {
    "newscrawler/infrastructure/datasource/dataflow/write/faiss/index_generation.py",
    "newscrawler/infrastructure/datasource/dataflow/write/faiss/faiss_news_data_source.py",
}


def _rel(root, path):
    return path.relative_to(root).as_posix()


def _tree(path):
    try:
        return ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return None


def _py_files(root, *dirs):
    for d in dirs:
        base = root / d
        if base.is_dir():
            for p in sorted(base.rglob("*.py")):
                if "experiments" not in p.relative_to(root).parts:
                    yield p


def _imported(node):
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
        return [node.module]
    return []


def _call_name(node):
    f = node.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None


def dotenv_violations(root):
    """Settings are read at import time: load_dotenv() must run before the first newscrawler import."""
    out = []
    candidates = sorted((root / "scripts").glob("*.py")) + [root / "__main__.py"]
    for path in candidates:
        tree = path.is_file() and _tree(path)
        if not tree:
            continue
        first_import = min((n.lineno for n in ast.walk(tree)
                            if any(m.split(".")[0] == "newscrawler" for m in _imported(n))), default=None)
        if first_import is None:
            continue
        dotenv = min((n.lineno for n in ast.walk(tree)
                      if isinstance(n, ast.Call) and _call_name(n) == "load_dotenv"), default=None)
        if dotenv is None or dotenv > first_import:
            out.append((_rel(root, path), f"{_rel(root, path)}:{first_import}: imports newscrawler before "
                                          "load_dotenv() (settings are read at import time)"))
    return out


def _enum_members(path, cls):
    tree = path.is_file() and _tree(path)
    if not tree:
        return set()
    return {t.id for c in tree.body if isinstance(c, ast.ClassDef) and c.name == cls
            for s in c.body if isinstance(s, ast.Assign) for t in s.targets if isinstance(t, ast.Name)}


def _dict_keys(path, var):
    tree = path.is_file() and _tree(path)
    if not tree:
        return set()
    for s in tree.body:
        if isinstance(s, ast.Assign) and any(getattr(t, "id", None) == var for t in s.targets) \
                and isinstance(s.value, ast.Dict):
            # keys are written WebsiteName.<NAME>.value
            return {k.value.attr for k in s.value.keys
                    if isinstance(k, ast.Attribute) and isinstance(k.value, ast.Attribute)}
    return set()


def registry_violations(root):
    """A source is registered in WebsiteName, URL, CRAWLER_DICT and WEB_URL_DICT, or in none."""
    names = _enum_members(root / EXTRACTION / "website_name.py", "WebsiteName")
    registries = {
        "URL": _enum_members(root / EXTRACTION / "url_data.py", "URL"),
        "CRAWLER_DICT": _dict_keys(root / "newscrawler/core/crawler_dict_list.py", "CRAWLER_DICT"),
        "WEB_URL_DICT": _dict_keys(root / "newscrawler/core/crawler_url_list.py", "WEB_URL_DICT"),
    }
    out = []
    for reg, keys in registries.items():
        for n in sorted(names - keys):
            out.append((f"{reg} lacks {n}", f"crawler registry: {reg} lacks WebsiteName.{n}"))
        for n in sorted(keys - names):
            out.append((f"{reg} has {n}", f"crawler registry: {reg} has {n}, which is not a WebsiteName"))
    return out


def layer_violations(root):
    """newscrawler/domain and newscrawler/core must not import infrastructure or application
    (dependencies point inward); only the scraper registry may import scrapers."""
    out = []
    for path in _py_files(root, "newscrawler/domain", "newscrawler/core"):
        rel = _rel(root, path)
        layer = rel.split("/")[1]
        tree = _tree(path)
        for node in ast.walk(tree) if tree else ():
            for mod in _imported(node):
                if not mod.startswith(("newscrawler.infrastructure", "newscrawler.application")):
                    continue
                if rel == SCRAPER_REGISTRY[0] and mod.startswith(SCRAPER_REGISTRY[1]):
                    continue
                out.append(((rel, mod), f"{rel}:{node.lineno}: layer: {layer} imports {mod}"))
    return out


def _calls(root, attr, dirs=("newscrawler", "scripts")):
    for path in _py_files(root, *dirs):
        tree = _tree(path)
        for node in ast.walk(tree) if tree else ():
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == attr:
                yield path, node.lineno


def create_all_violations(root):
    """The schema is owned by scripts/migrate_*.sql; metadata.create_all is never called."""
    return [(None, f"{_rel(root, p)}:{ln}: create_all() (the schema lives in scripts/migrate_*.sql)")
            for p, ln in _calls(root, "create_all")]


def load_local_violations(root):
    return [(_rel(root, p), f"{_rel(root, p)}:{ln}: FAISS.load_local outside index_generation.load_index "
                            "(SYS-53: a save would skip the generation check)")
            for p, ln in _calls(root, "load_local")]


PROTOTYPE_DIRS = ("services", "shared", "model_inference")
PROTOTYPE_FILES = ("docker-compose.yml", ".env.example")
# sha256 of the prototype as of OPS-74 (2026-12-08). It is abandoned: nothing may extend or change it.
PROTOTYPE_DIGEST = "4f683ddbda2a5d6776b0b7ca7bf96c92f7af043ec29ed4a7aff9c26244836edf"


def prototype_digest(root):
    root = Path(root)
    paths = [p for d in PROTOTYPE_DIRS for p in (root / d).rglob("*")
             if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"]
    paths += [root / f for f in PROTOTYPE_FILES if (root / f).is_file()]
    h = hashlib.sha256()
    for p in sorted(paths, key=lambda q: _rel(root, q)):
        h.update(_rel(root, p).encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def prototype_violations(root, digest=None):
    """services/, shared/, model_inference/, root docker-compose.yml and .env.example are an abandoned
    prototype: live code never imports them and they never change (OPS-74)."""
    root, digest = Path(root), PROTOTYPE_DIGEST if digest is None else digest
    out = []
    for path in _py_files(root, "newscrawler", "scripts", "tests"):
        tree = _tree(path)
        for node in ast.walk(tree) if tree else ():
            for mod in _imported(node):
                if mod.split(".")[0] in PROTOTYPE_DIRS:
                    rel = _rel(root, path)
                    out.append((("import", rel, mod), f"{rel}:{node.lineno}: imports {mod}, the abandoned "
                                                       "prototype: the live code is newscrawler/"))
    if prototype_digest(root) != digest:
        out.append((("changed",), f"{', '.join(PROTOTYPE_DIRS + PROTOTYPE_FILES)} changed: they are the abandoned "
                                  "prototype (the live Postgres is docker/docker-compose.yaml); build in newscrawler/"))
    return out


def check_all(root, frozen=True):
    """Every violation as one line; frozen=False ignores the frozen lists (fixture trees)."""
    root = Path(root)
    groups = [
        (dotenv_violations(root), FROZEN_DOTENV),
        (registry_violations(root), FROZEN_REGISTRY),
        (layer_violations(root), FROZEN_LAYERS),
        (create_all_violations(root), set()),
        (load_local_violations(root), FROZEN_LOAD_LOCAL),
        (prototype_violations(root, digest=None if frozen else prototype_digest(root)), set()),
    ]
    return [msg for found, allowed in groups for key, msg in found if not (frozen and key in allowed)]


def session_refusal(root, prefix):
    """Why a test session must not run here, or None. root: the repo root; prefix: sys.prefix."""
    parts = [p.lower() for p in Path(root).parts]
    if any(a == ".claude" and b == "worktrees" for a, b in zip(parts, parts[1:])):
        return (f"tests run from {root}, a .claude/worktrees checkout: work in the main repo root, "
                "where the app runs")
    if Path(prefix).name.lower() != "venv":
        return f"tests run by an interpreter outside the repo's venv ({prefix}): use venv\\Scripts\\python.exe"
    return None


_PATH_RE = re.compile(r"`([A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)+)(?::\d+)?`")


def doc_path_violations(doc, root):
    """Every repo path a doc names in backticks (a/b or a/b.py, optional :line) must exist."""
    doc, root = Path(doc), Path(root)
    out = []
    for m in _PATH_RE.finditer(doc.read_text(encoding="utf-8")):
        rel = m.group(1).rstrip(".")
        if not (root / rel).exists():
            out.append(f"{doc.name} names {rel}, which does not exist")
    return out
