"""SYS-225 (#497, ADR-034 §3, §6): merge batch 1 groups the top persons and organisations with their variants by a
shared QID or ticker, or by a deterministic name rule, and the survivor is the member with the most mentions.
A single-word PERSON is never merged globally ("Prabowo" is also Listyo Sigit Prabowo's)."""
import pytest

import newscrawler.core as core
from newscrawler.core.entity_normalizer import EntityNormalizer

_normalize = EntityNormalizer().normalize


def _rules():
    try:
        from newscrawler.core import entity_merge_rules
    except ImportError:
        entity_merge_rules = None
    assert entity_merge_rules is not None, f"SYS-225: {core.__name__}.entity_merge_rules does not exist"
    return entity_merge_rules


def _entity(entity_id, name, mentions, entity_type="ORGANIZATION", ticker=None):
    return _rules().Entity(entity_id, name, _normalize(name), entity_type, ticker, mentions)


def _groups(entities, qids=None):
    """{survivor id: set of member ids} with every entity an anchor of the batch."""
    plan = _rules().build_batch_plan(entities, anchors={e.entity_id for e in entities}, qids=qids or {})
    return {g.survivor.entity_id: {g.survivor.entity_id} | {m.entity_id for m in g.merged} for g in plan}


@pytest.mark.parametrize("case, entities, qids, survivor, members", [
    ("qid", [("Sri Mulyani Indrawati", 500, "PERSON"), ("Sri Mulyani", 900, "PERSON"),
             ("Sri Wahyuni", 300, "PERSON")],
     {1: "Q1", 2: "Q1"}, 2, {1, 2}),
    ("ticker", [("Bank Rakyat Indonesia", 300, "ORGANIZATION", "BBRI"), ("BRI", 100, "ORGANIZATION", "BBRI"),
                ("Bank Negara Indonesia", 200, "ORGANIZATION", "BBNI")],
     {}, 1, {1, 2}),
    ("name (acr)", [("Komisi Pemberantasan Korupsi (KPK)", 1013), ("KPK", 753),
                    ("Komisi Pemberantasan Korupsi", 2664), ("Komisi Yudisial", 400)],
     {}, 3, {1, 2, 3}),
    ("honorific", [("Bapak Joko Widodo", 5, "PERSON"), ("Joko Widodo", 400, "PERSON"),
                   ("Dr. Ir. Joko Widodo", 3, "PERSON"), ("Joko Anwar", 50, "PERSON")],
     {}, 2, {1, 2, 3}),
    ("ri suffix", [("DPR RI", 5602), ("DPR", 3060), ("DPR Republik Indonesia", 20), ("Komisi III DPR RI", 900)],
     {}, 1, {1, 2, 3}),
    ("edit distance", [("Purbaya Yudhi Sadewa", 1955, "PERSON"), ("Purbaya Yudi Sadewa", 8, "PERSON"),
                       ("Purbaya Sadewo", 2, "PERSON")],
     {}, 1, {1, 2}),
])
def test_ac1_keys_and_rules_form_one_group_and_the_survivor_has_most_mentions(case, entities, qids, survivor, members):
    rows = [_entity(i, *e) for i, e in enumerate(entities, start=1)]
    groups = _groups(rows, qids)
    assert groups.get(survivor) == members, f"{case}: groups {groups}"
    assert all(g == members or not (g & members) for g in groups.values()), f"{case}: groups {groups}"


def test_ac2_a_single_word_person_is_in_no_group():
    rows = [_entity(1, "Prabowo", 1614, "PERSON"), _entity(2, "Prabowo Subianto", 20793, "PERSON"),
            _entity(3, "Listyo Sigit Prabowo", 2153, "PERSON"), _entity(4, "Pak Prabowo", 12, "PERSON"),
            _entity(5, "Prabowo Subianto Djojohadikusumo", 40, "PERSON")]
    groups = _groups(rows, qids={2: "Q2107268", 5: "Q2107268"})
    assert groups, "the QID pair should still form a group"
    assert all(1 not in g for g in groups.values()), f"'Prabowo' was grouped: {groups}"


# AC4 (owner, 2026-11-23): `judge_panel.py --task merge --batch B --prune` undoes, on its own, each merge of the batch
# the calibrated panel does not judge correct (a `wrong`, an `unsure` or a split), and nothing while uncalibrated or
# while any merge is unjudged. Fake judges, store and undo; the store-side undo is the integration test's.
import contextlib  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402

