# Tanya Berita question

The reader types a question on the home page. The first request finds the articles and renders the question with its numbered source cards. The second request, fired by the page as soon as the fragment loads, writes the answer through the LLM. A follow-up form under the turn continues the same conversation.

## Sub-features

- `ask-retrieve` handles `POST /api/query/form` with an empty `session_id`. It returns the `_turn.html` fragment: `[id^=turn-]`, the question, source cards `[id^=src-<turn>-<n>]`, and a new session id in the follow-up form.
- `ask-notice` covers an empty or too-long question. It returns the same fragment with a form notice and no retrieval.
- `ask-answer-placeholder` is the `[hx-post^='/api/answer/']` element with `hx-trigger="load"`, which is the browser's cue to call the answer.
- `ask-followup` is `#followup`. It posts with `session_id` and `hx-swap="beforeend"`, so turns pile up in `#thread`.
- `ask-filters` sends `topic`, `source`, `rentang`, `date_from` and `date_to` with the question.
- `ask-json` is `POST /api/query`, the one-call JSON API with retrieval and answer together. It spends money.

## How to get to it (user POV)

- Type in `#query-input` on the home page and press `#ask-button`.
- Choose the ask button on an entity page. It pre-fills the question, and the reader then presses ask.
- Type in `#followup-input` under an earlier turn.

## Driving it with verify_web.py

Preconditions:

- The instance was launched with `--warm`. A cold instance loads MiniLM on the first question, which takes up to a minute, but still works.
- `doctor` passes.

- **Ask.** Run `venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py drive search --question "Apa keputusan Bank Indonesia soal suku bunga?"`. `turn rendered` finds `[id^=turn-]`, and `source cards` counts at least one card.
- **Answer not called.** `answer placeholder (not called)` shows the `/api/answer/<turn_id>` path a browser would POST. The harness stops there on purpose.
- **Session.** `follow-up form carries a session` finds `input[name=session_id]` with a value.
- **No spend.** `no LLM spend` shows today's `web:%` calls and cost unchanged.
- **Notice (by hand).** POST the form with `query=` empty and `HX-Request: true`. The fragment has a notice and no `[id^=src-]`.
- **Proof.** `NN-query-form.html` and `verdict.json` in the run folder.

## Gotchas

- Calling `/api/answer/<turn_id>` or `/api/query` costs DeepSeek money and counts against `RAG_DAILY_COST_LIMIT_USD`. Do it only when the change is in the answer path, say so first, and use `scripts/experiments/replay_rag_answers.py --base <base>`.
- A follow-up with a `session_id` may make one model call to rewrite the question (`web/followup.py`, ADR-010), so it is not free either.
- Turns and sessions live in the instance's memory. A relaunch drops them, and the expired-turn state is what the reader would see.
- Dense search reads Qdrant, which the crawl updates while it runs; `/api/health` shows `dense` and `dense_points`. Under `RAG_DENSE_BACKEND=faiss` the instance instead reloads NEWS_L1/L2 at most every `FAISS_RELOAD_CHECK_S` (30 s), and `faiss_in_memory` against `faiss_docs` shows which snapshot is being served.
