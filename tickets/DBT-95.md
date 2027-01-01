# DBT-95 (#669) -- Edition-first newsletter summarization & api_usage_log token/cost tracking
Status: qa-passed
Round: 1 / 3
Red commit: 23bf6511fb880b7776a7d3941d59561c9bd47b7d
Contract frozen: 2026-12-16

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a fixture `DayPlan` with 90 clusters across 12 sections where 32 clusters pass `edition_eligible()` (`SYS-308` `#663`), when `NewsletterGenerator` runs with default `NEWSLETTER_SUMMARIZE_ALL=0`, then `_summarize_sections()` invokes the summarizer only for edition-eligible clusters (skipping ineligible archive-only clusters) while rendering `YYYY-MM-DD.md` and `EditionDoc` (`SYS-310` `#665`) without error. | `test_dbt95_acceptance.py::test_ac1_default_summarizes_only_edition_eligible_clusters` | yes |
| AC2 | unit | Given `NEWSLETTER_SUMMARIZE_ALL=1` on the same fixture `DayPlan`, when `_summarize_sections()` runs, then all clustered sections are summarized as before. | `test_dbt95_acceptance.py::test_ac2_summarize_all_opt_in_summarizes_all_clusters` | yes |
| AC3 | unit | Given a mocked OpenAI-compatible response with `usage.prompt_tokens = 1200` and `usage.completion_tokens = 300`, when `OpenAICompatSummarizer.summarize()` runs, then `usage.increment_api_call_count()` receives `input_tokens=1200`, `output_tokens=300`, and non-zero `cost_usd` matching `core/peak_hours.py` under `newsletter:<model>`. | `test_dbt95_acceptance.py::test_ac3_openai_summarizer_records_tokens_and_peak_hours_cost` | yes |
| AC4 | unit | Given existing `tests/unit/test_newsletter_summaries.py` and `tests/unit/test_summarizer.py`, when the Verify command runs, then all existing unit tests pass with 0 regressions. | `ticket.py verify DBT-95` | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_dbt95_acceptance.py tests/unit/test_newsletter_summaries.py tests/unit/test_summarizer.py -q`

## Out of scope
- Disabling or removing `NLI_SHADOW`.
- Changing `GeminiSummarizer` free-tier daily quota rules.
- Altering `EditionDoc` schema (`SYS-310` `#665`) or `SYS-135` (`#312`) `Terkait` storage.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## QA log (newest first, 1-3 lines per round)
- 2026-12-16 QA Round 1 (Candidate `63cb2ea`, Dev ledger `d12e0dc`): tamper check clean (`git diff 23bf6511fb880b7776a7d3941d59561c9bd47b7d..63cb2ead3b2aa6d5e87671927086252318ae8f2f -- tests/unit/test_dbt95_acceptance.py` empty); `ticket.py verify DBT-95` -> `57 passed in 10.39s` (`rc=0`); `repo_rules.py check_all` (`rc=0`); 19-file regression/integration suite -> `282 passed in 41.48s` (`rc=0`); throwaway TEMP behavioral mutation testing `7/7 KILLED` (6 AC1–AC3 mutants + retargeted `ops20_call_not_counted`, `match=1`, TEMP cleaned). 0 BLOCKER, 0 FOLLOW-UP, 0 NIT. `VERDICT: PASS`.

## Dev log (newest first, 1-3 lines per session)
- 2026-12-16 dev (branch `imanueldrexel/dbt-95-edition-first-summarization`, Red `23bf651`, Candidate `63cb2ea`): added `NEWSLETTER_SUMMARIZE_ALL` (`constants.py`, default `0`) and filtered `_summarize_sections()` (`newsletter_generator.py`) via `newsletter_edition.relevance.edition_eligible` with headline fallback for skipped archive-only clusters; updated `OpenAICompatSummarizer.summarize()` (`summarizer.py`) to log `input_tokens`, `output_tokens`, and `peak_hours.cost_usd()` under `newsletter:<model>` (leaving `GeminiSummarizer` untouched); retargeted `ops20_call_not_counted` in `qa_mutation_runner.py`; updated 3 OpenAI count assertions in `test_summarizer.py` and added `NEWSLETTER_SUMMARIZE_ALL=1` to 7 pre-SYS-308 full-archive tests (`test_newsletter_summaries.py`, `test_newsletter_copy.py`, `test_newsletter_plan.py`, `test_newsletter_sections.py`, `test_story_grouping.py`).
- 2026-12-16 verification at `63cb2ea`: `git diff 23bf651..HEAD -- tests/unit/test_dbt95_acceptance.py` empty (`rc=0`); `ticket.py verify DBT-95` -> `57 passed in 5.46s` (`rc=0`); `repo_rules.py check_all` (`rc=0`); 15-file regression/hygiene suite -> `199 passed in 20.30s` (`rc=0`); 4 expanded pre-SYS-308 test files -> `83 passed in 6.89s` (`rc=0`); `ops20_call_not_counted` AST throwaway check -> `match=1, mutant_kill_rc=1` (`1 failed in 3.69s`).
