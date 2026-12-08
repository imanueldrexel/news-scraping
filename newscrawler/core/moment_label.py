"""SYS-261 (#551, ADR-036 build lane 3/5): moment labels with deterministic by-value pre-check.

One call per changed non-singleton moment (using `glm-5.3-flash`, a different model family from the DeepSeek pair
judge). Every name (`story_words`) and number (`source_check`, compared by value) in the label must appear in the
moment's member articles; a refused or unavailable label falls back to the medoid headline with a named reason.
"""
import hashlib
import json
import logging
import threading
import time
from collections import Counter
from datetime import date, datetime
from typing import Callable, NamedTuple, Optional, Sequence, Tuple

from sqlalchemy import text

from newscrawler.core import judge_panel, source_check, story_words
from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, TIMELINE_DAILY_COST_LIMIT_USD
from newscrawler.core.extraction_provider import OpenAICompatProvider, ProviderQuotaExhausted, ProviderTransientError

logger = logging.getLogger(__name__)

GLM_LABEL_MODEL = "glm-5.3-flash"
USAGE_PREFIX = "timeline:"
MAX_PROMPT_ARTICLES = 6
LEAD_CHARS = 220
RETRIES = 2


class LabelArticle(NamedTuple):
    sitemap_id: int
    published_at: datetime
    source: str
    headline: str
    lead: str


class LabelResult(NamedTuple):
    label: str
    refused: bool
    reason: Optional[str]
    model: Optional[str]
    called: bool


def member_hash(sitemap_ids: Sequence[int]) -> str:
    """Order-independent digest of a moment's member sitemap_ids; a changed set triggers relabelling."""
    key = ",".join(map(str, sorted(set(sitemap_ids))))
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def _roots(word: str) -> set:
    """`story_words.root` of `word`, again of that (di-per-), without -kan, and with the s a meny-/peny- prefix eats."""
    w = word.lower()
    bases = {w, w[:-3]} if w.endswith("kan") and len(w) >= 8 else {w}
    out = {story_words.root(story_words.root(b)) for b in bases} | {story_words.root(b) for b in bases}
    if w.startswith(("meny", "peny")) and len(w) >= 7:
        out.add("s" + w[4:])
    return out


def _root_backed(word: str, source_roots: set) -> bool:
    """True when `word`'s root matches a member root (or differs by one nasal-elided letter)."""
    return any(
        r == s or (min(len(r), len(s)) >= 4 and abs(len(r) - len(s)) == 1 and (r.endswith(s) or s.endswith(r)))
        for r in _roots(word) for s in source_roots
    )


def precheck(label: str, member_texts: Sequence[str]) -> Optional[str]:
    """Every name (`story_words`) and number (`source_check`, by value) in `label` must occur in `member_texts`."""
    if not label or not label.strip():
        return "empty_label"
    source = "\n".join(member_texts)
    bad_num = source_check.unsupported_number(label, source)
    if bad_num is not None:
        return f"unsupported_number:{bad_num}"
    vocab = story_words.vocabulary(source)
    source_roots = {r for w in vocab for r in _roots(w)}
    for name in sorted(story_words.names(label)):
        # A mid-sentence name needs an exact root: one letter off "Andi" is "Sandi", not a nasal elision (SYS-274).
        if name not in vocab and not (_roots(name) & source_roots):
            return f"unsupported_name:{name}"
    for word in sorted(story_words.names("x " + label) - story_words.names(label)):
        if word not in vocab and not _root_backed(word, source_roots):
            return f"unsupported_name:{word}"
    return None


def label_prompt(articles: Sequence[LabelArticle], entity_name: Optional[str] = None) -> str:
    """Prompt for a short Indonesian timeline label anchored on Article 1 (the medoid)."""
    primary = articles[0]
    primary_block = (
        f"  1. [{primary.published_at.strftime('%Y-%m-%d')}, {primary.source}] {primary.headline}\n"
        f"     {' '.join((primary.lead or '').split())[:LEAD_CHARS]}"
    )
    others = "\n".join(
        f"  {k}. [{a.published_at.strftime('%Y-%m-%d')}, {a.source}] {a.headline}\n"
        f"     {' '.join((a.lead or '').split())[:140]}"
        for k, a in enumerate(articles[1:MAX_PROMPT_ARTICLES], 2)
    )
    others_section = f"\nOther articles in this moment (conflict check only):\n{others}\n" if others else "\n"
    about = f" about {entity_name}" if entity_name else ""
    return (
        f"Rewrite Primary article 1 into ONE short, factual Indonesian timeline label (<= 14 words) naming the "
        f"single real-world occurrence{about}.\n"
        "Rules:\n"
        "- Stay anchored on Primary article 1's headline and lead. Strip clickbait, teaser phrases, outlet tags, "
        "and emotional filler, while keeping the exact factual claim and verb strength (never overstate e.g. "
        "do not turn 'belum disetujui' into 'batalkan').\n"
        "- Check the Other articles ONLY for contradictions: if another article gives a different number, date, "
        "or place than Primary article 1 (or a range), OMIT that disputed detail instead of picking one side.\n"
        "- NEVER import or combine extra numbers, dates, locations, or claims from the Other articles into the label.\n"
        "- Use ONLY names, numbers, and facts explicitly stated in the articles; be specific about the event, "
        "not a vague topic.\n\n"
        f"Primary article:\n{primary_block}\n"
        f"{others_section}\n"
        'Answer JSON only: {"label": "<short Indonesian event label>"}'
    )


