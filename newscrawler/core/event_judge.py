"""SYS-260 (#550, ADR-036 build lane 2/5): the timeline's production pair judge.

SYS-252's arm as measured (owner, 2026-11-30): one call over the two branch cards (`card_pair_prompt`, the prompt
SYS-241 R4 validated), one order -- R4 dropped the reverse pass at a 0.003 flip rate -- and an unparseable or
`unsure` answer is `unsure`, which never joins a moment. The card whose medoid article has the lower sitemap_id is
card A, so a pair has one key: (lower, higher, PROMPT_VERSION + a hash of the exact prompt). A grown branch reads a
new card and is asked again; the same cards are never asked twice. One lock per key: two threads asking one key
make one call (SYS-258's same-key race).

Spend: each call is checked against the day's cap before it is made, with the cost of the largest call it can be
(CALL_CEILING_TOKENS in, the provider's output cap out, at the peak price), so total spend never crosses it. A
spent cap raises `event_moments.BudgetSpent`: the night stops and the rest stays split. Usage is logged as
`timeline:<model>` (`eval:<model>` for an evaluation run)."""
import hashlib
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Dict, Optional, Sequence, Tuple

from sqlalchemy import text

from newscrawler.core import event_card, judge_panel
from newscrawler.core.constants import TIMELINE_DAILY_COST_LIMIT_USD
from newscrawler.core.event_moments import BudgetSpent
from newscrawler.core.extraction_provider import ProviderQuotaExhausted, ProviderTransientError
from newscrawler.core.peak_hours import cost_usd, is_peak

logger = logging.getLogger(__name__)

PROMPT_VERSION = "card_v1"
USAGE_PREFIX = "timeline:"
MAX_OUTPUT_TOKENS = 200         # the research judge's cap; the answer is one JSON line
CALL_CEILING_TOKENS = 1000      # two cards render within 2 x event_card.MAX_TOKENS plus ~150 of instructions
RETRIES = 4                     # SYS-252: SumoPod drops connections under parallel calls; backoff 2, 4, 8, 16 s

Key = Tuple[int, int, str]


def card_pair_prompt(card_a: event_card.Card, card_b: event_card.Card) -> str:
    """The branch-card prompt SYS-241 R4 measured (0.000 hard-negative mixing, 0.003 flip rate)."""
    return (
        "Do these two news branches report the SAME real-world occurrence (one event, ruling, visit, announcement, "
        "or incident, possibly from different angles on the same days)?\n"
        "Compare argument by argument: who, what, where, when, and key numbers. "
        "Two separate occurrences of the same entity or topic are different. "
        "Answer unsure if the cards do not settle it (unsure is treated as different).\n\n"
        f"{event_card.render(card_a, 'A')}\n\n{event_card.render(card_b, 'B')}\n\n"
        'Answer JSON only: {"label": "same" | "different" | "unsure", "why": "<= 15 words"}'
    )


def _anchor_id(branch: Sequence[event_card.Atom]) -> int:
    """The sitemap_id of the medoid atom's earliest article: the article the card's headline and lead come from."""
    return min(event_card.medoid(branch).articles, key=lambda a: (a.published_at, a.sitemap_id)).sitemap_id


def pair_key(x: Sequence[event_card.Atom], y: Sequence[event_card.Atom]) -> Tuple[Key, str]:
    """The cache key and the prompt of one pair, card A being the branch whose anchor article is lower."""
    (lo, lo_branch), (hi, hi_branch) = sorted(((_anchor_id(x), x), (_anchor_id(y), y)), key=lambda p: p[0])
    prompt = card_pair_prompt(event_card.build_card(lo_branch), event_card.build_card(hi_branch))
    return (lo, hi, f"{PROMPT_VERSION}:{hashlib.sha1(prompt.encode('utf-8')).hexdigest()[:12]}"), prompt


class MemoryStore:
    """A verdict cache in memory: an evaluation's cold run, or a test."""

    def __init__(self):
        self._rows: Dict[Key, str] = {}

    def get(self, key: Key) -> Optional[str]:
        return self._rows.get(key)

    def put(self, key: Key, verdict: str, model: str) -> None:
        self._rows[key] = verdict


