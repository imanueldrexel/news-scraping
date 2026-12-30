from sqlalchemy import BigInteger, Boolean, CheckConstraint, Column, Date, DateTime, Float, ForeignKey, Index, Integer, Numeric, SmallInteger, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, BYTEA, JSONB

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
    # SYS-389 (migrate_entity_merges_past_survivor.sql): survivor_id is history, not a foreign key.
    __table_args__ = (
        Index("entity_merges_merged_id", text("((merged_entity->>'entity_id')::bigint)"),
              postgresql_where=text("undone_at IS NULL")),
    )

    merge_id           = Column(BigInteger, primary_key=True, autoincrement=True)
    batch_id           = Column(String, nullable=False)
    survivor_id        = Column(BigInteger, nullable=False)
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


class EntityEffectiveOwnershipTable(Base):
    __tablename__ = "entity_effective_ownership"

    as_of            = Column(Date, primary_key=True)
    holder_entity_id = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    target_entity_id = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    direct_pct       = Column(Float, nullable=False)
    effective_pct    = Column(Float, nullable=False)
    hop_count        = Column(SmallInteger, nullable=False)
    top_paths        = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    is_cycle_member  = Column(Boolean, nullable=False, server_default=text("false"))


Index("idx_entity_eff_own_target_asof", EntityEffectiveOwnershipTable.target_entity_id, EntityEffectiveOwnershipTable.as_of)
Index("idx_entity_eff_own_holder_asof", EntityEffectiveOwnershipTable.holder_entity_id, EntityEffectiveOwnershipTable.as_of)


class EntityBlastPprTable(Base):
    __tablename__ = "entity_blast_ppr"

    as_of                = Column(Date, primary_key=True)
    seed_entity_id       = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    neighbor_entity_id   = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    ppr_ksei             = Column(Float, nullable=False, server_default=text("0.0"))
    ppr_comention_damped = Column(Float, nullable=False, server_default=text("0.0"))
    rank_ksei            = Column(SmallInteger, nullable=True)
    rank_comention       = Column(SmallInteger, nullable=True)


Index("idx_entity_blast_ppr_seed_asof", EntityBlastPprTable.seed_entity_id, EntityBlastPprTable.as_of)


class EntityStructuralGapsTable(Base):
    __tablename__ = "entity_structural_gaps"
    __table_args__ = (
        CheckConstraint(
            "gap_kind IN ('ksei_blind_spot', 'emergent_clique')",
            name="entity_structural_gaps_gap_kind_check",
        ),
    )

    as_of          = Column(Date, primary_key=True)
    entity_a       = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    entity_b       = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    gap_kind       = Column(String, primary_key=True)
    weight         = Column(Float, nullable=False)
    evidence_count = Column(Integer, nullable=False)


Index("idx_entity_structural_gaps_asof_kind", EntityStructuralGapsTable.as_of, EntityStructuralGapsTable.gap_kind)
Index("idx_entity_structural_gaps_a_asof", EntityStructuralGapsTable.entity_a, EntityStructuralGapsTable.as_of)
Index("idx_entity_structural_gaps_b_asof", EntityStructuralGapsTable.entity_b, EntityStructuralGapsTable.as_of)


class EntityDriftBridgesTable(Base):
    __tablename__ = "entity_drift_bridges"

    as_of              = Column(Date, primary_key=True)
    entity_a           = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    entity_b           = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    pair_class         = Column(String, nullable=False)
    articles_14d       = Column(Integer, nullable=False)
    outlets_14d        = Column(Integer, nullable=False)
    sample_sitemap_ids = Column(ARRAY(BigInteger), nullable=False, server_default=text("'{}'::bigint[]"))


Index("idx_entity_drift_bridges_asof_class", EntityDriftBridgesTable.as_of, EntityDriftBridgesTable.pair_class)
Index("idx_entity_drift_bridges_a_asof", EntityDriftBridgesTable.entity_a, EntityDriftBridgesTable.as_of)
Index("idx_entity_drift_bridges_b_asof", EntityDriftBridgesTable.entity_b, EntityDriftBridgesTable.as_of)


