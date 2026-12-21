# OPS-92 (#716) -- OpenAICompatLabeller sends no reasoning_effort=none, so weekly filter drift audit gets empty answers (refs OPS-18 #123, SYS-202 #456)
Status: ready-for-qa
Round: 1 / 3
Red commit: 5586653
Contract frozen: 2026-12-21

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fake client, when `OpenAICompatLabeller.call` runs, then the request has `reasoning_effort="none"` and still `extra_body == {"thinking": {"type": "disabled"}}`; and when content is empty it logs `finish_reason`, usage and reasoning token counts, without raising if `choices` or `usage` is missing. | tests/unit/test_ops92_acceptance.py::test_ac1_* | yes |
| AC2 | unit | Given a 20-item labeller answer, when `parse_labels` runs offline, then 20 labels parse, and the existing drift and labeller unit tests pass. | tests/unit/test_ops92_acceptance.py::test_ac2_* (guard, green at red) | yes |
| AC3 | live: one 20-headline batch through `OpenAICompatLabeller`, read-only, at most 0.005 USD | Given the SumoPod model, when one batch is labelled, then HTTP 200, `finish_reason="stop"`, `reasoning_tokens <= 5` and 20/20 labels parse, with zero DB writes, zero Telegram sends and zero `crawler_health/` writes. | live probe 2026-12-21: HTTP 200, finish stop, prompt 2059 / completion 406 / reasoning 0 tokens, 20/20 parsed, USD 0.000552 | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops92_acceptance.py -q`

## Out of scope
- `summarizer.py`, `extraction_provider.py` and the experiment scripts.
- Changing the drift audit's thresholds, schedule or alerting (#123).
- Retry or fallback when content is empty.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
2026-12-21 dev r1: call() sends reasoning_effort="none" plus the thinking switch; empty content logs finish_reason + prompt/completion/reasoning tokens (safe on missing choices/usage). Verify 4 passed; tests/unit 6667 passed, 8 skipped. Live 20-headline probe PASS (see AC3).
