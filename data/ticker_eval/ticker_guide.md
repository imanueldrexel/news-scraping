# Ticker aboutness judging guide (SYS-277, ADR-037 E1)

Each item pairs an Indonesian news article with one IDX listed company `<Ticker> (<Company>)`.
The question: is this article **materially about** `<Ticker> (<Company>)` or its stock/business?

**about**: the named company is a main subject of the article — either the sole subject or one of a small set (2–3) of companies the article substantively reports on:
- corporate actions (dividends, rights issues, buybacks, M&A, capex, expansion, debt/bonds, IPOs, suspensions/UMA);
- financial results, earnings, revenue, margins, operational performance, or business outlook;
- management, ownership, governance, legal/regulatory cases involving the company;
- stock-specific analysis, valuation, target price, or analyst recommendations focused on that company's shares.

**not_about**: the article is not materially about the named company:
- **acronym or word collision**: the 4-letter code refers to a different organization or common word (e.g., KONI sports committee, CSIS think tank, NATO alliance, KBRI embassy, NASA space agency, PSSI football association, or common words like "bumi", "kota", "bank") and NOT the listed IDX company;
- **market recap, listicle, or index table**: an IHSG wrap, top gainers/losers list, LQ45/MSCI/HSC constituent list, or multi-stock roundup that only names `<Ticker>` in a list without substantive reporting on it;
- **passing mention or backdrop**: the article is mainly about macro policy, an industry trend, or another company and mentions `<Ticker>` only briefly (as a peer, benchmark, customer/counterparty, or minor example);
- **wrong company**: the article is about a different company or unrelated entity.

Rules: strict. Judge against the named IDX company (`Ticker (Company)`), not merely whether the 4-letter string appears. Answer `unsure` only when the headline and lead say nothing either way.
