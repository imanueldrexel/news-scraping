import logging
from datetime import date, datetime, timezone
from typing import Dict, List, NamedTuple, Optional, Tuple

from sqlalchemy import text

from newscrawler.infrastructure.datasource.dataflow.model.entity_model import (
    EntityMentionModel,
    EntityModel,
)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class ApiUsage(NamedTuple):
    """One model's usage today (api_usage_log): answered calls, tokens, dollars."""
    call_count: int
    input_tokens: int
    output_tokens: int
    cost_usd: float


class SQLAlchemyKnowledgeDataSource:
    def __init__(self, client: SQLAlchemyClient):
        self.client = client

    # ── Article loading ──────────────────────────────────────────────────────

    def get_articles_pending_extraction(self, batch_size: int, max_attempts: int = None) -> List[dict]:
        """Returns up to batch_size articles where knowledge_extracted = 0.

        SYS-19: excludes articles that have already failed knowledge_extract_attempts
        times (a poison article -- unparseable response, or a shape that crashes
        _process_extraction -- would otherwise be re-selected by the newest-first
        order every run, burning one Gemini call each time and starving every other
        pending article). Orders by attempts first so a once-failed article sinks
        behind fresh ones instead of being retried ahead of them.

        SYS-39 (#125): within an attempt count, the finance topics come first
        (articles.topic from SYS-37), so a catch-up over the whole backlog never
        leaves ticker and entity lookups waiting behind general news; then newest first.
        """
        if max_attempts is None:
            from newscrawler.core.constants import KNOWLEDGE_EXTRACT_MAX_ATTEMPTS
            max_attempts = KNOWLEDGE_EXTRACT_MAX_ATTEMPTS
        sql = text("""
            SELECT a.articles_id, a.sitemap_id, a.extracted_text,
                   a.writer,
                   s.sources, s.posted_at, s.headline
            FROM articles a
            JOIN sitemaps s ON a.sitemap_id = s.sitemap_id
            WHERE a.knowledge_extracted = 0
              AND a.knowledge_extract_attempts < :max_attempts
            ORDER BY a.knowledge_extract_attempts ASC,
                     COALESCE(a.topic = ANY(:finance_topics), FALSE) DESC,
                     s.posted_at DESC
            LIMIT :batch_size
        """)
        from newscrawler.core.filter_rubric import TOPICS_FINANCE
        with self.client.get_session() as session:
            rows = session.execute(sql, {"batch_size": batch_size, "max_attempts": max_attempts,
                                         "finance_topics": list(TOPICS_FINANCE)}).fetchall()
        return [
            {
                "article_id":     row.articles_id,
                "sitemap_id":     row.sitemap_id,
                "extracted_text": row.extracted_text or "",
                "source":         row.sources or "",
                "posted_at":      row.posted_at,   # int YYYYMMDD
                "headline":       row.headline or "",
            }
            for row in rows
        ]

    def mark_article_extracted(self, article_id: int, session=None) -> None:
        sql = text("""
            UPDATE articles
            SET knowledge_extracted = 1,
                knowledge_extracted_at = NOW()
            WHERE articles_id = :article_id
        """)
        if session is not None:
            session.execute(sql, {"article_id": article_id})
            return
        with self.client.get_session() as session:
            session.execute(sql, {"article_id": article_id})
            session.commit()

    def record_extraction_failure(self, article_id: int, error_msg: str) -> None:
        """SYS-19: increments knowledge_extract_attempts and records the error, on
        its own commit -- this must survive even when the failure is a rolled-back
        transaction from an atomic_extraction_session(), so it is never passed an
        existing session."""
        sql = text("""
            UPDATE articles
            SET knowledge_extract_attempts = knowledge_extract_attempts + 1,
                last_extract_error = :error_msg
            WHERE articles_id = :article_id
        """)
        with self.client.get_session() as session:
            session.execute(sql, {"article_id": article_id, "error_msg": (error_msg or "")[:1000]})
            session.commit()

    def atomic_extraction_session(self):
        """SYS-19: exposes a raw session so KnowledgeExtractor can write every
        entity/mention for one article plus mark_article_extracted in a single
        transaction -- a failure partway through (e.g. a malformed entity) must roll
        back the whole article's writes, not leave some mentions committed while the
        article stays knowledge_extracted=0 (which would double-count them via
        upsert_entity's mention_count += 1 on the next attempt -- SYS-20)."""
        return self.client.get_session()

    # ── Link extraction (SYS-122) ────────────────────────────────────────────

    def get_articles_pending_links(self, batch_size: int, max_attempts: int) -> List[dict]:
        """link_extractor.LINK_QUEUE_SQL: up to batch_size articles waiting for extract_links."""
        from newscrawler.core.filter_rubric import TOPICS_FINANCE
        from newscrawler.core.link_extractor import LINK_QUEUE_SQL
        with self.client.get_session() as session:
            rows = session.execute(LINK_QUEUE_SQL, {"batch_size": batch_size, "max_attempts": max_attempts,
                                                    "finance_topics": list(TOPICS_FINANCE)}).fetchall()
        return [{"article_id": row.articles_id, "sitemap_id": row.sitemap_id,
                 "extracted_text": row.extracted_text or "", "posted_at": row.posted_at} for row in rows]

    def get_link_entities(self, sitemap_id: int) -> List[tuple]:
        """The article's ORGANIZATION/PERSON entities as (entity_id, name), in prompt list order."""
        from newscrawler.core.link_extractor import LINK_ENTITIES_SQL
        with self.client.get_session() as session:
            return [(row.entity_id, row.name)
                    for row in session.execute(LINK_ENTITIES_SQL, {"sitemap_id": sitemap_id}).fetchall()]

    def record_link_failure(self, article_id: int, error_msg: str) -> None:
        """SYS-19's poison-pill count for the link job, on its own commit."""
        sql = text("""
            UPDATE articles
            SET links_extract_attempts = links_extract_attempts + 1,
                last_link_error = :error_msg
            WHERE articles_id = :article_id
        """)
        with self.client.get_session() as session:
            session.execute(sql, {"article_id": article_id, "error_msg": (error_msg or "")[:1000]})
            session.commit()

    def save_links(self, article_id: int, sitemap_id: int, links: List[dict], model: str) -> None:
        """The article's kept links and its links_extracted flag, in one transaction. A link already stored
        for this article (entity_relations_news_uq) is left as it is."""
        insert = text("""
            INSERT INTO entity_relations (subject_id, object_id, relation_type, source, state, sitemap_id,
                                          evidence, evidence_norm, model)
            VALUES (:subject_id, :object_id, :relation_type, 'news', :state, :sitemap_id,
                    :evidence, :evidence_norm, :model)
            ON CONFLICT (subject_id, object_id, relation_type, sitemap_id) WHERE source = 'news' DO NOTHING
        """)
        with self.client.get_session() as session:
            for link in links:
                session.execute(insert, {**link, "sitemap_id": sitemap_id, "model": model})
            session.execute(text("UPDATE articles SET links_extracted = true WHERE articles_id = :a"),
                            {"a": article_id})
            session.commit()

    # ── Entity persistence ───────────────────────────────────────────────────

    def upsert_entity(self, model: EntityModel, session=None) -> int:
        """Insert the entity if it is new; always returns the entity_id. Pass an
        existing session (from atomic_extraction_session()) to make this part of
        a larger transaction instead of committing on its own.

        SYS-20 (#41): this no longer touches mention_count or the seen-dates. An
        entity is not a mention: an alias hit never reached this method, a name
        listed twice in one article reached it twice, and a seeded entity counted
        a mention on the day it was seeded. insert_entity_mention maintains all
        three, from the mention rows it actually inserts. The DO UPDATE is there
        only so RETURNING gives the id of an existing row."""
        sql = text("""
            INSERT INTO entities
                (name, normalized_name, entity_type, subtype, ticker,
                 first_seen_at, last_seen_at, mention_count, created_at, updated_at)
            VALUES
                (:name, :normalized_name, :entity_type, :subtype, :ticker,
                 NULL, NULL, 0, NOW(), NOW())
            ON CONFLICT (normalized_name, entity_type)
            DO UPDATE SET updated_at = NOW()
            RETURNING entity_id
        """)
        params = {
            "name":            model.name,
            "normalized_name": model.normalized_name,
            "entity_type":     model.entity_type,
            "subtype":         model.subtype,
            "ticker":          model.ticker,
        }
        if session is not None:
            return session.execute(sql, params).fetchone().entity_id
        with self.client.get_session() as session:
            row = session.execute(sql, params).fetchone()
            session.commit()
        return row.entity_id

    def insert_entity_mention(self, model: EntityMentionModel, session=None) -> None:
        """SYS-20 (#41): the mention and the entity's counters move together, in
        one statement. The entity is updated only when a mention row was really
        inserted, so a duplicate in one article or a retried article counts
        once; the dates move outwards only (LEAST/GREATEST skip NULL), so an
        older article processed after a newer one cannot move last_seen_at
        back."""
        sql = text("""
            WITH ins AS (
                INSERT INTO entity_mentions
                    (entity_id, sitemap_id, article_id, chunk_id,
                     context_snippet, event_type, role_text, posted_at, source, created_at)
                VALUES
                    (:entity_id, :sitemap_id, :article_id, :chunk_id,
                     :context_snippet, :event_type, :role_text, :posted_at, :source, NOW())
                ON CONFLICT (entity_id, sitemap_id) DO NOTHING
                RETURNING entity_id, posted_at
            )
            UPDATE entities e SET
                mention_count = e.mention_count + 1,
                first_seen_at = LEAST(e.first_seen_at, ins.posted_at),
                last_seen_at  = GREATEST(e.last_seen_at, ins.posted_at),
                updated_at    = NOW()
            FROM ins
            WHERE e.entity_id = ins.entity_id
        """)
        params = {
            "entity_id":       model.entity_id,
            "sitemap_id":      model.sitemap_id,
            "article_id":      model.article_id,
            "chunk_id":        model.chunk_id,
            "context_snippet": model.context_snippet,
            "event_type":      model.event_type,
            "role_text":       model.role_text,
            "posted_at":       model.posted_at,
            "source":          model.source,
        }
        if session is not None:
            session.execute(sql, params)
            return
        with self.client.get_session() as session:
            session.execute(sql, params)
            session.commit()

    def insert_alias(self, alias_name: str, normalized_alias: str, entity_id: int) -> None:
        sql = text("""
            INSERT INTO entity_aliases (alias_name, normalized_alias, entity_id)
            VALUES (:alias_name, :normalized_alias, :entity_id)
            ON CONFLICT (normalized_alias) DO NOTHING
        """)
        with self.client.get_session() as session:
            session.execute(sql, {
                "alias_name":       alias_name,
                "normalized_alias": normalized_alias,
                "entity_id":        entity_id,
            })
            session.commit()

    # ── Alias map ────────────────────────────────────────────────────────────

    def load_alias_map(self) -> Dict[Tuple[str, str], int]:
        """Returns {(entity_type, normalized_alias): entity_id} for all known aliases (SYS-388: an alias of an
        organisation says nothing about a place or a person of the same name)."""
        sql = text("SELECT a.normalized_alias, a.entity_id, e.entity_type FROM entity_aliases a "
                   "JOIN entities e ON e.entity_id = a.entity_id")
        with self.client.get_session() as session:
            rows = session.execute(sql).fetchall()
        return {(row.entity_type, row.normalized_alias): row.entity_id for row in rows}

    def load_listed_anchors(self) -> Dict[str, str]:
        """SYS-119: {normalised alias: ticker} of the listed companies (what `resolve` reads)."""
        sql = text("SELECT normalized_alias, ticker FROM listed_company_aliases")
        with self.client.get_session() as session:
            return {row.normalized_alias: row.ticker for row in session.execute(sql).fetchall()}

    def load_ticker_entities(self) -> Dict[str, int]:
        """SYS-119: {ticker: entity_id} of the organisation holding it (the most-mentioned while SYS-117 has
        not merged the duplicates)."""
        sql = text("""
            SELECT DISTINCT ON (ticker) ticker, entity_id FROM entities
            WHERE entity_type = 'ORGANIZATION' AND ticker IS NOT NULL
            ORDER BY ticker, mention_count DESC, entity_id
        """)
        with self.client.get_session() as session:
            return {row.ticker: row.entity_id for row in session.execute(sql).fetchall()}

    def load_organization_names(self) -> list:
        """SYS-119: (entity_id, name) of every organisation, most mentioned first, then oldest (SYS-388)."""
        sql = text("SELECT entity_id, name FROM entities WHERE entity_type = 'ORGANIZATION' "
                   "ORDER BY mention_count DESC, entity_id ASC")
        with self.client.get_session() as session:
            return [(row.entity_id, row.name) for row in session.execute(sql).fetchall()]

    def attach_ticker(self, entity_id: int, ticker: str, session=None) -> bool:
        """SYS-388: give an entity the ticker its name earned, only if it has none and no other entity holds it.
        The change is logged in entity_ticker_removals (old_ticker '', batch ingest-YYYYMMDD), so
        `merge_entities.py --undo-batch` takes it back. True when written."""
        sql = text("""
            WITH upd AS (
                UPDATE entities SET ticker = :ticker, updated_at = NOW()
                WHERE entity_id = :entity_id AND ticker IS NULL
                  AND NOT EXISTS (SELECT 1 FROM entities WHERE ticker = :ticker)
                RETURNING entity_id
            )
            INSERT INTO entity_ticker_removals (entity_id, batch_id, old_ticker)
            SELECT entity_id, :batch_id, '' FROM upd
            RETURNING entity_id
        """)
        params = {"entity_id": entity_id, "ticker": ticker,
                  "batch_id": "ingest-" + datetime.now(timezone.utc).strftime("%Y%m%d")}
        if session is not None:
            return session.execute(sql, params).fetchone() is not None
        with self.client.get_session() as session:
            attached = session.execute(sql, params).fetchone() is not None
            session.commit()
        return attached

    # ── API usage counter ────────────────────────────────────────────────────

    def get_today_api_call_count(self, api_name: str) -> int:
        sql = text("""
            SELECT call_count FROM api_usage_log
            WHERE log_date = CURRENT_DATE AND api_name = :api_name
        """)
        with self.client.get_session() as session:
            row = session.execute(sql, {"api_name": api_name}).fetchone()
        return row.call_count if row else 0

    def get_today_api_usage(self, api_name: str) -> ApiUsage:
        """SYS-39: today's calls, tokens and dollars for one model (zeros when none)."""
        sql = text("""
            SELECT call_count, input_tokens, output_tokens, cost_usd FROM api_usage_log
            WHERE log_date = CURRENT_DATE AND api_name = :api_name
        """)
        with self.client.get_session() as session:
            row = session.execute(sql, {"api_name": api_name}).fetchone()
        if row is None:
            return ApiUsage(0, 0, 0, 0.0)
        return ApiUsage(row.call_count, row.input_tokens, row.output_tokens, float(row.cost_usd))

    def increment_api_call_count(self, api_name: str, input_tokens: int = 0, output_tokens: int = 0,
                                 cost_usd: float = 0.0) -> None:
        """One more answered call today, with the tokens the provider reported and
        what they cost (SYS-39). The summarizer counts calls only."""
        sql = text("""
            INSERT INTO api_usage_log (log_date, api_name, call_count, input_tokens, output_tokens, cost_usd)
            VALUES (CURRENT_DATE, :api_name, 1, :input_tokens, :output_tokens, :cost_usd)
            ON CONFLICT (log_date, api_name)
            DO UPDATE SET call_count    = api_usage_log.call_count + 1,
                          input_tokens  = api_usage_log.input_tokens + EXCLUDED.input_tokens,
                          output_tokens = api_usage_log.output_tokens + EXCLUDED.output_tokens,
                          cost_usd      = api_usage_log.cost_usd + EXCLUDED.cost_usd
        """)
        with self.client.get_session() as session:
            session.execute(sql, {"api_name": api_name, "input_tokens": input_tokens,
                                  "output_tokens": output_tokens, "cost_usd": cost_usd})
            session.commit()

    # ── Chunk lookup ─────────────────────────────────────────────────────────

    def get_l1_chunk_id_for_article(self, sitemap_id: int) -> Optional[int]:
        sql = text("""
            SELECT chunk_id FROM chunks
            WHERE sitemap_id = :sitemap_id AND chunk_level = 1
            LIMIT 1
        """)
        with self.client.get_session() as session:
            row = session.execute(sql, {"sitemap_id": sitemap_id}).fetchone()
        return row.chunk_id if row else None

    # ── kb_query support ─────────────────────────────────────────────────────

    def query_entity_mentions(
        self,
        entity_name: Optional[str] = None,
        ticker: Optional[str] = None,
        days: Optional[int] = None,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        event_type: Optional[str] = None,
        limit: int = 200,
    ) -> dict:
        """
        Returns a dict with:
          - entity: basic entity info
          - mentions: list of mention dicts (date-sorted, newest first)
          - co_occurrences: top co-mentioned entities
        """
        # ── Resolve entity_id ────────────────────────────────────────────────
        if ticker:
            entity_row = self._find_entity_by_ticker(ticker)
        else:
            entity_row = self._find_entity_by_name(entity_name)

        if not entity_row:
            return {"entity": None, "mentions": [], "co_occurrences": []}

        entity_id   = entity_row["entity_id"]
        from_date   = from_date or (
            date.fromordinal(date.today().toordinal() - days) if days else None
        )
        to_date = to_date or date.today()

        # ── Fetch mentions ───────────────────────────────────────────────────
        mentions_sql = text("""
            SELECT em.posted_at, em.source, s.headline, s.link,
                   em.event_type, em.context_snippet
            FROM entity_mentions em
            JOIN sitemaps s ON em.sitemap_id = s.sitemap_id
            WHERE em.entity_id = :entity_id
              AND (:from_date IS NULL OR em.posted_at >= :from_date)
              AND em.posted_at <= :to_date
              AND (:event_type IS NULL OR em.event_type = :event_type)
            ORDER BY em.posted_at DESC
            LIMIT :limit
        """)
        with self.client.get_session() as session:
            rows = session.execute(mentions_sql, {
                "entity_id":  entity_id,
                "from_date":  from_date,
                "to_date":    to_date,
                "event_type": event_type,
                "limit":      limit,
            }).fetchall()

        mentions = [
            {
                "posted_at":       row.posted_at,
                "source":          row.source,
                "headline":        row.headline,
                "link":            row.link,
                "event_type":      row.event_type,
                "context_snippet": row.context_snippet,
            }
            for row in rows
        ]

        # ── Co-occurring entities ────────────────────────────────────────────
        co_sql = text("""
            SELECT e2.name, e2.entity_type, COUNT(*) AS co_count
            FROM entity_mentions em1
            JOIN entity_mentions em2
                ON em1.sitemap_id = em2.sitemap_id
               AND em1.entity_id  != em2.entity_id
            JOIN entities e2 ON em2.entity_id = e2.entity_id
            WHERE em1.entity_id = :entity_id
              AND (:from_date IS NULL OR em1.posted_at >= :from_date)
              AND em1.posted_at <= :to_date
            GROUP BY e2.entity_id, e2.name, e2.entity_type
            ORDER BY co_count DESC
            LIMIT 10
        """)
        with self.client.get_session() as session:
            co_rows = session.execute(co_sql, {
                "entity_id": entity_id,
                "from_date": from_date,
                "to_date":   to_date,
            }).fetchall()

        co_occurrences = [
            {"name": r.name, "entity_type": r.entity_type, "count": r.co_count}
            for r in co_rows
        ]

        # ── Unique source count ──────────────────────────────────────────────
        source_count = len({m["source"] for m in mentions})

        return {
            "entity":         entity_row,
            "mentions":       mentions,
            "co_occurrences": co_occurrences,
            "total_mentions": len(mentions),
            "source_count":   source_count,
        }

    def _find_entity_by_ticker(self, ticker: str) -> Optional[dict]:
        sql = text("""
            SELECT entity_id, name, entity_type, subtype, ticker
            FROM entities WHERE ticker = :ticker LIMIT 1
        """)
        with self.client.get_session() as session:
            row = session.execute(sql, {"ticker": ticker.upper()}).fetchone()
        if not row:
            return None
        return {"entity_id": row.entity_id, "name": row.name,
                "entity_type": row.entity_type, "subtype": row.subtype,
                "ticker": row.ticker}

    def _find_entity_by_name(self, name: str) -> Optional[dict]:
        sql = text("""
            SELECT entity_id, name, entity_type, subtype, ticker
            FROM entities
            WHERE name ILIKE :pattern OR normalized_name = :normalized
            ORDER BY mention_count DESC
            LIMIT 1
        """)
        normalized = name.lower() if name else ""
        with self.client.get_session() as session:
            row = session.execute(sql, {
                "pattern":    f"%{name}%",
                "normalized": normalized,
            }).fetchone()
        if not row:
            return None
        return {"entity_id": row.entity_id, "name": row.name,
                "entity_type": row.entity_type, "subtype": row.subtype,
                "ticker": row.ticker}

    # ── Seed helpers ─────────────────────────────────────────────────────────

    def find_entity_id_by_ticker(self, ticker: str) -> Optional[int]:
        """Return the entity_id already holding `ticker`, or None."""
        sql = text("SELECT entity_id FROM entities WHERE ticker = :ticker LIMIT 1")
        with self.client.get_session() as session:
            row = session.execute(sql, {"ticker": ticker}).fetchone()
        return row.entity_id if row else None

    def seed_aliases(self, seed_data: list) -> None:
        """Upserts canonical entities and their aliases from seed data.

        SYS-248: `entities_ticker_uq` enforces one entity per non-null ticker.
        When a ticker already exists under another name, reuse that entity_id
        instead of calling `upsert_entity` (which keys on normalized_name/type).
        """
        from newscrawler.core.entity_normalizer import EntityNormalizer
        normalizer = EntityNormalizer()

        for entry in seed_data:
            ticker = entry.get("ticker")
            entity_id = self.find_entity_id_by_ticker(ticker) if ticker else None
            if entity_id is None:
                model = EntityModel(
                    name=entry["canonical_name"],
                    normalized_name=normalizer.normalize(entry["canonical_name"]),
                    entity_type=entry["entity_type"],
                    subtype=entry.get("subtype"),
                    ticker=ticker,
                )
                entity_id = self.upsert_entity(model)

            for alias in entry.get("aliases", []):
                norm_alias = normalizer.normalize(alias)
                self.insert_alias(alias, norm_alias, entity_id)
