# architect decisions — index

## Active features
- [qa-1013-queue](qa-1013-queue.md) — 2026-10-19: QA 10-13 queue: SYS-144/145 own-subject rule + SYS-146 -nya roots (ADR-021), SYS-194 FTS order, DBT-60/70/71, SRC-62
- [p1-p2-newsletter-fixes](p1-p2-newsletter-fixes.md)
- [rag-search-redesign](rag-search-redesign.md) — tracker #272: components, data flow, boundaries, failure modes (ADR-005)
- [rag-keyword-search](rag-keyword-search.md) — SYS-103: keyword half by rare-word anchors + IDF-weighted coverage, df from pg_stats (ADR-006)
- [chunks-fit-encoder-window](chunks-fit-encoder-window.md) — SYS-109: L2 chunks ≤ 80-word windows that fit MiniLM's 128 tokens (ADR-008); L2-only re-chunk; DBT-64 indexes
- [qa-senior-fixes-2026-10-12](qa-senior-fixes-2026-10-12.md) — 2026-10-12 QA + senior list: SYS-111/139/104/140/141/137/138/112/142, DBT-65/66/67; owner decisions; ADR-010/011/012
- [qa-second-pass-fixes-2026-10-12](qa-second-pass-fixes-2026-10-12.md) — QA second pass 2026-10-12: SYS-138 subject gate (ADR-013), SYS-143/144/145 (ADR-014), DBT-68/69, DBT-67 store_repair module (ADR-015)
- [open-p2-p3-2026-10-12](open-p2-p3-2026-10-12.md) — SRC-59 INVESTORID via sitemap_post.xml, DBT-60 date rule, SYS-91 FAISS posted_at repair
- [newsletter-story-arcs](newsletter-story-arcs.md) — top 3-4 stories as pure-prose arcs: in-edition stage, NEWS_L1 thread finder, model-confirmed `alur` + code guards, `NEWSLETTER_ARCS` switch, no thread store (ADR-016); core seams first: source_check, ask_json, plan/build, own composition root (ADR-017); tracker #336
- ADR-018 (2026-10-17): story-arc causal claims anchored to one quoted source sentence, checked by code; judge shadow-only (SYS-152, SYS-180)
- ADR-019 (2026-10-17): the causal gate matches a claim to ONE link of the quote by direction (cause to cause side, effect to effect side), with sides cut from the source sentences the quote covers; amends ADR-018 decision 2 (SYS-152/181..185)
- ADR-020 (2026-10-18): a causal half is covered whole (owner: every word), names never cross the link, the previous sentence is lent only to a reference, unlisted causal verbs gated (purpose exemption), polarity and hedges carry over, lists checked per item (SYS-188/181/189/185/192/183/187)

- [nli-faithfulness](nli-faithfulness.md) -- ADR-024; arm B training outside the app, ADR-028
- [entity-links](entity-links.md) -- ADR-009 (Proposed): modules, DDL for A1/A2/A3, resolution tiers, gate computation
- [entity-timeline](entity-timeline.md) -- 2026-11-24: ADR-036 (Proposed): corpus-level events; pure complete-linkage atoms + vetoes; hierarchical merges proposed by the tree, each approved by a cached pair judge (parents = moments, atoms = angles; default split, $0.50/day); stable IDs; EVENT_VEC day files (not FAISS); research R0-R5 before build
- 2026-11-29 (night): entity-timeline: ADR-036 amendment proposed: frame-keyed atoms/moments (frame_conflict cannot-links on every member pair) and event_links for reactions/follow-ups; SYS-255 E1 decides (entity-timeline.md).
- [ticker-news](ticker-news.md) -- 2026-11-29: ADR-037 (proposed): fast lane (8 sources, 5-min poll, own tables, no run lock), evidence-tiered ticker tagger (A/M/L + collision list), story grouping (minhash/title), dispatcher (25 msg/s, idempotent deliveries), bot (consent, /hapusdata, Stars), Mayar webhook + /kode, coverage-spike daily post, /saham pages; research E1-E5; tickets T0-T10
- 2026-11-30 ticker-news: ADR-037 accepted (owner revision): tier F, lead-based tier L, event badges, 06:30-20:00 window, quiet hours/caps, `/connect`, recall + badge bars; amendments section at the top of ticker-news.md
- 2026-11-30 (later) ticker-news: ADR-037 V1-V7 applied (Tier F wins + story-level alert; Tier L recap rule; INSIDER dropped; E1b n=150; IDX Channel RSS; E3 bar)
- 2026-11-30 (later) ticker-news: revision 3: `primary_item_id` + per-user deliveries (held/edit/new after 6 h), top-5 outlet edit cap, E4 bars 0.90/0.70 (owner)
- 2026-12-04 ticker-news: SYS-276 AC5 recommendation: INVESTORID/EMITENNEWS are undated, not slow (page time p90 <= 15.4 min), so keep their sitemaps; WARTAEKONOMI gets a faster index (homepage listing) and is digest-only until it passes a 2-day poll; no 2-hour promise (ticker-news.md amendment 2026-12-04)
- 2026-11-30 (evening): [entity-timeline](entity-timeline.md) -- floor v0 designed (ADR-038: nightly `entity_timeline_rows`, key-day selection, no LLM, two tickets) and the story-unit experiment E4 (STORY panel task + calibration first, then a cold run on a fresh draw).
- 2026-11-30 (night): owner prefers ADR-036 and calls it good enough: ADR-038 withdrawn, E4 dropped, build lane (a)-(d) next on the SYS-252 arm; replacement acceptance (LB >= 0.80 on a fresh draw, labels unchanged, weekly live panel monitor) awaits the owner's confirmation ([entity-timeline](entity-timeline.md)).
- [rag-vector-store](rag-vector-store.md) -- 2026-12-05: ADR-040 draft 4 reviewed: approve with 9 changes (consumer inventory + port methods, DBT-43 test, reconcile-style outbox, Qdrant-down degradation, measured memory, dense-path/standalone gates, every MiniLM caller in Phase 3, snapshots off WSL2, IVF-SQ8+IDMap alternative named); owner approved, ADR-040 draft 5 accepted: single reconciler writer, port takes vectors, failure table, ONNX split out
- 2026-12-05 ticker-news: SYS-277 AC5 assessment: demotion-only rules cannot pass E1 (in-sample stack LB 0.9405, recall 0.7069); proposed method search, arm A two-sided rules vs arm B rules + out-of-family verifier on the ambiguous band (B preferred, fail-closed); frozen draws, n = 300 held-out (ticker-news.md amendment 2026-12-05)
- 2026-12-05 (later) ticker-news: SYS-286 AC5 (WINNER: NONE, Arm B 3/150 LB 0.951 recall 0.836): owner chose one bounded tightening round B' (list-headline demotion, verifier unchanged, fresh disjoint Nov 150 draw, ~$0.04), then the better of B/B' is frozen for T2 with no second round (ticker-news.md amendment 2026-12-05 later)
