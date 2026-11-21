# SRC-64 (#492) -- IDXCHANNEL: idxc-live lists 100 video-player pages per run; 85 are saved as ~500-character articles under category video
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-11-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given an IDXCHANNEL sitemap index fixture that holds `idxc-live`, when the crawler picks branches, then `idxc-live` is dropped and every other kept branch is unchanged, including `foto`, the desk SRC-45 kept. | | no |
| AC2 | unit | Given the category gate, when it is asked about IDXCHANNEL, then `category_gate("video", "IDXCHANNEL")` is `deny`, `category_gate("foto", "IDXCHANNEL")` is not `deny`, and `category_gate("video", "DETIK")` is unchanged. | | no |
| AC3 | live: `venv\Scripts\python.exe scripts/experiments/verify_branch_scope_live.py --website IDXCHANNEL` | Given the change, when the probe runs, then it reports 0 `video-1` URLs, and `foto-1` is still listed (about 100, the kept desk). | | no |
| AC4 | live: `venv\Scripts\python.exe scripts/check_crawlers.py --website IDXCHANNEL --sample-size 2` | Given the change, when the check runs, then IDXCHANNEL is healthy. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_src64_acceptance.py -q`

## Out of scope
- The 85 `video` articles already saved: removing saved articles is a production write and needs its own owner decision.
- `foto-1` / `foto`, which stays kept (SRC-45). Other sources' video feeds.
- Reading video transcripts or any other video content.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
- 2026-11-21 owner: option (a) approved, including the recall_general 0.8976 -> 0.8916 drop. Inside this ticket, refresh the gold strata in place (labels unchanged, the 6 `video` rows stay labelled news) and re-measure the sidecar; weights unchanged, every SYS-37 gate must still pass. Start after SRC-42 lands, on its refreshed gold.
- 2026-11-21 dev: parked before the red commit. AC2's `video` deny for IDXCHANNEL (SOURCE_SOFT_LEAVES["IDXCHANNEL"] = {idxc-live, video}, SOFT_BRANCH_DENY pointing at it) moves 5 frozen gold strata and the sidecar's recall_general 0.8976 -> 0.8916 (gates still pass): all 6 gold `video` rows are labelled news. Same gold/sidecar refresh blocker as SRC-42; owner decides.