def extract_label(reply_text: Optional[str]) -> str:
    """Parse the JSON `label` field from the model reply, tolerating prose wrapping around the JSON object."""
    raw = (reply_text or "").strip()
    wrapped = raw[raw.find("{"):raw.rfind("}") + 1] if "{" in raw and "}" in raw else ""
    for cand in (raw, wrapped):
        if not cand:
            continue
        try:
            val = json.loads(cand).get("label")
            if isinstance(val, str) and val.strip():
                return val.strip()
        except (ValueError, AttributeError):
            pass
    return ""


def compute_event_date(dates_iso: Sequence[str]) -> str:
    """Most-mentioned date among members, else average date (ADR-036)."""
    counts = Counter(dates_iso)
    top_n = max(counts.values())
    modes = [d for d, c in counts.items() if c == top_n]
    if len(modes) == 1:
        return modes[0]
    ordinals = sorted(date.fromisoformat(d).toordinal() for d in dates_iso)
    return date.fromordinal(round(sum(ordinals) / len(ordinals))).isoformat()


def check_date_sanity(moments: Sequence[dict]) -> Tuple[int, int]:
    """(valid, total) moments where first_date <= event_date <= last_date and span <= 7 days."""
    valid = 0
    for m in moments:
        try:
            d1 = date.fromisoformat(m["first_date"])
            de = date.fromisoformat(m["event_date"])
            d2 = date.fromisoformat(m["last_date"])
        except (KeyError, ValueError, TypeError):
            continue
        if d1 <= de <= d2 and (d2 - d1).days <= 7:
            valid += 1
    return valid, len(moments)


class MomentLabeller:
    """Generates and pre-checks moment labels under a shared daily cost cap."""

    def __init__(self, provider, log_usage: Callable, cap: float = TIMELINE_DAILY_COST_LIMIT_USD,
                 spent: float = 0.0, usage_prefix: str = USAGE_PREFIX, sleep: Callable[[float], None] = time.sleep):
        self.provider = provider
        self.log_usage = log_usage
        self.cap = cap
        self.spent = spent
        self.usage_prefix = usage_prefix
        self.sleep = sleep
        self.calls = 0
        self._lock = threading.Lock()

    def label_moment(self, articles: Sequence[LabelArticle], medoid_headline: str, *,
                     entity_name: Optional[str] = None, member_texts: Optional[Sequence[str]] = None) -> LabelResult:
        """Label one moment; singletons and refused/errored calls fall back to `medoid_headline`."""
        if len(articles) <= 1:
            return LabelResult(medoid_headline, False, None, None, False)
        with self._lock:
            if self.spent >= self.cap:
                return LabelResult(medoid_headline, True, "budget_spent", None, False)
        prompt = label_prompt(articles, entity_name=entity_name)
        reply = None
        last_err = None
        for attempt in range(RETRIES + 1):
            try:
                reply = self.provider.complete(prompt)
                break
            except ProviderQuotaExhausted:
                return LabelResult(medoid_headline, True, "quota_exhausted", None, False)
            except ProviderTransientError as e:
                last_err = e
                if attempt < RETRIES:
                    self.sleep(2.0 * 2 ** attempt)
            except Exception as e:  # noqa: BLE001 -- refused/error falls back to medoid headline
                last_err = e
                break
        if reply is None:
            return LabelResult(medoid_headline, True, f"error:{type(last_err).__name__}", None, False)
        usd = judge_panel._cost(self.provider.name, reply.input_tokens, reply.output_tokens) if self.provider.priced else 0.0
        with self._lock:
            self.spent += usd
            self.calls += 1
            self.log_usage(f"{self.usage_prefix}{self.provider.name}", reply.input_tokens, reply.output_tokens, usd)
        if reply.cut_at is not None:
            return LabelResult(medoid_headline, True, "reply_cut", self.provider.name, True)
        cand = extract_label(reply.text)
        texts = list(member_texts) if member_texts is not None else [f"{a.headline}. {a.lead}" for a in articles]
        reason = precheck(cand, texts)
        if reason is not None:
            return LabelResult(medoid_headline, True, reason, self.provider.name, True)
        return LabelResult(cand, False, None, self.provider.name, True)


def default_provider():
    """The SumoPod GLM model for moment labels (OPS-56: reasoning_effort='low' with default max_tokens)."""
    if not OPENAI_API_KEY:
        raise RuntimeError("the timeline labeller needs OPENAI_API_KEY (SumoPod); none is configured")
    return OpenAICompatProvider(GLM_LABEL_MODEL, OPENAI_API_KEY, OPENAI_BASE_URL, timeout_s=60, reasoning_effort="low")


def for_night(client, provider=None, cap: float = TIMELINE_DAILY_COST_LIMIT_USD) -> MomentLabeller:
    """Nightly labeller sharing `TIMELINE_DAILY_COST_LIMIT_USD` with the timeline pair judge."""
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    provider = provider or default_provider()
    usage = SQLAlchemyKnowledgeDataSource(client)
    with client.get_session() as session:
        spent = float(session.execute(text(
            "SELECT COALESCE(SUM(cost_usd), 0) FROM api_usage_log "
            "WHERE api_name LIKE 'timeline:%' AND log_date = CURRENT_DATE"
        )).scalar() or 0.0)
    return MomentLabeller(provider, usage.increment_api_call_count, cap=cap, spent=spent)
