"""OPS-53 (#509, ADR-035): the frozen two-family judge panel for semantic quality bars.

Two judges of different model families answer each item under one guide per task. The combination is strict: a
disagreement, an `unsure` or an unparseable answer is the task's failing label. A task's verdicts count only when
the panel agrees with its anchor rows (the owner's labels; a delegate's when the task has none, flagged
`delegate-anchored`; rows built wrong or right by construction count as known labels, flagged
`constructed-anchored`, OPS-57) on >= MIN_AGREEMENT of at least MIN_ANCHORS rows, with Cohen's kappa >= MIN_KAPPA and >=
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
CONSTRUCTED_TAG = "[constructed-anchored]"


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
    min_each: int = 0           # anchor rows needed of each label (OPS-57: 20 spliced and 20 pure moments)
    recall_label: str = ""      # the anchor label the recall term counts, when no anchor carries `failing` (OPS-59)

    @property
    def recalled(self) -> str:
        return self.recall_label or self.failing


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
    failing_n: int = 0          # anchor rows labelled the task's recalled label (its failing label by default)
    failing_found: int = 0      # of those, the ones the panel also gave that label
    constructed_only: bool = False      # no owner row, and every row is constructed (OPS-57)
    label_counts: Tuple[Tuple[str, int], ...] = ()     # anchor rows per label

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


def _article(article: dict) -> str:
    return f"[{article['date']}, {article['source']}] {article['headline']}\n     {article['lead']}"


def _members(item: dict) -> str:
    return "\n".join(f"  {k}. {_article(a)}" for k, a in enumerate(item["members"], 1))


def _event_pair_prompt(guide: str, item: dict) -> str:
    return (f"{guide}\n\n## Judge this pair\nA: {_article(item['a'])}\nB: {_article(item['b'])}\n\n"
            'Answer JSON only: {"label": "same" (one real-world occurrence), "different" or "unsure", '
            '"why": "<= 15 words"}')


def _moment_prompt(guide: str, item: dict) -> str:
    return (f"{guide}\n\n## Judge this moment\nEntity: {item['entity']}\nArticles:\n{_members(item)}\n\n"
            'Answer JSON only: {"label": "pure" (every article reports one occurrence), "mixed" (any article '
            'reports another) or "unsure", "why": "<= 15 words"}')


def _moment_label_prompt(guide: str, item: dict) -> str:
    return (f"{guide}\n\n## Judge this label\nEntity: {item['entity']}\nLabel: {item['label']}\n"
            f"Articles:\n{_members(item)}\n\n"
            'Answer JSON only: {"label": "supported" (the articles state every fact and the label names their '
            'occurrence), "unsupported" or "unsure", "why": "<= 15 words"}')


def _mention_prompt(guide: str, item: dict) -> str:
    m = item["mention"]
    return (f"{guide}\n\n## Judge this mention\nArticle [{item['date']}, {item['source']}] {item['headline']}\n"
            f"{item['text']}\n\nMention:\n  who: {m['who']}\n  what: {m['what']}\n  when: {m['when']}\n"
            f"  role: {m['role']}\n  quote: {m['quote']}\n\n"
            'Answer JSON only: {"label": "real" (an occurrence the article reports, stated correctly), "wrong" or '
            '"unsure", "why": "<= 15 words"}')


def _mention_pair_prompt(guide: str, item: dict) -> str:
    def one(m: dict) -> str:
        return f"who: {m['who']}; what: {m['what']}; when: {m['when']}; quote: {m['quote']}"

    return (f"{guide}\n\n## Judge this pair\nA: {one(item['a'])}\nB: {one(item['b'])}\n\n"
            'Answer JSON only: {"label": "same" (one real-world occurrence), "different" or "unsure", '
            '"why": "<= 15 words"}')


def _ticker_prompt(guide: str, item: dict) -> str:
    return (f"{guide}\n\n## Judge this (article, ticker) pair\n"
            f"Ticker: {item['ticker']} ({item['company']})\n"
            f"Article: {_article(item)}\n\n"
            'Answer JSON only: {"label": "about" (the article is materially about this listed company or its '
            'stock/business), "not_about" (it is not, or only lists/mentions it in passing or as a different '
            'acronym/word) or "unsure", "why": "<= 15 words"}')


BADGE_DEFINITIONS: Dict[str, str] = {
    "DIVIDEN": "Announcement, RUPS/board approval, schedule, or payment of interim/final cash or share dividends by the listed company.",
    "LABA/LK": "Financial results or financial statements (laporan/kinerja keuangan) reporting profit (laba), net loss (rugi bersih), or revenue (pendapatan).",
    "RIGHTS ISSUE/PP": "Equity capital raising via rights issue / HMETD (PMHMETD) or private placement / PMTHMETD (penambahan modal).",
    "SUSPENSI/UMA": "IDX trading-status change on the stock: trading suspension (suspensi/digembok), lifting of suspension (cabut/buka suspensi), or Unusual Market Activity (UMA) notice.",
    "M&A": "Corporate merger, acquisition (akuisisi/caplok), or takeover/change of control (ambil alih/pengambilalihan) involving the listed company.",
}


def _badge_prompt(guide: str, item: dict) -> str:
    badge = item["badge"]
    defn = item.get("badge_definition") or BADGE_DEFINITIONS.get(badge, "")
    return (f"{guide}\n\n## Judge this event badge assignment\n"
            f"Badge: {badge}\n"
            f"Badge definition: {defn}\n"
            f"Ticker: {item['ticker']} ({item['company']})\n"
            f"Article: {_article(item)}\n\n"
            'Answer JSON only: {"label": "correct" (the article genuinely reports an event matching this badge '
            'for the named company), "wrong" (it does not match this badge definition, is a different event, or is '
            'non-material/off-topic) or "unsure", "why": "<= 15 words"}')


def _ticker_story_prompt(guide: str, item: dict) -> str:
    return (f"{guide}\n\n## Judge this pair\nTicker: {item['ticker']} ({item['company']})\n"
            f"A: {_article(item['a'])}\nB: {_article(item['b'])}\n\n"
            'Answer JSON only: {"label": "same" (both report one story about this company: the same event, '
            'announcement or development), "different" (they report different stories) or "unsure", '
            '"why": "<= 15 words"}')


RAIL = Task("rail",("ok", "noise"), "noise", "data/rail_eval/labelling_guide.md", _rail_prompt)
# SYS-225 AC4: a merge of batch 1 is judged by its two names and the headlines each brought
MERGE = Task("merge", ("correct", "wrong"), "wrong", "data/merge_eval/judging_guide.md", _merge_prompt)
# ADR-036's timeline tasks (OPS-57): the safe label of an undecided pair drops it from a silver set
# no anchor is undecided: calling two events `same` is the error, so the recall counts `different` (OPS-59)
EVENT_PAIR = Task("event_pair", ("same", "different"), "undecided", "data/timeline_eval/event_pair_guide.md",
                  _event_pair_prompt, recall_label="different")
MOMENT = Task("moment", ("pure", "mixed"), "mixed", "data/timeline_eval/moment_guide.md", _moment_prompt, min_each=20)
MOMENT_LABEL = Task("moment_label", ("supported", "unsupported"), "unsupported",
                    "data/timeline_eval/moment_label_guide.md", _moment_label_prompt)
# SYS-269: an extractor's event mention is judged against its article; two mentions of one article are a pair
MENTION = Task("mention", ("real", "wrong"), "wrong", "data/timeline_eval/mention_guide.md", _mention_prompt,
               min_each=20)
MENTION_PAIR = Task("mention_pair", ("same", "different"), "undecided", "data/timeline_eval/mention_pair_guide.md",
                    _mention_pair_prompt, recall_label="different")
# SYS-277: ticker-news E1 aboutness task; strict combination falls back to `not_about`
TICKER = Task("ticker", ("about", "not_about"), "not_about", "data/ticker_eval/ticker_guide.md",
              _ticker_prompt, min_each=20)
# SYS-278: ticker-news E1b per-badge precision task; strict combination falls back to `wrong`
BADGE = Task("badge", ("correct", "wrong"), "wrong", "data/ticker_eval/badge_guide.md",
             _badge_prompt, min_each=20)
# SYS-295: ticker-news E4 story grouping; a disagreement is `different`, so no wrong merge is passed
TICKER_STORY = Task("ticker_story", ("same", "different"), "different", "data/ticker_eval/ticker_story_guide.md",
                    _ticker_story_prompt, min_each=20)
TASKS = {t.name: t for t in (RAIL, MERGE, EVENT_PAIR, MOMENT, MOMENT_LABEL, MENTION, MENTION_PAIR, TICKER, BADGE,
                             TICKER_STORY)}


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
    """The panel's agreement and Cohen's kappa on the task's owner anchor rows, or, when no owner row exists, on
    its constructed rows when every row is one (then `constructed_only`), else on all its rows (`delegate_only`)."""
    owner = [a for a in anchors if a.labeller == "owner"]
    constructed = not owner and bool(anchors) and all(a.labeller == "constructed" for a in anchors)
    rows = [a for a in (owner or anchors) if a.item_id in verdicts]
    if not rows:
        return Calibration(0.0, None, 0, not owner and not constructed, constructed_only=constructed)
    pairs = [(verdicts[a.item_id].label, a.label) for a in rows]
    agreement = sum(p == a for p, a in pairs) / len(pairs)
    chance = sum((sum(p == lab for p, _ in pairs) / len(pairs)) * (sum(a == lab for _, a in pairs) / len(pairs))
                 for lab in set(task.labels) | {a for _, a in pairs})
    kappa = None if chance >= 1 else (agreement - chance) / (1 - chance)
    failing = [p for p, a in pairs if a == task.recalled]
    counts = tuple((lab, sum(a == lab for _, a in pairs)) for lab in task.labels)
    return Calibration(agreement, kappa, len(pairs), not owner and not constructed, len(failing),
                       sum(p == task.recalled for p in failing), constructed, counts)


def missing(task: Task, calibration: Calibration) -> Dict[str, int]:
    """The anchor rows each label lacks of the task's `min_each` (OPS-57)."""
    have = dict(calibration.label_counts)
    return {lab: task.min_each - have.get(lab, 0) for lab in task.labels if have.get(lab, 0) < task.min_each}


