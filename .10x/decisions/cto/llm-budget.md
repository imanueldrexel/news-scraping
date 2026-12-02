# LLM budget (owner decision 2026-10-12)

## Constraint
- **The project's LLM budget is about $100** (owner, 2026-10-12). It is prepaid on SumoPod (DeepSeek). That one balance pays for:
  - the nightly knowledge extraction;
  - the 12:00 newsletter;
  - the search answers (`web:`).
- When the balance is empty, all three degrade (429 `ExceededBudget`, then 401 "Key is blocked"). That is the balance, not a limit on the key.
- **Monetization is deferred:** "let's see where we could monetize it later". No paid feature work until the owner raises it.

## Spend so far (`api_usage_log`)
- ~$23.50 through 2026-10-10, nearly all extraction.
- Today's top-up ($22.50) pays for clearing the backlog on the nights of 10-12/13/14: ~$20.5, ~20k articles per night at ~$0.34 per 1,000.
- About **$56 of the $100** remains after 10-15.

## Decision: extract every article
- After the backlog clears, every new article is extracted, all topics. Owner's choice over "finance only" and "pause".
- **Nightly limit:**
  - `KNOWLEDGE_DAILY_COST_LIMIT_USD` stays at 8 until the backlog is clear;
  - **from 2026-10-15 it is 1.5**. Intake runs 1,800–3,900 articles/day, ~$0.60–1.35, so $1.5 covers a full day with headroom and stops a runaway night from emptying the shared balance.
- **Steady state:** ~$1.20/day, ~$36/month. The remaining ~$56 lasts about 1.5 months (to about the end of November).
- **The owner tops up "later".** With ~$2 left on the morning of 10-15, the balance covers about one more night. **A top-up is due by about 2026-10-16**, or the 10-17 newsletter fails.

## Levers if the budget gets tight (not chosen)
- A lower nightly limit (e.g. $0.60): extraction is finance-first, so the knowledge base stays current on finance topics.
- Pausing extraction: the newsletter and search cost cents a day.

## 2026-10-18 (evening): arcs stay on after the ADR-020 fixes
- **Owner decision 2026-10-18 (evening): keep `NEWSLETTER_ARCS=1`** for the 10-19 12:00 edition on the new gate code. Grounds: the new code is strictly stricter than what ran live 10-17/10-18 and fails closed to the plain story; the guards raised 0 exceptions on 6,231 real articles (EXPERIMENTS.md, fuzz_gate_on_corpus.py); SYS-152's measurement needs live sebab logs. QA keeps its sentence-by-sentence check; on the first false fact, set 0.
- Cost check: arc retries are cents (<= 8 calls/day); the day's spend is extraction at its $1.50 cap. Balance ~$4.

## 2026-12-02: what moving everything to GLM saves (CTO estimate from `api_usage_log`, last 14 full days)
- Prices in the code: DeepSeek $0.15 in / $0.60 out per 1M off-peak ($0.30/$1.20 peak); GLM $0.015 / $0.25 flat. SumoPod returns no price, so GLM's rate is the owner's figure, not a bill.
- **Extraction already moved:** `KNOWLEDGE_LLM_MODEL=glm-5.3-flash` since 2026-11-28. On DeepSeek it hit the $1.50 cap daily for ~4,500 calls; on GLM ~20,000 calls cost $1.49 (about 4.4x more calls per dollar).
- Same tokens re-priced on GLM: production DeepSeek $10.88 -> $3.02 (-72%); eval DeepSeek $11.66 -> $1.63 (-86%); whole 14 days $26.49 -> $8.62, about $1.28/day.
- **What is left to capture:** eval/judge traffic still on DeepSeek, about $0.8/day average (lumpy, experiment-driven), saving ~86% of it. Newsletter, RAG, kb, links are cents a day logged; newsletter calls log 0 tokens, so its true cost is unmetered.
- Not measured here: GLM quality on newsletter summaries and RAG answers (arc gates, ADR-031); extraction quality was evaluated separately (`reports/glm_extraction_eval/`).

### Correction (same day): the eval traffic is the timeline lane, and the panel is frozen
- `eval:` rows are written by `judge_panel.py:227`, which every `timeline_r*.py` research script and the rail/merge calibration use. By date, ~$10.9 of the $11.66 `eval:deepseek` spend falls on 11-24..12-01 (timeline R-series days: 11-26 $2.27, 11-27 $2.24, 11-29 $2.39, 12-01 $3.03); 11-22 $0.71 is the entity-pages rail/merge calibration. Attribution is by date and caller, not a tag on the row.
- **The earlier line "move eval and judge traffic to GLM" is withdrawn.** The panel is DeepSeek + GLM, a strict AND, frozen by ADR-035; moving its DeepSeek judge to GLM makes it GLM + GLM and voids the calibration. The pair judge's move to GLM is SYS-271 #565 (in dev, its own bar and dollars-a-day AC), which is the right place to decide it.
- Timeline research is a bounded lane, not a daily cost; after SYS-260..263 the recurring timeline spend is the live monitor and the extractor (SYS-269, ~$0.185/day budgeted).
