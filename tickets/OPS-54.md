# OPS-54 (#512) -- Judge panel: second judge glm-5.3-flash through SumoPod, priced at its own rate (replaces gemini-2.5-flash on the free tier)
Status: qa-passed
Round: 1 / 3
Red commit: dd4cb10
Contract frozen: 2026-11-23

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given `scripts/judge_panel.py`, when the panel is built, then its two judges are `deepseek-v4-flash` and `glm-5.3-flash`, both called at `OPENAI_BASE_URL` with `OPENAI_API_KEY`. Without `GEMINI_API_KEY` it still builds, and without `OPENAI_API_KEY` it refuses with a named reason. | tests/unit/test_ops54_acceptance.py::test_ac1_the_two_judges_are_deepseek_and_glm_on_the_sumopod_key_and_gemini_is_not_needed, ::test_ac1_without_the_openai_key_the_panel_refuses_naming_it | yes (QA r1: passed; judge-pair, base-url and key-refusal mutants red) |
| AC2 | unit | Given a `glm-5.3-flash` reply of 954 input and 231 output tokens, when the panel logs it, then `eval:glm-5.3-flash` is logged with cost 954 × 0.015 / 1e6 + 231 × 0.25 / 1e6 (≈ $0.0000721), not with DeepSeek's price, and a `deepseek-v4-flash` reply is still priced by `peak_hours.cost_usd`. | tests/unit/test_ops54_acceptance.py::test_ac2_glm_is_logged_at_its_own_price_and_deepseek_at_the_peak_hours_price | yes (QA r1: passed; both price mutants red) |
| AC3 | live: `venv\Scripts\python.exe scripts/judge_panel.py --task rail --calibrate` | On the owner's 50 rail rows, judged by the new pair (no gemini-2.5-flash reply from the cache is used), all 50 are judged. It prints the agreement, Cohen's kappa and the spend (<= $0.10), and exits 0 whatever the agreement. | `judge_panel.py --task rail --calibrate` | yes (QA r1 LIVE 11-24: 50 of 50 by deepseek-v4-flash + glm-5.3-flash, agreement 0.680, kappa 0.010, exit 0; eval spend today ~$0.017 <= $0.10; dev 11-23 live: 50/50 judged, agreement 0.680, kappa 0.010, $0.0091, exit 0) |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops54_acceptance.py -q`

## Out of scope
- A kappa floor or a minimum count of failing anchors in the calibration gate (proposed as D5, waiting on the owner).
- The merge task and per-merge undo (SYS-225 AC4).
- The rail judge's prompt or evidence (D4 research), and any change to the DeepSeek judge.
- Gemini in extraction, the newsletter or search (`KNOWLEDGE_LLM_PROVIDER`, `RAG_LLM_PROVIDER`).

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| F1 | - | FOLLOW-UP | - | 3 of 50 GLM replies cut at max_tokens=3000, counted `noise` and cached: already filed by dev as OPS-56 (#514); not an AC here | filed (dev) |

## Dev log (newest first, 1-3 lines per session)
- 2026-11-23: both judges are OpenAICompatProvider on OPENAI_API_KEY/BASE_URL (OPENAI_MODEL + GLM_JUDGE); Gemini and its pacing are removed from the script; GLM priced by jp.JUDGE_PRICE_PER_M, others by peak_hours.cost_usd. Live AC3: 50/50, 0.680 / kappa 0.010, $0.0091. 3 GLM replies were cut at 3000 tokens = OPS-56 #514.

## QA round 1 (2026-11-24, HEAD 6bb4021, red dd4cb10) -- PASS
- verify 3 passed; tests/unit 4687 passed, 6 skipped, 2 failed (test_repo_hygiene, uncommitted HANDOFF deletions; not this diff). No DB code: integration not run. Red-test diff since dd4cb10: empty.
- Mutants (scratch copy): 5/5 killed (GLM priced as DeepSeek, wrong GLM price, second judge not GLM, no key refusal, wrong base URL).
- AC3 LIVE: `judge_panel.py --task rail --calibrate` -> `panel (deepseek-v4-flash, glm-5.3-flash) agreement 0.680 on 50 of 50 owner rows, kappa 0.010`, exit 0. Cache keyed by (judge.name, item): the 22 gemini replies are never read.
- Out of scope: diff = judge_panel.py price table, scripts/judge_panel.py, EXPERIMENTS.md. No kappa floor, merge task, prompt or Gemini-elsewhere change. Holds.
