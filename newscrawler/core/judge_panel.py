"""OPS-53 (#509, ADR-035): the frozen two-family judge panel for semantic quality bars.

Two judges of different model families answer each item under one guide per task. The combination is strict: a
disagreement, an `unsure` or an unparseable answer is the task's failing label. A task's verdicts count only when
the panel agrees with its anchor rows (the owner's labels; a delegate's when the task has none, flagged
`delegate-anchored`) on >= MIN_AGREEMENT of at least MIN_ANCHORS rows, with Cohen's kappa >= MIN_KAPPA and >=
MIN_FAILING_RECALL of at least MIN_FAILING_ANCHORS failing-label rows found (OPS-55: a panel that always answers the
passing label must not calibrate), and a bar passes at the conservative end: the one-sided 95% Wilson upper bound of
the failure rate.
"""
import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Dict, Optional, Sequence, Tuple, Union

from newscrawler.core.extraction_provider import ProviderQuotaExhausted, ProviderTransientError
from newscrawler.core.peak_hours import cost_usd, is_peak


UNSURE = "unsure"
# a judge model's own $ per million (input, output) tokens; any other priced judge is DeepSeek's peak_hours price.
# SumoPod returns no price, so the owner set GLM's rate (OPS-54)
JUDGE_PRICE_PER_M = {"glm-5.3-flash": (0.015, 0.25)}
Z_ONE_SIDED_95 = 1.645
MIN_ANCHORS, MIN_AGREEMENT = 30, 0.90
MIN_KAPPA, MIN_FAILING_ANCHORS, MIN_FAILING_RECALL = 0.60, 10, 0.75
GATE_TEXT = (f"needs agreement >= {MIN_AGREEMENT:.2f} on >= {MIN_ANCHORS}, kappa >= {MIN_KAPPA:.2f}, "
             f"recall >= {MIN_FAILING_RECALL:.2f} on >= {MIN_FAILING_ANCHORS}")
DELEGATE_TAG = "[delegate-anchored]"


class NoAnswer(Exception):
    """A judge gave no answer (network, timeout, 5xx, a per-minute 429) or one cut at its token cap: the item is
    left unjudged, not failed, and nothing is cached, so a rerun asks again (OPS-09: no response is not an unusable
    response; OPS-56: a cut reply is the cap's fault, not the item's)."""


@dataclass(frozen=True)
class Task:
    name: str
    labels: Tuple[str, ...]     # what a judge may answer, besides `unsure`
    failing: str                # the verdict of a disagreement, an `unsure` or an unparseable answer
    guide: str                  # the guide's path, relative to the repo root
    prompt: Callable[[str, dict], str]   # (guide text, item) -> the judge's prompt


@dataclass(frozen=True)
class Verdict:
    label: str
    reason: str


@dataclass(frozen=True)
class Anchor:
    item_id: str
    label: str
    labeller: str               # "owner" | "delegate" | "constructed" (wrong by a key, OPS-58)
    rule: str = ""              # a constructed row's rule (core.merge_anchors.RULES)


@dataclass(frozen=True)
class Calibration:
    agreement: float
    kappa: Optional[float]      # None when both sides use one label only (chance agreement is 1)
    n: int
    delegate_only: bool
    failing_n: int = 0          # anchor rows labelled the task's failing label
    failing_found: int = 0      # of those, the ones the panel also gave the failing label

    @property
    def recall(self) -> float:
        return self.failing_found / self.failing_n if self.failing_n else 0.0


@dataclass(frozen=True)
class Score:
    k: int
    n: int
    rate: float
    bound: float
    passed: bool


def _rail_prompt(guide: str, item: dict) -> str:
    return (f"{guide}\n\n## Judge this entry\nAnchor: {item['anchor']}\nOther: {item['other']}\n"
            f"Shared articles:\n{item['evidence']}\n\n"
            'Answer JSON only: {"label": "ok" (meaningful), "noise" (any hub-noise kind) or "unsure", '
            '"why": "<= 15 words"}')


def _headlines(items) -> str:
    return "\n".join(f"  {k}. {h}" for k, h in enumerate(items, 1)) or "  (none)"


