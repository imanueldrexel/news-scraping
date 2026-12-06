# Event badge precision judging guide (SYS-278, ADR-037 E1b)

Each item pairs an Indonesian IDX stock news article (headline and lead) about a named listed company `<Ticker> (<Company>)` with one proposed event badge and that badge's definition.
The question: does this article **accurately and materially match the proposed badge** for `<Ticker> (<Company>)`?

**Badge definitions:**
- **DIVIDEN**: dividend announcement, RUPS/board approval, dividend amount/yield, cum-date/ex-date/payment schedule, or interim/final dividend distribution by the listed company.
- **LABA/LK**: financial results / financial statements (*laporan keuangan* / *kinerja keuangan*) reporting net profit (*laba bersih*), operating/gross profit, revenue (*pendapatan*), or net loss (*rugi bersih*) of the listed company.
- **RIGHTS ISSUE/PP**: equity fundraising via *rights issue* / HMETD (PMHMETD) or *private placement* / PMTHMETD (*penambahan modal*), including approval, pricing, or schedule for the listed company.
- **SUSPENSI/UMA**: IDX trading-status action on the company's shares: trading suspension (*suspensi*, *disuspensi*, *digembok*), lifting/reopening of suspension (*cabut suspensi*, *suspensi dicabut*, *pembukaan suspensi*), or Unusual Market Activity (*UMA*) notice.
- **M&A**: corporate merger (*merger*), acquisition (*akuisisi*, *mengakuisisi*, *diakuisisi*, *caplok*, *dicaplok*, *ambil alih*, *pengambilalihan*), or takeover involving the listed company (either as acquirer or target/acquired entity).

**correct**: the article (headline and lead) genuinely reports a corporate action, financial result, or IDX trading-status event matching the proposed badge's definition and involving `<Ticker> (<Company>)`.

**wrong**: the proposed badge does NOT accurately apply to this article for `<Ticker> (<Company>)`:
- the article reports a different kind of event (e.g., labeled `DIVIDEN` when the article reports `M&A`, `SUSPENSI/UMA`, `LABA/LK`, or `RIGHTS ISSUE/PP`);
- a keyword appears in a non-qualifying or figurative sense (e.g., government/tax revenue rather than company revenue, competitor's action, sports/non-stock suspension, or incidental background mention);
- analyst opinion / price target / stock recommendation framed around future expectations rather than a factual company event or reported results.

Rules: strict. Judge against both the headline and lead for the named badge definition. Answer `unsure` only when the headline and lead say nothing either way.