class JournalistProfilesTable(Base):
    """SYS-329 (#690, ADR-044, migrate_journalist_graph.sql): normalized outlet-scoped journalist profiles."""
    __tablename__ = "journalist_profiles"
    __table_args__ = (
        UniqueConstraint("source", "canonical_name", name="journalist_profiles_source_canonical_name_key"),
    )

    journalist_id   = Column(BigInteger, primary_key=True, autoincrement=True)
    source          = Column(String, nullable=False)
    canonical_name  = Column(String, nullable=False)
    raw_variants    = Column(ARRAY(String), nullable=False, server_default=text("'{}'::text[]"))
    is_desk_or_wire = Column(Boolean, nullable=False, server_default=text("false"))
    articles_90d    = Column(Integer, nullable=False, server_default=text("0"))
    first_seen      = Column(Date, nullable=True)
    last_seen       = Column(Date, nullable=True)


Index("idx_journalist_profiles_source", JournalistProfilesTable.source)
Index("idx_journalist_profiles_is_desk_or_wire", JournalistProfilesTable.is_desk_or_wire)


class JournalistBeatStatsTable(Base):
    """SYS-329 (#690, ADR-044, migrate_journalist_graph.sql): per-reporter beat counts, clean entities, speed, and outlet coverage."""
    __tablename__ = "journalist_beat_stats"

    as_of                      = Column(Date, primary_key=True)
    journalist_id              = Column(BigInteger, ForeignKey("journalist_profiles.journalist_id", ondelete="CASCADE"), primary_key=True)
    beat                       = Column(String, primary_key=True)
    articles_90d               = Column(Integer, nullable=False, server_default=text("0"))
    first_mover_wins           = Column(Integer, nullable=False, server_default=text("0"))
    first_mover_eligible       = Column(Integer, nullable=False, server_default=text("0"))
    first_mover_rate           = Column(Float, nullable=True)
    top_entity_ids             = Column(ARRAY(BigInteger), nullable=False, server_default=text("'{}'::bigint[]"))
    outlet_byline_coverage_pct = Column(Float, nullable=False)


Index("idx_journalist_beat_stats_asof_beat", JournalistBeatStatsTable.as_of, JournalistBeatStatsTable.beat)
Index("idx_journalist_beat_stats_journalist", JournalistBeatStatsTable.journalist_id, JournalistBeatStatsTable.as_of)


class EntitySemanticBaselinesTable(Base):
    """SYS-330 (#692, ADR-045, migrate_early_warning_signals.sql): nightly <=8 unit-normalized news_l1 medoids per entity."""
    __tablename__ = "entity_semantic_baselines"

    entity_id    = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    as_of        = Column(Date, primary_key=True)
    medoid_idx   = Column(SmallInteger, primary_key=True)
    vector_fp16  = Column(BYTEA, nullable=False)
    sample_count = Column(Integer, nullable=False)


Index("idx_entity_semantic_baselines_asof", EntitySemanticBaselinesTable.as_of)


class EarlyWarningSignalsTable(Base):
    """SYS-330 (#692, ADR-045, migrate_early_warning_signals.sql): Composite EWS alerts with PG 12.2 NULL-safe watch_id=0."""
    __tablename__ = "early_warning_signals"
    __table_args__ = (
        CheckConstraint(
            "tier IN ('WATCH', 'ELEVATED', 'CRITICAL')",
            name="early_warning_signals_tier_check",
        ),
        UniqueConstraint("watch_id", "story_key", name="early_warning_signals_watch_id_story_key_key"),
    )

    signal_id       = Column(BigInteger, primary_key=True, autoincrement=True)
    watch_id        = Column(BigInteger, nullable=False, server_default=text("0"))
    story_key       = Column(String, nullable=False)
    entity_id       = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), nullable=False)
    novelty_z       = Column(Float, nullable=True)
    blast_score     = Column(Float, nullable=True)
    velocity_groups = Column(Integer, nullable=True)
    ews_score       = Column(Float, nullable=False)
    tier            = Column(String, nullable=False)
    first_seen_at   = Column(DateTime(timezone=True), nullable=False)
    emitted_at      = Column(DateTime(timezone=True), nullable=True)


Index(
    "idx_early_warning_signals_entity_seen",
    EarlyWarningSignalsTable.entity_id,
    EarlyWarningSignalsTable.first_seen_at.desc(),
)
Index(
    "idx_early_warning_signals_watch_seen",
    EarlyWarningSignalsTable.watch_id,
    EarlyWarningSignalsTable.first_seen_at.desc(),
)


