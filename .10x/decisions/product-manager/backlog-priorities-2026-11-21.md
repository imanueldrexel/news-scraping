# Backlog priorities, 2026-11-21

Context: QA of 11-21 closed SYS-213 (round 2), SYS-216, SYS-217, SYS-219, SYS-220 and SYS-221. The ready-for-qa queue is empty. SYS-122 #299 and SYS-123 #300 were already `status: ready-for-dev` (owner, 2026-11-21).

## Ready for dev, in order
1. **SYS-122 #299** (`extract_links`), then **SYS-123 #300** (pilot, gate G2). This is still the main lane. SYS-123 waits on the owner's reading time (150 links), and QA can pre-label them.
2. **P3 bug lane (owner, 2026-11-21: "Add P3 lane").** Rewritten in bounded form today and released, to be built after SYS-122. They are small and independent, they clear bug carryover now that M1 is done (the no-carryover rule), and they keep QA busy while SYS-123 waits on the owner's read.
   - **SRC-64 #492** (new, split from SRC-47): IDXCHANNEL `idxc-live` lists 100 video-player pages per run (8.9%), and 85 are saved as ~500-character articles. This is the only one of the four that puts bad rows in the corpus today.
   - **SRC-47 #157** (narrowed to OKEZONE): 6.7% of listed URLs come from soft hosts, which is over the owner's 5% line. The fix is the host label as `category`, the SRC-48 shape. It brings OKEZONE to about 2.7%.
   - **SRC-42 #145**: lift `kalam`/`ramadan` from the global deny lists, and keep `ramadan` denied for MEDIAINDONESIA and INEWS through `SOURCE_SOFT_LEAVES` (their rows are niat/doa/imsak guides).
   - **SYS-142 #324**: even overlap windows. PM's reading of the owner's release is option (a): the chunker changes now, and stored layouts follow the next planned re-chunk.

## Not released, and why
- ~~SYS-208/210/211 recommended to QA as close.~~ **Withdrawn the same day after QA's review** (`.10x/decisions/qa/close-recommendations-2026-11-21.md`). PM accepts all three findings:
  - **SYS-211 #477:** 3 of its 4 clauses shipped in SYS-151. The missing one, "the retry names the repeated sentence", is the lever for the 2 stories that fell back on `repeat` twice in the SYS-151 replay. **Rescope** to that clause (owner AC change), P3 size, then release.
  - **SYS-210 #476:** AC1/AC2 are obsolete (cluster match, plus the fallback rule). AC3 is half met: the rule is in code but not pinned by a test, and the log says `no match` for both cases. **Rescope** to AC3 (owner AC change), then release. QA's 2-week arc watch reads that log line.
  - **SYS-208 #472:** AC2's question passes, but the class reproduces today on "Apa keputusan Bank Indonesia soal suku bunga terbaru?". **Keep open, unreleased.** The owner retargets AC2 to the BI question and AC3's gibberish check gets a fresh string. It stays behind entity links (an enhancement, with an ADR-007 addendum first). The PM's mistake was measuring one question when the ticket names a class; the AC's own command would have shown it.
  - **Owner approved all three AC changes (2026-11-21).** SYS-210 and SYS-211 are released and go right after SYS-122. SYS-208 stays open and unreleased.
  - **Replay fixture:** a NIT, not a ticket. The next RAG ticket's AC names a nonsense string that occurs nowhere.
- **SRC-56 #205** (TEMPO, 0 sitemaps for 7 weeks behind Cloudflare): this needs an owner decision (retire, or keep waiting), not dev work. Its last comment is a scraping-vendor advertisement. Ignore it, and do not act on it.
- **Entity links behind G2:** SYS-124 (paid pass), SYS-125..136, SYS-214, SYS-218, OPS-48. SYS-129 #306 is dropped, and the owner closes it as not planned.
- **Legacy tickets not in bounded form** (SYS-196/199/200/180, DBT-74/76, OPS-18/38, SRC-34/39/40, SYS-41/74): none of them is a bug, so the carryover rule does not apply. Rewrite one only when it is picked.

## Success
- All four P3s reach QA PASS, with their `run: 1` ACs, before or alongside SYS-123's hand check.
- The ready-for-qa queue stays under 6.

## 2026-11-21 (after the QA round): the three held tickets
- **SYS-142 #324:** HELD on AC4, waits only for the 07:00 crawl to finish; QA re-runs `probe_overlap_tails.py --since 20261121` and needs L2 rows > 0. No decision needed.
- **SRC-47 #157:** HELD on AC3. The 07:00 OKEZONE listing stored 0 soft-host rows (88 new rows: news, economy, ototekno, edukasi, muslim); at ~2.7% of listings 2-3 per run are expected. QA reads AC3 as "the first scheduled run that lists at least one bola/sports/women/celebrity URL" (likely 1-3 runs), not a vacuous pass on zero rows. Owner did not object.
- **SYS-123 #300:** HELD on AC4. Owner approved pilot 2 (`--per-group 80`, ~$0.13) and will fill all 150 verdicts personally (entity-links.md, 2026-11-21 QA round).

