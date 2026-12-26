import logging
from datetime import date, datetime, timedelta
from typing import List, Optional

from sqlalchemy import text

from newscrawler.core import safe_log
from newscrawler.core.utils.utils import unescape_headline
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class SQLAlchemyNewsletterDataSource:
    def __init__(self, client: SQLAlchemyClient):
        self.client = client

    def get_articles_for_date(self, date_int: int) -> List[dict]:
        """
        Returns articles published on date_int (YYYYMMDD) that have been embedded,
        joined with their L1 chunk text.
        """
        sql = text("""
            SELECT s.sitemap_id, s.headline, s.sources, s.category,
                   s.link, s.posted_at, a.topic,
                   c.text_content AS l1_text
            FROM sitemaps s
            JOIN articles a ON a.sitemap_id = s.sitemap_id
            JOIN chunks   c ON c.sitemap_id = s.sitemap_id AND c.chunk_level = 1
            WHERE s.posted_at = :date_int
            ORDER BY s.sitemap_id
        """)
        with self.client.get_session() as session:
            rows = session.execute(sql, {"date_int": date_int}).fetchall()

        return [
            {
                "sitemap_id": row.sitemap_id,
                "headline":   unescape_headline(row.headline or ""),     # SYS-88: rows stored before the fix
                "source":     row.sources  or "",
                "category":   row.category or "",
                "link":       row.link     or "",
                "posted_at":  row.posted_at,
                "topic":      row.topic,
                "l1_text":    row.l1_text  or "",
            }
            for row in rows
        ]

    def get_recent_editions(self, before: date, days: int) -> List[dict]:
        """SYS-151: [{"day", "stories"}] of the `days` newsletter_digests rows before `before` whose
        `_edition` holds stories (written by the arcs, SYS-149), newest first."""
        sql = text("""
            SELECT digest_date, categories -> '_edition' -> 'stories' AS stories
            FROM newsletter_digests
            WHERE digest_date < :before AND digest_date >= :since
              AND jsonb_typeof(categories -> '_edition' -> 'stories') = 'array'
            ORDER BY digest_date DESC
        """)
        with self.client.get_session() as session:
            rows = session.execute(sql, {"before": before, "since": before - timedelta(days=days)}).fetchall()
        return [{"day": row.digest_date, "stories": row.stories} for row in rows]

    def get_group_news_rows(self, since: date, until: date) -> dict:
        """SYS-135: the latest KSEI as_of's edges (holder, issuer, stake_pct, holder_kind, holder name), the
        issuers' tickers, and the distinct (sitemap_id, issuer) pairs of mentions posted since..until."""
        with self.client.get_session() as session:
            edges = [tuple(row) for row in session.execute(text("""
                SELECT r.subject_id, r.object_id, r.stake_pct::float, r.holder_kind, h.name
                FROM entity_relations r JOIN entities h ON h.entity_id = r.subject_id
                WHERE r.source = 'ksei'
                  AND r.as_of = (SELECT max(as_of) FROM entity_relations WHERE source = 'ksei')
            """))]
            issuers = sorted({e[1] for e in edges})
            tickers = {row.entity_id: row.ticker for row in session.execute(text(
                "SELECT entity_id, ticker FROM entities WHERE entity_id = ANY(:ids) AND ticker IS NOT NULL"),
                {"ids": issuers})}
            mentions = [tuple(row) for row in session.execute(text("""
                SELECT DISTINCT sitemap_id, entity_id FROM entity_mentions
                WHERE entity_id = ANY(:ids) AND posted_at BETWEEN :since AND :until
            """), {"ids": sorted(tickers), "since": since, "until": until})]
        return {"edges": edges, "tickers": tickers, "mentions": mentions}

    def get_timeline_rows(self, sitemap_ids) -> dict:
        """SYS-147 (#337): {sitemap_id: {headline, source, posted_at, l1_text}}
        for the story arcs' timeline items. Only sitemaps with an article row
        (a vector of a settled or deleted article tells a reader nothing), and
        headline/date from the DB, not FAISS metadata (ADR-005, SYS-91)."""
        ids = sorted({int(i) for i in sitemap_ids})
        if not ids:
            return {}
        sql = text("""
            SELECT s.sitemap_id, s.headline, s.sources, s.posted_at, c.text_content AS l1_text
            FROM sitemaps s
            JOIN articles a ON a.sitemap_id = s.sitemap_id
            LEFT JOIN chunks c ON c.sitemap_id = s.sitemap_id AND c.chunk_level = 1
            WHERE s.sitemap_id = ANY(:ids)
        """)
        with self.client.get_session() as session:
            rows = session.execute(sql, {"ids": ids}).fetchall()
        return {
            row.sitemap_id: {
                "headline":  unescape_headline(row.headline or ""),
                "source":    row.sources or "",
                "posted_at": row.posted_at,
                "l1_text":   row.l1_text or "",
            }
            for row in rows
        }

    def save_digest(
        self,
        digest_date: date,
        file_path: str,
        cluster_count: int,
        article_count: int,
        categories: dict,
        source_ids: list,
        generation_ms: int,
    ) -> int:
        # SYS-23: SQLAlchemy's text() does not recognize ":name" as a bind param
        # when immediately followed by "::" (the Postgres cast operator) -- it left
        # ":categories::jsonb"/":source_ids::jsonb" as literal, unsubstituted SQL
        # text, so this INSERT was never syntactically valid and task=newsletter
        # has never completed. CAST(:name AS jsonb) has no such ambiguity.
        sql = text("""
            INSERT INTO newsletter_digests
                (digest_date, file_path, cluster_count, article_count,
                 categories, source_ids, generated_at, generation_ms)
            VALUES
                (:digest_date, :file_path, :cluster_count, :article_count,
                 CAST(:categories AS jsonb), CAST(:source_ids AS jsonb), NOW(), :generation_ms)
            ON CONFLICT (digest_date) DO UPDATE SET
                file_path     = EXCLUDED.file_path,
                cluster_count = EXCLUDED.cluster_count,
                article_count = EXCLUDED.article_count,
                categories    = EXCLUDED.categories,
                source_ids    = EXCLUDED.source_ids,
                generated_at  = NOW(),
                generation_ms = EXCLUDED.generation_ms
            RETURNING digest_id
        """)
        import json
        with self.client.get_session() as session:
            row = session.execute(sql, {
                "digest_date":   digest_date,
                "file_path":     file_path,
                "cluster_count": cluster_count,
                "article_count": article_count,
                "categories":    json.dumps(categories),
                "source_ids":    json.dumps(source_ids),
                "generation_ms": generation_ms,
            }).fetchone()
            session.commit()
        return row.digest_id

    def save_nli_shadow(self, edition_date: date, rows: List[dict], keep_days: int = 90) -> int:
        """SYS-198 (#428): replace the date's shadow rows (a rerun of the same day is idempotent) and drop
        rows older than `keep_days`. Returns the rows written."""
        import json
        delete_day = text("DELETE FROM nli_shadow WHERE edition_date = :d")
        delete_old = text("DELETE FROM nli_shadow WHERE created_at < NOW() - make_interval(days => :keep)")
        insert = text("""
            INSERT INTO nli_shadow
                (edition_date, story_id, field, sentence, error_tags, premise_ids, best_premise,
                 p_entail, p_neutral, p_contradict, model_revision)
            VALUES
                (:edition_date, :story_id, :field, :sentence, :error_tags, CAST(:premise_ids AS jsonb),
                 :best_premise, :p_entail, :p_neutral, :p_contradict, :model_revision)
        """)
        params = [{**r, "premise_ids": json.dumps(r["premise_ids"])} for r in rows]
        with self.client.get_session() as session:
            session.execute(delete_day, {"d": edition_date})
            session.execute(delete_old, {"keep": keep_days})
            if params:
                session.execute(insert, params)
            session.commit()
        return len(params)

    # OPS-05 (4): one metric's query and its (key, needs str()) pairing. Queried
    # independently -- a single missing/broken table (e.g. newsletter_digests
    # before its migration was applied, ~4 months undetected) used to blank all
    # seven numbers via one statement of correlated sub-selects in a single
    # try/except returning {}. Now every other metric still comes through.
    _STATS_QUERIES = {
        "total_articles":    ("SELECT COUNT(*) FROM articles", False),
        "total_chunks":      ("SELECT COUNT(*) FROM chunks", False),
        "total_entities":    ("SELECT COUNT(*) FROM entities", False),
        "min_date":          ("SELECT MIN(posted_at) FROM sitemaps", True),
        "max_date":          ("SELECT MAX(posted_at) FROM sitemaps", True),
        "digests_generated": ("SELECT COUNT(*) FROM newsletter_digests", False),
        "last_crawl":        ("SELECT MAX(started_at) FROM crawl_log WHERE status = 'completed'", True),
    }

    # OPS-06 (#54): the key under which get_stats reports which metrics FAILED.
    # A failed query and a genuine zero are different facts and used to be the
    # same `None`, so /api/health answered {"status": "ok", "articles_indexed": 0}
    # on a DB outage -- a monitor keyed on `status` saw green and a human had to
    # guess whether the corpus was empty or the query broke.
    ERRORS_KEY = "errors"

    def get_stats(self) -> dict:
        """Every metric queried independently (OPS-05). `stats[ERRORS_KEY]` maps
        each metric that failed to its error text, and is empty when all
        succeeded -- so a caller can tell "0 rows" from "we do not know"."""
        stats = {}
        errors = {}
        for key, (sql_text, stringify) in self._STATS_QUERIES.items():
            try:
                with self.client.get_session() as session:
                    value = session.execute(text(sql_text)).scalar()
            except Exception as e:
                logger.warning(f"Stats query for '{key}' failed: {safe_log.describe(e)}")
                errors[key] = f"{type(e).__name__}: {e}"
                value = None
            stats[key] = str(value) if (stringify and value is not None) else value
        stats[self.ERRORS_KEY] = errors
        return stats