class SQLStore:
    """The verdict cache in `event_pair_verdicts`."""

    def __init__(self, client):
        self.client = client

    def get(self, key: Key) -> Optional[str]:
        with self.client.get_session() as session:
            return session.execute(text(
                "SELECT verdict FROM event_pair_verdicts WHERE a_sitemap_id = :a AND b_sitemap_id = :b "
                "AND prompt_version = :v"), {"a": key[0], "b": key[1], "v": key[2]}).scalar()

    def put(self, key: Key, verdict: str, model: str) -> None:
        with self.client.get_session() as session:
            session.execute(text(
                "INSERT INTO event_pair_verdicts (a_sitemap_id, b_sitemap_id, prompt_version, verdict, model) "
                "VALUES (:a, :b, :v, :verdict, :m) ON CONFLICT DO NOTHING"),
                {"a": key[0], "b": key[1], "v": key[2], "verdict": verdict, "m": model})
            session.commit()


class PairJudge:
    """`judge(x, y)` -> "same" | "different" | "unsure" for two branches (tuples of atoms). `log_usage(model_key,
    input_tokens, output_tokens, usd)`; `spent` is what the day had already spent before this run."""

    def __init__(self, provider, store, log_usage: Callable, cap: float = TIMELINE_DAILY_COST_LIMIT_USD,
                 spent: float = 0.0, usage_prefix: str = USAGE_PREFIX, sleep: Callable[[float], None] = time.sleep):
        self.provider, self.store, self.log_usage = provider, store, log_usage
        self.cap, self.spent, self.usage_prefix, self.sleep = cap, spent, usage_prefix, sleep
        self.calls = 0
        self.ceiling = (cost_usd(CALL_CEILING_TOKENS, MAX_OUTPUT_TOKENS, peak=True, model=provider.name)
                        if provider.priced else 0.0)
        self._reserved = 0.0
        self._guard = threading.Lock()
        self._locks: Dict[Key, threading.Lock] = {}

    def _lock(self, key: Key) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())

    def __call__(self, x: Sequence[event_card.Atom], y: Sequence[event_card.Atom]) -> str:
        key, prompt = pair_key(x, y)
        with self._lock(key):
            cached = self.store.get(key)
            if cached is not None:
                return cached
            with self._guard:
                if self.spent + self._reserved + self.ceiling > self.cap:
                    raise BudgetSpent(f"${self.spent:.4f} spent of ${self.cap:.2f}")
                self._reserved += self.ceiling
            try:
                reply = self._complete(prompt)
            finally:
                with self._guard:
                    self._reserved -= self.ceiling
            usd = (cost_usd(reply.input_tokens, reply.output_tokens, is_peak(datetime.now(timezone.utc)),
                            model=self.provider.name) if self.provider.priced else 0.0)
            verdict = judge_panel.parse_answer(judge_panel.EVENT_PAIR, reply.text) or "unsure"
            with self._guard:
                self.spent += usd
                self.calls += 1
                self.log_usage(f"{self.usage_prefix}{self.provider.name}", reply.input_tokens, reply.output_tokens,
                               usd)
            self.store.put(key, verdict, self.provider.name)
            return verdict

    def _complete(self, prompt: str):
        for attempt in range(RETRIES + 1):
            try:
                return self.provider.complete(prompt)
            except ProviderQuotaExhausted:
                raise
            except ProviderTransientError as e:
                if attempt == RETRIES:
                    raise
                logger.warning(f"timeline judge: {e}; retrying in {2.0 * 2 ** attempt:.0f}s")
                self.sleep(2.0 * 2 ** attempt)


def default_provider():
    """The SumoPod model the research judged with, at the research settings (no thinking, 200 output tokens)."""
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    if not OPENAI_API_KEY:
        raise RuntimeError("the timeline pair judge needs OPENAI_API_KEY (SumoPod); none is configured")
    return OpenAICompatProvider(OPENAI_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL, timeout_s=30,
                                max_tokens=MAX_OUTPUT_TOKENS, reasoning_effort="none")


def for_night(client, provider=None, cap: float = TIMELINE_DAILY_COST_LIMIT_USD) -> PairJudge:
    """The nightly judge: verdicts cached in `event_pair_verdicts`, usage logged as `timeline:<model>`, and the cap
    counted from what the day's earlier timeline runs already spent."""
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    provider = provider or default_provider()
    usage = SQLAlchemyKnowledgeDataSource(client)
    spent = usage.get_today_api_usage(f"{USAGE_PREFIX}{provider.name}").cost_usd
    return PairJudge(provider, SQLStore(client), usage.increment_api_call_count, cap=cap, spent=spent)


def total_spend(session) -> float:
    """Cumulative historical `timeline:*` spend recorded in `api_usage_log` (SYS-263)."""
    return float(session.execute(text(
        "SELECT COALESCE(SUM(cost_usd), 0) FROM api_usage_log WHERE api_name LIKE 'timeline:%'"
    )).scalar() or 0.0)
