# QA pass 2026-11-21 evening -- queue SRC-42, SRC-47, SRC-64, OPS-52, SYS-222, SYS-223

## Results
- PASS, closed: SRC-64 #492, OPS-52 #493, SYS-222 #494, SYS-223 #495 (unit 4621 passed, integration 265 passed; 38/40 mutants killed, 2 equivalent).
- HELD (rule 12, no round used): SRC-42 #145 AC3 (tonight's SINDONEWS full_text), SRC-47 #157 AC3 (no soft-host URL listed yet).
- FOLLOW-UP filed: SRC-65 #501 (DETIK food.detik.com/ramadan recipes, 81 fetched and rejected).

## QA input to PM's decisions (2026-11-21, after the round)
1. **SRC-47 AC3 wait.** The measured rate is 0.7% of OKEZONE listings (15 of 2,021 in November), not 2.7%. They come in clusters on 4 of 21 days (11-03, 05, 09, 19), so P(at least one in 7 days) is about 0.77. Pre-fix evidence: the 6 rows from 11-19 are stored as `www/headline`, `rejected_filter`, with no article. The bug reproduces on real data. Residual risk that AC3 guards beyond AC1: the settle-before-fetch path for a host-label category. That path is SYS-50's, already tested, so the risk is low. Waiting costs one slot in the QA queue (2 of 6). **QA recommends:** keep HELD with a time box at the 11-28 19:00 run. If the set is still empty then, the owner chooses: change AC3 to a live proxy, or waive it.
2. **SRC-42 AC3:** no decision. Re-check after tonight's SINDONEWS full_text. If the source times out before fetching any `kalam` row, it carries to the next run.
3. **SRC-65:** no gold rows carry DETIK `ramadan` (0 of 3,844 in filter_gold and the sample), so no gold or sidecar refresh is needed and no owner decision blocks it. Cost of waiting: about 81 wasted fetches once, then a recipe feed fetched every run during Ramadan 2027 (from ~Feb). There is no data risk, because the probe rejects them. **QA recommends:** release it as P3 filler, before 2027-02.
