# Backlog priorities, 2026-11-19

Context: the 11-17 batch is drained. SRC-63, SYS-209, SYS-117 (applied on production 11-18) and SYS-120 (AC3 passed after springboard#45, 11-19) are closed. SYS-119 is ready-for-qa, HELD on AC4 (the 11-19 21:00 extraction is the first valid run). SYS-121 is ready-for-dev but practically blocked: it parses a real KSEI file, and the owner has not supplied one. `NEWSLETTER_ARCS=1` is live.

## Released to dev (owner, 2026-11-19): labelled `status: ready-for-dev`
Order after SYS-121:
1. SYS-215 (#484, P2 bug). Clear non-IDX organisation tickers through `entity_ticker_removals`, which is the owner's 11-18 decision. It blocks SYS-118's index and the literal reading of SYS-119 AC4 query 1. AC4 is a production write: backup + owner approval.
2. SYS-118 (#295). Its hold (SYS-117 on production) has lifted. AC3's production index waits on SYS-215 AC4.
3. SYS-212 (#478). Released before SYS-121 reaches QA, which departs from the 11-17 rule. The reason: SYS-121 waits on the owner's file, not on code, and AC1-AC3 are pure union-find. AC4 waits on the KSEI data.
4. SYS-213 (#479). SYS-120 is closed. AC1/AC2 are synthetic. AC3's live backtest needs groups, so it needs the KSEI file. AC4 is the owner's G1 decision.

Cost: SYS-119 + SYS-121 + these four fill the 6-ticket ready-for-qa cap, and most of them will be HELD on owner inputs. Dev stops at the cap.

**Critical path to G1 is now the owner's KSEI > 1% holder file**, not code.

## Not released, and why
- SYS-208 (#472): its blocker, SYS-195, closed 11-15, but the ticket says to re-measure first. Run `probe_rag_rank_breakdown.py --replay --followups`. Release only if "Siapa Menteri Keuangan sekarang?" still gets fewer than 2 of 3 on-topic top cards; otherwise close it as not needed.
- SYS-210 (#476), SYS-211 (#477), SYS-196 (#426): the arcs flag is on, so the 2-week live watch is their trigger. SYS-211 is QA's close-as-superseded.
- M2+ (SYS-122..136, SYS-214, OPS-48): behind G1.
- P3 bugs and tech debt (SYS-142, SRC-56/47/42, DBT-74/76, SYS-74): after M1.
- SYS-199/200: date-gated data work.
