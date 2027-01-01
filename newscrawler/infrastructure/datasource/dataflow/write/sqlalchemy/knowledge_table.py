from datetime import datetime

from sqlalchemy import (Column, BigInteger, Boolean, Integer, String, Date, DateTime, TIMESTAMP, ForeignKey, Index,
                        Numeric, Float, CheckConstraint)

from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.table import Base
from newscrawler.infrastructure.datasource.dataflow.model.entity_model import (
    EntityModel,
    EntityMentionModel,
)


class EntitiesTable(Base):
    __tablename__ = "entities"

    entity_id       = Column(BigInteger, primary_key=True, autoincrement=True)
    name            = Column(String, nullable=False)
    normalized_name = Column(String, nullable=False)
    entity_type     = Column(String, nullable=False)
    subtype         = Column(String, nullable=True)
    ticker          = Column(String, nullable=True)
    first_seen_at   = Column(Date, nullable=True)
    last_seen_at    = Column(Date, nullable=True)
    mention_count   = Column(Integer, nullable=False, default=0)
    created_at      = Column(TIMESTAMP, default=datetime.utcnow)
    updated_at      = Column(TIMESTAMP, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __init__(self, model: EntityModel):
        self.name            = model.name
        self.normalized_name = model.normalized_name
        self.entity_type     = model.entity_type
        self.subtype         = model.subtype
        self.ticker          = model.ticker
        self.first_seen_at   = model.first_seen_at
        self.last_seen_at    = model.last_seen_at
        self.mention_count   = model.mention_count
        self.created_at      = datetime.utcnow()
        self.updated_at      = datetime.utcnow()


Index("idx_entities_type",       EntitiesTable.entity_type)
Index("idx_entities_ticker",     EntitiesTable.ticker)
Index("idx_entities_normalized", EntitiesTable.normalized_name)


class EntityAliasesTable(Base):
    __tablename__ = "entity_aliases"

    alias_id         = Column(BigInteger, primary_key=True, autoincrement=True)
    alias_name       = Column(String, nullable=False)
    normalized_alias = Column(String, nullable=False, unique=True)
    entity_id        = Column(BigInteger, ForeignKey("entities.entity_id"), nullable=False)


Index("idx_aliases_entity_id", EntityAliasesTable.entity_id)


class EntityMentionsTable(Base):
    __tablename__ = "entity_mentions"

    mention_id      = Column(BigInteger, primary_key=True, autoincrement=True)
    entity_id       = Column(BigInteger, ForeignKey("entities.entity_id"), nullable=False)
    sitemap_id      = Column(BigInteger, ForeignKey("sitemaps.sitemap_id"), nullable=False)
    article_id      = Column(BigInteger, ForeignKey("articles.articles_id"), nullable=False)
    chunk_id        = Column(BigInteger, ForeignKey("chunks.chunk_id"), nullable=True)
    context_snippet = Column(String, nullable=True)
    event_type      = Column(String, nullable=True)
    role_text       = Column(String, nullable=True)
    posted_at       = Column(Date, nullable=False)
    source          = Column(String, nullable=False)
    created_at      = Column(TIMESTAMP, default=datetime.utcnow)

    def __init__(self, model: EntityMentionModel):
        self.entity_id       = model.entity_id
        self.sitemap_id      = model.sitemap_id
        self.article_id      = model.article_id
        self.chunk_id        = model.chunk_id
        self.context_snippet = model.context_snippet
        self.event_type      = model.event_type
        self.role_text       = model.role_text
        self.posted_at       = model.posted_at
        self.source          = model.source
        self.created_at      = datetime.utcnow()


Index("idx_mentions_entity_id",  EntityMentionsTable.entity_id)
Index("idx_mentions_posted_at",  EntityMentionsTable.posted_at)
Index("idx_mentions_source",     EntityMentionsTable.source)
Index("idx_mentions_event_type", EntityMentionsTable.event_type)
Index("idx_mentions_entity_posted", EntityMentionsTable.entity_id, EntityMentionsTable.posted_at,
      EntityMentionsTable.sitemap_id)


class ApiUsageLogTable(Base):
    __tablename__ = "api_usage_log"

    log_id     = Column(BigInteger, primary_key=True, autoincrement=True)
    log_date   = Column(Date, nullable=False)
    api_name   = Column(String, nullable=False)
    call_count = Column(Integer, nullable=False, default=0)
    # SYS-39: what the provider reported and what it cost (migrate_api_usage_tokens.sql)
    input_tokens  = Column(BigInteger, nullable=False, default=0)
    output_tokens = Column(BigInteger, nullable=False, default=0)
    cost_usd      = Column(Numeric(12, 6), nullable=False, default=0)

class EntityComentionsTable(Base):
    """SYS-228 (migrate_entity_comentions.sql): the nightly co-mention pairs, rebuilt whole by core/comentions.py."""
    __tablename__ = "entity_comentions"

    entity_a   = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    entity_b   = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    n_articles = Column(Integer, nullable=False)
    n_outlets  = Column(Integer, nullable=False)
    npmi       = Column(Float, nullable=False)
    built_at   = Column(TIMESTAMP, nullable=False, default=datetime.utcnow)


Index("idx_entity_comentions_b", EntityComentionsTable.entity_b)


class EventsTable(Base):
    """SYS-259 (migrate_entity_timeline.sql): corpus-level events (ADR-036), written by core/timeline_build.py."""
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'frozen', 'retired')", name="events_status_check"),
        CheckConstraint(
            "origin_kind IS NULL OR origin_kind IN ('scoop', 'wire', 'pr_blast', 'organic')",
            name="events_origin_kind_check",
        ),
    )

    event_id          = Column(BigInteger, primary_key=True, autoincrement=True)
    status            = Column(String, nullable=False, default="active")
    successor_id      = Column(BigInteger, ForeignKey("events.event_id"), nullable=True)
    first_date        = Column(Date, nullable=True)
    last_date         = Column(Date, nullable=True)
    event_date        = Column(Date, nullable=True)
    label             = Column(String, nullable=True)
    label_member_hash = Column(String, nullable=True)
    label_model       = Column(String, nullable=True)
    label_refused     = Column(Boolean, nullable=False, default=False)
    n_articles        = Column(Integer, nullable=False, default=0)
    n_canonical       = Column(Integer, nullable=False, default=0)
    n_outlets         = Column(Integer, nullable=False, default=0)
    origin_kind       = Column(String, nullable=True)
    updated_at        = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)


