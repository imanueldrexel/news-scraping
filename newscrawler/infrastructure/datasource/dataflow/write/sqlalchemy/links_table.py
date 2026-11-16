from sqlalchemy import BigInteger, Column, Date, DateTime, ForeignKey, Index, Numeric, String, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy import knowledge_table  # noqa: F401  (registers entities, the foreign keys' target)
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.table import Base

# SYS-115 (ADR-009): the entity-links tables of scripts/migrate_entity_links_a1.sql, kept in sync
# with that file by hand (tests/integration/test_schema_matches_orm.py compares the two).


class ListedCompaniesTable(Base):
    __tablename__ = "listed_companies"

    ticker         = Column(String, primary_key=True)
    legal_name     = Column(String, nullable=False)
    sector         = Column(String, nullable=True)
    listing_date   = Column(Date, nullable=True)
    delisting_date = Column(Date, nullable=True)
    refreshed_at   = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


class ListedCompanyAliasesTable(Base):
    __tablename__ = "listed_company_aliases"

    normalized_alias = Column(String, primary_key=True)
    alias            = Column(String, nullable=False)
    ticker           = Column(String, ForeignKey("listed_companies.ticker"), nullable=False)
    kind             = Column(String, nullable=False)


class EntityMergesTable(Base):
    __tablename__ = "entity_merges"

    merge_id           = Column(BigInteger, primary_key=True, autoincrement=True)
    batch_id           = Column(String, nullable=False)
    survivor_id        = Column(BigInteger, ForeignKey("entities.entity_id"), nullable=False)
    merged_entity      = Column(JSONB, nullable=False)
    repointed_mentions = Column(ARRAY(BigInteger), nullable=False)
    deleted_mentions   = Column(JSONB, nullable=False)
    aliases_added      = Column(ARRAY(BigInteger), nullable=False)
    survivor_before    = Column(JSONB, nullable=False)
    applied_at         = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    undone_at          = Column(DateTime(timezone=True), nullable=True)


class EntityTickerRemovalsTable(Base):
    __tablename__ = "entity_ticker_removals"

    # The table has no primary key; the mapper needs one, and a batch removes an entity's ticker once.
    entity_id  = Column(BigInteger, ForeignKey("entities.entity_id"), primary_key=True)
    batch_id   = Column(String, primary_key=True)
    old_ticker = Column(String, nullable=False)
    applied_at = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    undone_at  = Column(DateTime(timezone=True), nullable=True)


class EntityRelationsTable(Base):
    __tablename__ = "entity_relations"

    relation_id   = Column(BigInteger, primary_key=True, autoincrement=True)
    subject_id    = Column(BigInteger, ForeignKey("entities.entity_id"), nullable=False)
    object_id     = Column(BigInteger, ForeignKey("entities.entity_id"), nullable=False)
    relation_type = Column(String, nullable=False)
    source        = Column(String, nullable=False)
    state         = Column(String, nullable=False, server_default=text("'berjalan'"))
    sitemap_id    = Column(BigInteger, ForeignKey("sitemaps.sitemap_id"), nullable=True)
    evidence      = Column(String, nullable=True)
    evidence_norm = Column(String, nullable=True)
    stake_pct     = Column(Numeric(7, 4), nullable=True)
    as_of         = Column(Date, nullable=True)
    holder_kind   = Column(String, nullable=True)
    model         = Column(String, nullable=True)
    created_at    = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


Index("entity_relations_news_uq", EntityRelationsTable.subject_id, EntityRelationsTable.object_id,
      EntityRelationsTable.relation_type, EntityRelationsTable.sitemap_id, unique=True,
      postgresql_where=text("source = 'news'"))
Index("entity_relations_ksei_uq", EntityRelationsTable.subject_id, EntityRelationsTable.object_id,
      EntityRelationsTable.as_of, unique=True, postgresql_where=text("source = 'ksei'"))
Index("entity_relations_object_idx", EntityRelationsTable.object_id)
