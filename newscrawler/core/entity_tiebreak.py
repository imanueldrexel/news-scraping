"""SYS-226 (#498, ADR-034 §4): an LLM judges the entity pairs that keys and rules leave open (batch 1's tie queue).

Only a `same` answer that carries every required field and names the pair's own ids becomes a merge candidate;
`different`, `unsure`, a missing field, an unknown verdict or text that is no JSON go to the owner review file with
the reason. Calls are counted in api_usage_log under kb:<model>. At TIEBREAK_DAILY_COST_LIMIT_USD no further call
is made and the rest of the queue goes to the owner. Nothing here merges: SYS-225's tool does, after the pilot."""
import json
import logging
import os
from datetime import datetime, timezone
from typing import Callable, List, NamedTuple, Optional, Tuple

from newscrawler.core.constants import TIEBREAK_DAILY_COST_LIMIT_USD
from newscrawler.core.extraction_provider import ProviderTransientError
from newscrawler.core.peak_hours import cost_usd, is_peak

logger = logging.getLogger(__name__)

REQUIRED_FIELDS = ("a", "b", "verdict", "reason")
VERDICTS = ("same", "different", "unsure")
HEADLINES = 3       # per entity in the prompt

_PROMPT = (
    "Two entities were extracted from Indonesian news articles. Decide whether they name the same real-world "
    "{kind}.\n\n{a}\n\n{b}\n\n"
    "Answer \"same\" only when either name could stand for the other in every one of these headlines: a body and "
    "its acronym, a party and its short name, one person written two ways. A unit, branch, subsidiary, office or "
    "member of the other is \"different\" (a ministry and one of its directorates, a company and its subsidiary), "
    "and so are two people or bodies that share a name. When the headlines do not settle it, answer \"unsure\".\n"
    "Return ONLY a JSON object and no other text:\n"
    '{{"a": <id of the first entity>, "b": <id of the second entity>, "verdict": "same" | "different" | "unsure", '
    '"reason": "one short sentence"}}'
)
_KIND = {"PERSON": "person", "ORGANIZATION": "organisation"}


class PairEntity(NamedTuple):
    entity_id: int
    name: str
    entity_type: str
    mentions: int
    headlines: List[str]


class Pair(NamedTuple):
    a: PairEntity
    b: PairEntity
    queue_reason: str       # why SYS-224 queued the entity the pair came from (ambiguous / single_word / kind)


class Decision(NamedTuple):
    merge: bool
    reason: str


def build_prompt(pair: Pair) -> str:
    def block(e: PairEntity) -> str:
        lines = "\n".join(f"- {h}" for h in e.headlines[:HEADLINES]) or "- (no headline)"
        return f'Entity id {e.entity_id}: "{e.name}" ({e.mentions} mentions). Headlines:\n{lines}'
    return _PROMPT.format(kind=_KIND.get(pair.a.entity_type, pair.a.entity_type.lower()), a=block(pair.a),
                          b=block(pair.b))


def parse_answer(pair: Pair, text: Optional[str]) -> Decision:
    """A merge candidate only for a complete `same` answer about this pair; otherwise why not."""
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        raw = raw[4:] if raw.startswith("json") else raw
    try:
        answer = json.loads(raw)
    except json.JSONDecodeError:
        return Decision(False, "unparseable: the answer is no JSON")
    if not isinstance(answer, dict):
        return Decision(False, "unparseable: the answer is no JSON object")
    missing = [f for f in REQUIRED_FIELDS if answer.get(f) in (None, "")]
    if missing:
        return Decision(False, "missing field: " + ", ".join(missing))
    if (str(answer["a"]), str(answer["b"])) != (str(pair.a.entity_id), str(pair.b.entity_id)):
        return Decision(False, f"wrong pair: the answer is about {answer['a']} / {answer['b']}")
    verdict = str(answer["verdict"]).strip().lower()
    if verdict not in VERDICTS:
        return Decision(False, f"unparseable: verdict {answer['verdict']!r}")
    return Decision(verdict == "same", f"{verdict}: {answer['reason']}")


def _record(pair: Pair, reason: str, answer: Optional[str] = None) -> dict:
    return {"a": pair.a._asdict(), "b": pair.b._asdict(), "queue_reason": pair.queue_reason, "reason": reason,
            "answer": answer}


class TieBreaker:
    def __init__(self, knowledge_datasource, provider, now: Callable[[], datetime] = None):
        if not provider.priced:
            raise ValueError(f"{provider.name}: the tie-break's cap is in dollars (TIEBREAK_DAILY_COST_LIMIT_USD); "
                             "it needs a priced provider")
        self.ds = knowledge_datasource
        self._provider = provider
        self.api_name = f"kb:{provider.name}"
        self._now = now or (lambda: datetime.now(timezone.utc))

    def _stop_reason(self) -> Optional[str]:
        spent = self.ds.get_today_api_usage(self.api_name).cost_usd
        if spent >= TIEBREAK_DAILY_COST_LIMIT_USD:
            return (f"daily cost limit reached (${spent:.2f} of ${TIEBREAK_DAILY_COST_LIMIT_USD:.2f}; "
                    f"TIEBREAK_DAILY_COST_LIMIT_USD)")
        return None

    def run(self, pairs: List[Pair], out_dir: str) -> Tuple[List[dict], List[dict]]:
        """Judge `pairs` in order; write candidates.jsonl and review.jsonl to `out_dir` and return both."""
        candidates, review = [], []
        stopped = None
        for pair in pairs:
            stopped = stopped or self._stop_reason()
            if stopped:
                review.append(_record(pair, stopped))
                continue
            try:
                completion = self._provider.complete(build_prompt(pair))
            except ProviderTransientError as e:
                review.append(_record(pair, f"no response: {type(e).__name__}: {e}"[:200]))
                continue
            self.ds.increment_api_call_count(self.api_name, completion.input_tokens, completion.output_tokens,
                                             cost_usd(completion.input_tokens, completion.output_tokens,
                                                      is_peak(self._now())))
            decision = parse_answer(pair, completion.text)
            (candidates if decision.merge else review).append(_record(pair, decision.reason, completion.text))
        if stopped:
            logger.warning(f"Tie-break stopped: {stopped}; the rest of the queue is in the review file.")
        os.makedirs(out_dir, exist_ok=True)
        for name, rows in (("candidates.jsonl", candidates), ("review.jsonl", review)):
            with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
                f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        return candidates, review