def missing_text(task: Task, calibration: Calibration) -> str:
    have = dict(calibration.label_counts)
    return "".join(f"; {n} {lab} anchors missing ({have.get(lab, 0)} of >= {task.min_each})"
                   for lab, n in missing(task, calibration).items())


def anchor_tag(calibration: Calibration) -> str:
    if calibration.constructed_only:
        return f" {CONSTRUCTED_TAG}"
    return f" {DELEGATE_TAG}" if calibration.delegate_only else ""


def calibrated(calibration: Calibration, task: Optional[Task] = None) -> bool:
    """Whether the task's verdicts count: the one gate of a scored run and of a prune (SYS-225)."""
    return (calibration.n >= MIN_ANCHORS and calibration.agreement >= MIN_AGREEMENT
            and calibration.kappa is not None and calibration.kappa >= MIN_KAPPA
            and calibration.failing_n >= MIN_FAILING_ANCHORS and calibration.recall >= MIN_FAILING_RECALL
            and not (task and missing(task, calibration)))


def calibration_text(task: Task, calibration: Calibration) -> str:
    return (f"agreement {calibration.agreement:.3f} on {calibration.n} anchor rows, kappa "
            f"{kappa_text(calibration.kappa)}, {task.recalled} found {calibration.failing_found} of "
            f"{calibration.failing_n}, recall {calibration.recall:.3f}")


