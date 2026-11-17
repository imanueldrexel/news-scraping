# Backlog priorities, 2026-11-17

Context: the dev queue was empty (no `status: qa-failed` and no `status: ready-for-dev` tickets). SYS-151 (#341) is the only ready-for-qa ticket and waits on QA's hand-check under the changed AC4, with no dev work. The arcs go-live no longer needs dev time, so the hold on entity-links that `backlog-priorities-2026-11-15.md` set ends here.

## Released to dev (owner, 2026-11-17): labelled `status: ready-for-dev`
The orchestrator takes P-labelled tickets first, then oldest first. That gives this order:
1. SRC-63 (#480, P2 bug). OKEZONE writes the sitemap's render time into `published_at`, and SYS-114's first-seen rule never corrects it. Every crawl adds wrong rows to the timestamp that M1's before/after-16:00 signal reads. Clearing the rows already written is an owner-approved production write.
2. SYS-209 (#474, P2 bug). The live edition hides a returning story that reports a new event but no new number (SYS-89 AC1 names "number or event").
3. SYS-117 (#294). The merge tool, with a dry run and an exact undo (production write 2; AC5 needs the owner).
4. SYS-118 (#295). One entity per ticker, as a unique index (production write 3; needs SYS-117 applied on production).
5. SYS-119 (#296). Extraction resolves organisations against `listed_companies` and aliases, so no new duplicates appear.
6. SYS-121 (#298). The KSEI > 1% shareholder ingest. AC4 needs the owner to review the top 50 holders.

Six tickets is the ready-for-qa limit, so dev stops after these until QA drains the queue.

## Not released, and why
- SYS-120 (#297): blocked on the owner's price-DB access and six facts. SYS-213 (#479) depends on it.
- SYS-212 (#478): depends on SYS-121's data. Release it when SYS-121 reaches QA.
- SYS-210 (#476) and SYS-211 (#477), both SYS-151 follow-ups. SYS-151's changed AC1 (`cluster_ids`) and AC2 (per-sentence guard, which also covers a repaired arc via B1) passed QA in round 3. That covers SYS-211's AC1-AC3 and SYS-210's AC1. QA should check SYS-211 and close it as superseded. SYS-210 AC3 (a fallback story stores no latar, the Gibran miss) is still open, but its AC1 cites `terkait_ids`, so rewrite it after the 2-week live watch, if that watch shows misses.
- SYS-214 (#482): blocked by SYS-122/125/133 (M2-M3).
- SYS-208 (#472): blocked until SYS-195 passes QA (re-measure first).
- SYS-196 (#426): held behind the arcs live watch (2026-11-15 decision).
- SYS-200 (#430): the natural-set top-up was due around 11-17. It is date-gated data work, not dev.
- P3 bugs SRC-56, SRC-47, SRC-42 and SYS-142, plus tech debt DBT-74/76 and SYS-74: after M1.
