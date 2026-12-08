"""Typed links between an article's own entities (SYS-122 #299, ADR-009 decision 5, spec 3b).

`extract_links` sends one already-extracted article at a time, with the numbered list of the
ORGANIZATION/PERSON entities its mentions resolved to, through the shared ExtractionProvider. The reply
names links by list number, so the model cannot invent an entity, and `validate_links` keeps a link only
when its type, numbers, state and evidence all check out. Kept links go to entity_relations
(source='news').

The guards are extract_knowledge's: the peak window, a daily budget of its own
(LINKS_DAILY_COST_LIMIT_USD under `links:<model>` in api_usage_log), a stop after
KNOWLEDGE_MAX_CONSECUTIVE_ERRORS failed calls in a row, and OPS-09: a call that got no response never
counts against the article. A reply that arrived but cannot be used does (SYS-19).

The queue SQL, the prompt, `parse_link_reply` and `validate_links` write nothing, so the pilot (SYS-123)
can use them on its own.
"""
import collections
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, List, Optional, Sequence, Tuple

from sqlalchemy import text

from newscrawler.core.constants import (
    GEMINI_DAILY_CALL_LIMIT,
    KNOWLEDGE_ALLOW_PEAK,
    KNOWLEDGE_BATCH_SIZE,
    KNOWLEDGE_EXTRACT_MAX_ATTEMPTS,
    KNOWLEDGE_MAX_CONSECUTIVE_ERRORS,
    LINKS_DAILY_COST_LIMIT_USD,
    OPENAI_MODEL,
)
from newscrawler.core.extraction_provider import ProviderQuotaExhausted, ProviderTransientError, build_provider
from newscrawler.core.knowledge_extractor import ARTICLE_CHARS, parse_extraction
from newscrawler.core.peak_hours import cost_usd, is_peak, next_off_peak

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Read as "subject <type> object". Board types (director_of, commissioner_of) are not extracted in v1.
LINK_TYPES = ("supplier_of", "customer_of", "contract_with", "lender_to", "jv_partner", "acquires",
              "subsidiary_of", "shareholder_of", "same_group")
LINK_STATES = ("berjalan", "rencana", "berakhir")
ENTITY_TYPES = ("ORGANIZATION", "PERSON")

# Extracted, not yet linked, under the attempt cap, and holding two or more distinct ORGANIZATION/PERSON
# entities. Within an attempt count: finance topics first, then newest (as extract_knowledge, SYS-39).
LINK_QUEUE_SQL = text("""
    SELECT a.articles_id, a.sitemap_id, a.extracted_text, s.posted_at
    FROM articles a
    JOIN sitemaps s ON s.sitemap_id = a.sitemap_id
    WHERE a.knowledge_extracted = 1
      AND NOT a.links_extracted
      AND a.links_extract_attempts < :max_attempts
      AND (SELECT count(DISTINCT m.entity_id)
           FROM entity_mentions m JOIN entities e ON e.entity_id = m.entity_id
           WHERE m.sitemap_id = a.sitemap_id AND e.entity_type IN ('ORGANIZATION', 'PERSON')) >= 2
    ORDER BY a.links_extract_attempts ASC,
             COALESCE(a.topic = ANY(:finance_topics), FALSE) DESC,
             s.posted_at DESC
    LIMIT :batch_size
""")

# The numbered list the prompt shows, in a stable order: list number n is the n-th row.
LINK_ENTITIES_SQL = text("""
    SELECT DISTINCT e.entity_id, e.name
    FROM entity_mentions m JOIN entities e ON e.entity_id = m.entity_id
    WHERE m.sitemap_id = :sitemap_id AND e.entity_type IN ('ORGANIZATION', 'PERSON')
    ORDER BY e.entity_id
""")

_PROMPT_TEMPLATE = (
    "Below are an Indonesian news article and a numbered list of the companies, institutions and people "
    "it names. List every business link between two of them that the article itself states.\n"
    "Return ONLY a JSON object with this exact schema and no other text:\n"
    '{{"links": [{{"subject": number, "relation": "string", "object": number, "state": "string", '
    '"evidence": "string"}}]}}\n'
    "Rules:\n"
    "- subject and object are numbers from the list, never names. Read a link as "
    '"subject <relation> object": "1 supplier_of 2" means 1 supplies 2.\n'
    '- "relation" must be exactly one of: ' + ", ".join(LINK_TYPES) + ".\n"
    '- "state" must be exactly one of: berjalan (in force now), rencana (planned or announced), '
    "berakhir (ended).\n"
    '- "evidence" is the sentence of the article that states the link, copied word for word.\n'
    '- Return {{"links": []}} when the article states no link. A quote by a company\'s CEO is not a link '
    "between companies, and two companies named in the same article are not linked by that alone.\n\n"
    "Entities:\n{entities}\n\n"
    "Article:\n{article_text}"
)