def report_calibration(task: Task, verdicts: Dict[str, Verdict], anchors: Sequence[Anchor],
                       out: Callable[[str], None] = print) -> Calibration:
    """Print the gate on the combined anchor rows, then the failing-label recall of each source: the delegate's
    rows and each constructed rule (OPS-58), so one rule a judge cannot see is not hidden by the others."""
    calibration = calibrate(task, verdicts, anchors)
    tag = anchor_tag(calibration)
    ok = calibrated(calibration, task)
    out(f"{task.name}: panel {calibration_text(task, calibration)}: "
        f"{'calibrated' if ok else 'uncalibrated (' + GATE_TEXT + missing_text(task, calibration) + ')'}{tag}")
    owner = [a for a in anchors if a.labeller == "owner"]
    groups: Dict[str, list] = {}
    for a in owner or anchors:
        if a.label == task.recalled and a.item_id in verdicts:
            groups.setdefault(f"{a.labeller} {a.rule}".strip(), []).append(verdicts[a.item_id].label == task.recalled)
    for name, found in groups.items():
        out(f"  {name} {task.recalled} found {sum(found)} of {len(found)}, recall {sum(found) / len(found):.3f}{tag}")
    return calibration


def scored_run(task: Task, verdicts: Sequence[Verdict], max_failure: float, calibration: Calibration,
               out: Callable[[str], None] = print) -> Union[Score, str]:
    """The bar's result, or "uncalibrated" when the panel does not agree with the task's anchors."""
    tag = anchor_tag(calibration)
    if not calibrated(calibration, task):
        out(f"{task.name}: uncalibrated: panel {calibration_text(task, calibration)} "
            f"({GATE_TEXT}{missing_text(task, calibration)}){tag}")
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
