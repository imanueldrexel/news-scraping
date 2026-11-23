# OPS-54 (#512) -- Judge panel: second judge glm-5.3-flash through SumoPod, priced at its own rate (replaces gemini-2.5-flash on the free tier)
Status: in-qa
Round: 0 / 3
Red commit: dd4cb10
Contract frozen: 2026-11-23

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given `scripts/judge_panel.py`, when the panel is built, then its two judges are `deepseek-v4-flash` and `glm-5.3-flash`, both called at `OPENAI_BASE_URL` with `OPENAI_API_KEY`. Without `GEMINI_API_KEY` it still builds, and without `OPENAI_API_KEY` it refuses with a named reason. | tests/unit/test_ops54_acceptance.py::test_ac1_the_two_judges_are_deepseek_and_glm_on_the_sumopod_key_and_gemini_is_not_needed, ::test_ac1_without_the_openai_key_the_panel_refuses_naming_it | yes (dev) |
| AC2 | unit | Given a `glm-5.3-flash` reply of 954 input and 231 output tokens, when the panel logs it, then `eval:glm-5.3-flash` is logged with cost 954 × 0.015 / 1e6 + 231 × 0.25 / 1e6 (≈ $0.0000721), not with DeepSeek's price, and a `deepseek-v4-flash` reply is still priced by `peak_hours.cost_usd`. | tests/unit/test_ops54_acceptance.py::test_ac2_glm_is_logged_at_its_own_price_and_deepseek_at_the_peak_hours_price | yes (dev) |
| AC3 | live: `venv\Scripts\python.exe scripts/judge_panel.py --task rail --calibrate` | On the owner's 50 rail rows, judged by the new pair (no gemini-2.5-flash reply from the cache is used), all 50 are judged. It prints the agreement, Cohen's kappa and the spend (<= $0.10), and exits 0 whatever the agreement. | `judge_panel.py --task rail --calibrate` | yes (dev 11-23 live: 50/50 judged, agreement 0.680, kappa 0.010, $0.0091, exit 0) |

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

## Dev log (newest first, 1-3 lines per session)
- 2026-11-23: both judges are OpenAICompatProvider on OPENAI_API_KEY/BASE_URL (OPENAI_MODEL + GLM_JUDGE); Gemini and its pacing are removed from the script; GLM priced by jp.JUDGE_PRICE_PER_M, others by peak_hours.cost_usd. Live AC3: 50/50, 0.680 / kappa 0.010, $0.0091. 3 GLM replies were cut at 3000 tokens = OPS-56 #514.
