# QA: entity links (tracker #315), owner gates of 2026-11-19

State after the dev run of 2026-11-19: SYS-215, SYS-118, SYS-121, SYS-212, SYS-213 are ready-for-qa; each holds an owner/live AC that needs a production step or a decision.

## Production gate order (each step depends on the one before)
1. Backup (`scripts/backup_db.py`), then SYS-215 `merge_entities.py --apply`. Gate: shared tickers 163 -> 0; dry run said 1,047 rows cleared, 0 entities folded. Undo: `--undo-batch <id>`, only possible before step 2.
2. SYS-118 `migrate.py`. Gate: `entities_ticker_uq` exists and `schema_migrations` lists it. After this, an undo that restores a shared ticker fails.
3. Owner reviews the SYS-121 top-50 (#298), then `ingest_ksei_ownership.py ... --apply`. Gate: KSEI rows per holder_kind close to the test rehearsal (holder 4,187 / controller 1,157 / affiliate 910 / custodian 614; 6,868 total). Run outside 21:00-05:00, because extraction also creates entities.
4. SYS-212 `report_owner_groups.py`. Gate: 39 groups >= 3 listed, Adaro group 15, none above 60.
5. SYS-216 sector source -> SYS-213 backtest -> G1 on #315.

## Risks QA watches
- The first extraction run after step 2: a UniqueViolation on entities_ticker_uq in the run log means a path that writes a ticker without the ticker_entities lookup.
- KSEI individuals are matched by name only. Two different people with one name (e.g. HAIYANTO, 13 issuers) become one node, and a KSEI person can merge with a news person of the same name. This is inherent to the file (it has no investor ID).
- The custodian list is names only. Listed brokers (TRIM, PANS) count as custodian. Kejaksaan (seized stakes flagged CONTROLLER) chains 8 issuers.
- The one-pool smoke run (statistic 0.98) is not G1 evidence; do not tune on it.