def build_link_prompt(article_text: str, entity_names: Sequence[str]) -> str:
    entities = "\n".join(f"{n}. {name}" for n, name in enumerate(entity_names, start=1))
    return _PROMPT_TEMPLATE.format(entities=entities, article_text=(article_text or "")[:ARTICLE_CHARS])


def normalise_space(value: str) -> str:
    return " ".join((value or "").split())


def evidence_norm(evidence: str) -> str:
    """entity_relations.evidence_norm: casefold, collapsed spaces."""
    return normalise_space(evidence).casefold()


def parse_link_reply(reply: Optional[str]) -> Optional[list]:
    """The reply's list of links, or None for a reply we cannot use (no text, bad JSON, no `links` list)."""
    parsed = parse_extraction(reply)
    links = parsed.get("links") if parsed is not None else None
    return links if isinstance(links, list) else None


def _is_number(value, n_entities: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= n_entities


def validate_links(links: list, n_entities: int, article_text: str) -> Tuple[List[dict], collections.Counter]:
    """The links that pass, as given, and a count of the rest by reason: `type` (not on LINK_TYPES),
    `entity` (a number not on the list), `self` (subject = object), `state` (not on LINK_STATES),
    `evidence` (not in the article after whitespace normalisation), `shape` (not an object)."""
    article = normalise_space(article_text)
    kept, drops = [], collections.Counter()
    for link in links:
        if not isinstance(link, dict):
            drops["shape"] += 1
        elif link.get("relation") not in LINK_TYPES:
            drops["type"] += 1
        elif not (_is_number(link.get("subject"), n_entities) and _is_number(link.get("object"), n_entities)):
            drops["entity"] += 1
        elif link["subject"] == link["object"]:
            drops["self"] += 1
        elif link.get("state") not in LINK_STATES:
            drops["state"] += 1
        elif not (isinstance(link.get("evidence"), str) and normalise_space(link["evidence"])
                  and normalise_space(link["evidence"]) in article):
            drops["evidence"] += 1
        else:
            kept.append(link)
    return kept, drops


class LinkResult(int):
    """The number of articles linked (an int, like ExtractionResult), with what the run spent, kept,
    dropped and why it stopped."""

    def __new__(cls, processed: int = 0, attempted: int = 0, transient_failures: int = 0,
                input_tokens: int = 0, output_tokens: int = 0, cost_usd: float = 0.0, links_kept: int = 0,
                drops: Optional[dict] = None, stopped: Optional[str] = None):
        obj = super().__new__(cls, processed)
        obj.processed = int(processed)
        obj.attempted = attempted
        obj.transient_failures = transient_failures
        obj.input_tokens = input_tokens
        obj.output_tokens = output_tokens
        obj.cost_usd = cost_usd
        obj.links_kept = links_kept
        obj.drops = dict(drops or {})
        obj.stopped = stopped
        return obj

    def note(self) -> str:
        """What crawl_log shows beside the count."""
        dropped = ", ".join(f"{reason}: {n}" for reason, n in sorted(self.drops.items())) or "none"
        return (f"{self.processed}/{self.attempted} articles linked; {self.input_tokens} in / "
                f"{self.output_tokens} out tokens, ${self.cost_usd:.4f}; {self.links_kept} links kept; "
                f"dropped: {dropped}; stopped: {self.stopped}")


@dataclass
class _RunState:
    processed: int = 0
    attempted: int = 0
    transient_failures: int = 0
    first_transient_error: Optional[str] = None
    consecutive_failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    links_kept: int = 0
    drops: collections.Counter = field(default_factory=collections.Counter)
    stopped: Optional[str] = None
    seen: set = field(default_factory=set)


_FROM_CONFIG = object()   # "build the provider from the environment" (None means: none)


class LinkExtractor:
    def __init__(self, knowledge_datasource, provider=_FROM_CONFIG, allow_peak: bool = None,
                 batch_size: int = None, now: Callable[[], datetime] = None):
        """provider: an ExtractionProvider; left out, the configured one (KNOWLEDGE_LLM_PROVIDER).
        None disables the job. `now` is the clock (UTC)."""
        self.ds = knowledge_datasource
        self._provider = build_provider(model=OPENAI_MODEL, reasoning_effort="none") if provider is _FROM_CONFIG else provider
        self.api_name = f"links:{self._provider.name}" if self._provider else None
        self.allow_peak = KNOWLEDGE_ALLOW_PEAK if allow_peak is None else allow_peak
        self.batch_size = batch_size or KNOWLEDGE_BATCH_SIZE
        self._now = now or (lambda: datetime.now(timezone.utc))

    def _stop_reason(self) -> Optional[str]:
        if not self.allow_peak and is_peak(self._now()):
            return (f"peak hours (UTC weekdays 01-04, 06-10; next off-peak "
                    f"{next_off_peak(self._now()):%Y-%m-%d %H:%M} UTC)")
        if self._provider.priced:
            spent = self.ds.get_today_api_usage(self.api_name).cost_usd
            if spent >= LINKS_DAILY_COST_LIMIT_USD:
                return (f"daily cost limit reached (${spent:.2f} of ${LINKS_DAILY_COST_LIMIT_USD:.2f}; "
                        f"LINKS_DAILY_COST_LIMIT_USD)")
        else:
            calls = self.ds.get_today_api_call_count(self.api_name)
            if calls >= GEMINI_DAILY_CALL_LIMIT:
                return f"daily call limit reached ({calls}/{GEMINI_DAILY_CALL_LIMIT}; GEMINI_DAILY_CALL_LIMIT)"
        return None

    def extract_all(self, limit: Optional[int] = None) -> LinkResult:
        """Link queued articles until the queue is empty, `limit` articles were tried, or a stop fires."""
        if not self._provider:
            logger.warning("Skipping link extraction: no extraction provider configured.")
            return LinkResult(stopped="no extraction provider configured")

        run = _RunState()
        while not run.stopped:
            if limit is not None and run.attempted >= limit:
                run.stopped = f"--limit {limit} reached"
                break
            run.stopped = self._stop_reason()
            if run.stopped:
                break
            # A transient failure leaves its article queued (OPS-09); fetch past the ones this run has
            # seen so they cannot end the run while unseen articles wait behind them.
            want = self.batch_size if limit is None else min(self.batch_size, limit - run.attempted)
            articles = [a for a in self.ds.get_articles_pending_links(want + len(run.seen),
                                                                     KNOWLEDGE_EXTRACT_MAX_ATTEMPTS)
                        if a["article_id"] not in run.seen][:want]
            if not articles:
                run.stopped = "queue empty"
                break
            for meta in articles:
                if run.attempted > 0:
                    run.stopped = self._stop_reason()
                if run.stopped:
                    break
                run.seen.add(meta["article_id"])
                run.attempted += 1
                self._link_article(meta, run)
                if run.stopped:
                    break

        result = LinkResult(run.processed, run.attempted, run.transient_failures, run.input_tokens,
                            run.output_tokens, round(run.cost, 6), run.links_kept, run.drops, run.stopped)
        logger.info(f"Link extraction complete: {result.note()}.")
        return result

    def _link_article(self, meta: dict, run: _RunState) -> None:
        article_id = meta["article_id"]
        entities = self.ds.get_link_entities(meta["sitemap_id"])
        peak = is_peak(self._now())
        try:
            completion = self._provider.complete(build_link_prompt(meta["extracted_text"], [n for _, n in entities]))
        except ProviderQuotaExhausted as e:
            run.transient_failures += 1
            run.stopped = f"provider quota exhausted ({e.quota or 'unnamed quota'})"
            logger.warning(f"Stopping link extraction: {run.stopped}.")
            return
        except ProviderTransientError as e:
            # OPS-09: no response, so nothing about this article caused it -- its attempts stay as they are.
            run.transient_failures += 1
            run.consecutive_failures += 1
            run.first_transient_error = run.first_transient_error or f"{type(e).__name__}: {e}"[:200]
            logger.warning(f"Article {article_id}: transient provider failure, attempts untouched: {e}")
            if run.consecutive_failures >= KNOWLEDGE_MAX_CONSECUTIVE_ERRORS:
                run.stopped = f"{run.consecutive_failures} failed calls in a row ({run.first_transient_error})"
                logger.error(f"Stopping link extraction: {run.stopped}.")
            return
        run.consecutive_failures = 0

        call_cost = cost_usd(completion.input_tokens, completion.output_tokens, peak) if self._provider.priced else 0.0
        run.input_tokens += completion.input_tokens
        run.output_tokens += completion.output_tokens
        run.cost += call_cost
        self.ds.increment_api_call_count(self.api_name, input_tokens=completion.input_tokens,
                                         output_tokens=completion.output_tokens, cost_usd=call_cost)

        links = parse_link_reply(completion.text)
        if links is None:
            # SYS-19: a reply we got but cannot use counts, or it is re-sent every run forever.
            self.ds.record_link_failure(article_id, "no usable reply (safety block/parse failure)")
            return
        kept, drops = validate_links(links, len(entities), meta["extracted_text"])
        run.drops.update(drops)
        rows = [{"subject_id": entities[link["subject"] - 1][0], "object_id": entities[link["object"] - 1][0],
                 "relation_type": link["relation"], "state": link["state"], "evidence": link["evidence"],
                 "evidence_norm": evidence_norm(link["evidence"])} for link in kept]
        try:
            self.ds.save_links(article_id, meta["sitemap_id"], rows, self._provider.name)
        except Exception as e:
            logger.error(f"Article {article_id}: saving links failed: {e}")
            self.ds.record_link_failure(article_id, str(e))
            return
        run.processed += 1
        run.links_kept += len(rows)
