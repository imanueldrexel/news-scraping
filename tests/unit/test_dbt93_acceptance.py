"""DBT-93 (#630): the OPS-71 commit-history replay checks message form, not the live QA queue."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ac1_history_replay_passes_with_the_live_queue_over_the_cap(tmp_path, monkeypatch):
    ops71 = _load("ops71_for_dbt93", "tests/unit/test_ops71_acceptance.py")
    real = ops71.ticket.awaiting_review
    over_cap = [f"SYS-9{i:02d}" for i in range(ops71.ticket.QUEUE_CAP)]
    monkeypatch.setattr(ops71.ticket, "awaiting_review",
                        lambda root=ROOT: over_cap if Path(root).resolve() == ROOT else real(root))

    ops71.test_ac3_every_ticket_commit_since_ops50_passes(tmp_path)


def test_ac2_a_new_red_commit_is_still_refused_at_the_cap(tmp_path):
    ticket = _load("ticket_dbt93", "scripts/ticket.py")
    (tmp_path / "tickets").mkdir()
    for i in range(ticket.QUEUE_CAP):
        (tmp_path / "tickets" / f"SYS-9{i:02d}.md").write_text(f"# SYS-9{i:02d} (#1) -- t\nStatus: in-qa\n",
                                                                encoding="utf-8")
    msg = tmp_path / "MSG"
    msg.write_text("test(OPS-99): acceptance tests (red)\n\nRefs #99\n", encoding="utf-8")

    assert ticket.check_commit_msg(msg, root=tmp_path) == 1
