# Entity links: delivery plan (EM, 2026-11-16)

Tracker #315 · ADR-009 (Accepted 2026-11-16) · PM `../product-manager/entity-links.md` · review `.10x/reviews/2026-11-16-entity-links-review.md`.
The owner answered D1–D8 on 2026-11-16: yes to all but D1. The link job keeps the spec's wide queue, which changes steps 2.2 and 2.4 only.

## Sequence
Sizes are dev sessions; QA is one session per two or three tickets. "Write" marks a production write (dry run → backup → owner approval → apply).

### M0: before any code
| Step | Ticket | Work | Size |
|---|---|---|---|
| 0.1 | SYS-113 #290 | These documents; owner answers D1–D8; ADR-009 Accepted; PRD §3 | done once answered |
| 0.2 | SYS-120 #297 (owner part) | Access and the six facts | owner |
| 0.3 | tracker #315 | Rewrite the build order; re-file M1 tickets in bounded form (table below) | 0.5 |

### M1: anchor, ownership, prices
| Step | Ticket | Depends on | Size | Gate to the next step |
|---|---|---|---|---|
| 1.1 | SYS-114 #291 publication timestamp (own one-column migration, **write**) | n/a | 0.5 | one scheduled crawl; per-source share of non-null `published_at` |
| 1.2 | SYS-115 #292 (A1) migration A1 (**write**) | n/a | 0.5 | integration on test DB; applied on production |
| 1.3 | SYS-116 #293 listed companies + alias seed | 1.2 | 1 | row count = CSV; alias seed report for the owner |
| 1.4 | SYS-117 #294 merge tool (tiers, organisations only, exact undo) | 1.3 | 1.5 | apply + undo equal the snapshot (integration); dry-run report on production |
| 1.5 | SYS-117 apply (**write**) | 1.4 + owner's review of tier 3 and the aliases | 0.5 | before/after counts; BBRI, PGAS, BBCA, GIAA rows posted |
| 1.6 | SYS-119 #296 extraction resolves through `entity_resolution` | 1.4 | 1 | one nightly run creates 0 second entities per ticker |
| 1.7 | SYS-118 #295 unique ticker index (**write**) | 1.5, 1.6 | 0.5 | fails before the merge, passes after (integration) |
| 1.8 | SYS-121 #298 KSEI ingest + custodian review | 1.6 | 1 | top-50 holder review attached; latest month loaded |
| 1.9 | SYS-212 #478 groups from ownership | 1.8 | 0.5 | size distribution + five largest groups posted for the owner |
| 1.10 | SYS-120 #297 PriceSource | 0.2 | 1 | live read-only probe: BBCA + IHSG, 60 trading days |
| 1.11 | SYS-213 #479 `group_divergence` price backtest | 1.9, 1.10 | 1 | report in EXPERIMENTS.md → **G1 (owner)** |
| 1.12 | SYS-115c migration A3 + SYS-127a returns/alignment, SYS-127b flags, SYS-127c ranking + task | G1 = continue | 2.5 | task runs on production with one detector |
| 1.13 | SYS-129 #306 detector + SYS-131 #308 outcome filler; daily job scheduled (first slice of OPS-48) | 1.12 | 1.5 | first signals and first 1-day outcomes in `link_signals` |

M1: about 13 dev sessions. Steps 1.1–1.9 need nothing from the owner's price DB; 1.10 onward do.

### M2: news links
| Step | Ticket | Depends on | Size | Gate |
|---|---|---|---|---|
| 2.1 | SYS-115b migration A2 (**write**) | M1 | 0.5 | applied |
| 2.2 | SYS-122 #299 `extract_links` (the spec's queue, state, no board types) | 2.1 | 1.5 | end to end with a fake provider |
| 2.3 | SYS-123 #300 pilot + 150-link hand check | 2.2 | 1 + owner's verdicts | **G2:** ≥ 85% overall, ≥ 80% supplier / customer / lender |
| 2.4 | SYS-124 #301 the pass (**write**, recount + price in the request) | G2 | 0.5 + about 2.5 months of nights at the $1.50 daily cap | queue empty but poison pills |
| 2.5 | SYS-125b `entity_links` view + well-backed by distinct sentence | 2.2 | 1 | refresh + predicate (integration) |
| 2.6 | SYS-127d trigger rule for unlisted entities + SYS-128 #305 `second_order` | 2.5, 1.12 | 1.5 | shadow signals logged |
| 2.7 | SYS-135 #312 newsletter "Terkait" | 2.5, G2 | 1 | edition byte-identical when no link qualifies |
| 2.8 | SYS-133 #310 `/entitas` | 2.5 | 1.5 | page renders without the price DB |

M2: about 8.5 sessions.

