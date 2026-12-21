"""OPS-89 (#709): scripts/judge_panel.py loads the common-repo seed cache on every run inside a git worktree."""
import importlib.util
import json
import os

from newscrawler.core import judge_panel as jp


def _script():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    spec = importlib.util.spec_from_file_location("judge_panel_script_ops89", os.path.join(root, "scripts", "judge_panel.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for judge, key, reply in rows:
            f.write(json.dumps({"judge": judge, "key": key, "reply": reply}) + "\n")


def _layout(tmp_path, monkeypatch, in_worktree=True):
    script = _script()
    common, wt = tmp_path / "common", tmp_path / "wt"
    monkeypatch.setattr(script, "ROOT", str(wt))
    monkeypatch.setattr(script, "_common_repo_root", lambda: str(common) if in_worktree else None)
    rel = os.path.join("reports", "judge_panel", "merge_cache.jsonl")
    return script, str(common / rel), str(wt / rel)


class _CountingJudge:
    name = "j"
    priced = False

    def __init__(self):
        self.calls = 0

    def complete(self, prompt):
        self.calls += 1
        raise AssertionError("duplicate judge call")


def test_ac1_run1_in_fresh_worktree_loads_every_common_repo_seed_row(tmp_path, monkeypatch):
    script, seed, wt_cache = _layout(tmp_path, monkeypatch)
    _write(seed, [("j", f"k{i}", f"r{i}") for i in range(5)])
    cache = script._load_cache(jp.MERGE, wt_cache, "sha")
    assert cache == {("j", f"k{i}"): f"r{i}" for i in range(5)}


def test_ac2_run2_loads_seed_first_worktree_overlays_and_no_duplicate_judge_calls(tmp_path, monkeypatch):
    script, seed, wt_cache = _layout(tmp_path, monkeypatch)
    _write(seed, [("j", "k0", "seed0"), ("j", "k1", "seed1"), ("j", "k2", "seed2")])
    _write(wt_cache, [("j", "k1", "wt1"), ("j", "k3", "wt3")])
    assert [os.path.normcase(p) for p in script._cache_load_paths(wt_cache)] == [os.path.normcase(seed), os.path.normcase(wt_cache)]
    cache = script._load_cache(jp.MERGE, wt_cache, "sha")
    assert cache == {("j", "k0"): "seed0", ("j", "k1"): "wt1", ("j", "k2"): "seed2", ("j", "k3"): "wt3"}
    judge = _CountingJudge()
    panel = jp.Panel(jp.MERGE, [judge], lambda *a: None, "", cache, None)
    for key in ("k0", "k1", "k2", "k3"):
        panel._ask(judge, key, "p")
    assert judge.calls == 0


def test_ac3_non_worktree_run_loads_cache_path_once_unchanged(tmp_path, monkeypatch):
    script, seed, wt_cache = _layout(tmp_path, monkeypatch, in_worktree=False)
    _write(wt_cache, [("j", "k1", "wt1")])
    assert script._cache_load_paths(wt_cache) == [wt_cache]
    assert script._load_cache(jp.MERGE, wt_cache, "sha") == {("j", "k1"): "wt1"}
    os.remove(wt_cache)
    assert script._load_cache(jp.MERGE, wt_cache, "sha") == {}