from newscrawler.core.extraction_provider import Completion, ProviderTransientError  # noqa: E402
from newscrawler.tools import run_lock  # noqa: E402

PANEL_SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                            "scripts", "judge_panel.py")


def _panel_script():
    spec = importlib.util.spec_from_file_location("judge_panel_script", PANEL_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Judge:
    priced = True

    def __init__(self, name, answers):
        self.name, self.answers = name, answers     # a name in the prompt -> the label, or an exception

    def complete(self, prompt):
        for needle, answer in self.answers.items():
            if f"B (folded into A): {needle} " in prompt:
                if isinstance(answer, Exception):
                    raise answer
                return Completion(json.dumps({"label": answer}), 10, 5)
        return Completion('{"label": "correct"}', 10, 5)


def _item(a, b):
    return {"entity_type": "ORGANIZATION", "a": a, "a_mentions": 1, "a_headlines": ["x"], "b": b, "b_mentions": 1,
            "b_headlines": ["y"]}


class _Client:
    @contextlib.contextmanager
    def get_session(self):
        yield object()


def _prune(monkeypatch, capsys, glm_answers=None, anchor_rows=30, dry_run=False):
    script = _panel_script()
    jp = script.jp
    items, anchors = {}, []
    for i in range(anchor_rows):
        wrong = i < 10      # the calibration floor's 10 failing-label rows (OPS-55)
        items[f"a{i}"] = _item(f"Anchor {i}", f"Anchor variant {i}{' bad' if wrong else ''}")
        anchors.append(jp.Anchor(f"a{i}", "wrong" if wrong else "correct", "delegate"))
    bad = {f"Anchor variant {i} bad": "wrong" for i in range(10)}
    merges = {"1<-2": (11, _item("Polri", "Kepolisian")), "1<-3": (12, _item("Polri", "Polisi RI")),
              "4<-5": (13, _item("Bursa Efek Indonesia", "Bursa Efek Indonesia (BEI)"))}
    undone = []
    fake_me = type("MergeEntities", (), {"_refusal": staticmethod(lambda session: None),
                                         "undo_merges": staticmethod(lambda s, b, ids: undone.append((b, ids)))})
    monkeypatch.setattr(script, "merge_anchors", lambda session: (items, anchors))
    monkeypatch.setattr(script, "batch_merges", lambda session, batch: merges)
    monkeypatch.setattr(script, "cross_merges", lambda session, batch, skip=(): [])
    monkeypatch.setattr(script, "_merge_entities", lambda: fake_me)
    monkeypatch.setattr(run_lock, "RunLock", lambda purpose: contextlib.nullcontext())
    judges = [_Judge("deepseek-v4-flash", dict(bad, Kepolisian="wrong")),
              _Judge("glm-5.3-flash", dict(bad, **(glm_answers or {"Polisi RI": "unsure"})))]
    panel = jp.Panel(jp.MERGE, judges, log_usage=lambda *a: None)
    code = script.prune(panel, _Client(), "batch-x", dry_run)
    return code, undone, capsys.readouterr().out


def test_ac4_each_merge_judged_wrong_or_unsure_is_undone_on_its_own_and_the_counts_print(monkeypatch, capsys):
    code, undone, out = _prune(monkeypatch, capsys)
    assert code == 0
    assert undone == [("batch-x", [11, 12])], "the wrong and the unsure merge are undone, the correct one stays"
    assert "judged 3, kept 1, undid 2" in out
    assert "no remaining merge joins them" in out


def test_ac4_a_dry_run_lists_and_undoes_nothing(monkeypatch, capsys):
    code, undone, out = _prune(monkeypatch, capsys, dry_run=True)
    assert code == 0 and undone == []
    assert "judged 3, kept 1, would undo 2" in out


def test_ac4_an_uncalibrated_task_undoes_nothing(monkeypatch, capsys):
    code, undone, out = _prune(monkeypatch, capsys, anchor_rows=10)
    assert code == 1 and undone == []
    assert "uncalibrated" in out


def test_ac4_an_unjudged_merge_leaves_the_batch_untouched(monkeypatch, capsys):
    code, undone, out = _prune(monkeypatch, capsys, glm_answers={"Polisi RI": ProviderTransientError("timeout")})
    assert code == 2 and undone == []
    assert "incomplete" in out and "nothing undone" in out
