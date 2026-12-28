"""Hybrid retrieval and the answer for the search page (ADR-005, ADR-007).

`retrieve` finds the articles: FAISS (L2 paragraphs) and Postgres full-text,
merged per article, given their headline / link / portal / date / topic from
the database (SYS-92: FAISS metadata is neither the topic nor always the right
date, SYS-91), filtered (SYS-100), scored on both signals (SYS-106), re-ranked,
cut at the relevance floor. A "this week" question prefers the last 7 days (a soft window,
ADR-012) whose articles lead only when they hold the question's subject (ADR-013). A follow-up is first rewritten into a standalone question by one
model call, with a deterministic fallback (`followup`, ADR-010).

`answer` writes the answer through the shared Summarizer (SYS-98) and returns a
state, never an error as text (SYS-94): `ok`, `unavailable` (no provider, a
daily quota, or the page's own daily cap), `failed` (this call failed; retry),
`no_hits` (nothing relevant, so no call is made). Its usage is counted under
`web:<model>` with tokens and dollars, apart from the extraction's budget.
"""
import dataclasses
import itertools
import logging
import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional, Sequence

from sqlalchemy import text

from newscrawler.core import public_safe, safe_log
from newscrawler.web import i18n
from newscrawler.web.i18n import copy
from newscrawler.core.constants import (
    RAG_ANSWER_MAX_TOKENS,
    RAG_ANSWER_TIMEOUT_S,
    RAG_BM25_WEIGHT,
    RAG_DAILY_COST_LIMIT_USD,
    RAG_FILTERED_K,
    RAG_LLM_PROVIDER,
    RAG_MIN_KEYWORD_COVERAGE,
    RAG_MIN_SEMANTIC_SCORE,
    RAG_RECENCY_WEIGHT,
    RAG_REWRITE_MAX_TOKENS,
    RAG_REWRITE_TIMEOUT_S,
    RAG_SEMANTIC_WEIGHT,
    RAG_TOP_K,
)
from newscrawler.core.hippo_graph import (
    HIPPO_GRAPH_PATH,
    HIPPORAG_MIN_BRIDGE_COSINE,
    HIPPORAG_PPR_STEPS,
    HippoGraph,
    hipporag_enabled,
    might_trigger_hipporag,
    rrf_merge,
)
from newscrawler.core.newsletter_copy import outlet
from newscrawler.core.peak_hours import cost_usd, is_peak
from newscrawler.core.summarizer import QuotaExhausted, SummarizerError, build_summarizer
from newscrawler.domain.repositories.chunk_search_repository import SearchFilters
from newscrawler.web import answer as answer_text
from newscrawler.web import abbreviations, followup, glossary, keywords
from newscrawler.web.filters import Filters

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

SEARCH_K = 20               # paragraphs of the keyword half
# SYS-307: paragraph text per statement in `_per_text`. A request over ~8 KB stalls ~44 ms on the Docker
# port forward to Postgres; the quoting and the word bindings need the rest.
PER_TEXT_MAX_BYTES = 6000
# SYS-107 (#277): FAISS paragraphs without a filter. A daily story (gold, rupiah) has hundreds of
# near-identical paragraphs, and the 20 most similar were an arbitrary, often week-old, slice.
SEMANTIC_K = 100
RERANK_POOL_K = 20          # SYS-208: opening-aboutness rerank over the top floor-passing articles
# SYS-105 (#275): a matched paragraph shorter than this is a sign-off, a caption or a credit line,
# never an answer; and a vector of a few words lies near every question (a "hub").
MIN_PARAGRAPH_WORDS = 15
SNIPPET_CHARS = 280
USAGE_PREFIX = "web:"       # api_usage_log key of the page's calls: never the extraction's own key

OK, UNAVAILABLE, FAILED, NO_HITS = "ok", "unavailable", "failed", "no_hits"
SEMANTIC, KEYWORD, BOTH = "semantic", "keyword", "both"     # which retriever found an article
_FROM_CONFIG = object()


@dataclass
class AnswerResult:
    status: str
    text: str = ""                          # the cleaned answer, citations as [n]
    blocks: list = field(default_factory=list)
    unverified: Optional[str] = None        # the first number the cited articles lack
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    graph_paths: list = field(default_factory=list)
    lang: str = "id"                        # SYS-369: the language the answer is written in


def posted_date(value) -> Optional[date]:
    """An int / str yyyymmdd (sitemaps.posted_at) as a date; None when it is not one."""
    try:
        return datetime.strptime(str(value)[:8], "%Y%m%d").date()
    except (TypeError, ValueError):
        return None


def substantial(hits: List[dict]) -> List[dict]:
    """SYS-105: the hits whose matched paragraph is long enough to answer anything."""
    return [h for h in hits if len((h.get("text_content") or "").split()) >= MIN_PARAGRAPH_WORDS]


def recency(d: Optional[date], today: date, horizon: Optional[int] = None) -> float:
    """In [0, 1]. By default a slow fade, 0.1 a week. For a question that asks for recent news
    (SYS-107) it halves at the cue's horizon (keywords.recency_cue: 1 day for "hari ini"), so
    today's report beats last week's near-copy. An undated article sits in the middle."""
    if d is None:
        return 0.5
    days = max(0, (today - d).days)
    return 1.0 / (1 + days / horizon) if horizon else max(0.0, 1.0 - days * 0.1 / 7)


def passes_floor(hit: dict) -> bool:
    """Relevant enough to show: similar enough, or covering most of the question's weighted words
    (ADR-006). Below both, an off-topic question gets nothing rather than its nearest neighbours."""
    return (hit.get("semantic_score", 0.0) >= RAG_MIN_SEMANTIC_SCORE
            or hit.get("keyword_score", 0.0) >= RAG_MIN_KEYWORD_COVERAGE)


def safe_link(link: Optional[str]) -> str:
    """The article URL when it is http(s); '' otherwise (a scraped `javascript:` must not become an href)."""
    link = (link or "").strip()
    return link if link.lower().startswith(("http://", "https://")) else ""


def snippet(hit: dict) -> str:
    body = " ".join((hit.get("text_content") or "").split())
    if len(body) <= SNIPPET_CHARS:
        return body
    cut = body[:SNIPPET_CHARS].rsplit(" ", 1)[0]
    return f"{cut}…"


def card(n: int, hit: dict) -> dict:
    """What the page and the JSON API show for source n. The internal source name is kept only
    as `source` (a filter value), never as display text."""
    d = hit.get("posted_date")
    return {
        "n": n,
        "outlet": outlet(hit.get("source", "")),
        "source": hit.get("source", ""),
        "date": copy.tanggal_kartu(d),
        "posted_date": d.isoformat() if d else None,
        "title": hit.get("title", ""),
        "link": safe_link(hit.get("link")),
        "topic": hit.get("topic"),
        "topic_name": copy.topic_name(hit.get("topic")),
        "snippet": "" if public_safe.is_public_safe() else snippet(hit),     # SYS-359: no body text in public
        "entities": list(hit.get("entities") or ())[:4],
    }


def _no_wait(seconds: float) -> None:
    """The rewrite's summarizer never sleeps on a rate limit: the cards are waiting (ADR-010)."""
    raise SummarizerError(f"rate limited (retry in {seconds:.0f}s); not waiting")