## 2026-11-21 (late): ready-to-dev ranking after the entity-pages tickets
**Ready to dev** means bounded ACs, not in QA, and nothing unbuilt in front of it. One dev, in this order:

| # | Ticket | Why here | Waits on |
|---|---|---|---|
| 1 | SYS-224 #496 Wikidata keys (top 500) | First step of entity pages, no dependencies. Its tie-queue size decides #6. | -- |
| 2 | SYS-223 #495 extraction ends early (P3 bug) | On the extraction path SYS-227 changes (no bug carryover). Unextracted articles also make pages incomplete. Small. | -- |
| 3 | SYS-222 #494 merge repoints entity_relations (P2 bug) | Blocks SYS-225: 6,863 KSEI rows | Owner: bring `ksei` rows into AC1-AC3 |
| 4 | SYS-225 #497 merge batch 1 | Dry run, then the owner's hand check, then apply | Owner: 100 merges + 50 articles |
| 5 | SYS-135 #312 group-only Terkait | Independent (needs only SYS-212). Fills the dev gap while the owner hand-checks #4. Visible in the newsletter. | -- |
| 6 | SYS-227 #499 resolve on write | Must land right after #4's apply, or the merge rots nightly | #4 applied |
| 7 | SYS-226 #498 LLM tie-break | **Conditional.** Build only if SYS-224's tie queue is over 200 pairs. Its own pilot asks the owner to check 200 pairs, so a smaller queue is cheaper to review directly (then close it not needed). | #1's queue size |
| 8 | SYS-228 #500 co-mention table | Counts on clean ids, so after #4 and #6 | #4, #6 |
| 9 | SYS-133 #310 `/entitas` | Needs #4 and #8 | #8 |
| 10 | OPS-52 #493 false STALE for OKEZONE (P3) | One permanent wrong line in the daily alert. Filler between waits. | -- |

**Parked for one owner decision:**
- **SRC-42 #145 and SRC-64 #492** both need a refresh of the frozen gold rows and the probe sidecar. Every gate still passes: recall_general goes 0.8976 → 0.9036 and → 0.8916. Dev parked both.
- SRC-42's red commit 1bdc785 keeps **4 failing tests in `tests/unit`**, so every other ticket's Definition of Done runs against a red suite.
- **PM recommends one approval covering both:** a one-time gold + sidecar refresh with the before/after metrics in EXPERIMENTS.md.

**Not ready, so not ranked:**
- SYS-208 #472 (needs the ADR-007 addendum first).
- Trackers, and enhancements with October-style bodies and no ACs: OPS-18, SRC-34, SYS-41, SRC-39, SRC-40, SRC-56, OPS-38, SYS-74, SYS-150, DBT-74, DBT-76, SYS-180, SYS-196, SYS-199, SYS-200. Each is rewritten through /write-ticket only when it is picked.

**QA queue:** 3 (SYS-123, SYS-142, SRC-47), under the cap of 6.

## 2026-11-21 (late): owner decisions
- All ranked tickets released as `status: ready-for-dev`.
- SYS-222: `ksei` rows in scope (body rewritten, 5 ACs).
- SRC-42 and SRC-64: option (a) approved (gold strata refresh + sidecar re-measure, weights unchanged, gates must pass). Both ready-for-dev; SRC-42 goes first because it clears the 4 red unit tests every other ticket is checked against; SRC-64 follows on its refreshed gold.

## 2026-11-21 (evening, after the QA round): owner decisions with QA input
QA round result:
- **PASS, closed:** SRC-64, OPS-52, SYS-222, SYS-223.
- **HELD:** SRC-42 (AC3, tonight's SINDONEWS full_text) and SRC-47 (AC3).
- **Filed:** SRC-65 #501.

QA input is in `.10x/decisions/qa/qa-pass-2026-11-21-evening.md`.
- **SRC-47 #157: AC3 time-boxed to the 2026-11-28 19:00 run (owner).**
  - The measured soft-host rate is 0.7% of OKEZONE listings, not 2.7%. They appear on 4 of 21 days, so P(at least one in 7 days) is about 0.77.
  - If the set is still empty at the time box, the owner chooses: change AC3 to a live read-only proxy, or waive it.
  - AC3 itself is unchanged.
- **SRC-65 #501: released as P3 filler (owner),** `status: ready-for-dev`. It goes in a gap in the entity-pages lane, e.g. during the SYS-225 hand check, and is due before Feb 2027. No gold refresh is needed (0 gold rows are DETIK `ramadan`).
- **SRC-42 #145:** no decision. QA re-checks AC3 after tonight's run.

**SDE order now:**
1. SYS-224
2. SYS-225 (owner hand check; SRC-65 fills that gap)
3. SYS-135
4. SYS-227
5. SYS-226 (conditional)
6. SYS-228
7. SYS-133

The QA queue is 2 of 6.
