"""QA 2026-12-03, SYS-259 (#549) AC4: build_timeline.py invokes event_judge.for_night(client) on every night.

SYS-259 AC4 requires 3 consecutive nightly runs of task='timeline' with no model call made
(api_usage_log has no `timeline:` row). Commit ccc1c85 (SYS-260, in-dev) changed
scripts/build_timeline.py:37 to pass `judge=event_judge.for_night(client)`, so all 3 nights
(crawl_log 8677, 8819, 8960) ran the pair-judge LLM and wrote 2 `timeline:deepseek-v4-flash`
rows (5,228 calls, $0.5516) to api_usage_log.
"""
import contextlib
import inspect
from datetime import date

import scripts.build_timeline as bt
from newscrawler.core import timeline_build


def test_b1_nightly_script_runs_timeline_without_a_model_judge(monkeypatch):
    for_night_called = []
    captured = {}

    monkeypatch.setattr(bt, "SQLAlchemyClient", lambda: object())

    def fake_for_night(client):
        for_night_called.append(client)
        return "JUDGE"

    def fake_run(client, day=None, **kwargs):
        captured["day"] = day
        captured["judge"] = kwargs.get("judge")
        return timeline_build.Counts(3, 3, 2)

    monkeypatch.setattr(bt.event_judge, "for_night", fake_for_night)
    monkeypatch.setattr(bt.timeline_build, "run", fake_run)

    rc = bt.main(["--day", "2026-12-02"])

    assert rc == 0
    assert for_night_called == [], f"event_judge.for_night was called: {for_night_called}"
    assert captured["judge"] is None, f"nightly script passed judge={captured['judge']!r}"


def test_b1_control_timeline_build_run_without_judge_uses_no_model(monkeypatch):
    sig = inspect.signature(timeline_build.run)
    assert sig.parameters["judge"].default is None

    captured = {}

    class DummySession:
        def execute(self, *args, **kwargs):
            class Res:
                def scalar(self):
                    return 1
            return Res()

        def commit(self):
            pass

    class DummyClient:
        @contextlib.contextmanager
        def get_session(self):
            yield DummySession()

    def fake_build(client, day, *, encoder, embed, vec_dir, judge=None):
        captured["judge"] = judge
        return timeline_build.Counts(3, 3, 2)

    def fake_finish(client, log_id, status, count, note):
        captured["status"] = status
        captured["count"] = count
        captured["note"] = note

    monkeypatch.setattr(timeline_build, "build", fake_build)
    monkeypatch.setattr(timeline_build, "_finish", fake_finish)

    counts = timeline_build.run(DummyClient(), date(2026, 12, 2), encoder={}, embed=lambda x: x)

    assert counts == timeline_build.Counts(3, 3, 2)
    assert captured["judge"] is None
    assert captured["status"] == "completed"
    assert captured["count"] == 3
    for part in ("articles=3", "groups=3", "atoms=2", "runtime_s="):
        assert part in captured["note"]
    assert "judge_calls=" not in captured["note"]