class PersonOrgAffiliationsTable(Base):
    """SYS-335 (#699, ADR-049, migrate_affiliations_quotes.sql): person-org affiliations with is_former guard."""
    __tablename__ = "person_org_affiliations"

    person_entity_id          = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    org_entity_id             = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    role_label                = Column(String, nullable=False)
    is_former                 = Column(Boolean, primary_key=True, nullable=False, server_default=text("false"))
    is_corsec_or_spokesperson = Column(Boolean, nullable=False, server_default=text("false"))
    evidence_count            = Column(Integer, nullable=False)
    confidence                = Column(Float, nullable=False)
    first_seen                = Column(Date, nullable=True)
    last_seen                 = Column(Date, nullable=True)


Index(
    "idx_person_org_affiliations_org",
    PersonOrgAffiliationsTable.org_entity_id,
    PersonOrgAffiliationsTable.is_former,
)
Index(
    "idx_person_org_affiliations_person",
    PersonOrgAffiliationsTable.person_entity_id,
)


class ArticleQuotesTable(Base):
    """SYS-335 (#699, ADR-049, migrate_affiliations_quotes.sql): deterministic Indonesian quote attribution & 5-gram dedup."""
    __tablename__ = "article_quotes"
    __table_args__ = (
        UniqueConstraint("sitemap_id", "quote_5gram_hash", name="article_quotes_sitemap_id_quote_5gram_hash_key"),
    )

    quote_id           = Column(BigInteger, primary_key=True, autoincrement=True)
    sitemap_id         = Column(BigInteger, ForeignKey("sitemaps.sitemap_id", ondelete="CASCADE"), nullable=False)
    event_id           = Column(BigInteger, nullable=True)
    speaker_entity_id  = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="SET NULL"), nullable=True)
    speaker_org_id     = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="SET NULL"), nullable=True)
    is_former_speaker  = Column(Boolean, nullable=False, server_default=text("false"))
    quote_text         = Column(String, nullable=False)
    quote_5gram_hash   = Column(String, nullable=False)
    is_canonical_quote = Column(Boolean, nullable=False, server_default=text("true"))
    quote_verb         = Column(String, nullable=False)
    published_at       = Column(DateTime(timezone=True), nullable=True)


Index("idx_article_quotes_event", ArticleQuotesTable.event_id)
Index("idx_article_quotes_speaker", ArticleQuotesTable.speaker_entity_id)
Index("idx_article_quotes_org", ArticleQuotesTable.speaker_org_id)
Index("idx_article_quotes_published", ArticleQuotesTable.published_at.desc())


class KseiOwnershipDeltasTable(Base):
    """SYS-338 (#702, ADR-051, migrate_ksei_ownership_deltas.sql): monthly KSEI longitudinal ownership diffs."""
    __tablename__ = "ksei_ownership_deltas"
    __table_args__ = (
        CheckConstraint(
            "delta_kind IN ('new_entry','exit','accumulation','reduction','custodian_shift','group_rewire','seized_stake')",
            name="ksei_ownership_deltas_delta_kind_check",
        ),
        UniqueConstraint(
            "prev_as_of",
            "curr_as_of",
            "holder_entity_id",
            "target_entity_id",
            name="ksei_ownership_deltas_prev_as_of_curr_as_of_holder_entity_i_key",
        ),
    )

    delta_id         = Column(BigInteger, primary_key=True, autoincrement=True)
    prev_as_of       = Column(Date, nullable=False)
    curr_as_of       = Column(Date, nullable=False)
    holder_entity_id = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), nullable=False)
    target_entity_id = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), nullable=False)
    prev_pct         = Column(Float, nullable=False)
    curr_pct         = Column(Float, nullable=False)
    delta_pct        = Column(Float, nullable=False)
    delta_kind       = Column(String, nullable=False)
    news_30d_count   = Column(Integer, nullable=False)
    is_unreported    = Column(Boolean, nullable=False)
    detected_at      = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


Index("idx_ksei_ownership_deltas_curr_kind", KseiOwnershipDeltasTable.curr_as_of, KseiOwnershipDeltasTable.delta_kind)
Index("idx_ksei_ownership_deltas_target", KseiOwnershipDeltasTable.target_entity_id, KseiOwnershipDeltasTable.curr_as_of)
Index("idx_ksei_ownership_deltas_holder", KseiOwnershipDeltasTable.holder_entity_id, KseiOwnershipDeltasTable.curr_as_of)
Index("idx_ksei_ownership_deltas_unreported", KseiOwnershipDeltasTable.curr_as_of, KseiOwnershipDeltasTable.is_unreported)