def _merge_prompt(guide: str, item: dict) -> str:
    return (f"{guide}\n\n## Judge this merge\nType: {item['entity_type']}\n"
            f"A (kept): {item['a']} -- {item['a_mentions']} articles. Its newest headlines:\n"
            f"{_headlines(item['a_headlines'])}\n"
            f"B (folded into A): {item['b']} -- {item['b_mentions']} articles. Its newest headlines:\n"
            f"{_headlines(item['b_headlines'])}\n\n"
            'Answer JSON only: {"label": "correct" (A and B are one real-world entity), "wrong" (they are not) or '
            '"unsure", "why": "<= 15 words"}')


RAIL = Task("rail", ("ok", "noise"), "noise", "data/rail_eval/labelling_guide.md", _rail_prompt)
# SYS-225 AC4: a merge of batch 1 is judged by its two names and the headlines each brought
MERGE = Task("merge", ("correct", "wrong"), "wrong", "data/merge_eval/judging_guide.md", _merge_prompt)
TASKS = {RAIL.name: RAIL, MERGE.name: MERGE}


def parse_answer(task: Task, text: Optional[str]) -> Optional[str]:
    """A judge's label, `unsure`, or None when the reply is not one of them."""
    try:
        label = json.loads(text or "").get("label")
    except (ValueError, AttributeError):
        return None
    label = label.strip().lower() if isinstance(label, str) else None
    return label if label in task.labels or label == UNSURE else None


def combine(task: Task, answers: Dict[str, Optional[str]]) -> Verdict:
    """The panel verdict on one item from each judge's parsed answer (None: unparseable)."""
    reason = ", ".join(f"{name}={answer!r}" for name, answer in answers.items())
    labels = set(answers.values())
    if len(labels) == 1 and next(iter(labels)) in task.labels:
        return Verdict(next(iter(labels)), reason)
    return Verdict(task.failing, f"strict: {reason}")


def _cost(model: str, input_tokens: int, output_tokens: int) -> float:
    if model in JUDGE_PRICE_PER_M:
        price_in, price_out = JUDGE_PRICE_PER_M[model]
        return (input_tokens * price_in + output_tokens * price_out) / 1_000_000
    return cost_usd(input_tokens, output_tokens, is_peak(datetime.now(timezone.utc)))


class Panel:
    """Asks every judge, logs each call's usage as `eval:<model>`, and combines the answers. `cache`
    (judge name, item key) -> raw reply keeps a judged item from being judged again."""

    def __init__(self, task: Task, judges: Sequence, log_usage: Callable, guide_text: str = "",
                 cache: Optional[dict] = None, on_answer: Optional[Callable] = None):
        self.task, self.judges, self.log_usage = task, list(judges), log_usage
        self.guide_text, self.cache, self.on_answer = guide_text, {} if cache is None else cache, on_answer
        self.spent, self.unpriced_calls = 0.0, 0

    def _ask(self, judge, key: str, prompt: str) -> Optional[str]:
        if (judge.name, key) in self.cache:
            return self.cache[(judge.name, key)]
        try:
            reply = judge.complete(prompt)
        except ProviderQuotaExhausted:
            raise               # every later call fails too: the run stops, and the cache resumes it
        except ProviderTransientError as e:
            raise NoAnswer(f"{judge.name}: no answer for {key}: {str(e)[:160]}") from e
        usd = _cost(judge.name, reply.input_tokens, reply.output_tokens) if judge.priced else 0.0
        self.spent += usd
        self.unpriced_calls += not judge.priced
        self.log_usage(f"eval:{judge.name}", reply.input_tokens, reply.output_tokens, usd)
        if reply.cut_at is not None:
            raise NoAnswer(f"{judge.name}: reply cut at max_tokens={reply.cut_at} for {key}")
        self.cache[(judge.name, key)] = reply.text
        if self.on_answer:
            self.on_answer(judge.name, key, reply.text)
        return reply.text

    def judge(self, item: dict, key: str = "") -> Verdict:
        prompt = self.task.prompt(self.guide_text, item)
        return combine(self.task, {j.name: parse_answer(self.task, self._ask(j, key or prompt, prompt))
                                   for j in self.judges})


def wilson_upper(k: int, n: int, z: float = Z_ONE_SIDED_95) -> float:
    """The one-sided 95% Wilson upper bound of the rate k/n."""
    p = k / n
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre + spread) / (1 + z * z / n)


