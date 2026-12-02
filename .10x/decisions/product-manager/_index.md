# product-manager decisions — index

## Active features
- [knowledge-extraction-provider](knowledge-extraction-provider.md) — DeepSeek for extraction, finance-first; pending SYS-39 bake-off (#125)
- [night-2026-10-04-p1-p2](night-2026-10-04-p1-p2.md) — closed event_type list, outlets are not entities, SRC-03 won't fix, SYS-67 as scoped
- [newsletter-5min-edition](newsletter-5min-edition.md) — 5-minute phone edition (editor pass, structured summaries, phone PDF, Telegram text); tracker #244; P0 SYS-82/83/80; not started
- [rag-search-redesign](rag-search-redesign.md) — **next top priority (owner 2026-10-07)**: RAG search web UI; tracker #272, SYS-92..SYS-102 (#261-#271); owner decides SYS-98 provider and SYS-102 mockup
- [qa-senior-fixes-2026-10-12](qa-senior-fixes-2026-10-12.md) — 2026-10-12 QA + senior list: SYS-111/139/104/140/141/137/138/112/142, DBT-65/66/67; owner decisions; ADR-010/011/012
- [newsletter-story-arcs](newsletter-story-arcs.md) — **owner aligned 2026-10-13**: top 3-4 stories told as pure-prose arcs over ≤ 30 days (L1 vector thread finder + arc prompt + guards), replay A/B as the ship gate; P1 story memory. ADR-016 accepted; tracker #336, SYS-147..152 = #337..#342; next SDE. **2026-11-10 (owner): no false fact is the aim; acceptance raised only by repairing non-fact refusals (SYS-203 #457, ADR-033); fact checks never loosened; 90% target replaced**

- [nli-faithfulness](nli-faithfulness.md) -- scope and success, 2026-10-25

## 2026-11-14 owner decisions
- SYS-204 #462 (repair contrast words, newsletter-story-arcs), SYS-205 #463 (colloquial openers, rag-search-redesign), SYS-206 #464 (hedged completion, P2, newsletter-story-arcs), owner reads on #126/#239/#240/#242 delegated to QA (newsletter-5min-edition).
- [backlog-priorities-2026-11-15](backlog-priorities-2026-11-15.md) -- queue drained; owner call on #342 AC4, then SYS-204/205/207/112

- 2026-11-15 later: arcs go live soon, ADR-031 stays, SYS-196 held (newsletter-story-arcs.md); SYS-89 criteria set.
- [entity-links](entity-links.md) -- 2026-11-16: success measures, milestones M0-M4, owner decisions D1-D8 (awaiting answers)
- 2026-11-17: SYS-151 AC1 -> whole-cluster same-story signal (`cluster_ids`); AC4 kept until the replay, which reports fallbacks too (newsletter-story-arcs.md).
- 2026-11-17 later: SYS-151 AC4 changed (owner): memory must do no harm (fallbacks 8 = 8; 0 unattributed facts by QA's hand-check); repetition moves to QA's live 2-week watch (newsletter-story-arcs.md).
- [backlog-priorities-2026-11-17](backlog-priorities-2026-11-17.md) -- dev queue empty; owner released SRC-63, SYS-209, then entity-links M1 SYS-117/118/119/121 (`status: ready-for-dev`); SYS-211 to QA as superseded
- 2026-11-18: SYS-120 price facts answered (parquet lake, not a DB); owner: IHSG gaps fixed at source (springboard#45) + SYS-120 AC5 guard (entity-links.md)
- [backlog-priorities-2026-11-19](backlog-priorities-2026-11-19.md) -- owner released SYS-215, SYS-118, SYS-212, SYS-213 (`status: ready-for-dev`); G1 now waits only on the owner's KSEI file; SYS-208 re-measure first
- 2026-11-19: KSEI file in hand (monthly, reminder on the 7th); owner-group rule = >= 20% OR issuer controller/affiliate flag, custodians excluded; SYS-121/SYS-212 AC5 added (entity-links.md)
- [backlog-priorities-2026-11-20](backlog-priorities-2026-11-20.md) -- owner released SYS-216, SYS-217, SYS-219 (`status: ready-for-dev`) so the groups and sectors are right before SYS-213's G1 backtest; SYS-218 waits for SYS-125
- 2026-11-21: production loads done; G1 FAIL (0.979, p 0.99), owner's call on #315 next; SYS-220 #490 released with option A (no overwrite of a stored sector by an empty cell); sector freshness parked until G1 (entity-links.md).
- 2026-11-21: **G1 decided**: FAIL; group_divergence dropped (SYS-129 not built); continue to the M2 pilot only (A2, SYS-122, SYS-123 -> G2); paid pass SYS-124 waits on G2; sector freshness parks until M4 (entity-links.md).
- 2026-11-21: M2-to-G2 tickets in bounded form: SYS-221 #491, SYS-122 #299, SYS-123 #300 (the pilot writes no rows); awaiting release (entity-links.md).
- [backlog-priorities-2026-11-21](backlog-priorities-2026-11-21.md) -- QA queue empty; SYS-122 -> SYS-123 stay the main lane; P3 lane released (owner): SRC-64 #492 (new), SRC-47 (OKEZONE only), SRC-42, SYS-142; SYS-208/210/211 recommended to QA as close (re-measured / superseded by SYS-151)
- 2026-11-21 (QA round): SYS-122/210/211 closed; held: SYS-142 (crawl), SRC-47 (needs a run that lists a soft-host URL), SYS-123 (owner approved pilot 2, ~$0.13, and fills all 150 verdicts) (entity-links.md, backlog-priorities-2026-11-21.md).
- 2026-11-21 (evening): **G2 FAIL** (0.567; supplier_of 0.424, lender_to 0.500; two raters, kappa 0.89). Owner aligned with CTO: the programme stops at clean KB (Terkait SYS-135 is not built: group-only rewrite or drop is the owner's open call); SYS-124/127/131/A3/M3/M4 not built; re-open only on a stronger model or a named consumer (entity-links.md).
- [entity-pages](entity-pages.md) -- 2026-11-21: after G2's stop, build cross-portal entity pages for politics/economy/companies on mentions + co-mentions only; phase 1 head canonicalisation (KPK is 8 entities) + resolve-on-write, then /entitas + group Terkait, then watchlist + scoped Q&A; **owner aligned 2026-11-21 late**: batch 1 = top 500 via registries/Wikidata first, bars pre-registered (merge precision >= 0.95, rail noise <= 20%), tokoh terpegah separate; tickets next (P0-P2)
- 2026-11-21 (evening, QA round): SRC-64/OPS-52/SYS-222/SYS-223 closed; SRC-47 AC3 time-boxed to the 11-28 19:00 run (owner); SRC-65 #501 released as P3 filler (backlog-priorities-2026-11-21.md).
- 2026-11-22 (night): SYS-228 rail check FAIL (69/250, strict); recommend same-story rail for SYS-133, re-test only on a new ticket with fresh anchors; owner may override (entity-pages.md).
- 2026-11-23: owner: a required feature must go on; one experiment never decides it. Rail v1 FAIL becomes dev data; multi-draw method search proposed (entity-pages.md). PM principle: a failed check starts a method search, not a fallback.
- 2026-11-23: **no owner hand checks** (owner, ADR-035, `../cto/quality-judging.md`). PM rules: never write an `owner` AC for labelling; a quality bar is measured in a research experiment before its build ticket is released. AC changes: SYS-135 AC4 and SYS-225 AC4 to `live:` checks (both back to ready-for-dev), SYS-226 AC3 and SYS-228 AC5 decided as failed. OPS-53 #509 filed and released.
- 2026-11-23 (evening): held tickets resolved with QA + CTO, owner decided: SRC-47 AC3 -> replay (PASS), SYS-225 AC4 -> judge every merge + per-merge undo, SYS-135 AC4 + name check, run ACs keep 3 runs (../qa/held-tickets-2026-11-23.md).
- 2026-11-23 (late): QA blockers -- SYS-231 #511 released now (AC3 unchanged); SYS-133 #510 held until SYS-234 #507 is handed off, AC5 stays cold (entity-pages.md).

- [quality-judging](quality-judging.md) -- 2026-11-23 night: PM+CTO proposal on SYS-135 N, Gemini capacity, SYS-225 prune, rail judge 0.52, and a kappa/negatives floor for calibration (OPS-54 proposed); awaiting owner
- [entity-timeline](entity-timeline.md) -- 2026-11-24 ADR-036 accepted; research lane filed (OPS-57 #515, SYS-236..241 #516-#521), build lane drafted; owner aligned: "Linimasa" on /entitas, key moments = clustered central articles over time with a short generated label (scope B); no backfill; salience = canonical volume x effective outlets x entity-relative Kleinberg burst x refer-back; gates purity LB >= 0.90 (n 100, <= 5) + label LB >= 0.95 (n 118, <= 2) after judge calibration on spliced moments; research (purity sweep, top 20 entities) now, build after SYS-133; P1
- 2026-11-25: QA queue 1 (SYS-135 HELD to ~12-08). Owner released OPS-59 #526 before SYS-240; SYS-232/233/235 kept unreleased. Dev: SYS-242, SYS-239, OPS-59, then SYS-240, SYS-241 (entity-timeline.md).
- 2026-11-25 (later): dev draw frozen; OPS-60 #527 guard (refuse overwrite, `--out`) released before SYS-240; "A" stays in the draw (entity-timeline.md).
- 2026-11-25 (PM check, owner): **lane A, ship /entitas first**: SYS-234 #507 and SYS-235 #508 released; dev order SYS-234 -> SYS-133 r2 (#510) -> SYS-235; SYS-240 R2/R3 resume when memory allows; the 1,855 existing initials-only entities need a separate owner decision (entity-pages.md).
- 2026-11-29 (later): SYS-252 AC4 -> recommend iterate (round 3, SYS-254 proposed: merge-judge rubric parity + far-member edge check, <= $3); held-out run not filed (purity 87/100, LB 0.805); label_support PASS; awaiting owner (entity-timeline.md).
- 2026-11-29 (later): owner chose option A on SYS-252 AC4; SYS-254 #541 filed + released (rubric parity x worst-pair edge check, cut 0.07, <= $3) (entity-timeline.md).
- 2026-12-03: owner fixed the row unit: one case per row, cut at 7 days (existing limits). Next: freeze the case guide (research), then swap SYS-260 AC4 rulebook; mention-level route held (entity-timeline.md).
- 2026-12-03 (later): SYS-273 #578 filed (case-unit research); SYS-266/270/272 marked obsolete for QA; GLM dropped (r19) (entity-timeline.md).
- 2026-11-29 (night): SYS-254 FAIL (87/100). Deep research: the moment unit is the problem. Owner chose frame unit + E1/E2; filed + released SYS-255 #542 (frame kill test) and OPS-63 #543 (panel false-fail on real pure anchors) (entity-timeline.md).
- [entity-timeline](entity-timeline.md) -- 2026-11-29 late night: SYS-255 E1 = KILL for the v1 frame rule; owner chose B (floor interim + E3 SYS-256 #544, dev draw B SYS-257 #545, E1b SYS-258 #546, E2 OPS-63 #543), all `status: ready-for-dev`
- 2026-11-29 (night, after QA): owner confirmed OPS-63 AC5 (next gate run: n=400, pass at 370, stop at the 31st failure; n=100 does not stay) and SYS-256 AC4 (release the floor build ticket; filed after SYS-133 passes QA) (entity-timeline.md).
- [ticker-news](ticker-news.md) -- 2026-11-29: first revenue feature, owner aligned on scope B: retail IDX investors; ticker-link precision gate (LB >= 0.95) -> free 'why it moved' post (Telegram + /saham pages) + hourly market-hours crawl + free watchlist bot -> freemium paid tier at ~200 watchlist users (VPS first); goal MRR >= Rp 2M within 6 months of paid launch; facts + links only; P1, **starts after the entity-timeline lane** (owner)
- 2026-11-29 (later): ticker-news scope amended by the CTO/architect round: price-free v1 (D1), Stars + web (D2), no LLM summary (D7, vetoable), goal math 51 payers ~ 1-2.4k free users; gates E1/E2 before the build (ticker-news.md)
- 2026-11-30 ticker-news: ADR-037 accepted; conversion target 5% -> 2%; badges, tier F, quiet hours, web membership added to scope (ticker-news.md)
- 2026-11-30 (later) ticker-news: ADR-037 revision 2 verdicts: INSIDER badge out of v1; analyst pieces digest-only; recap articles never alert (ticker-news.md)
- 2026-11-30: SYS-258 E1b = KILL (pure frame-split UB 0.66-0.69 vs 0.20 on dev B); frame unit ends; PM recommends floor v0 now + one story-unit experiment after a $0 recount; owner decides AC5 (entity-timeline.md).
- 2026-11-30 ticker-news: owner confirmed V2 (Tier F wins over badges); V5/E2 noted; user stories for V2/V5/E2 recorded (ticker-news.md)
- 2026-11-30 (later): owner chose floor v0 now + one bounded story-unit experiment (E4); $0 recount: no frame slot separates split-pure from mixed; E4 needs a `story` panel task first; design to architect/CTO (entity-timeline.md).
- 2026-11-30 (evening): SYS-258 PASS/closed, SYS-133 closed: floor v0 gate cleared; tickets wait on the architect's floor design (salience cut, storage, page, live purity check) and the E4 design (entity-timeline.md).
- 2026-11-30 (later) ticker-news: revision 3: E4 0.90 + recall 0.70 (owner), SUSPENSI/UMA covers lifting + UMA if supply >= 73
- 2026-11-30 (night): ADR-036 build lane filed as SYS-259..263 (#549-#553), P1, in order; only SYS-259 is ready-for-dev; SYS-263 waits on the owner reading the SumoPod balance ([entity-timeline](entity-timeline.md)).
- 2026-11-30 (PM check after SYS-259 QA r1 HELD AC4): owner chose to migrate prod tonight and release SYS-260 #550 now (start-only waiver of the QA-passed rule); SYS-261..263 stay strict ([entity-timeline](entity-timeline.md)).
- 2026-11-30 (evening): dev queue while SYS-259 AC4 is HELD: owner skips SYS-260 #550; dev order SYS-235 #539, SYS-264 #554, SRC-66 #547, OPS-62 #538 (all `ready-for-dev`); DBT-87 and SYS-261..263 not for dev ([entity-timeline](entity-timeline.md)).
- [backlog-priorities-2026-11-30](backlog-priorities-2026-11-30.md) -- 2026-11-30 (night): QA closed SYS-264/SRC-66/OPS-62/SRC-67; owner: SRC-68 #556 tonight (FAISS re-date, no code, before the 07:00 crawl), then SYS-260 #550 (skip lifted)
- 2026-12-01: SYS-260 in dev; SRC-68 closed; trackers #25/#56/#244/#272 closed; next closes: SYS-255, #539, then held ACs (backlog-priorities-2026-11-30.md).
- 2026-12-01 (PM): SYS-260 AC4 FAIL (161/200, LB 0.755); owner chose a hard moment-size cap of 4, measured first by SYS-266 #558 (dev B, bar LB >= 0.80); SYS-260 stays in dev, SYS-261..263 behind it; SYS-265 passed, its build ticket waits ([entity-timeline](entity-timeline.md)).
- 2026-12-01 (PM): SYS-267 #559 filed (rising list replaces the raw-count 'ramai dibahas' on home + /entitas; ADR-039; P2, unreleased) ([entity-pages](entity-pages.md)).
- 2026-12-02 (PM): SYS-267 #559 released (`status: ready-for-dev`, owner); ADR-039 accepted; AC3/AC4 now say dev adds `--shipped`/`--lists` ([entity-pages](entity-pages.md)).
- 2026-12-02: [scraper-health-2026-12-02](scraper-health-2026-12-02.md) -- SRC-69 #567 LIPUTAN6, SRC-70 #568 MERDEKA (P2), SRC-71 #569 TIRTO (P3) filed, not released; SRC-72 #570 PIKIRANRAKYAT 403 (P2) filed later the same day, not released.

- [scraper-scope](scraper-scope.md) -- 2026-12-02: SRC-39 #133 is the one scope ticket, SRC-34 #124 recommended closed as superseded (QA/owner closes); first wave IDNTIMES + SUARA, then INEWS, ANTARANEWS; TEMPO/TIRTO blocked by Cloudflare; owner asked about extraction-budget headroom; P2, not scheduled
- 2026-12-02 (later) scraper-scope: filed SRC-73..76 (#571-#574), bounded, not released; owner moving all LLM calls to GLM (not ticketed) (scraper-scope.md)
- 2026-12-03 (PM, after DBT-88 PASS + SYS-259 HELD AC4 on 3 nights from 12-03): dev next = **SYS-273 #578** (only released ticket; #577 fixed in 1bc5bc3; gates SYS-260 -> 261..263). Guardrails: no SYS-273 run overlapping the 21:00 nightly (SYS-259 AC4 count), check SumoPod headroom >= $1.50 first. Runner-up if a second lane is released: SRC-72 #570 (P2 bug, PIKIRANRAKYAT 403) ([entity-timeline](entity-timeline.md)).
- 2026-12-03 (later): owner released SRC-72 #570; the 403 already cleared (crawl_log 8868/8923 completed 168/316, health OK 12-02 22:30 UTC), so AC2 looks met and AC3 reads "flap"; dev = AC1 probe + EXPERIMENTS entry, ~small ([scraper-health-2026-12-02](scraper-health-2026-12-02.md)).
- 2026-12-03 (late): owner AC3 "close as a flap"; SRC-72 #570 QA PASS, closed. Second lane free.
