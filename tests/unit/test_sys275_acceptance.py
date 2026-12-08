"""SYS-275 (#582): a `--judge --label` night shares one TIMELINE_DAILY_COST_LIMIT_USD between the pair judge and the
moment labeller, so the labeller must see what the judge spent earlier in the same run.

The night runs through `scripts/build_timeline.main` -> `timeline_build.run` -> `timeline_build.build` with the real
`event_judge.for_night` / `moment_label.for_night` / `PairJudge` / `MomentLabeller`; only the database, the
providers, the price and the window's data steps are faked. One in-memory usage ledger stands for `api_usage_log`.
"""
import contextlib
import threading
from datetime import datetime, timedelta, timezone

import scripts.build_timeline as bt
from newscrawler.core import event_card, event_judge, event_vectors, judge_panel, moment_label, timeline_build
from newscrawler.core.event_moments import BudgetSpent, Run
from newscrawler.core.extraction_provider import Completion
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy import sql_alchemy_knowledge_data_source as kds

WIB = timezone(timedelta(hours=7))
T0 = datetime(2026, 12, 3, 8, 0, tzinfo=WIB)
CAP = moment_label.TIMELINE_DAILY_COST_LIMIT_USD
PER_CALL = CAP / 4          # a power-of-two fraction: four calls reach the cap exactly


class _Ledger:
    """`api_usage_log` for today: dollars per api_name."""

    def __init__(self):
        self.usd = {}
        self._lock = threading.Lock()

    def add(self, api_name, usd):
        with self._lock:
            self.usd[api_name] = self.usd.get(api_name, 0.0) + usd

    def timeline_total(self):
        return sum(v for k, v in self.usd.items() if k.startswith("timeline:"))


class _Session:
    def __init__(self, ledger):
        self.ledger = ledger

    def execute(self, sql, *args, **kwargs):
        ledger = self.ledger

        class _Res:
            def scalar(self):
                return ledger.timeline_total() if "api_usage_log" in str(sql) else 1
        return _Res()

    def commit(self):
        pass


class _Client:
    def __init__(self, ledger):
        self.ledger = ledger

    @contextlib.contextmanager
    def get_session(self):
        yield _Session(self.ledger)


class _Usage:
    def __init__(self, client):
        self.ledger = client.ledger

    def get_today_api_usage(self, api_name):
        class _U:
            cost_usd = self.ledger.usd.get(api_name, 0.0)
        return _U()

    def increment_api_call_count(self, api_name, input_tokens=0, output_tokens=0, cost_usd=0.0):
        self.ledger.add(api_name, cost_usd)


class _Provider:
    priced = True

    def __init__(self, name, reply):
        self.name, self.reply, self.calls = name, reply, 0
        self._lock = threading.Lock()

    def complete(self, prompt):
        with self._lock:
            self.calls += 1
        return Completion(self.reply, 300, 20)


def _atom(sid):
    art = event_card.Article(sid, T0 + timedelta(minutes=sid), f"Kabar nomor {sid}", f"Isi kabar nomor {sid}.", {})
    return event_card.Atom(f"a{sid}", [art], [1.0, 0.0])