### M3: attention and the signal page
| Step | Ticket | Depends on | Size |
|---|---|---|---|
| 3.1 | SYS-126 #303 weekly co-mentions (scope, weight, cap; backfill is a **write**) | M1 merge | 1 |
| 3.2 | SYS-130 #307 `rising_attention` | 3.1 + 8 weeks of baseline (the backfill supplies it from 2026-09) | 1 |
| 3.3 | SYS-134 #311 `/sinyal` | 1.13 | 1.5 |
| 3.4 | OPS-48 #314 full nightly chain, monthly refreshes, runbook, health checks | all jobs | 1 |

M3: about 4.5 sessions.

### M4: gate
| Step | Ticket | Depends on | Size |
|---|---|---|---|
| 4.1 | SYS-132 #309 gate report (events, matched baseline, primary window, direction test) | ≥ 50 trigger events with a matured primary window, per detector | 1.5 |
| 4.2 | SYS-136 #313 "Efek berantai" | owner's `LINK_DETECTORS_PASSED` | 1 |

The gate script itself can be built during M3 and run on synthetic data; the verdict waits for n.

**Total:** about 29 dev sessions, plus the owner's reviews and the waiting time of the forward test.

## Critical path
`SYS-120 owner inputs → PriceSource → backtest → G1 → signal core → first logged signal → ~3–4 months → gate.`
Everything else is parallel to it or behind G1/G2. The single most valuable early action is the owner's SYS-120 answers.

## Parallelism
- 1.1 (timestamp) is independent of everything.
- 1.3–1.9 (entities, KSEI, groups) and 1.10 (prices) touch disjoint files.
- 2.7, 2.8 (surfaces) are parallel to 2.6 (detector).
- Never in parallel: two tickets that edit `knowledge_extractor.py` (1.6) or `newsletter_edition.py` (2.7, 4.2).

## Production writes, in order
| # | Write | Ticket | Undo |
|---|---|---|---|
| 1 | `sitemaps.published_at` | SYS-114 | drop the column |
| 2 | Migration A1 | SYS-115 #292 (A1) | drop the new tables |
| 3 | Entity merge + ticker removals | SYS-117 | `--undo-batch` (exact); pg_dump behind it |
| 4 | Unique ticker index | SYS-118 | drop the index |
| 5 | KSEI rows | SYS-121 | delete `source='ksei'` for that `as_of` |
| 6 | Migration A3 | SYS-115c | drop the new tables |
| 7 | Migration A2 | SYS-115b | drop the columns and the view |
| 8 | Link pass | SYS-124 | delete `source='news'` rows; the money is spent |
| 9 | Co-mention backfill | SYS-126 | truncate the table |

Writes 2–4 may share one approval, as the spec allowed for 1–3.

## Ticket changes to file (D1–D8 answered 2026-11-16)
Use `/write-ticket` for new ones; edit the legacy ones into bounded form when their milestone starts (drafts for M1 in `../senior-engineer/entity-links.md`).

| Action | Ticket |
|---|---|
| Edit | #315 build order = this plan; success criteria per PM |
| Edit | SYS-114, 116, 117, 119, 120, 121 (M1 bounded form + R2/R6 changes) |
| Split | SYS-115 → A1 (keeps #292), A2, A3 (two new SYS ids) |
| Split | SYS-125 → groups (new id, M1) and view (keeps #302, M2) |
| Split | SYS-127 → returns/alignment (keeps #304), flags, ranking + task, unlisted trigger (three new ids) |
| Split | SYS-129 → backtest (new id, before G1) and detector (keeps #306) |
| New | Probe: IDX company profiles as a structured board/subsidiary source (R6), P3 |
| Later (at M2 start) | SYS-122, 123, 124, 126, 132: R7, R8, R9, R4/R5 changes (R1 declined) |

About seven new ids, all SYS. Next free number is checked at filing time.

## Process
- OPS-50 contract throughout: red acceptance tests first, `status: ready-for-qa`, QA closes, three-round cap.
- Dev holds at most six `ready-for-qa` tickets; M1 has thirteen steps, so QA runs after 1.4, 1.9 and 1.13.
- Commit footers `Refs #N`. Every probe, dry run, review and backtest goes in EXPERIMENTS.md the same session.
- Scheduling against the rest: the arcs go-live work (SYS-89, SYS-151, the flag flip and QA's two-week watch) keeps its priority. M1's entity steps start when the dev queue from `backlog-priorities-2026-11-15.md` allows; SYS-114 can go at once.

## Risks to the plan
| Risk | Effect | Answer |
|---|---|---|
| SYS-120 answers come late | M1 stops at 1.9; the forward clock does not start | Ask now; 1.1–1.9 proceed |
| Prices are unadjusted | A new adjustment ticket before 1.11 | Known from fact 2; sized then |
| Alias review is larger than expected | 1.5 slips | The seed only proposes names with ≥ 5 mentions; the long tail goes to tier 3 without review |
| G1 says stop | M3/M4 and 1.12–1.13, 2.6 are not built | By design; M2's links, `/entitas` and Terkait still ship |
| Host memory during mutants or backfills | Runs killed (happened 2026-11-10) | Outside the job windows; the new jobs avoid the crawler's composition root |