Index("idx_events_last_date", EventsTable.last_date)


class EventMembersTable(Base):
    __tablename__ = "event_members"

    event_id             = Column(BigInteger, ForeignKey("events.event_id"), nullable=False)
    sitemap_id           = Column(BigInteger, ForeignKey("sitemaps.sitemap_id", ondelete="CASCADE"), primary_key=True)
    canonical_sitemap_id = Column(BigInteger, nullable=False)
    atom_key             = Column(String, nullable=False)


Index("idx_event_members_event", EventMembersTable.event_id)


class EventPairVerdictsTable(Base):
    """The pair judge's cache (SYS-260 writes it); rejections are kept, so no FK to sitemaps."""
    __tablename__ = "event_pair_verdicts"

    a_sitemap_id   = Column(BigInteger, primary_key=True)
    b_sitemap_id   = Column(BigInteger, primary_key=True)
    prompt_version = Column(String, primary_key=True)
    verdict        = Column(String, nullable=False)
    orders_agree   = Column(Boolean, nullable=True)
    model          = Column(String, nullable=False)
    created_at     = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)


class EntityEventsTable(Base):
    """The per-entity view /entitas reads (SYS-261 rebuilds it nightly)."""
    __tablename__ = "entity_events"

    entity_id     = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    event_id      = Column(BigInteger, ForeignKey("events.event_id", ondelete="CASCADE"), primary_key=True)
    central_count = Column(Integer, nullable=False)
    salience      = Column(Float, nullable=False)
    shown         = Column(Boolean, nullable=False, default=False)


Index("idx_entity_events_event", EntityEventsTable.event_id)