class QueryProcessor:
    rewriter = None     # no rewrite call: every follow-up takes the fallback (ADR-010)

    def __init__(self, faiss_datasource, db_client, summarizer=_FROM_CONFIG, usage=_FROM_CONFIG,
                 rewriter=_FROM_CONFIG, hippo_graph=_FROM_CONFIG, hippo_graph_path: Optional[Path] = None):
        """summarizer: anything with `name`, `priced` and `complete(prompt)` (ADR-005); left out,
        it is built from RAG_LLM_PROVIDER. usage: anything with `increment_api_call_count` and
        `get_today_api_usage` (api_usage_log); left out, the knowledge datasource on this client.
        rewriter: the same kind of object, for a follow-up's one-line rewrite (ADR-010); left out,
        RAG_LLM_PROVIDER's with the rewrite's short timeout, no retry and no wait."""
        self.faiss_ds = faiss_datasource
        self.client = db_client
        self.keyword_df = keywords.DocFrequency(db_client)
        self._hippo_lock = threading.Lock()
        self._hippo_graph: Optional[HippoGraph] = None if hippo_graph is _FROM_CONFIG else hippo_graph
        self._hippo_loaded: bool = hippo_graph is not _FROM_CONFIG
        self._hippo_path: Path = (
            Path(hippo_graph_path)
            if hippo_graph_path is not None
            else Path(os.getenv("HIPPORAG_GRAPH_PATH") or HIPPO_GRAPH_PATH)
        )
        if summarizer is _FROM_CONFIG:
            summarizer = build_summarizer(provider=RAG_LLM_PROVIDER, setting="RAG_LLM_PROVIDER",
                                          timeout_s=RAG_ANSWER_TIMEOUT_S, max_tokens=RAG_ANSWER_MAX_TOKENS)
            if summarizer is None:
                logger.warning(f"RAG_LLM_PROVIDER={RAG_LLM_PROVIDER!r} has no API key: the search page "
                               "shows articles without an AI answer.")
        if usage is _FROM_CONFIG:
            from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (  # noqa: E501
                SQLAlchemyKnowledgeDataSource,
            )
            usage = SQLAlchemyKnowledgeDataSource(db_client)
        if rewriter is _FROM_CONFIG:
            rewriter = build_summarizer(provider=RAG_LLM_PROVIDER, setting="RAG_LLM_PROVIDER",
                                        timeout_s=RAG_REWRITE_TIMEOUT_S, max_tokens=RAG_REWRITE_MAX_TOKENS,
                                        sleep=_no_wait, max_retries=0)
        self.summarizer = summarizer
        self.usage = usage
        self.rewriter = rewriter

    # ── Retrieval ────────────────────────────────────────────────────────────

    def retrieve(self, question: str, filters: Optional[Filters] = None, today: Optional[date] = None,
                 history: Sequence[dict] = ()) -> List[dict]:
        """The relevant articles, best first, at most RAG_TOP_K, each with `n` (1-based). `history` is
        the conversation so far: a follow-up is resolved against its previous questions (ADR-010)."""
        filters = filters or Filters()
        today = today or date.today()
        start = time.monotonic()
        # SYS-303: the port client's per-request state; a FAISS reader has none
        scope = getattr(self.faiss_ds, "request_scope", nullcontext) if self._uses_port_dense() else nullcontext
        with scope() as dense:
            ranked, counts = self.candidates(question, filters, today, history)
            relevant = [h for h in ranked if passes_floor(h)][:RAG_TOP_K]
            # SYS-339 (ADR-052): zero-overhead single-hop bypass; trigger-gated HippoRAG only on multi-hop
            if hipporag_enabled() and might_trigger_hipporag(question):
                relevant = self._hippo_augment(question, relevant, filters, today)
        self._attach_entities(relevant)
        for n, hit in enumerate(relevant, 1):
            hit["n"] = n
        logger.info(f"rag retrieve ms={int((time.monotonic() - start) * 1000)} semantic={counts['semantic']} "
                    f"fts={counts['fts']} articles={len(ranked)} kept={len(relevant)} "
                    f"keyword_only={sum(1 for h in relevant if h.get('origin') == KEYWORD)} "
                    f"recent={counts['recent']} window={counts['window']} followup={bool(history)} "
                    f"rewrite={counts['rewrite']} "
                    f"filters={filters.describe()}{self._dense_tokens(dense)}")
        return relevant

    @staticmethod
    def _dense_tokens(dense) -> str:
        """The end of the `rag retrieve` line (SYS-303): the dense half's state and time; "" for FAISS."""
        if dense is None:
            return ""
        reason = f" dense_reason={dense.reason}" if dense.reason else ""
        return f" dense={dense.status}{reason} dense_ms={dense.dense_ms} dense_calls={dense.dense_calls}"

    def candidates(self, question: str, filters: Filters, today: date, history: Sequence[dict] = ()):
        """Every candidate article, scored on both signals and ranked, before the floor and the cut
        (ADR-007). Returns (ranked hits, {"semantic", "fts", "recent", "window", "rewrite"} for the log).

        SYS-138 (ADR-012, ADR-013): a cue with a window ("pekan ini": 7 days) and no date filter of
        the reader's is retrieved within the window first. The window's articles that may lead
        (`_window_leaders`) come first; when they are fewer than RAG_TOP_K, the unwindowed ranking
        fills the rest."""
        query = self.resolve(question, history)
        cue = keywords.recency_cue(query.cue_text)
        # SYS-369: an English question is searched by its Indonesian words too; an Indonesian one as typed
        kq = self._keyword_query(*(glossary.translate(q) or q for q in query.questions))
        text_ = glossary.with_indonesian(query.text)
        window = self._soft_window(cue, filters)
        if window is None:
            ranked, counts = self._ranked(text_, kq, filters, today, cue)
            counts["window"] = None
        else:
            in_window, counts = self._ranked(text_, kq, window, today, cue)
            leaders = self._window_leaders(kq, in_window)
            if len(leaders) >= RAG_TOP_K:
                rest = in_window
                counts["window"] = f"{window.days}d"
            else:
                rest, counts = self._ranked(text_, kq, filters, today, cue)
                counts["window"] = f"{window.days}d+{len(leaders)}"
            led = {h.get("sitemap_id") for h in leaders}
            ranked = leaders + [h for h in rest if h.get("sitemap_id") not in led]
        counts.update(recent=f"{cue.days}d" if cue else None, rewrite=query.how)
        return ranked, counts

    def _window_leaders(self, kq: Optional["keywords.KeywordQuery"], in_window: List[dict]) -> List[dict]:
        """ADR-013: the window's articles that may lead, best first: past the floor and holding the
        question's subject (`KeywordQuery.subject`). The floor alone let a this-week paragraph
        without a single question word lead (a Primbon piece for 'Danantara pekan ini').

        A keyword hit holds the subject by construction (the FTS rule requires a name, or `need`
        anchors); only semantic-only hits are tested. Without a keyword query there is no subject
        to test and the floor decides. If the test fails, no unchecked paragraph leads."""
        inside = [h for h in in_window if passes_floor(h)]
        unchecked = [h for h in inside if h.get("origin") == SEMANTIC]
        if kq is None or not unchecked:
            return inside
        try:
            held = self._holds_subject_of(kq, unchecked)
        except Exception as e:  # noqa: BLE001 -- the window still leads with its keyword hits
            logger.warning(f"Subject test of the window's hits failed: {safe_log.describe(e)}")
            held = [False] * len(unchecked)
        off_subject = {id(h) for h, ok in zip(unchecked, held) if not ok}
        return [h for h in inside if id(h) not in off_subject]

    def _ranked(self, text_: str, kq: Optional["keywords.KeywordQuery"], filters: Filters, today: date,
                cue: Optional["keywords.RecencyCue"]):
        """Both retrievers under `filters`, merged per article, filtered, scored on both signals and
        ranked. Returns (ranked hits, {"semantic", "fts"})."""
        embedded = abbreviations.expand(text_)     # SYS-207: the keyword query below keeps the original words
        if self._uses_port_dense():
            pushed = self._to_search_filters(filters, today)

            def search(q):
                return substantial(self.faiss_ds.search_l2(q, k=SEMANTIC_K, filters=pushed))
        else:
            def search(q):
                return substantial(self.faiss_ds.search_l2(q, k=RAG_FILTERED_K if filters.active else SEMANTIC_K))
        # SYS-285 (ADR-040): the keyword half runs on its own connection while FAISS searches
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="rag-fts") as pool:
            fts_future = (pool.submit(self._fts_search, kq, SEARCH_K, filters, today, cue is not None)
                          if kq is not None else None)
            # SYS-207: the as-typed hits stay in (replacing them cost IHSG/OJK/KPK cards); best paragraph first
            semantic_hits = search(text_) if embedded != text_ else []
            semantic_hits = sorted(semantic_hits + search(embedded), key=lambda h: h.get("semantic_score", 0.0),
                                   reverse=True)
            if fts_future is not None and self._uses_port_dense():
                self._encode_titles_early(semantic_hits, fts_future)
            fts_hits = substantial(fts_future.result()) if fts_future is not None else []
        merged = self._attach_metadata(self._merge(semantic_hits, fts_hits))
        if filters.active:
            merged = self._apply_filters(merged, filters, today)
        self._complete_scores(text_, kq, merged)
        ranked = self._re_rank(merged, today, cue)
        ranked = self._about_first(text_, kq, ranked)
        return self._names_first(kq, ranked), {"semantic": len(semantic_hits), "fts": len(fts_hits)}

    def _uses_port_dense(self) -> bool:
        return getattr(self.faiss_ds, "pushes_filters", False) is True

    def _encode_titles_early(self, semantic_hits: List[dict], fts_future) -> None:
        """SYS-307: encode the headlines `_about_first` will likely ask for while FTS still runs, on this
        thread, which holds the port's request state. `semantic_hits` are best first: one headline per
        article past the semantic floor (those pass it whatever their keyword score)."""
        seen, titles = set(), {}
        for h in semantic_hits:
            if len(titles) >= RERANK_POOL_K:
                break
            sid = h.get("sitemap_id")
            if sid in seen or h.get("semantic_score", 0.0) < RAG_MIN_SEMANTIC_SCORE:
                continue
            seen.add(sid)
            if h.get("title"):
                titles[h["title"]] = None
        try:
            self.faiss_ds.encode_titles(list(titles), stop=fts_future.done)
        except Exception as e:  # noqa: BLE001 -- opening_similarity encodes them later, as before
            logger.warning(f"Early headline encode failed: {safe_log.describe(e)}")

    @staticmethod
    def _to_search_filters(filters: Filters, today: date) -> Optional[SearchFilters]:
        start, end = filters.bounds(today)
        pushed = SearchFilters(
            posted_from=int(start.strftime("%Y%m%d")) if start else None,
            posted_to=int(end.strftime("%Y%m%d")) if end else None,
            sources=[filters.source] if filters.source else None,
            topics=[filters.topic] if filters.topic else None,
        )
        return None if pushed == SearchFilters() else pushed

    @staticmethod
    def _is_score_list(seq, n: int) -> bool:
        return (
            isinstance(seq, (list, tuple))
            and len(seq) == n
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in seq)
        )

    def _about_first(self, text_: str, kq: Optional["keywords.KeywordQuery"], ranked: List[dict]) -> List[dict]:
        """SYS-208 (ADR-007 addendum): demote passing mentions behind articles whose opening
        (headline or NEWS_L1 lead) is about the question, within the top RERANK_POOL_K
        floor-passing candidates. Fails soft to `ranked` on error."""
        pool_idx = [i for i, h in enumerate(ranked) if passes_floor(h)][:RERANK_POOL_K]
        if len(pool_idx) < 2:
            return ranked
        pool = [ranked[i] for i in pool_idx]
        expanded = abbreviations.expand(text_)
        queries = (text_, expanded) if expanded != text_ else (text_,)
        titles = [h.get("title") or "" for h in pool]
        l1_texts = [h.get("l1_text") or "" for h in pool]
        l1_ids = [h.get("l1_embedding_id") for h in pool]
        try:
            if self._uses_port_dense():
                sem_scores = self.faiss_ds.opening_similarity(queries, titles, l1_texts, l1_ids,
                                                              sitemap_ids=[h.get("sitemap_id") for h in pool])
            else:
                sem_scores = self.faiss_ds.opening_similarity(queries, titles, l1_texts, l1_ids)
        except Exception as e:  # noqa: BLE001 -- keep the weighted-sum ranking on failure
            logger.warning(f"Opening similarity of candidates failed: {safe_log.describe(e)}")
            return ranked
        if not self._is_score_list(sem_scores, len(pool)):
            return ranked
        kw_scores = [0.0] * len(pool)
        if kq is not None and getattr(kq, "words", None):
            try:
                got = self._title_coverage(kq, titles)
                if self._is_score_list(got, len(pool)):
                    kw_scores = got
            except Exception as e:  # noqa: BLE001 -- semantic opening check still applies
                logger.warning(f"Title coverage of candidates failed: {safe_log.describe(e)}")
        about, mention = [], []
        for h, s, k in zip(pool, sem_scores, kw_scores):
            if s >= RAG_MIN_SEMANTIC_SCORE or k >= RAG_MIN_KEYWORD_COVERAGE:
                about.append(h)
            else:
                mention.append(h)
        if not about or not mention:
            return ranked
        out = list(ranked)
        for idx, h in zip(pool_idx, about + mention):
            out[idx] = h
        return out

    def _names_first(self, kq: Optional["keywords.KeywordQuery"], ranked: List[dict]) -> List[dict]:
        """SYS-195 (ADR-013 for the cards): for a question with names, a paragraph holding none of
        them ranks after every one that holds one, however close its vector ('Apa itu Danantara dan
        siapa pemimpin?': three leadership stories, semantic 0.69, above Danantara keyword hits).
        Not dropped: the floor decides what shows. A keyword hit holds a name by construction; only
        semantic-only hits are tested, and if the test fails the ranking stays as it was."""
        unchecked = [h for h in ranked if h.get("origin") == SEMANTIC]
        if kq is None or not kq.names or not unchecked:
            return ranked
        try:
            held = self._holds_subject_of(kq, unchecked)
        except Exception as e:  # noqa: BLE001 -- the ranking stays as the weighted sum made it
            logger.warning(f"Name test of the semantic hits failed: {safe_log.describe(e)}")
            return ranked
        off = {id(h) for h, ok in zip(unchecked, held) if not ok}
        return [h for h in ranked if id(h) not in off] + [h for h in ranked if id(h) in off]

    @staticmethod
    def _soft_window(cue: Optional["keywords.RecencyCue"], filters: Filters) -> Optional[Filters]:
        """SYS-138 (ADR-012): the filters of the cue's window, or None. A reader's own date filter
        (a range chip, a date) always wins over the cue."""
        if cue is None or not cue.window or filters.days or filters.date_from or filters.date_to:
            return None
        return dataclasses.replace(filters, days=cue.window)

    def resolve(self, question: str, history: Sequence[dict] = ()) -> "followup.Retrieval":
        """What this turn is retrieved on (ADR-010): a question without a thread as it is; a follow-up
        rewritten into a standalone question by one call, or by the deterministic fallback. The call
        is counted under `web:<model>` and capped by the page's daily spend, like the answer."""
        previous = followup.previous_questions(history)
        if not previous:
            return followup.alone(question)
        complete = None
        if self.rewriter is not None and not self._over_daily_cap(USAGE_PREFIX + self.rewriter.name, "rewrite"):
            complete = self.rewriter.complete
        rewritten, reply, ms, why = followup.rewrite(complete, question, previous)
        if reply is not None:
            dollars = (cost_usd(reply.input_tokens, reply.output_tokens, is_peak())
                       if self.rewriter.priced else 0.0)
            self._record(USAGE_PREFIX + self.rewriter.name, reply.input_tokens, reply.output_tokens, dollars)
        query = followup.resolve(question, previous, rewritten)
        logger.info(f"rag follow-up rewrite={query.how} ms={ms}"
                    + (f" fallback_because={why!r}" if why else "") + ("" if safe_log.withholding() else f" query={query.text[:200]!r}"))
        return query

    def _keyword_query(self, question: str, *more: str) -> Optional["keywords.KeywordQuery"]:
        """The questions' weighted words (ADR-006), or None: no content word, every word a typo, or
        the df lookup failed (the semantic half still answers). Names are judged per question (SYS-140)."""
        try:
            question_terms = keywords.terms(question, *more)
            if not question_terms:
                return None
            return keywords.KeywordQuery.build(question_terms, self.keyword_df.get([t.word for t in question_terms]))
        except Exception as e:  # noqa: BLE001 -- keyword search is one of two retrievers
            logger.warning(f"Keyword query failed: {safe_log.describe(e)}")
            return None

    _FTS_FILTERS = (
        ("topic", "AND a.topic = :topic"),
        ("source", "AND s.sources = :source"),
        ("from_day", "AND s.posted_at >= :from_day"),
        ("to_day", "AND s.posted_at <= :to_day"),
    )

    def _fts_search(self, kq: "keywords.KeywordQuery", k: int, filters: Filters, today: date,
                    recent: bool = False) -> List[dict]:
        """The paragraphs holding the question's rare words, by IDF-weighted coverage (ADR-006).
        `keyword_score` is that coverage, in [0, 1]."""
        try:
            sql, params = self._fts_sql(kq, k, filters, today, recent)
            with self.client.get_session() as session:
                # SYS-285 (ADR-040): PG 12's JIT compile cost ~145 ms per search and saved nothing
                session.execute(text("SET LOCAL jit = off"))
                # SYS-285: at the 4MB default a common word's bitmap goes lossy (91k rows rechecked, p95 ~500 ms)
                session.execute(text("SET LOCAL work_mem = '64MB'"))
                rows = session.execute(sql, params).fetchall()
            return [{"chunk_id": row.chunk_id, "text_content": row.text_content, "sitemap_id": row.sitemap_id,
                     "embedding_id": row.embedding_id, "keyword_score": float(row.keyword_score),
                     "semantic_score": 0.0} for row in rows]
        except Exception as e:  # noqa: BLE001 -- keyword search is one of two retrievers
            logger.warning(f"FTS search failed: {safe_log.describe(e)}")
            return []

    @staticmethod
    def _word_tests(kq: "keywords.KeywordQuery", vector: str):
        """(coverage SQL, {word: SQL that is 1 when `vector` holds it}, bind parameters). `vector` is a
        fixed SQL expression; every word and weight is a bind parameter."""
        params, has = {}, {}
        for i, w in enumerate(kq.words):
            params[f"t{i}"], params[f"w{i}"] = keywords.lexeme(w), kq.weights[w]
            has[w] = f"({vector} @@ to_tsquery('simple', :t{i}))::int"
        score = " + ".join(f"CAST(:w{i} AS float8) * {has[w]}" for i, w in enumerate(kq.words))
        return score, has, params

    _PRECISE_MAX_TERMS = 20     # a compound tsquery holds at most this many operands per part

    @classmethod
    def _precise_tsquery(cls, kq: "keywords.KeywordQuery") -> str:
        """SYS-307 (V8): the tsquery `WHERE` hands the GIN index, as fixed SQL over the per-word bind
        parameters `:t<i>`. `:anchors` (any anchor) selects every paragraph holding one rare word; the rule
        below keeps only those holding `need` anchors and one name. This asks the index for exactly that:
        an OR of the `need`-subsets of anchors ANDed, then ANDed with an OR of the names. The rows it
        returns are the rule's, so ids and order are unchanged. Past 20 operands (or C(n, need) > 20)
        it falls back to `:anchors`."""
        idx = {w: i for i, w in enumerate(kq.words)}

        def q(w):
            return f"to_tsquery('simple', :t{idx[w]})"
        anchors, names, need = list(kq.anchors), list(kq.names), kq.need
        anchor_expr = "to_tsquery('simple', :anchors)"
        if anchors and need > 1 and len(anchors) >= 2:
            if need > len(anchors):
                if len(anchors) <= cls._PRECISE_MAX_TERMS:
                    anchor_expr = "(" + " && ".join(q(a) for a in anchors) + ")"
            elif math.comb(len(anchors), need) <= cls._PRECISE_MAX_TERMS:
                anchor_expr = "(" + " || ".join(
                    "(" + " && ".join(q(w) for w in combo) + ")"
                    for combo in itertools.combinations(anchors, need)) + ")"
        if names and len(names) <= cls._PRECISE_MAX_TERMS and not (
                need >= 1 and anchors and set(anchors) <= set(names)):
            return f"{anchor_expr} && (" + " || ".join(q(n) for n in names) + ")"
        return anchor_expr

    @classmethod
    def _fts_sql(cls, kq: "keywords.KeywordQuery", k: int, filters: Filters, today: date, recent: bool = False):
        """The keyword query as fixed SQL fragments; every word and weight is a bind parameter.

        Equal coverage is broken by `ts_rank_cd` (ADR-006 measured newest-first there: it let
        off-topic recent paragraphs in). For a question that asks for the latest news (SYS-107)
        the newest of the paragraphs that hold every word come first: a daily story has hundreds
        of them and the rank among them is arbitrary. The paragraph's id comes last (SYS-194 #396):
        without a unique key, tied paragraphs beyond `k` were cut differently on each run, and the
        same question got other cards.

        SYS-307: `ts_rank_cd` is computed only for the rows that can still reach the top `k`: those whose
        `rank()` over the leading keys (coverage, then newest) is <= k. `rank()`, so every row tied at
        place `k` stays in; a row ranked past it has `k` rows ahead whatever its later keys say. The window
        sorts ids and keys only, the paragraphs are joined back after it. Without a recency cue, when
        `WHERE` already requires every word, every match ties and the statement has no window."""
        start_day, end_day = filters.bounds(today)
        score, has, params = cls._word_tests(kq, "c.fts_vector")
        params.update({"k": k, "anchors": " | ".join(keywords.lexeme(w) for w in kq.anchors), "need": kq.need})
        rule = f"AND ({' + '.join(has[w] for w in kq.anchors)}) >= :need"
        if kq.names:
            rule += f" AND ({' + '.join(has[w] for w in kq.names)}) >= 1"
        filter_values = {"topic": filters.topic, "source": filters.source,
                         "from_day": int(start_day.strftime("%Y%m%d")) if start_day else None,
                         "to_day": int(end_day.strftime("%Y%m%d")) if end_day else None}
        # Fixed fragments, chosen by which filters are set; the values are bind parameters only.
        where = " ".join(sql for name, sql in cls._FTS_FILTERS if filter_values[name] is not None)
        params.update({name: v for name, v in filter_values.items() if v is not None})
        join = "LEFT JOIN articles a ON a.sitemap_id = c.sitemap_id" if filters.topic else ""
        card = "c.text_content, c.sitemap_id, c.embedding_id"      # a hit, besides its id and score
        precise = cls._precise_tsquery(kq)
        if precise != "to_tsquery('simple', :anchors)":
            precise = f"({precise})"          # `@@` and `&&` share a precedence: the query is one operand
        matched = f"""FROM chunks c
                    JOIN sitemaps s ON c.sitemap_id = s.sitemap_id
                    {join}
                    WHERE c.fts_vector @@ {precise}
                      AND c.chunk_level = 2
                      {rule}
                      {where}"""
        if not recent and kq.need >= len(kq.anchors) and set(kq.words) <= set(kq.anchors):
            sql = text(f"""
                SELECT c.chunk_id, {card}, ({score}) AS keyword_score
                {matched}
                ORDER BY keyword_score DESC, ts_rank_cd(c.fts_vector, to_tsquery('simple', :anchors)) DESC,
                         c.chunk_id DESC
                LIMIT :k
            """)
            return sql, params
        newest = f", CASE WHEN ({score}) > 0.9999 THEN s.posted_at END AS newest" if recent else ""
        lead = "q.keyword_score DESC" + (", q.newest DESC NULLS LAST" if recent else "")
        order = "w.keyword_score DESC" + (", w.newest DESC NULLS LAST" if recent else "")
        sql = text(f"""
            SELECT w.chunk_id, {card}, w.keyword_score
            FROM (
                SELECT q.*, rank() OVER (ORDER BY {lead}) AS pos
                FROM (
                    SELECT c.chunk_id, ({score}) AS keyword_score{newest}
                    {matched}
                ) q
            ) w
            JOIN chunks c ON c.chunk_id = w.chunk_id
            WHERE w.pos <= :k
            ORDER BY {order}, ts_rank_cd(c.fts_vector, to_tsquery('simple', :anchors)) DESC,
                     w.chunk_id DESC
            LIMIT :k
        """)
        return sql, params

    def _coverage(self, kq: "keywords.KeywordQuery", texts: List[str]) -> List[float]:
        """Each text's IDF-weighted coverage of the question (ADR-006's `keyword_score`), computed by
        the same `to_tsvector('simple', ...)` that `chunks.fts_vector` stores."""
        score, _, params = self._word_tests(kq, "x.v")
        return [float(v) for v in self._per_text(score, params, texts)]

    def _title_coverage(self, kq: "keywords.KeywordQuery", titles: List[str]) -> List[float]:
        """SYS-208: headline IDF-weighted coverage of the question, computed via `_per_text`."""
        score, _, params = self._word_tests(kq, "x.v")
        return [float(v) for v in self._per_text(score, params, titles)]

    def _holds_subject(self, kq: "keywords.KeywordQuery", texts: List[str]) -> List[bool]:
        """Whether each text holds one of the question's subject words (ADR-013), by the same
        tokenization as `_coverage`."""
        expression, params = self._subject_test(kq, "x.v")
        return [bool(v) for v in self._per_text(expression, params, texts)]

    def _subject_test(self, kq: "keywords.KeywordQuery", vector: str):
        """(SQL that is true when `vector` holds one of the question's subject words, bind parameters)."""
        _, has, params = self._word_tests(kq, vector)
        return f"({' + '.join(has[w] for w in kq.subject)}) >= 1", params

    def _coverage_of(self, kq: "keywords.KeywordQuery", hits: List[dict]) -> List[float]:
        """`_coverage` of each hit's paragraph. SYS-307: from the stored `fts_vector` when the hits carry
        their chunk ids, so no text is sent."""
        ids = self._stored_chunk_ids(hits)
        if ids is None:
            return self._coverage(kq, [h.get("text_content") or "" for h in hits])
        score, _, params = self._word_tests(kq, "c.fts_vector")
        return [float(v) for v in self._by_chunk(score, params, ids, hits, lambda texts: self._coverage(kq, texts))]

    def _holds_subject_of(self, kq: "keywords.KeywordQuery", hits: List[dict]) -> List[bool]:
        """`_holds_subject` of each hit's paragraph, by chunk id like `_coverage_of`."""
        ids = self._stored_chunk_ids(hits)
        if ids is None:
            return self._holds_subject(kq, [h.get("text_content") or "" for h in hits])
        expression, params = self._subject_test(kq, "c.fts_vector")
        return [bool(v) for v in self._by_chunk(expression, params, ids, hits,
                                                lambda texts: self._holds_subject(kq, texts))]

    def _stored_chunk_ids(self, hits: List[dict]) -> Optional[List[int]]:
        """The hits' chunk ids when all of them can be scored in `chunks`: port hits, whose paragraph is
        `chunks.text_content`. None for a FAISS reader or a hit without an id."""
        if not self._uses_port_dense():
            return None
        ids = [h.get("chunk_id") for h in hits]
        return ids if all(isinstance(i, int) and not isinstance(i, bool) for i in ids) else None

    def _by_chunk(self, expression: str, params: dict, ids: List[int], hits: List[dict], by_text) -> list:
        """`expression` for each hit's stored chunk; a chunk deleted since the search is scored from the
        hit's text by `by_text`."""
        values = self._per_chunk(expression, params, ids)
        gone = [i for i, v in enumerate(values) if v is None]
        if gone:
            for i, v in zip(gone, by_text([hits[i].get("text_content") or "" for i in gone])):
                values[i] = v
        return values

    def _per_chunk(self, expression: str, params: dict, ids: List[int]) -> list:
        """`expression` (fixed SQL over `c.fts_vector`) for each chunk id, in order; None for an id that
        is not in `chunks`."""
        sql = text(f"""
            SELECT x.i, {expression} AS value
            FROM unnest(CAST(:ids AS bigint[])) WITH ORDINALITY AS x(id, i)
            LEFT JOIN chunks c ON c.chunk_id = x.id
            ORDER BY x.i
        """)
        with self.client.get_session() as session:
            return [row.value for row in session.execute(sql, dict(params, ids=list(ids))).fetchall()]

    def _per_text(self, expression: str, params: dict, texts: List[str]) -> list:
        """`expression` (fixed SQL over `x.v`, each text's `to_tsvector('simple', ...)`) for each text,
        in order. SYS-307: in statements of at most PER_TEXT_MAX_BYTES of text (a longer text alone)."""
        sql = text(f"""
            SELECT x.i, {expression} AS value
            FROM (SELECT u.i, to_tsvector('simple', u.body) AS v
                  FROM unnest(CAST(:texts AS text[])) WITH ORDINALITY AS u(body, i)) AS x
            ORDER BY x.i
        """)
        batches, size = [[]], 0
        for body in texts:
            length = len(body.encode("utf-8"))
            if batches[-1] and size + length > PER_TEXT_MAX_BYTES:
                batches.append([])
                size = 0
            batches[-1].append(body)
            size += length
        with self.client.get_session() as session:
            return [row.value for batch in batches
                    for row in session.execute(sql, dict(params, texts=batch)).fetchall()]

    def _complete_scores(self, text_: str, kq: Optional["keywords.KeywordQuery"], hits: List[dict]) -> None:
        """SYS-106 (#276): an article only one retriever found gets the other signal's score for its
        own paragraph, so the re-rank compares like with like. A missing score used to count as 0:
        a keyword-only hit scored at most 0.40 and never reached the five sources (0 of 95), and a
        FAISS hit the keyword half had not returned lost its words' share. On a failure the
        missing score stays 0, as before."""
        keyword_only = [h for h in hits if h.get("origin") == KEYWORD]
        if keyword_only:
            try:
                texts = [h.get("text_content") or "" for h in keyword_only]
                embedding_ids = [h.get("embedding_id") for h in keyword_only]
                if self._uses_port_dense():
                    scores = self.faiss_ds.similarity(text_, texts, embedding_ids,
                                                      chunk_ids=[h.get("chunk_id") for h in keyword_only])
                else:
                    scores = self.faiss_ds.similarity(text_, texts, embedding_ids)
                for h, s in zip(keyword_only, scores):
                    h["semantic_score"] = s
            except Exception as e:  # noqa: BLE001 -- the hits keep their keyword score
                logger.warning(f"Semantic score of keyword-only hits failed: {safe_log.describe(e)}")
        semantic_only = [h for h in hits if h.get("origin") == SEMANTIC]
        if kq is not None and semantic_only:
            try:
                for h, c in zip(semantic_only, self._coverage_of(kq, semantic_only)):
                    h["keyword_score"] = c
            except Exception as e:  # noqa: BLE001 -- the hits keep their semantic score
                logger.warning(f"Keyword coverage of semantic-only hits failed: {safe_log.describe(e)}")

    @staticmethod
    def _merge(semantic: List[dict], fts: List[dict]) -> List[dict]:
        """One hit per article: its best paragraph from either retriever, both scores, and which
        retriever found it (`origin`: semantic / keyword / both)."""
        combined: dict = {}
        for hit in semantic:
            sid = hit.get("sitemap_id")
            if sid not in combined:
                combined[sid] = dict(hit, origin=SEMANTIC)
                combined[sid].setdefault("keyword_score", 0.0)
            else:
                combined[sid]["semantic_score"] = max(combined[sid].get("semantic_score", 0.0),
                                                      hit.get("semantic_score", 0.0))
        for hit in fts:
            sid = hit.get("sitemap_id")
            if sid not in combined:
                combined[sid] = dict(hit, origin=KEYWORD)
                combined[sid].setdefault("semantic_score", 0.0)
            else:
                combined[sid]["keyword_score"] = max(combined[sid].get("keyword_score", 0.0),
                                                      hit.get("keyword_score", 0.0))
                if combined[sid]["origin"] == SEMANTIC:
                    combined[sid]["origin"] = BOTH
        return list(combined.values())

    def _attach_metadata(self, hits: List[dict]) -> List[dict]:
        """Headline, link, portal, date and topic from the database, and the article's lead (L1).
        A hit whose sitemap has no article is dropped: the article row is what is searchable
        (a leftover vector of a rejected sitemap must not become a source). If the query
        fails, the hits keep the FAISS metadata and have no topic."""
        ids = [h["sitemap_id"] for h in hits if h.get("sitemap_id") is not None]
        if not ids:
            return hits
        sql = text("""
            SELECT s.sitemap_id, s.headline, s.link, s.sources, s.posted_at, a.topic,
                   l1.text_content AS l1_text, l1.embedding_id AS l1_embedding_id
            FROM sitemaps s
            JOIN articles a ON a.sitemap_id = s.sitemap_id
            LEFT JOIN chunks l1 ON l1.sitemap_id = s.sitemap_id AND l1.chunk_level = 1
            WHERE s.sitemap_id = ANY(:ids)
        """)
        try:
            with self.client.get_session() as session:
                rows = {row.sitemap_id: row for row in session.execute(sql, {"ids": ids}).fetchall()}
        except Exception as e:  # noqa: BLE001 -- show the hits with what FAISS knows
            logger.warning(f"Article metadata fetch failed; using the index's metadata: {safe_log.describe(e)}")
            for h in hits:
                h["posted_date"] = posted_date(h.get("posted_at"))
                h.setdefault("topic", None)
            return hits
        out = []
        for h in hits:
            row = rows.get(h.get("sitemap_id"))
            if row is None:
                continue
            h.update(title=row.headline or "", link=row.link or "", source=row.sources or "",
                     posted_at=row.posted_at, posted_date=posted_date(row.posted_at), topic=row.topic,
                     l1_text=row.l1_text or "", l1_embedding_id=getattr(row, "l1_embedding_id", None))
            out.append(h)
        return out

    def _attach_entities(self, hits: List[dict]) -> None:
        """SYS-244: attach up to 4 eligible person/org links to each kept source card."""
        ids = [h["sitemap_id"] for h in hits if h.get("sitemap_id") is not None and "entities" not in h]
        if not ids:
            return
        try:
            from newscrawler.web import entity_pages
            by_sid = entity_pages.article_entities(entity_pages.EntityStore(self.client), ids)
        except Exception as e:  # noqa: BLE001 -- cards still render without entity chips
            logger.warning(f"Source card entities unavailable: {safe_log.describe(e)}")
            return
        for h in hits:
            if "entities" not in h:
                h["entities"] = by_sid.get(h.get("sitemap_id"), [])

    # ── HippoRAG multi-hop subgraph retrieval (SYS-339, ADR-052) ─────────────

    def _get_hippo_graph(self) -> Optional[HippoGraph]:
        """Lazy-load `hippo_graph.npz` on first triggered multi-hop query; returns None if absent."""
        if not hipporag_enabled():
            return None
        if not hasattr(self, "_hippo_loaded"):
            return None
        if not self._hippo_loaded:
            with self._hippo_lock:
                if not self._hippo_loaded:
                    try:
                        self._hippo_graph = HippoGraph.load(self._hippo_path)
                    except Exception as e:  # noqa: BLE001 -- fail soft to baseline retrieval
                        logger.warning(f"HippoGraph load failed ({self._hippo_path}): {safe_log.describe(e)}")
                        self._hippo_graph = None
                    self._hippo_loaded = True
        return self._hippo_graph

    def _hippo_augment(self, question: str, baseline: List[dict], filters: Filters, today: date) -> List[dict]:
        """Run 10-step node-specificity PPR, verify bridge chunks (cosine >= 0.45), and RRF-merge."""
        graph = self._get_hippo_graph()
        if graph is None:
            return baseline
        triggered, seed_ids = graph.should_trigger(question)
        if not triggered or not seed_ids:
            return baseline
        ppr_ranked = graph.ppr(seed_ids, steps=HIPPORAG_PPR_STEPS, top_k=12)
        if not ppr_ranked:
            return baseline
        bridge_ids = [eid for eid, _ in ppr_ranked]
        ppr_score_by_eid = {eid: score for eid, score in ppr_ranked}
        paths = graph.extract_paths(seed_ids, bridge_ids, max_paths=5)

        if self._uses_port_dense():
            verified_bridge = self._hippo_bridge_via_qdrant(question, bridge_ids, ppr_score_by_eid, filters, today)
        else:
            verified_bridge = self._hippo_bridge_via_similarity(question, bridge_ids, ppr_score_by_eid, filters, today)

        if not verified_bridge:
            if paths and baseline:
                baseline[0]["_hippo_paths"] = paths
            return baseline

        merged = rrf_merge(baseline, verified_bridge, top_k=RAG_TOP_K, bridge_weight=1.0)
        if paths and merged:
            merged[0]["_hippo_paths"] = paths
        return merged

    def _hippo_bridge_via_qdrant(self, question: str, bridge_ids: List[int], ppr_score_by_eid: dict,
                                 filters: Filters, today: date) -> List[dict]:
        """Resolve bridge canonical sitemaps from entity_events/event_members and run one batched
        Qdrant search filtered by bridge sitemap_ids (reuses cached query vector, 0 double encoding)."""
        sid_to_ppr = self._fetch_bridge_sitemaps(bridge_ids, ppr_score_by_eid, per_entity=15)
        if not sid_to_ppr:
            return []
        base_sf = self._to_search_filters(filters, today) or SearchFilters()
        bridge_sf = dataclasses.replace(base_sf, sitemap_ids=list(sid_to_ppr.keys()))
        try:
            raw_hits = substantial(self.faiss_ds.search_l2(question, k=25, filters=bridge_sf))
        except Exception as e:  # noqa: BLE001 -- fail soft to baseline retrieval
            logger.warning(f"HippoRAG batched Qdrant bridge search failed: {safe_log.describe(e)}")
            return []

        # Strict ADR-052 bridge cosine gate: keep ONLY bridge chunks with cosine >= 0.45
        verified_by_sid: dict = {}
        for h in raw_hits:
            cos_f = float(h.get("semantic_score", 0.0))
            if cos_f < HIPPORAG_MIN_BRIDGE_COSINE:
                continue
            sid = h.get("sitemap_id")
            if sid is None:
                continue
            ppr_s = float(sid_to_ppr.get(int(sid), 0.0))
            prev = verified_by_sid.get(sid)
            if prev is None or (cos_f, ppr_s) > (prev["semantic_score"], prev["hippo_ppr_score"]):
                cand = dict(h, origin="hippo_bridge", keyword_score=0.0, hippo_ppr_score=ppr_s)
                verified_by_sid[sid] = cand

        if not verified_by_sid:
            return []
        attached = self._attach_metadata(list(verified_by_sid.values()))
        if filters.active:
            attached = self._apply_filters(attached, filters, today)
        return sorted(
            attached,
            key=lambda h: (-(h["semantic_score"] * 0.75 + min(1.0, h.get("hippo_ppr_score", 0.0) * 10.0) * 0.25),
                           -h["semantic_score"],
                           h["sitemap_id"]),
        )

    def _fetch_bridge_sitemaps(self, entity_ids: List[int], ppr_score_by_eid: dict,
                               per_entity: int = 15) -> dict:
        """Fetch canonical sitemap_ids for top PPR bridge entities via entity_events + event_members
        (with fallback to entity_mentions for entities without events), using SET LOCAL jit = off."""
        if not entity_ids:
            return {}
        sql_events = text("""
            SELECT e.entity_id, m.canonical_sitemap_id AS sitemap_id
            FROM unnest(CAST(:entity_ids AS bigint[])) AS e(entity_id)
            CROSS JOIN LATERAL (
                SELECT DISTINCT em.canonical_sitemap_id
                FROM entity_events ee
                JOIN event_members em ON em.event_id = ee.event_id
                WHERE ee.entity_id = e.entity_id AND ee.shown = true
                ORDER BY em.canonical_sitemap_id DESC
                LIMIT :per_entity
            ) m
        """)
        sql_mentions = text("""
            SELECT m.entity_id, m.sitemap_id
            FROM unnest(CAST(:entity_ids AS bigint[])) AS e(entity_id)
            CROSS JOIN LATERAL (
                SELECT em.entity_id, em.sitemap_id
                FROM entity_mentions em
                WHERE em.entity_id = e.entity_id
                ORDER BY em.posted_at DESC NULLS LAST, em.sitemap_id DESC
                LIMIT :per_entity
            ) m
        """)
        sid_to_ppr: dict = {}
        try:
            with self.client.get_session() as session:
                session.execute(text("SET LOCAL jit = off"))
                ev_rows = session.execute(sql_events, {"entity_ids": [int(i) for i in entity_ids],
                                                       "per_entity": int(per_entity)}).fetchall()
                covered_eids = set()
                for row in ev_rows:
                    eid, sid = int(row.entity_id), int(row.sitemap_id)
                    covered_eids.add(eid)
                    score = float(ppr_score_by_eid.get(eid, 0.0))
                    if sid not in sid_to_ppr or score > sid_to_ppr[sid]:
                        sid_to_ppr[sid] = score
                missing_eids = [int(i) for i in entity_ids if int(i) not in covered_eids]
                if missing_eids:
                    m_rows = session.execute(sql_mentions, {"entity_ids": missing_eids,
                                                            "per_entity": min(6, int(per_entity))}).fetchall()
                    for row in m_rows:
                        eid, sid = int(row.entity_id), int(row.sitemap_id)
                        score = float(ppr_score_by_eid.get(eid, 0.0))
                        if sid not in sid_to_ppr or score > sid_to_ppr[sid]:
                            sid_to_ppr[sid] = score
        except Exception as e:  # noqa: BLE001 -- fail soft to baseline retrieval
            logger.warning(f"HippoRAG bridge sitemap fetch failed: {safe_log.describe(e)}")
            return {}
        return sid_to_ppr

    def _hippo_bridge_via_similarity(self, question: str, bridge_ids: List[int], ppr_score_by_eid: dict,
                                     filters: Filters, today: date) -> List[dict]:
        """Fallback bridge verification path for non-port dense readers / unit-test doubles."""
        candidates = self._fetch_bridge_chunks(bridge_ids, filters, today, per_entity=4)
        if not candidates:
            return []
        try:
            texts = [c.get("text_content") or "" for c in candidates]
            emb_ids = [c.get("embedding_id") for c in candidates]
            chunk_ids = [c.get("chunk_id") for c in candidates]
            cosines = self.faiss_ds.similarity(question, texts, emb_ids, chunk_ids=chunk_ids)
        except Exception as e:  # noqa: BLE001 -- fail soft to baseline retrieval
            logger.warning(f"HippoRAG bridge cosine verification failed: {safe_log.describe(e)}")
            return []

        verified_by_sid: dict = {}
        for cand, cos in zip(candidates, cosines):
            cos_f = float(cos)
            if cos_f < HIPPORAG_MIN_BRIDGE_COSINE:
                continue
            sid = cand["sitemap_id"]
            cand["semantic_score"] = cos_f
            cand["hippo_ppr_score"] = float(ppr_score_by_eid.get(cand.get("bridge_entity_id"), 0.0))
            prev = verified_by_sid.get(sid)
            if prev is None or (cos_f, cand["hippo_ppr_score"]) > (prev["semantic_score"], prev["hippo_ppr_score"]):
                verified_by_sid[sid] = cand

        return sorted(
            verified_by_sid.values(),
            key=lambda h: (-(h["semantic_score"] * 0.65 + min(1.0, h["hippo_ppr_score"] * 10.0) * 0.35),
                           -h["semantic_score"],
                           h["sitemap_id"]),
        )

    def _fetch_bridge_chunks(self, entity_ids: List[int], filters: Filters, today: date,
                             per_entity: int = 4) -> List[dict]:
        """Fetch recent substantial L2 chunks mentioning top PPR bridge entities."""
        if not entity_ids:
            return []
        sql = text("""
            SELECT m.entity_id, c.chunk_id, c.sitemap_id, c.text_content, c.embedding_id,
                   s.headline, s.link, s.sources, s.posted_at, a.topic,
                   l1.text_content AS l1_text, l1.embedding_id AS l1_embedding_id
            FROM unnest(CAST(:entity_ids AS bigint[])) AS e(entity_id)
            CROSS JOIN LATERAL (
                SELECT em.entity_id, em.sitemap_id
                FROM entity_mentions em
                WHERE em.entity_id = e.entity_id
                ORDER BY em.posted_at DESC NULLS LAST, em.sitemap_id DESC
                LIMIT :per_entity
            ) m
            JOIN chunks c ON c.sitemap_id = m.sitemap_id AND c.chunk_level = 2 AND c.chunk_index = 0
            JOIN sitemaps s ON s.sitemap_id = m.sitemap_id
            JOIN articles a ON a.sitemap_id = m.sitemap_id
            LEFT JOIN chunks l1 ON l1.sitemap_id = m.sitemap_id AND l1.chunk_level = 1
        """)
        try:
            with self.client.get_session() as session:
                rows = session.execute(sql, {"entity_ids": [int(i) for i in entity_ids],
                                             "per_entity": int(per_entity)}).fetchall()
        except Exception as e:  # noqa: BLE001 -- fail soft to baseline retrieval
            logger.warning(f"HippoRAG bridge chunk fetch failed: {safe_log.describe(e)}")
            return []
        hits: List[dict] = []
        for row in rows:
            body = row.text_content or ""
            if len(body.split()) < MIN_PARAGRAPH_WORDS:
                continue
            hits.append({
                "bridge_entity_id": int(row.entity_id),
                "chunk_id": int(row.chunk_id),
                "sitemap_id": int(row.sitemap_id),
                "text_content": body,
                "embedding_id": getattr(row, "embedding_id", None),
                "title": row.headline or "",
                "link": row.link or "",
                "source": row.sources or "",
                "posted_at": row.posted_at,
                "posted_date": posted_date(row.posted_at),
                "topic": getattr(row, "topic", None),
                "l1_text": getattr(row, "l1_text", None) or "",
                "l1_embedding_id": getattr(row, "l1_embedding_id", None),
                "semantic_score": 0.0,
                "keyword_score": 0.0,
                "origin": "hippo_bridge",
            })
        if filters.active:
            hits = self._apply_filters(hits, filters, today)
        return hits

    @staticmethod
    def _apply_filters(hits: List[dict], filters: Filters, today: date) -> List[dict]:
        start, end = filters.bounds(today)
        out = []
        for h in hits:
            d = h.get("posted_date")
            if (start or end) and d is None:
                continue
            if start and d < start or end and d > end:
                continue
            if filters.topic and h.get("topic") != filters.topic:
                continue
            if filters.source and (h.get("source") or "").upper() != filters.source:
                continue
            out.append(h)
        return out

    @staticmethod
    def _re_rank(hits: List[dict], today: Optional[date] = None,
                 cue: Optional["keywords.RecencyCue"] = None) -> List[dict]:
        """`cue`: the question asks for recent news (SYS-107, ADR-007). Recency then weighs the
        cue's weight and halves at its horizon, but only for an article that is relevant by meaning
        (semantic >= RAG_MIN_SEMANTIC_SCORE). A keyword match alone does not make today's article
        the answer: 'Siapa Menteri Keuangan sekarang?' ranked a rice-aid story first."""
        today = today or date.today()
        for h in hits:
            d = h.get("posted_date") or posted_date(h.get("posted_at"))
            semantic = h.get("semantic_score", 0.0)
            if cue is None:
                fresh = recency(d, today) * RAG_RECENCY_WEIGHT
            else:
                fresh = recency(d, today, cue.days) * cue.weight if semantic >= RAG_MIN_SEMANTIC_SCORE else 0.0
            # keyword_score is the IDF-weighted coverage, already in [0, 1] (ADR-006)
            h["final_score"] = semantic * RAG_SEMANTIC_WEIGHT + h.get("keyword_score", 0.0) * RAG_BM25_WEIGHT + fresh
        return sorted(hits, key=lambda h: h["final_score"], reverse=True)

    # ── Answer ───────────────────────────────────────────────────────────────

    def answer(self, question: str, hits: Sequence[dict], history: Sequence[dict],
               today: Optional[date] = None, lang: Optional[str] = None) -> AnswerResult:
        """`lang` defaults to the page's language (SYS-369; "id" outside a web request)."""
        lang = lang or i18n.current_lang()
        today = today or date.today()
        if not hits:
            return AnswerResult(NO_HITS)
        if self.summarizer is None:
            return AnswerResult(UNAVAILABLE)
        key = USAGE_PREFIX + self.summarizer.name
        if self._over_daily_cap(key):
            return AnswerResult(UNAVAILABLE)

        start = time.monotonic()
        try:
            reply = self.summarizer.complete(answer_text.build_prompt(question, hits, history, today, lang))
        except QuotaExhausted as e:
            logger.warning(f"rag answer unavailable: {self.summarizer.name} daily quota ({e.quota or safe_log.describe(e)})")
            return AnswerResult(UNAVAILABLE)
        except SummarizerError as e:
            logger.warning(f"rag answer failed: {safe_log.describe(e)}")
            return AnswerResult(FAILED)
        except Exception as e:  # noqa: BLE001 -- the reader gets the articles and a retry, never a traceback
            logger.error(f"rag answer failed unexpectedly: {safe_log.describe(e)}\n{safe_log.frames(e)}")
            return AnswerResult(FAILED)

        dollars = cost_usd(reply.input_tokens, reply.output_tokens, is_peak()) if self.summarizer.priced else 0.0
        self._record(key, reply.input_tokens, reply.output_tokens, dollars)
        cleaned = answer_text.clean(reply.text)
        if not cleaned:
            logger.warning(f"rag answer failed: {self.summarizer.name} returned an empty answer")
            return AnswerResult(FAILED, input_tokens=reply.input_tokens, output_tokens=reply.output_tokens,
                                cost_usd=dollars)
        blocks = answer_text.parse(cleaned, len(hits))
        hippo_paths = next((list(h["_hippo_paths"]) for h in hits if h.get("_hippo_paths")), [])
        if hippo_paths:
            path_block = answer_text.format_graph_path_block(hippo_paths)
            if path_block is not None:
                blocks.append(path_block)
        unverified = answer_text.unverified_number(cleaned, hits, answer_text.cited(blocks), today, lang)
        logger.info(f"rag answer status=ok ms={int((time.monotonic() - start) * 1000)} model={self.summarizer.name} "
                    f"tokens={reply.input_tokens}/{reply.output_tokens} cost=${dollars:.5f} "
                    f"words={len(cleaned.split())} unverified={safe_log.value(unverified)}")
        return AnswerResult(OK, cleaned, blocks, unverified, reply.input_tokens, reply.output_tokens, dollars,
                            graph_paths=hippo_paths, lang=lang)

    def _over_daily_cap(self, key: str, what: str = "answer") -> bool:
        try:
            spent = self.usage.get_today_api_usage(key).cost_usd
        except Exception as e:  # noqa: BLE001 -- an unreadable ledger must not hide every answer
            logger.warning(f"Could not read today's {key} spend; answering anyway: {safe_log.describe(e)}")
            return False
        if spent >= RAG_DAILY_COST_LIMIT_USD:
            logger.warning(f"rag {what} unavailable: {key} spent ${spent:.4f} today, "
                           f"RAG_DAILY_COST_LIMIT_USD={RAG_DAILY_COST_LIMIT_USD}")
            return True
        return False

    def _record(self, key: str, input_tokens: int, output_tokens: int, dollars: float) -> None:
        try:
            self.usage.increment_api_call_count(key, input_tokens=input_tokens, output_tokens=output_tokens,
                                                cost_usd=dollars)
        except Exception as e:  # noqa: BLE001 -- accounting must never cost the answer
            logger.warning(f"Could not count the {key} call in api_usage_log: {safe_log.describe(e)}")

    # ── Both, for the JSON API ───────────────────────────────────────────────

    def query(self, question: str, session_history: Sequence[dict], filters: Optional[Filters] = None,
              today: Optional[date] = None, thread: Optional[Sequence[dict]] = None) -> dict:
        """`session_history`: the answered turns (the prompt). `thread`: every question asked in the
        session (retrieval, SYS-104); without it, the answered turns' questions."""
        hits = self.retrieve(question, filters, today, history=session_history if thread is None else thread)
        with i18n.pinned("id"):   # SYS-369: the JSON API is not the page; it answers in Indonesian
            result = self.answer(question, hits, session_history, today)
        with i18n.pinned("id"):   # SYS-344: the JSON API is not the page; its source dates stay Indonesian
            sources = [card(h["n"], h) for h in hits]
        return {
            "question": question,
            "answer_status": result.status,
            "answer": result.text,
            "numbers_unverified": result.unverified is not None,
            "sources": sources,
            "graph_paths": result.graph_paths,
        }
