# Data rights and data sources for IDX end-of-day prices and company disclosures (researched 2026-11-29)

Method note: the IDX price list (dated 2026-05-13 in its file name) and the IDX General Terms of Use (version 0.3, effective 2024-01-01) were downloaded from the `idx.id` mirror and read as text. Vendor pages were fetched on 2026-11-29. Every `idx.co.id` URL I tried (including `robots.txt`, the disclosure page and the JSON paths) returned an HTTP 403 Cloudflare "Attention Required!" page to a plain HTTP client on 2026-11-29. The price tables in the IDX PDF extract as jumbled columns, so the mapping of some fees to rows is my reconstruction; this is flagged where it applies.

## 1. IDX market data policy: is a licence needed to publish EOD prices or % changes, and what does it cost?

### Takeaway
Yes. IDX sells end-of-day data under a licence, and publishing it on your own public media is a "Display" use that needs a Display licence. The cheapest licence that covers close and change for every stock is "IDX-i Equity EoD Basic" via a redistributor: about IDR 2.3M a month (USD 230) on a single-company ("Non-Group") licence, plus a security deposit of 3x the fee. I found no exemption for derived or minimal data that would cover a regular daily movers post. A limited "extracts" carve-out exists for end users, but it excludes anything continuous or regular.

### Cited Findings
- **Three kinds of data.** IDX Market Data consists of Real Time, Delayed and End of Day Information. Each is sold Direct (from IDX through a Network Service Provider leased line) or Indirect (through a redistributor), and as Display or Non-Display — [IDX General Terms v0.3 2024, §2.1](https://www.idx.id/media/vaupc3md/20240215_final-general-term-of-use-version-0-3-2024-efektif-1-january-2024-2.pdf)
- **Definitions.** "End of Day Information" means "the closing price distributed at the end of each trade on the Exchange Day". "Delayed Information" is data more than 10 minutes after IDX first transmits it to the market — [IDX General Terms v0.3, §10.21–10.22](https://www.idx.id/media/vaupc3md/20240215_final-general-term-of-use-version-0-3-2024-efektif-1-january-2024-2.pdf)
- **What Display means.** Under a Display licence, IDX Data "is to be displayed through media owned by the Licensee, which can be displayed to the public in a comprehensive or limited manners" — [IDX General Terms v0.3, §2.1.2](https://www.idx.id/media/vaupc3md/20240215_final-general-term-of-use-version-0-3-2024-efektif-1-january-2024-2.pdf)
- **Public display without login.** A Display licensee may show data to the general public through the internet, videotron and other media without a user ID and password, but such public display "shall only be in form Delayed Information and End of Day Information". The licensee must show a clear date and time stamp — [IDX General Terms v0.3, §3.1.1(e)(9)(c)–(d)](https://www.idx.id/media/vaupc3md/20240215_final-general-term-of-use-version-0-3-2024-efektif-1-january-2024-2.pdf)
- **Other distribution is banned.** "Any distribution of the IDX Data or any parts thereof by the Licensee … [that] violates the provisions of this General Terms, is prohibited" — [IDX General Terms v0.3, §3.1.1(e)(9)(e)](https://www.idx.id/media/vaupc3md/20240215_final-general-term-of-use-version-0-3-2024-efektif-1-january-2024-2.pdf)
- **Scope of the grant.** IDX grants a "non-exclusive, limited and nontransferable right to use, store, process, and present" IDX Data "as a part of the Information Service marketed by the Licensee … to its customers". It also grants a right to "modify, change the form and repackage" the data for that service, which IDX may review — [IDX General Terms v0.3, §3.1.1(e)(1),(3)](https://www.idx.id/media/vaupc3md/20240215_final-general-term-of-use-version-0-3-2024-efektif-1-january-2024-2.pdf)
- **The only "minimal extract" carve-out.** A licensee may sublicense end users to redistribute IDX Data "in limited extracts" only as research materials or for receiving buy/sell orders. Such redistribution must be "(i) not continuous; (ii) does not have any real time data update; (iii) is carried out infrequently and irregularly, and (iv) cannot be used as a substitute for the IDX Data Product services". Otherwise the end user must sign directly with IDX — [IDX General Terms v0.3, §3.1.1(e)(7)](https://www.idx.id/media/vaupc3md/20240215_final-general-term-of-use-version-0-3-2024-efektif-1-january-2024-2.pdf)
- **Reporting duties.** Licensees must report "resulting products from the management of IDX Data and Unit of Count" by the 20th of each month. Redistributors report their indirect licensees every quarter, and IDX bills indirect licensees directly — [IDX General Terms v0.3, reporting clause and §3.1.1(e)(10)(c)–(d)](https://www.idx.id/media/vaupc3md/20240215_final-general-term-of-use-version-0-3-2024-efektif-1-january-2024-2.pdf)
- **Fines.** For example, IDX may fine IDR 1,000,000 (local) or USD 100 (foreign) for each finding of multiple simultaneous logins — [IDX General Terms v0.3, §3.1.1(e)](https://www.idx.id/media/vaupc3md/20240215_final-general-term-of-use-version-0-3-2024-efektif-1-january-2024-2.pdf)
- **IDX's 2026 EOD price list (per month, Indirect, through a redistributor).** "IDX-i Equity EoD Basic" covers "Previous, Close, Change, Volume, Value, Freq on all IDX Trading Boards in the Regular market". It is listed as suitable for "Data Vendor, Financial Application Developer, Investment Manager, Fintech Startup". The page lists the fee figures IDR 4,600,000 / 2,300,000 / 2,300,000 / 1,200,000 (USD 460 / 230 / 230 / 120) — [IDX Data Services Catalogue & Pricelist 2026 (file dated 2026-05-13), p.16](https://www.idx.id/media/rzfl4wzy/20260513_idx-data-services-catalogue-pricelist-non-ab-2026.pdf). *My reading of the column order (reconstruction):* Group-Main, Group-Additional, Non-Group-Main, Non-Group-Additional. On that reading a single company would pay about IDR 2.3M (USD 230) a month.
  - "IDX-i Equity EoD Professional" adds High, Low, Weight and best bid/offer: IDR 5.4M / 2.7M / 2.7M / 1.4M (USD 540 / 270 / 270 / 140).
  - The full "IDX-i Equity EoD" package (all lists, including Top Gainers/Losers and foreign flow) costs IDR 9.9M Group-Main / 5.0M (USD 1,800 / 900) — same source.
  - "IDX-i Equity EoD Indices" (OHLC and market cap of all IDX indices) is IDR 2,800,000 / USD 280 Group-Main, with IDR 1,400,000 also listed. The lower tiers could not be mapped reliably — same source, p.16.
- **Direct-connection EOD (2026 list), same products.** Full EoD package IDR 11.0M / 5.5M / 5.5M / 2.8M (USD 2,000 / 1,000). Further rows are IDR 6.0M/3.0M/3.0M/1.5M, 5.0M/2.5M/2.5M/1.3M and 3.0M/1.5M/1.5M/0.8M. I map these, in order, to Professional, Basic and Indices (reconstruction). Direct connection also needs an NSP leased line (Arthatel, CBN, Matrix, Biznet, Lintasarta, IPC, TNS) — [IDX Pricelist 2026, pp.5, 34](https://www.idx.id/media/rzfl4wzy/20260513_idx-data-services-catalogue-pricelist-non-ab-2026.pdf)
- **Delayed (≥10 min) "Stock Summary" products** list "Start-up, Media" among suitable users. One Delayed Stock Data + Stock Summary row shows IDR 16.2M / 8.1M / 8.1M / 4.1M (USD 2,900 / 1,450 / 1,450 / 750) — [IDX Pricelist 2026, p.14](https://www.idx.id/media/rzfl4wzy/20260513_idx-data-services-catalogue-pricelist-non-ab-2026.pdf)
- **"Free if sourced from redistributor" applies only to Non-Display use.** The footnote "*Free if sourced from redistributor" sits under the Non-Display Delayed/EoD categories (Categories 3–4: portfolio valuation, risk management, index creation). It is not a display exemption — [IDX Pricelist 2026, p.24](https://www.idx.id/media/rzfl4wzy/20260513_idx-data-services-catalogue-pricelist-non-ab-2026.pdf). The 2022 list said the same: "Free if Non-Display Usage use Delayed and EoD IDX Data via Redistributor" — [IDX Pricelist Oct 2022](https://www.idx.co.id/media/20221218/20221026_pricelist-non-ab_updated-october-2022.pdf) (search snippet only; idx.co.id returned 403).
- **Per-user fees are for real-time data only.** The Unit-of-Count fee (IDR 30,000 / USD 23 per user per month for Type A; IDR 15,000 / USD 12 for Type B, effective 2024-04-01) applies to real-time interactive data. A public display board (videotron/signage) showing Delayed/EOD data costs IDR 300,000 / USD 100 per device per month — [IDX Pricelist 2026, pp.35–37](https://www.idx.id/media/rzfl4wzy/20260513_idx-data-services-catalogue-pricelist-non-ab-2026.pdf)
- **Other provisions.** A security deposit applies to all IDX Data products: 300% of the subscription fee, charged only on the highest-priced product. IDX gives a 1-month free trial after subscription — [IDX Pricelist 2026, p.38](https://www.idx.id/media/rzfl4wzy/20260513_idx-data-services-catalogue-pricelist-non-ab-2026.pdf)
- **How to subscribe.** Pick a product, submit documents on data.idx.co.id, sign the agreement, then coordinate with a redistributor (Indirect) or an NSP (Direct). A local licensee must supply articles of association (Anggaran Dasar), the deed naming current directors, NIB and a company domicile letter (SKDP) — [IDX Pricelist 2026, pp.32–33](https://www.idx.id/media/rzfl4wzy/20260513_idx-data-services-catalogue-pricelist-non-ab-2026.pdf)
- **Authorized redistributors (2026 list).**
  - Local: Perum LKBN Antara (formerly PT IMQ Multimedia Utama, imq21.com), PT IQ Plus Prima (iqplus.info), PT RTI Infokom (rti.co.id), PT IDX Solusi Teknologi Informasi (idxsti.co.id).
  - Foreign: Bloomberg Finance L.P., Refinitiv Asia, SIX Financial Information, ICE Data Services, FactSet, FIS Data Systems, Morningstar Real Time Data, ACTIV Financial Systems, Baha Tech Holding.
  - [IDX Pricelist 2026, pp.30–31](https://www.idx.id/media/rzfl4wzy/20260513_idx-data-services-catalogue-pricelist-non-ab-2026.pdf)
- **IDX Data Reference** (financial statements, corporate actions, routine reports, material-information disclosures, suspensions) costs IDR 20M / 10M Direct and IDR 18M / 9M / 9M / 4.5M Indirect per month (USD 1,800 / 900 / 900 / 450). "Media/Press" and "Startup Companies" are among the recommended users — [IDX Pricelist 2026, pp.23–24](https://www.idx.id/media/rzfl4wzy/20260513_idx-data-services-catalogue-pricelist-non-ab-2026.pdf)

### Inferences
- A free daily public post of top movers is a public Display of EOD data on the developer's own media. Under IDX's framework this is licensed activity, allowed without login only for Delayed/EOD data, which a 16:15 post satisfies. It does not fit the end-user "limited extracts" carve-out, because it is continuous, regular and daily.
- The cheapest compliant path appears to be Indirect "IDX-i Equity EoD Basic", Non-Group-Main.
  - Cost: about IDR 2.3M (≈ USD 230) a month plus about IDR 6.9M deposit, plus whatever the redistributor charges for delivery (not published).
  - Cover: close/change/volume for all stocks. Add "EoD Indices" (around IDR 1.4–2.8M) for IHSG.
  - Payback: at Rp 49–99k a month, that is roughly 25–50 paying subscribers just to cover the IDX fee. This is my arithmetic, not a sourced figure.
- The local administrative requirements (Anggaran Dasar, director deed, NIB, SKDP) imply the licensee must be a legal entity such as a PT. A solo developer would probably need to incorporate first. This is an inference from the document list; ask idxdata@idx.co.id.
- Indonesian news portals that publish daily "top gainers" lists are most likely Display licensees, directly or through a redistributor such as IQ Plus or RTI. I did not verify this.

### Gaps
- The exact fee per row in the 2026 IDX tables cannot be confirmed from the PDF text: the columns extract out of order. The exact Non-Group figure for EoD Basic should be confirmed with idxdata@idx.co.id.
- Redistributor delivery or handling fees (Antara/IMQ, IQ Plus, RTI, IDX STI) are not published.
- Whether IDX treats a single "% change" figure per stock as "IDX Data": the General Terms define the data broadly and set no de-minimis threshold. I found no written exemption either way.
- The full License Agreement (bit.ly/IDXDataLicenseAgreement) and the 2026 "Ketentuan Umum" (if newer than v0.3 2024) were not read.

## 2. Yahoo Finance / yfinance: can .JK prices be used commercially or republished?

### Takeaway
No. yfinance's own README says the Yahoo Finance API "is intended for personal use only", and Yahoo's developer API terms forbid deriving income from Yahoo APIs. Yahoo also gives no IDX redistribution right, so republishing `.JK` bars in a freemium product breaches Yahoo's terms on top of IDX's. I found no public record of Yahoo suing a yfinance user.

### Cited Findings
- **yfinance README.** "Remember - the Yahoo! finance API is intended for personal use only". The project is "intended for research and educational purposes" and "is not affiliated, endorsed, or vetted by Yahoo, Inc.". Users "should refer to Yahoo!'s terms of use … for details on your rights to use the actual data downloaded". The code is Apache-licensed, but that covers the code, not the data — [yfinance README](https://raw.githubusercontent.com/ranaroussi/yfinance/main/README.md)
- **Yahoo Developer API Terms (REV 3-2022), §1(g).** You may not "derive income from the use or provision of the Yahoo APIs, whether for direct commercial or monetary gain or otherwise". You may not "Sell, lease, share, transfer, or sublicense the Yahoo APIs" or use them "in a product or service that competes with products or services offered by Yahoo". APIs are rate-limited "at Yahoo's absolute and sole discretion" — [Yahoo Developer API Terms of Use](https://legal.yahoo.com/us/en/yahoo/terms/product-atos/apiforydn/index.html)
- **Yahoo's general Terms of Service.** These grant only a "personal, royalty-free, non-transferable, non-assignable, revocable and non-exclusive licence" to Yahoo software/APIs, and bar commercial or high-volume activity without prior written consent — [Yahoo Terms of Service (search snippet)](https://legal.yahoo.com/xw/en/yahoo/terms/otos/index.html). Snippet only; the page was not fetched in full.
- **A paid competitor's characterisation.** Massive (formerly Polygon) says the same: yfinance is unsuitable for commercial use — [Massive vs yfinance](https://massive.com/compare/massive-vs-yfinance). This is a competitor, so treat it as biased.

### Inferences
- The developer's `<TICKER>.JK` parquet lake is fine for research, back-testing and choosing which movers to cover internally. It is not a legitimate source for published prices or % changes in a commercial product, and that includes a "free" tier that drives a paid one.
- Yahoo's own `.JK` data comes from some licensed upstream. Yahoo holding a licence does not pass any rights on to yfinance users.

### Gaps
- No documented Yahoo enforcement action (cease-and-desist or lawsuit) against yfinance users was found. Practical enforcement so far has been technical: rate limits, endpoint changes and blocking. I did not research the history of those changes in this pass.

## 3. Cheap legitimate EOD sources for IDX: coverage, delay, price, display rights

### Takeaway
No cheap global API I checked grants public-display rights on its self-serve plans.
- EODHD's personal plans (from USD 19.99/mo) cover the Jakarta exchange, but its USD 399/mo commercial plan is internal-only. Display rights are "contact sales".
- Twelve Data covers IDX (XIDX) on Pro; its individual plans forbid external display and point to separate business plans.
- Invezgo (Indonesian, from Rp 499,900/mo) bans redistribution except on Enterprise.
- For a public product, every route ends at an IDX Display licence: directly, through a local redistributor (IQ Plus, RTI, Antara/IMQ, IDX STI), or through a vendor's enterprise agreement that passes IDX fees through.

### Cited Findings
- **EODHD — coverage.** EODHD has an exchange listing for Jakarta (code "JK") — [EODHD exchange JK](https://eodhd.com/exchange/JK)
- **EODHD — personal plans (page fetched 2026-11-29).**
  - Free: 20 calls/day.
  - "Historian (EOD Historical All-World)": USD 19.99/mo or USD 199/yr.
  - "Active trader": USD 29.99/mo.
  - "ALL-IN-ONE": USD 99.99/mo.
  - Paid plans allow 100,000 calls/day; a bulk request counts as 100+ calls.
  - These are labelled "Personal use".
  - [EODHD pricing](https://eodhd.com/pricing)
- **EODHD — commercial plans.**
  - "Internal use (single-company)": USD 399/mo (USD 3,990/yr). "Displaying it or sharing it with people outside your company is not permitted."
  - "Enterprise": USD 2,499/mo; "Custom": from USD 399/mo. The page states no display rights for either.
  - [EODHD commercial pricing](https://eodhd.com/commercial-pricing)
- **EODHD — redistribution claim.** EODHD's ASX page says its commercial plans include the needed exchange redistribution rights. That is specific to ASX — [EODHD search result summary](https://eodhd.com/asx-data). Not verified for IDX.
- **Twelve Data — coverage.** IDX (MIC XIDX) is listed under "Level B", available on the Pro plan — [Twelve Data support: Indonesia Stock Exchange](https://support.twelvedata.com/en/articles/5749757-indonesia-stock-exchange-idx)
- **Twelve Data — prices (page fetched 2026-11-29).** Basic USD 0; Grow USD 29–79/mo; Pro USD 99–229/mo; Ultra USD 329–999/mo — [Twelve Data pricing](https://twelvedata.com/pricing)
- **Twelve Data — licence terms.** Individual plans are "licensed for personal or internal use", and Basic is "not licensed for commercial use". If data is shown to customers, app users or the public, "you need a business plan", priced separately and not shown — [Twelve Data pricing](https://twelvedata.com/pricing)
- **Invezgo (Indonesian) — prices (page undated, © 2026).** Advance Rp 499,900/mo (50,000 requests/mo), Prime Rp 999,000, Max Rp 1,999,900, Elite Rp 3,999,900 (WebSocket real-time). History is 2 years; back to 2010 on Enterprise only — [Invezgo data API](https://invezgo.com/data-api-saham-indonesia)
- **Invezgo — data and terms.** It covers "every IDX-listed company", IHSG and "IDX company disclosures with an AI summary". Its FAQ says data "may not be redistributed, resold or commercialised to third parties", with distribution licensing through Enterprise. The page does not say whether Invezgo itself is an IDX licensee — [Invezgo data API](https://invezgo.com/data-api-saham-indonesia)
- **Sectors.app (Supertype, Indonesian).** A Sectors docs page lists Forever Free; Standard USD 49/mo (USD 490/yr); Insider USD 59/mo (USD 531/yr), with only Insider including API access (5,000 API credits/month) — [Sectors docs (via search summary)](https://docs.sectors.app/broker-summary-api). A GitHub pull request on the docs says these values should be confirmed against sectors.app — [supertypeai/sectors_api_docs PR #113](https://github.com/supertypeai/sectors_api_docs/pull/113). The pricing page returned HTTP 429 on 2026-11-29 — [sectors.app/pricing](https://sectors.app/pricing). Unverified; redistribution terms not found.
- **GoAPI (goapi.io, Indonesian).** It has a free tier and IDX endpoints such as `/stock/idx/prices` and `/stock/idx/trending`. One repository says its data is delayed 3–10 minutes — [search summary incl. GitHub ngebenis/trading-view PR #7](https://github.com/ngebenis/trading-view/pull/7); [GoAPI hub](https://goapi.io/hub/). `goapi.io/pricing` returned 404 on 2026-11-29. Paid prices and redistribution terms are unverified.
- **Financial Modeling Prep.** No source confirmed `.JK` coverage. A third-party review says global listings start at the "Ultimate" tier — [Narwhal FMP review](https://narwhalapi.com/compare/financial-modeling-prep-review) (competitor site). FMP itself advises asking support about specific exchanges — [FMP education page](https://site.financialmodelingprep.com/education/data/when-financial-modeling-prep-is-the-right-tool--and-when-it-isnt). Unverified.
- **Massive (Polygon) and Alpha Vantage.** I found no evidence of IDX coverage.
- **Bloomberg Terminal.** About USD 31,980/yr for a single terminal (USD 2,665/mo) and USD 28,320/yr per seat for 2+ seats, on two-year contracts, reported as of November 2026. These come from third-party guides; Bloomberg publishes no rate card — [privateequitylist.com](https://privateequitylist.com/intelligence/bloomberg-terminal-cost); [eulerpool (Aug 2026)](https://eulerpool.com/blog/bloomberg-terminal-cost)
- **LSEG Workspace (Refinitiv).** No public price; estimates run from about USD 3,600 to 24,000 per seat per year — [multiples.vc](https://multiples.vc/compare/pricing); [costbench](https://www.costbench.com/compare/bloomberg-terminal-vs-refinitiv-eikon/). A terminal seat in any case gives no right to republish publicly.
- **IDX's own daily stock summary (the "Ringkasan Saham" / trading-summary JSON on idx.co.id).** The site's Terms of Use forbid commercial use or dissemination of its data without written permission, and forbid scraping (see Q4).

### Inferences
- **Delay after close.** EODHD and Twelve Data generally publish IDX EOD bars some time after the close. I did not verify their exact posting time for XIDX (e.g. before 17:00 WIB), so it is a gap.
- **Cost comparison.** For a public product, self-serve global APIs cost little (USD 20–100/mo), but their licences do not permit publishing. The cheapest compliant options are likely:
  - (a) an IDX Indirect EoD Basic licence, about IDR 2.3M/mo plus the redistributor's fee;
  - (b) an EODHD custom or enterprise agreement, from USD 399/mo plus any IDX pass-through — unknown, must ask;
  - (c) an Indonesian redistributor's packaged feed (IQ Plus, RTI) — prices not published.
- **Disclosures bundle.** Invezgo bundles disclosures with prices and is local, so it could be a one-vendor option at Enterprise level. Price unknown.

### Gaps
- Not verified: Sectors.app and GoAPI current prices and their redistribution terms.
- Not verified: FMP, Massive and Alpha Vantage IDX coverage.
- Not verified: EODHD and Twelve Data XIDX update latency after the 16:00/16:15 WIB close.
- Not verified: Twelve Data business plan prices, and whether EODHD Enterprise includes external display for IDX.
- RTI, IQ Plus and Antara/IMQ API or feed prices are not published.

## 4. IDX keterbukaan informasi (disclosures): endpoint, bot protection, terms, alternatives, timeliness

### Takeaway
idx.co.id serves disclosures through undocumented JSON endpoints that open-source projects call (e.g. "GetAllAnnouncement" / `primary/ListedCompany/GetAnnouncement`). The whole site sits behind Cloudflare and returned a 403 challenge page to a plain client on 2026-11-29. The site's Terms of Use explicitly forbid web scraping or crawling and any commercial use or dissemination without IDX's written permission. The licensed route is "IDX Data Reference": IDR 9–18M/mo Indirect, about IDR 4.5M on the lowest tier. Listed companies must disclose material facts within 2 working days under POJK 31/2015, a rule that may since have been replaced.

### Cited Findings
- **Undocumented endpoints.** An open-source Python client lists IDX endpoints by name: `GetStockSummary` (daily OHLCV, foreign flow), `GetIndexSummary` (IHSG, LQ45), `GetAllAnnouncement` (disclosures and PDF filings), `GetIssuedHistory` (corporate actions) and others. Its disclaimer: "For educational and research purposes only. Comply with IDX terms of service" — [nichsedge/idx-bei](https://github.com/nichsedge/idx-bei)
- **Bot protection (reported).** The same project says it uses browser TLS-fingerprint impersonation to get through "Cloudflare WAF". Other community projects use browser automation for the same reason — [nichsedge/idx-bei](https://github.com/nichsedge/idx-bei); [antonizer/IDX-Scrapper](https://github.com/antonizer/IDX-Scrapper). How they bypass it is not reported here, on purpose.
- **Bot protection (observed directly).** On 2026-11-29 a plain HTTP client got HTTP 403 with `server: cloudflare` and an "Attention Required! | Cloudflare" page from all of these:
  - `https://www.idx.co.id/primary/ListedCompany/GetAnnouncement?...`
  - `https://www.idx.co.id/primary/TradingSummary/GetStockSummary?...`
  - `https://www.idx.co.id/id/perusahaan-tercatat/keterbukaan-informasi/`
  - `https://www.idx.co.id/robots.txt`

  The `idx.id` mirror served PDF documents normally. *(Own observation, 2026-11-29.)*
- **idx.co.id Terms of Use ("Syarat Penggunaan").**
  - Users may not "menggunakan atau menyebarluaskan Informasi dan atau data yang diperoleh dari Website kepada pihak lain untuk tujuan komersial tanpa izin tertulis terlebih dahulu dari Bursa Efek Indonesia dan atau pemilik asal" (may not use or disseminate the site's information or data to others for commercial purposes without prior written permission from IDX or the original owner).
  - Non-commercial use, including quoting, is allowed "dengan menyebutkan sumbernya secara lengkap yang disertai tanggal akses" (with the source cited in full, together with the access date).
  - Web scraping and crawling are not permitted.
  - Commercial use of the "BEI"/"IDX" names and logo needs written permission.
  - [IDX Syarat Penggunaan](https://www.idx.co.id/id/syarat-penggunaan); [IDX Terms of Use (EN)](https://www.idx.co.id/en/terms-of-use/) (search-summary text; the pages themselves are behind Cloudflare)
- **The licensed product.** "IDX Data Reference for Enterprise" covers financial statements, corporate actions, listed-company routine reports, material-information disclosure reports and suspension/unsuspension reports. Fees per month:
  - Direct: IDR 20M Group-Main / 10M.
  - Indirect: IDR 18M / 9M / 9M / 4.5M (USD 1,800 / 900 / 900 / 450).
  - Recommended users include "Media/Press" and "Startup Companies".
  - [IDX Pricelist 2026, pp.23–24](https://www.idx.id/media/rzfl4wzy/20260513_idx-data-services-catalogue-pricelist-non-ab-2026.pdf)
- **Third-party disclosure feed.** Invezgo advertises "IDX company disclosures with an AI summary" on its API plans, but redistribution needs Enterprise — [Invezgo](https://invezgo.com/data-api-saham-indonesia)
- **Timeliness rule.** POJK 31/POJK.04/2015 requires a listed company to report and announce material information or facts no later than the end of the 2nd working day after it arises. If the information arises on a holiday, it is due on the first working day after — [POJK 31/2015 (OJK)](https://ojk.go.id/id/kanal/pasar-modal/regulasi/peraturan-ojk/Pages/pojk-31-keterbukaan-atas-informasi-fakta-material-oleh-emiten-perusahaan-publik.aspx); [peraturan.go.id text](https://peraturan.go.id/files/ojk31-2015bt.pdf)
- **Possible replacement of that rule.** One source says POJK 31/2015 was revoked by POJK No. 45 of 2024 — [search summary, source not opened](https://peraturan.bpk.go.id/Details/128835). Unverified.

### Inferences
- **Disclosures are a weaker legal problem than prices, with a different owner.** The disclosure documents are authored by the listed companies and are public by regulation. The obstacles are idx.co.id's no-scraping/no-commercial-use terms, the Cloudflare protection, and IDX's sale of the same content as "Data Reference".
- **Lower-risk ways to use disclosures in a public product:**
  - (a) report the fact of a disclosure in your own words, with a link to the IDX PDF and the access date, as news portals do;
  - (b) license IDX Data Reference;
  - (c) use a vendor whose licence permits display.

  Automated collection from idx.co.id for a commercial product is contrary to the site terms whatever the technical protection.
- **Timing.** The 2-working-day rule means a disclosure can lag the price move it explains by up to two days. For same-day "why it moved" posts, news articles (the developer's existing crawler) will often be the faster source.

### Gaps
- I found no RSS feed for IDX announcements. idx.co.id was unreachable to check.
- Alternatives not researched in this pass: KSEI (corporate-action data via its website and AKSes), the OJK e-reporting portal, and whether listed companies' own websites mirror disclosures.
- Not verified: the current successor rule to POJK 31/2015 (possibly POJK 45/2024) and its deadline.
- How fast disclosures appear on idx.co.id after submission (IDXnet → website) was not measured.

## 5. Is "stock X rose 12% today" (a fact) treated differently from republishing a price feed? Indonesian precedent?

### Takeaway
Under Indonesian copyright law, raw data and facts are not protected works (UU 28/2014 Art. 41), so a sentence stating a stock's move is not copyright infringement as such. IDX's rights, however, rest on contract and licence terms (the data licence and the website terms), not on copyright. And a systematic daily list of top movers derived from IDX data looks like a "display" of IDX Data. I found no Indonesian court or regulator precedent on this question.

### Cited Findings
- **Facts and data are not protected.** UU 28/2014 on Copyright, Art. 41, excludes from protection ideas, procedures, systems, methods, concepts, principles, findings "atau data" (or data), even when expressed in or combined with a work — [UU 28/2014 (Hukumonline PDF)](https://learning.hukumonline.com/wp-content/uploads/2020/10/UU_NO_28_2014.pdf); [WIPO Lex](https://www.wipo.int/wipolex/en/legislation/details/15600)
- **Compilations are protected.** The same law lists "kompilasi Ciptaan atau data" (compilations of works or data) as protected works. A database qualifies when the selection or arrangement of its contents is an intellectual creation — [KBLI.CO.ID summary of UU 28/2014](https://kbli.co.id/regulations/uu-28-2014); [Wikisumber page of UU 28/2014](https://id.wikisource.org/wiki/Halaman:UU_No._28_Tahun_2014.djvu/20)
- **The licence covers modified data too.** IDX's licence speaks of "IDX Data or any parts thereof" and grants a right to "modify, change the form and repackage" IDX Data. This implies IDX treats processed or derived values (such as % change) as IDX Data under its contracts — [IDX General Terms v0.3](https://www.idx.id/media/vaupc3md/20240215_final-general-term-of-use-version-0-3-2024-efektif-1-january-2024-2.pdf)
- **Non-commercial quoting is allowed.** The idx.co.id terms allow non-commercial quoting with a full source citation and access date. Commercial dissemination needs written permission — [IDX Syarat Penggunaan](https://www.idx.co.id/id/syarat-penggunaan)

### Inferences
- **Three different risks:**
  - (1) Copyright: a single factual statement ("BBCA naik 12%") is very unlikely to infringe under Art. 41.
  - (2) Contract or terms of use: any source you obtained the numbers from binds you to its terms — Yahoo, idx.co.id or a vendor.
  - (3) IDX's commercial posture: IDX sells exactly this "Top Gainers / Top Losers" list as part of its EoD packages. A regular, all-stock movers post is close to a substitute for a licensed product. That is the point at which IDX would object, and it fails the "not continuous / infrequent" test of the extract carve-out.
- **Lower-risk pattern absent a licence:** occasional, editorial mentions of individual moves, sourced from licensed news reports or from a licensed vendor's display-permitted feed, with a timestamp. A daily automated ranking of about 950 stocks is the high-risk pattern.
- **Not legal advice.** A short opinion from an Indonesian capital-markets or IP lawyer, or simply asking idxdata@idx.co.id whether a daily top-10 movers post needs a Display licence, would settle it.

### Gaps
- I found no Indonesian case law, OJK or IDX enforcement action, or published IDX guidance on media or social posts quoting price changes.
- No evidence on how Indonesian finance influencers or Telegram channels that post daily top gainers are treated by IDX (licensed, tolerated or warned).