def _night(monkeypatch, pairs, moments):
    """Run one `--judge --label` night: the judge is asked `pairs` pairs, then `moments` moments are labelled.
    Returns (ledger, judge provider, label provider, label results, the labeller)."""
    ledger = _Ledger()
    judge_p = _Provider("judge-fake", '{"label": "different", "why": "beda"}')
    label_p = _Provider("label-fake", '{"label": "Kabar nomor"}')
    seen = {}

    monkeypatch.setattr(bt, "SQLAlchemyClient", lambda: _Client(ledger))
    monkeypatch.setattr(kds, "SQLAlchemyKnowledgeDataSource", _Usage)
    monkeypatch.setattr(event_judge, "default_provider", lambda: judge_p)
    monkeypatch.setattr(moment_label, "default_provider", lambda: label_p)
    monkeypatch.setattr(event_judge, "SQLStore", lambda client: event_judge.MemoryStore())
    monkeypatch.setattr(event_judge, "cost_usd", lambda *a, **k: PER_CALL)
    monkeypatch.setattr(judge_panel, "_cost", lambda *a, **k: PER_CALL)

    monkeypatch.setattr(event_vectors, "load_encoder", lambda: ({}, lambda texts: texts))
    monkeypatch.setattr(timeline_build, "_load_window", lambda session, day: [])
    monkeypatch.setattr(timeline_build, "_frozen_members", lambda session, sids: set())
    monkeypatch.setattr(timeline_build, "_vectors", lambda rows, encoder, embed, vec_dir: ({}, 0))
    monkeypatch.setattr(timeline_build.event_atoms, "build_atoms", lambda *a, **k: [])

    def fake_judged(atoms, judge, max_articles=None):
        stopped = None
        for k in range(pairs):
            try:
                judge((_atom(2 * k + 1),), (_atom(2 * k + 2),))
            except BudgetSpent as e:
                stopped = str(e)
                break
        units = [(_atom(100 + 2 * m), _atom(101 + 2 * m)) for m in range(moments)]
        return Run(units, [], set(), 0, stopped)

    def fake_label(session, claimed_units, by_id, labeller):
        seen["labeller"] = labeller
        seen["results"] = [labeller.label_moment(
            [moment_label.LabelArticle(a.sitemap_id, a.published_at, "SRC", a.headline, a.lead)
             for atom in unit for a in atom.articles], unit[0].articles[0].headline)
            for _, unit in claimed_units]
        return len(claimed_units)

    monkeypatch.setattr(timeline_build, "_judged_moments", fake_judged)
    monkeypatch.setattr(timeline_build, "_persist", lambda session, units, members_of: list(enumerate(units, 1)))
    monkeypatch.setattr(timeline_build, "_label_events", fake_label)
    monkeypatch.setattr(timeline_build, "_freeze", lambda session, day: 0)
    monkeypatch.setattr(timeline_build, "rebuild_entity_events", lambda session: 0)
    monkeypatch.setattr(timeline_build, "_finish", lambda *a, **k: None)

    assert bt.main(["--day", "2026-12-03", "--judge", "--label"]) == 0
    return ledger, judge_p, label_p, seen["results"], seen["labeller"]


def test_ac1_judge_exhausts_the_cap_so_labelling_makes_no_call_and_records_budget_spent(monkeypatch):
    ledger, judge_p, label_p, results, labeller = _night(monkeypatch, pairs=6, moments=3)

    assert judge_p.calls == 4, f"the judge should reach the cap in 4 calls, made {judge_p.calls}"
    assert abs(ledger.timeline_total() - CAP) < 1e-9
    assert labeller.spent >= CAP, f"the labeller saw ${labeller.spent:.4f} spent; the judge spent ${CAP:.4f}"
    assert label_p.calls == 0, f"the labeller made {label_p.calls} model calls after the judge spent the cap"
    assert [r.reason for r in results] == ["budget_spent"] * 3
    assert all(r.refused and not r.called for r in results)


def test_ac2_labelling_stops_once_judge_plus_label_spend_reaches_the_cap(monkeypatch):
    ledger, judge_p, label_p, results, labeller = _night(monkeypatch, pairs=1, moments=6)

    assert judge_p.calls == 1
    assert label_p.calls == 3, (f"judge ${PER_CALL:.4f} + 3 labels reach the ${CAP:.2f} cap; "
                                f"the labeller made {label_p.calls} calls")
    assert ledger.timeline_total() <= CAP + 1e-9, f"the night spent ${ledger.timeline_total():.4f} of ${CAP:.2f}"
    assert [r.called for r in results] == [True] * 3 + [False] * 3
    assert [r.reason for r in results[3:]] == ["budget_spent"] * 3