class EventVoiceBalanceTable(Base):
    """SYS-336 (#700, ADR-049, migrate_event_voice_balance.sql): per-event voice balance & SILENCE_GAP crisis detector."""
    __tablename__ = "event_voice_balance"

    event_id                 = Column(BigInteger, ForeignKey("events.event_id", ondelete="CASCADE"), primary_key=True)
    target_entity_id         = Column(BigInteger, ForeignKey("entities.entity_id", ondelete="CASCADE"), primary_key=True)
    self_quote_count         = Column(Integer, nullable=False)
    regulator_quote_count    = Column(Integer, nullable=False)
    external_quote_count     = Column(Integer, nullable=False)
    independent_portal_count = Column(Integer, nullable=False)
    first_external_at        = Column(DateTime(timezone=True), nullable=True)
    first_self_at            = Column(DateTime(timezone=True), nullable=True)
    silence_gap_hours        = Column(Float, nullable=True)
    silence_gap_triggered    = Column(Boolean, nullable=False, server_default=text("false"))
    updated_at               = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


class BriefingProfilesTable(Base):
    """SYS-337 (#701, ADR-050, migrate_briefing_profiles.sql): multi-profile briefing configuration."""
    __tablename__ = "briefing_profiles"
    __table_args__ = (
        CheckConstraint(
            "persona IN ('corpsec_ir','equity_fund','ministry_reg','investigative')",
            name="briefing_profiles_persona_check",
        ),
        CheckConstraint(
            "delivery_mode IN ('headline_link_only','private_internal_summary')",
            name="briefing_profiles_delivery_mode_check",
        ),
        CheckConstraint(
            "delivery_mode = 'headline_link_only' OR is_owner_internal = TRUE OR legal_clearance_ref IS NOT NULL",
            name="briefing_profiles_summary_clearance_check",
        ),
    )

    profile_id          = Column(String, primary_key=True)
    name                = Column(String, nullable=False)
    watch_id            = Column(BigInteger, ForeignKey("watch_specs.watch_id"), nullable=False)
    persona             = Column(String, nullable=False)
    delivery_mode       = Column(String, nullable=False, server_default=text("'headline_link_only'"))
    is_owner_internal   = Column(Boolean, nullable=False, server_default=text("false"))
    legal_clearance_ref = Column(String, nullable=True)
    schedule_cron       = Column(String, nullable=False)
    channels            = Column(ARRAY(String), nullable=False)
    output_dir          = Column(String, nullable=False)
    enabled             = Column(Boolean, nullable=False, server_default=text("true"))
    updated_at          = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


Index("idx_briefing_profiles_watch", BriefingProfilesTable.watch_id)


class EventSummariesCacheTable(Base):
    """SYS-337 (#701, ADR-050, migrate_briefing_profiles.sql): shared per-event verified summary cache."""
    __tablename__ = "event_summaries_cache"

    event_id         = Column(BigInteger, primary_key=True)
    prompt_version   = Column(String, primary_key=True)
    summary_text     = Column(String, nullable=False)
    numbers_verified = Column(Boolean, nullable=False)
    pasal93_clean    = Column(Boolean, nullable=False)
    llm_cost_usd     = Column(Float, nullable=False)
    created_at       = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


class BriefingDeliveriesTable(Base):
    """SYS-337 (#701, ADR-050, migrate_briefing_profiles.sql): PG 12.2 NULL-safe idempotent delivery log."""
    __tablename__ = "briefing_deliveries"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('daily_pdf','daily_html','telegram_digest','flash_card')",
            name="briefing_deliveries_kind_check",
        ),
        UniqueConstraint(
            "profile_id",
            "digest_date",
            "kind",
            "channel",
            "artifact_path",
            name="briefing_deliveries_profile_id_digest_date_kind_channel_arti_key",
        ),
    )

    delivery_id   = Column(BigInteger, primary_key=True, autoincrement=True)
    profile_id    = Column(String, ForeignKey("briefing_profiles.profile_id", ondelete="CASCADE"), nullable=False)
    digest_date   = Column(Date, nullable=False)
    kind          = Column(String, nullable=False)
    channel       = Column(String, nullable=False)
    artifact_path = Column(String, nullable=False, server_default=text("''"))
    status        = Column(String, nullable=False)
    delivered_at  = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


