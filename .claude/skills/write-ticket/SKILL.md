---
name: write-ticket
description: File a GitHub issue in this repo's bounded form (numbered acceptance criteria, one Verify command, Out of scope). Use for every new bug, requirement, QA follow-up or owner request before any code is written.
argument-hint: "<what the ticket is about>"
---

File one ticket for: $ARGUMENTS

A ticket is a contract QA can check, not a design document. `scripts/ticket.py lint-body` enforces the form: 2-5 `AC<k> [kind]: Given …, when …, then …` lines, one Verify command, an Out of scope list, at most 40 lines. The judgement it cannot make is yours:

1. **One behaviour per ticket.** Anything that needs two Verify commands is two tickets.
2. **Every "then" is observable:** a value, a count, a refusal reason or an exit code. "Works well" and "handles synonyms" are not criteria.
3. **AC kinds:**
   - `unit`: a test in `tests/unit/test_<id>_acceptance.py`;
   - `integration`: a test against `newsaggregator_test`;
   - `live: <cmd>`: a read-only command against prod;
   - `run: N`: the next N scheduled runs;
   - `owner`: a decision (spend, retiring a source, a product trade-off), never a hand check or labelling. A semantic bar is a `live:` run of the judge panel; cite the `EXPERIMENTS.md` entry that measured it on dev draws, or file that research ticket first.
4. **Out of scope** names the neighbouring cases you are deliberately leaving out. It is what stops the next QA round from growing the ticket.
5. **Design goes in an ADR** (`.10x/adrs/NNN-*.md`) that the ticket links. A bug body opens with Where `file:line`, Symptom, Root cause (or "unknown yet") and Evidence. QA-filed tickets have no Fix section.
6. **Labels.** A bug gets `bug`, one of `P0 - critical` / `P1 - high` / `P2 - medium` / `P3 - low`, and one area. A requirement gets `enhancement` and one area. Areas: `area: pipeline`, `area: observability`, `area: scraper`, `area: tech-debt`, `area: web`.

## Steps
1. Check for a duplicate: `gh issue list --state open --search "<keywords>"`.
2. Get the ID with `venv\Scripts\python.exe scripts/ticket.py next-id <SYS|OPS|SRC|DBT>`. The title is `[XXX-NN] <what is wrong / what is wanted>`.
3. Write the body (template: `.github/ISSUE_TEMPLATE/`) to a scratchpad file. Run `venv\Scripts\python.exe scripts/ticket.py lint-body <file>` and fix the body until it exits 0.
4. `gh issue create --title "[XXX-NN] …" --label … --body-file <file>`, then report `XXX-NN (#N)` with its link. Don't start coding unless this session was asked to.