def calibrate(task: Task, verdicts: Dict[str, Verdict], anchors: Sequence[Anchor]) -> Calibration:
    """The panel's agreement and Cohen's kappa on the task's owner anchor rows, or on its delegate rows when no
    owner row exists (then `delegate_only`)."""
    owner = [a for a in anchors if a.labeller == "owner"]
    rows = [a for a in (owner or anchors) if a.item_id in verdicts]
    if not rows:
        return Calibration(0.0, None, 0, not owner)
    pairs = [(verdicts[a.item_id].label, a.label) for a in rows]
    agreement = sum(p == a for p, a in pairs) / len(pairs)
    chance = sum((sum(p == lab for p, _ in pairs) / len(pairs)) * (sum(a == lab for _, a in pairs) / len(pairs))
                 for lab in set(task.labels) | {a for _, a in pairs})
    kappa = None if chance >= 1 else (agreement - chance) / (1 - chance)
    failing = [p for p, a in pairs if a == task.failing]
    return Calibration(agreement, kappa, len(pairs), not owner, len(failing), sum(p == task.failing for p in failing))


def calibrated(calibration: Calibration) -> bool:
    """Whether the task's verdicts count: the one gate of a scored run and of a prune (SYS-225)."""
    return (calibration.n >= MIN_ANCHORS and calibration.agreement >= MIN_AGREEMENT
            and calibration.kappa is not None and calibration.kappa >= MIN_KAPPA
            and calibration.failing_n >= MIN_FAILING_ANCHORS and calibration.recall >= MIN_FAILING_RECALL)


def calibration_text(task: Task, calibration: Calibration) -> str:
    return (f"agreement {calibration.agreement:.3f} on {calibration.n} anchor rows, kappa "
            f"{kappa_text(calibration.kappa)}, {task.failing} found {calibration.failing_found} of "
            f"{calibration.failing_n}, recall {calibration.recall:.3f}")


def report_calibration(task: Task, verdicts: Dict[str, Verdict], anchors: Sequence[Anchor],
                       out: Callable[[str], None] = print) -> Calibration:
    """Print the gate on the combined anchor rows, then the failing-label recall of each source: the delegate's
    rows and each constructed rule (OPS-58), so one rule a judge cannot see is not hidden by the others."""
    calibration = calibrate(task, verdicts, anchors)
    tag = f" {DELEGATE_TAG}" if calibration.delegate_only else ""
    ok = calibrated(calibration)
    out(f"{task.name}: panel {calibration_text(task, calibration)}: "
        f"{'calibrated' if ok else 'uncalibrated (' + GATE_TEXT + ')'}{tag}")
    owner = [a for a in anchors if a.labeller == "owner"]
    groups: Dict[str, list] = {}
    for a in owner or anchors:
        if a.label == task.failing and a.item_id in verdicts:
            groups.setdefault(f"{a.labeller} {a.rule}".strip(), []).append(verdicts[a.item_id].label == task.failing)
    for name, found in groups.items():
        out(f"  {name} {task.failing} found {sum(found)} of {len(found)}, recall {sum(found) / len(found):.3f}")
    return calibration


def scored_run(task: Task, verdicts: Sequence[Verdict], max_failure: float, calibration: Calibration,
               out: Callable[[str], None] = print) -> Union[Score, str]:
    """The bar's result, or "uncalibrated" when the panel does not agree with the task's anchors."""
    tag = f" {DELEGATE_TAG}" if calibration.delegate_only else ""
    if not calibrated(calibration):
        out(f"{task.name}: uncalibrated: panel {calibration_text(task, calibration)} ({GATE_TEXT}){tag}")
        return "uncalibrated"
    n = len(verdicts)
    k = sum(v.label == task.failing for v in verdicts)
    rate, bound = k / n, wilson_upper(k, n)
    passed = bound <= max_failure
    out(f"{task.name}: {k} of {n} {task.failing}, rate {rate:.3f}, one-sided 95% Wilson upper bound {bound:.3f}, "
        f"bar {max_failure:.3f}: {'PASS' if passed else 'FAIL'}; panel {calibration_text(task, calibration)}{tag}")
    return Score(k, n, rate, bound, passed)


def kappa_text(kappa: Optional[float]) -> str:
    return "n/a" if kappa is None else f"{kappa:.3f}"