Index(
    "idx_briefing_deliveries_profile_date",
    BriefingDeliveriesTable.profile_id,
    BriefingDeliveriesTable.digest_date.desc(),
)



Index("idx_event_voice_balance_target", EventVoiceBalanceTable.target_entity_id, EventVoiceBalanceTable.updated_at.desc())
Index("idx_event_voice_balance_triggered", EventVoiceBalanceTable.silence_gap_triggered, EventVoiceBalanceTable.updated_at.desc())


class EventCentroidsTable(Base):
    """SYS-340 (#706, ADR-053, migrate_story_arc_dags.sql): unit-normalized EVENT_VEC event centroids."""
    __tablename__ = "event_centroids"

    event_id               = Column(BigInteger, ForeignKey("events.event_id", ondelete="CASCADE"), primary_key=True)
    event_date             = Column(Date, nullable=False)
    vector_fp16            = Column(BYTEA, nullable=False)
    idf_entity_ids         = Column(ARRAY(BigInteger), nullable=False)
    canonical_outlet_count = Column(Integer, nullable=False)
    updated_at             = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


Index("idx_event_centroids_date", EventCentroidsTable.event_date)


class StoryArcsTable(Base):
    """SYS-340 (#706, ADR-053, migrate_story_arc_dags.sql): persistent up-to-180-day cross-event story arc DAGs."""
    __tablename__ = "story_arcs"

    arc_id            = Column(BigInteger, primary_key=True, autoincrement=True)
    root_event_id     = Column(BigInteger, ForeignKey("events.event_id", ondelete="CASCADE"), nullable=False, unique=True)
    title             = Column(String, nullable=False)
    anchor_entity_ids = Column(ARRAY(BigInteger), nullable=False)
    start_date        = Column(Date, nullable=False)
    last_date         = Column(Date, nullable=False)
    event_count       = Column(Integer, nullable=False)
    updated_at        = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


Index("idx_story_arcs_dates", StoryArcsTable.last_date.desc(), StoryArcsTable.start_date.desc())


class StoryArcEdgesTable(Base):
    """SYS-340 (#706, ADR-053, migrate_story_arc_dags.sql): transitively reduced chronological story arc edges."""
    __tablename__ = "story_arc_edges"
    __table_args__ = (
        CheckConstraint("link_method IN ('deterministic_high', 'judge_verified')", name="story_arc_edges_link_method_check"),
        CheckConstraint("parent_event_id <> child_event_id", name="story_arc_edges_no_self_loop_check"),
    )

    arc_id          = Column(BigInteger, ForeignKey("story_arcs.arc_id", ondelete="CASCADE"), nullable=False)
    parent_event_id = Column(BigInteger, ForeignKey("events.event_id", ondelete="CASCADE"), primary_key=True)
    child_event_id  = Column(BigInteger, ForeignKey("events.event_id", ondelete="CASCADE"), primary_key=True)
    cosine_sim      = Column(Float, nullable=False)
    idf_jaccard     = Column(Float, nullable=False)
    link_method     = Column(String, nullable=False)
    created_at      = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


Index("idx_story_arc_edges_arc", StoryArcEdgesTable.arc_id)
Index("idx_story_arc_edges_child", StoryArcEdgesTable.child_event_id)


class StoryArcPairCacheTable(Base):
    """SYS-340 (#706, ADR-053, migrate_story_arc_dags.sql): cached borderline pair judge verdicts."""
    __tablename__ = "story_arc_pair_cache"
    __table_args__ = (
        CheckConstraint("verdict IN ('same_arc', 'different', 'unsure')", name="story_arc_pair_cache_verdict_check"),
        CheckConstraint("parent_event_id <> child_event_id", name="story_arc_pair_cache_no_self_loop_check"),
    )

    parent_event_id = Column(BigInteger, primary_key=True)
    child_event_id  = Column(BigInteger, primary_key=True)
    prompt_version  = Column(String, primary_key=True)
    verdict         = Column(String, nullable=False)
    model           = Column(String, nullable=False)
    cost_usd        = Column(Float, nullable=False, server_default=text("0.0"))
    created_at      = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
