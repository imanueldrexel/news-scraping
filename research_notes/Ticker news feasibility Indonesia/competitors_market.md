# Competitive landscape and market size: per-ticker stock news for retail IDX investors (research as of 2026-11-29)

Method note: about 28 web searches and fetches on 2026-11-29. Several primary pages returned HTTP 403 to the fetcher: KSEI's Oct-2026 article (via timexkupang), infokomputer.grid.id, and the Ajaib feature page. For those, the figures come from search-result snippets and are marked "(snippet)". Prices change often, and each one carries the date it was seen. Treat vendors' own blogs (Stockbit Snips, Ajaib Belajar) as promotional.

## 1. What existing products offer for per-ticker news, watchlist news alerts and "why it moved", and at what price

### Takeaway
The two big broker apps have already moved into per-ticker news. Stockbit aggregates Kontan, CNBC, Bareksa and Detik into a per-stock news and reports filter it markets as "find out why a stock is making a move", and it added an "IDX Movers" view in v3.23.0. Ajaib Terminal launched "Stock News AI" in mid-2026: real-time per-ticker news with AI bullet summaries and catalyst tags. I found no product that (a) pushes a Telegram alert when any of about 30 portals writes about a user's watchlist ticker, or (b) publishes each day's top movers paired with their news and an explicit "no news found" label. Paid tools cluster around Rp 40k–330k/month. Their paid value sits in data (bandarmology, broker flow, order book, alerts on price or formula), not in news.

### Cited Findings

**Stockbit (Stockbit Sekuritas; the largest retail broker app)**
- App Store listing (seen 2026-11-29): the "News" section carries stock news "from sources such as Kontan, CNBC, Bareksa, and Detik", and a "news and reports filter" lets users "find out why a stock is making a move". The "Stream Report" has an "AI Summary". Version 3.23.0 added "IDX Movers", which shows what is driving the IHSG. The price alert was revamped in 3.22.10. The latest version is 3.23.2 (21 Nov), rated 4.7 from about 36k ratings. — [App Store ID listing](https://apps.apple.com/id/app/id1184800207)
- The only alerts named on the listing are price alerts and trailing stops. I found no source confirming a news or watchlist-based news alert. — [App Store ID listing](https://apps.apple.com/id/app/id1184800207); third-party reviews describe "Price Alert" only — [Rankia review](https://rankia.id/review-stockbit/), [Stockbit Snips feature review](https://snips.stockbit.com/investasi/fitur-stockbit-sekuritas)
- Stream is a social feed ("discuss, analyse and trade") that also carries corporate actions, insider transactions and company reports. Disclosures in Stream are grouped by report type. A Research tab inside Stream collects research, news and events. — [Stockbit Snips: Stockbit report feature](https://snips.stockbit.com/investasi/fitur-stockbit-report); [Stockbit Snips: Research tab](https://snips.stockbit.com/investasi/lebih-cepat-cari-info-seputar-saham-di-tab-research-stockbit)
- "AI Reports" (H1 2026; one source says available since June 2026) condenses issuer disclosure documents (rights issues, RUPS, financial reports) into "key takeaway" bullets on the stock page. It summarises disclosures, not media news. — [Stockbit Snips: AI Reports](https://snips.stockbit.com/fitur-stockbit/ai-reports-stockbit-inovasi-ai-dari-sekuritas-terbaik-dan-aman-di-indonesia); [Warta Ekonomi, H1-2026 features](https://wartaekonomi.co.id/read630680/perkuat-analisis-investor-stockbit-luncurkan-beragam-fitur-baru-sepanjang-semester-i-2026); [DailyFX.id](https://dailyfx.id/stockbit-tingkatkan-fitur-investasi-dengan-data-broker-dan-ai-reports/)
- On 11 Nov 2026 Stockbit's PR named its research arsenal as Broker Flow, Running Trade, fundamental and technical tools, and AI Reports. The article names no "why it moved" or news-alert feature. — [Suara.com, 2026-11-11](https://www.suara.com/bisnis/2026/11/11/185620/pasar-saham-gonjang-ganjing-aplikasi-investasi-kini-bersaing-lewat-fitur-riset)
- **Stockbit Pro price:**
  - Official web shop: "Mulai dari Rp 200,000/bulan" (seen 2026-11-29) — [stockbit.com/shop](https://stockbit.com/shop)
  - App Store in-app purchases (seen 2026-11-29): daily Rp 15k, monthly Rp 330k, 6 months Rp 1.589M (about Rp 265k/mo), yearly Rp 2.399M (about Rp 200k/mo) — [App Store ID listing](https://apps.apple.com/id/app/id1184800207)
  - Third-party 2026 articles: Rp 250k for 1 month and Rp 150–200k/mo on longer plans, plus an IDX data fee of Rp 15k/mo — [Rankia, Stockbit vs Ajaib 2026](https://rankia.id/stockbit-vs-ajaib/); [Postclic](https://www.postclic.com/id-id/letters/finance/pembatalan-stockbit/); [InvestBro](https://investbro.id/ajaib-vs-stockbit-lebih-baik-yang-mana/)
  - These figures conflict. Web is cheaper than in-app, probably because of the app-store fee (inference).
- Grey-market resale of "akun Stockbit Pro" exists on marketplaces, which is a signal that people want Pro but find the price high. — [toco.id listing](https://toco.id/listing/akun-stockbit-pro-aktif-semua-fitur-garansi-30-hari-termurah)

**Ajaib (broker app)**
- In Ajaib Terminal, the "Berita (Stock News AI)" feature sits on the stock detail page:
  - real-time financial news filtered to the ticker being viewed;
  - an AI "Poin Utama" bullet summary for each article;
  - topic and catalyst tags such as `kinerja_keuangan` and `dividen`;
  - one-tap add to watchlist for other tickers a story mentions.
  - Ajaib articles from May–Aug 2026 describe it (all promotional, snippet). No price, source list or latency is stated, and no push alert is described. — [Ajaib: Stock News AI in Ajaib Terminal](https://ajaib.co.id/belajar/fitur-update/pantau-katalis-saham-real-time-fitur-berita-ai-di-ajaib-terminal); [Ajaib: BRPT/TPIA catalysts via Stock News AI](https://ajaib.co.id/belajar/saham/saham-brpt-tpia-menghijau-bedakan-katalis-saham-konglo-pakai-stock-news-ai); [Ajaib: BMRI catalyst via Stock News AI](https://ajaib.co.id/belajar/saham/sektor-keuangan-menghijau-bmri-terangkat-katalis-stock-news-ai)
- Ajaib's own content marketing uses the "why it moved" framing: articles titled "sector X green, BMRI lifted by catalyst [found with] Stock News AI". — [Ajaib](https://ajaib.co.id/belajar/saham/sektor-keuangan-menghijau-bmri-terangkat-katalis-stock-news-ai)

**Pluang**
- Pluang runs a "news-feed" of market articles, each with a headline summary and live prices for the stocks it mentions. The feed is mostly US and global (AI or semiconductor stories dated 27–29 Nov 2026). The pages do not say whether the summaries are AI-generated. — [Pluang news-feed example](https://pluang.com/news-feed/pemulihan-singkat-saham-ai-bernapas-atau-henti)

**Invezgo ("AI Saham")** (pricing page seen 2026-11-29)
- Monthly plans:
  - Starter Rp 39,900, discounted from Rp 61,000: tools, watchlist and journal; no alerts or AI.
  - Basic Rp 79,900: adds 7 "Live Alert" formulas.
  - Pro Rp 149,900: 15 formulas, unlimited AI Analysis, AI Chat 500 msgs/mo.
  - Ultra Rp 299,900: 30 formulas, AI via Telegram, 1,100 msgs/mo.
  - A 3-day free trial; Developer API from Rp 499,900/mo.
- Live Alert is "real-time notifications from user-built formulas, sent via Telegram". The page mentions no news, news summaries, why-it-moved or watchlist news alerts. — [Invezgo pricing](https://invezgo.com/id/pricing); [App Store](https://apps.apple.com/us/app/invezgo-ai-saham/id6757487473) lists USD in-app prices of Starter $3.99, Basic $6.99, Pro $12.99, Ultra $24.99
- **Relevance:** an Indonesian tool already sells Telegram-delivered alerts in the Rp 79.9k–299.9k/month band, but for technical and price formulas, not news.

**Data Saham Indonesia (datasaham.id)**
- Free with ads. Premium in-app purchase (price not shown) removes ads and adds screening, scoring, price and formula alerts, bid/offer detail, bandarmology charts and broker accumulation rankings. No news feature is described. — [datasaham.id](https://datasaham.id/en); [FAQ](https://datasaham.id/en/faq)

**Sectors.app (Supertype)**
- Free tier plus Standard at about $49/mo (broker analysis/bandarmology, order books, insider transactions) and Insider at about $53/mo (adds API credits). The pricing page was indexed long ago, so verify it. — [Sectors pricing](https://sectors.app/pricing)

**Media subscriptions (paywalled news, not per-ticker tools)**
- Bisnis Indonesia (prices differ by source):
  - ePaper Rp 220k for 1 month, Rp 590k for 3 months, Rp 2.2M for 12 months; Toko Bisnis shows Rp 198k.
  - BIGPro bundle (ePaper, Bisnis Indonesia Premium and BisnisPro) Rp 190k for 30 days, discounted from Rp 245k.
  - The 2025 digital rate card lists Rp 20k/month and Rp 150k/year, apparently for premium web content.
  - — [Toko Bisnis BIGPro](https://toko.bisnis.com/bigpro); [Rate card 2026](https://cdn.bisnis.com/bisnis-web/assets/advertise-with-us/2026/Rate-Card-2026-BIG.pdf?id=283a3ecbfeb1facaca6e8fe7ff09c42d); [BIG digital rate card 2025](https://bisnisindonesiagroup.com/assets/download/BIG-Rate-Card-Langganan-Digital-2025-3.pdf)
- Kontan ePaper and Business Insight: Rp 960k for 12 months, discounted from Rp 1.44M. The snippet is old, so the price may be stale. — [Kontan ePaper](https://epaper.kontan.co.id/); [Kontan Business Insight subscription](https://insight.kontan.co.id/subscription)

**Media daily "top gainers" articles (free substitutes for part 1 of the product)**
- Bisnis.com publishes daily "Daftar 10 Top Gainers Hari Ini" lists, for example ESIP +34.72% on 13 Nov 2026, MPXL/FORU >30% on 23 Sep 2026, and a weekly list with MKNT +190.91% for 2–6 Nov 2026. Movers are sometimes tied to a macro reason, such as expectations of a steady BI rate on 23 Sep 2026. — [Bisnis 2026-11-13](https://market.bisnis.com/read/20261113/7/2021225/daftar-10-top-gainers-hari-ini-saham-esip-melonjak-3472); [Bisnis 2026-09-23](https://market.bisnis.com/read/20260923/7/2006635/deretan-top-gainers-ihsg-hari-ini-saham-mpxl-foru-terbang-di-atas-30); [Bisnis weekly 2026-11-07](https://market.bisnis.com/read/20261107/7/2019256/daftar-10-saham-top-gainers-sepekan-mknt-naik-paling-tinggi)
- IDX Channel (syndicated on RCTI+) runs a recurring "10 Saham Top Gainer Perdagangan [date]" series. Per the search summary, these list movers without detailed per-stock causes (snippet, not verified article by article). — [RCTI+/IDX Channel 2026-11-02](https://www.rctiplus.com/news/detail/ekonomi/5507417/10-saham-top-gainer-perdagangan-senin-2-november-2026--dfam-mknt-posisi-teratas); [RCTI+/IDX Channel 2026-10-05](https://www.rctiplus.com/news/detail/idxchannel/5487181/10-saham-top-gainer-perdagangan-senin-5-oktober-2026--simak-daftar-emitennya)
- Bisnis also publishes "10 Saham Penopang IHSG Hari Ini" (top index leaders), for example MORA/DSSA on 23 Oct 2026. — [Bisnis 2026-10-23](https://market.bisnis.com/read/20261023/7/2015223/10-saham-penopang-ihsg-hari-ini-mora-dssa-pimpin-top-leaders)
- Stockbit Snips (Stockbit's free newsletter and blog) posts daily top gainer and loser lists from IDX data. — [Stockbit Snips](https://snips.stockbit.com/)

**Global aggregators**
- TradingView has an Indonesian "market movers – gainers" page. — [TradingView ID gainers](https://id.tradingview.com/markets/stocks-indonesia/market-movers-gainers/)
- Simply Wall St has an IDX top-gainers page. — [Simply Wall St](https://simplywall.st/stocks/id/top-gainers)
- Investing.com has an Indonesia markets section, and id.investing.com publishes AI-pick articles. — [Investing.com Indonesia markets](https://au.investing.com/markets/indonesia); [id.investing.com example](https://id.investing.com/news/stock-market-news/kenaikan-52-di-november-awal-atau-akhir-untuk-saham-adtech-pilihan-ai-ini-3135744)
- None of these was confirmed to pair IDX movers with Indonesian-portal news.

### Inferences
- The "why did X move" job is already claimed in incumbents' marketing: Stockbit's news filter and IDX Movers, and Ajaib's Stock News AI. The product's differentiation therefore has to come from:
  - breadth: about 30 portals against Stockbit's named 4 (Kontan, CNBC, Bareksa, Detik);
  - dedup: one story instead of many copies of it;
  - push delivery: Telegram, outside the broker app;
  - the explicit "no news found" signal;
  - broker neutrality: works whichever broker the user has.
- None of these incumbents is shown to push news alerts per watchlist ticker. Their alerts are price or formula alerts (Stockbit, Invezgo, datasaham). This looks like the clearest feature gap, with the caveat that I could not inspect the apps directly.
- Pricing anchors for a Rp 49–99k tier:
  - It sits below Stockbit Pro (Rp 200–330k).
  - It is comparable to Invezgo Basic (Rp 79.9k), which already sells Telegram alerts.
  - It sits near the low end of paid Telegram groups (Rp 75–100k+; see §2).
  - The positioning is plausible, but the product competes with free in-app news for users of Stockbit or Ajaib.

### Gaps
- **Not researched (ran out of budget, or no results):** I found nothing on news or alert features for RTI Business/RTI Pro, IPOT/Indo Premier, Mirae HOTS, Bibit, Bloomberg Technoz premium, Investor Daily/Investor.id premium, emitennews.com premium, Google Finance IDX coverage, or TradingView news for IDX. The searches returned no pricing for these.
- **Ajaib unknowns:** whether Stock News AI pushes notifications, which sources it uses, whether it is free (the source page returned 403), and Ajaib's own premium pricing.
- **Stockbit unknowns:** whether its per-stock news can send a push alert for watchlist tickers. I could not confirm this either way without the app.
- **"No news found" and dedup:** I found no product that labels an unexplained move "no news found", and none that merges one story from many portals. Absence in search is not proof of absence.

## 2. Indonesian stock Telegram channels/groups and X/Threads/Instagram accounts: content, audience, paid prices

### Takeaway
Free Telegram channels with daily close recaps (top gainers and losers, foreign flows, bandarmology) already exist, and the largest publicly cited ones have about 50k–200k subscribers. Paid "VIP" groups sell signals and recommendations, typically at Rp 75k–500k/month. I found no channel described as pairing each mover with its news. I found no reliable data on X, Threads or Instagram accounts.

### Cited Findings
- Industry.co.id (18 Sep 2026), "5 recommended Telegram stock communities 2026", lists these groups as free:
  - **Belajar Saham+ (@wigunainvestment):** 52,000+ subscribers; posts "daily market close reports with top gainers and losers, bandar accumulation/distribution, IHSG summary incl. foreign flows, technical analysis".
  - **Tumbuh Kaya Saham (@tumbuhkayasaham):** 15,000+.
  - **Swing Trading Saham (@swingtradingsaham):** 15,700+.
  - **Win Rider Saham (@WinRiderCakThoni):** "smart money", insider information and rumours.
  - **Komunitas Rekom Saham Ritel:** retail recommendations.
  - — [Industry.co.id 2026](https://www.industry.co.id/read/156123/5-rekomendasi-grup-komunitas-saham-indonesia-di-telegram-2026)
- Older lists give larger counts, which may be stale (articles roughly 4–7 years old):
  - Investor Saham Pemula: about 197,800 followers.
  - Kapten Saham 707: about 114.5k–152.1k, depending on the source.
  - Sahamku Investasiku: about 107.6k.
  - — [infokomputer.grid.id](https://infokomputer.grid.id/read/122652538/inilah-sepuluh-komunitas-saham-di-telegram-yang-banyak-diikuti-trader?page=all) (snippet; page 403); [Kaskus thread](https://www.kaskus.co.id/thread/5d57f6acb8408839c1096520/channel-telegram-saham-paling-populer-di-indonesia); [uzone.id](https://uzone.id/10-komunitas-saham-di-telegram-yang-banyak-diikuti-i-trader-i-); [teknologi.id](https://teknologi.id/insight/mau-belajar-saham-coba-10-channel-telegram-ini)
- **Paid-group prices:**
  - A list of 16 Indonesian VIP stock-signal groups gives about Rp 75k–100k/month, for example "Rp 95,000 / 1 month or Rp 175,000 / 2 months", plus lifetime memberships. The article is about 6 years old. — [dudadidu.my.id](https://dudadidu.my.id/artikel/rekomendasi-16-grup-vip-telegram-untuk-sinyal-saham/)
  - A Telegram monetisation guide (Metricgram, Indonesian) gives typical ranges of Rp 100k–500k/month for trading and signal groups and Rp 50k–300k for education. A VIP tier with mentoring runs about $100–300/month. These are generic, not per-group. — [Metricgram: monetisasi grup Telegram](https://metricgram.com/id/blog/monetisasi-grup-telegram); [Metricgram: grup Telegram trading](https://metricgram.com/id/blog/grup-telegram-trading)
- **Trust problem:** the same guide warns that trading-group space is "full of scams and pump-and-dump schemes". — [Metricgram](https://metricgram.com/id/blog/grup-telegram-trading)

### Inferences
- A free daily movers recap on Telegram is a crowded format (Belajar Saham+ and others), and the media run daily top-gainer lists. The novelty would be the per-mover news attribution and the explicit "no news found". In a market wary of pump-and-dump, "no news found" doubles as a pump warning, which is a credible trust angle against signal groups.
- Users already pay for Telegram-delivered stock content at Rp 75k–500k/month. A Rp 49–99k news-alert tier is within the accepted range, but signal groups sell "what to buy", which carries stronger perceived value than "what was written".

### Gaps
- **Social accounts:** I found no reliable, dated follower counts for Indonesian stock-news accounts on X, Threads, Instagram or TikTok. The search returned only news articles.
- **Current paid-group prices:** I found no verified 2025–2026 prices for specific named paid Telegram stock groups.
- **Recap formats:** I found no evidence on whether any channel already writes "why it moved" for each ticker. I could not read channel contents.

## 3. The gap: auto-pairing top movers with news; "no news found"

### Takeaway
I found no product, channel or media outlet that automatically pairs every day's top movers with the news behind each, or that publishes an explicit "no news found / unexplained move" flag. The closest are:
- Stockbit's per-stock news filter and "IDX Movers" (in-app, pull-based, 4 named sources, index-driver focus);
- Ajaib's Stock News AI (in-app, per-ticker, AI-summarised);
- media "top gainers" lists that rarely give per-stock causes.

### Cited Findings
- Stockbit "IDX Movers" (v3.23.0) "shows what is driving the IHSG index", which is index-level attribution. The news filter answers "why a stock is making a move" on demand, inside the app. — [App Store ID listing](https://apps.apple.com/id/app/id1184800207)
- Ajaib Stock News AI tags catalysts per ticker inside Ajaib Terminal (mid-2026). — [Ajaib](https://ajaib.co.id/belajar/fitur-update/pantau-katalis-saham-real-time-fitur-berita-ai-di-ajaib-terminal)
- Per the search summary, IDX Channel's daily top-gainer lists "don't give detailed causes". Bisnis's lists sometimes cite a macro cause. — [RCTI+/IDX Channel](https://www.rctiplus.com/news/detail/ekonomi/5507417/10-saham-top-gainer-perdagangan-senin-2-november-2026--dfam-mknt-posisi-teratas); [Bisnis 2026-09-23](https://market.bisnis.com/read/20260923/7/2006635/deretan-top-gainers-ihsg-hari-ini-saham-mpxl-foru-terbang-di-atas-30)
- Searches for a Stockbit "Why It Moves" or "kenapa naik" feature found none. — [search summary; Sindonews on Stockbit analysis features](https://ekbis.sindonews.com/read/1743201/178/stockbit-perkuat-fitur-analisis-dorong-efisiensi-investasi-saham-1787742486)
- Market context that makes "why did it move" salient in late 2026:
  - IHSG was down about 23% year to date as of Aug 2026 (OJK via Katadata).
  - It closed at 6,298.61 on 24 Sep 2026 and at 5,439.26 on 23 Oct 2026.
  - It fell about 14.79% in two days before the 2–6 Nov rebound.
  - On 11 Nov 2026 an announcement put about 300 stocks under "HSC" and the index dropped 0.21%. That headline is from the Suara sidebar only.
  - — [Katadata](https://katadata.co.id/finansial/bursa/6a9e8f4143b18/ojk-investor-ri-tembus-31-14-juta-per-agustus-2026-ihsg-masih-koreksi-23-ytd); [Bisnis 2026-09-24](https://market.bisnis.com/read/20260924/7/2006644/rekomendasi-saham-dan-pergerakan-ihsg-hari-ini-kamis-24-september-2026); [Bisnis 2026-10-23](https://market.bisnis.com/read/20261023/7/2015223/10-saham-penopang-ihsg-hari-ini-mora-dssa-pimpin-top-leaders); [Bisnis weekly 2026-11-07](https://market.bisnis.com/read/20261107/7/2019256/daftar-10-saham-top-gainers-sepekan-mknt-naik-paling-tinggi); [Suara 2026-11-11](https://www.suara.com/bisnis/2026/11/11/185620/pasar-saham-gonjang-ganjing-aplikasi-investasi-kini-bersaing-lewat-fitur-riset)

### Inferences
- **The gap is narrower than "nothing exists".** The broker apps cover in-app, per-ticker news lookup. What remains open:
  - push delivery to the channel where retail already lives (Telegram);
  - wider source coverage with dedup;
  - a daily, publishable, shareable "movers + reason" artifact, which suits distribution on X and Threads;
  - the honest "no news found" label, which no one was found to offer.
- **Defensibility is low.** Stockbit or Ajaib could add watchlist news push notifications cheaply, since they already have the news pipeline and the watchlists. The durable edges are broker neutrality and portal breadth.
- **Many top gainers are small-caps** (ESIP, WMUU, MKNT, DFAM, MPXL). Many of these likely have no portal coverage on the day, so "no news found" may be a frequent and genuinely informative result. This is an inference to validate against the product's own data.

### Gaps
- I did not inspect the Stockbit or Ajaib apps directly to confirm the absence of watchlist news push. Search-based evidence only.
- I found nothing on Bibit, IPOT, Mirae HOTS, RTI or TradingView for this specific pairing.

## 4. Market size, demographics, activity, willingness to pay, freemium conversion

### Takeaway
As of 29 Oct 2026 Indonesia had 33.5M capital-market SIDs. Only 10.36M are stock (C-BEST) investors; most of the growth is mutual-fund (S-Invest) accounts. Only about 0.9–1.4M stock investors transact in a given month. Investors are young (55.25% under 30 as of Aug 2026) but asset-poor (under-30s hold 3.87% of individual assets). The relevant paying pool is therefore the roughly 1M monthly-active stock traders, not 33.5M. At typical freemium conversion (median about 2%), a solo product's realistic paid base is hundreds to low thousands of users.

### Cited Findings

**Investor counts (KSEI/IDX/OJK)**
- **29 Oct 2026:** 33.5M SID, +65% (+13.15M) from 20.34M at end-2025. C-BEST (stock) SIDs 10.36M; S-Invest (mutual fund) 32.19M; SBN 1.64M (the categories overlap). Java's share fell to 62.16% as of 23 Oct 2026 (snippet; page 403). — [Timex Kupang/Fajar 2026-11-10](https://timexkupang.fajar.co.id/2026/11/10/investor-pasar-modal-tembus-335-juta-naik-65-persen/); [Liputan6](https://www.liputan6.com/saham/read/8326018/investor-pasar-modal-di-luar-jawa-meningkat)
- **End-2025 base:** the end-2025 figure appears as 20.34M or 20.32M depending on the source. — [Warta Ekonomi](https://wartaekonomi.co.id/read595450/generasi-muda-mendominasi-investor-pasar-modal-tembus-2032-juta-di-akhir-2025)
- **Intermediate points in 2026:**
  - About 21M (Jan 2026) — [Akurat](https://www.akurat.co/keuangan/1307142560/jumlah-investor-pasar-modal-tembus-21-juta-per-januari-2026)
  - 26M (Apr 2026) — [Bareksa](https://www.bareksa.com/berita/saham/2026-04-27/investor-pasar-modal-tembus-26-juta-sid-bei-catat-lonjakan-minat-investasi-hingga-april-2026/amp)
  - 27M (13 May 2026) — [Kontan](https://insight.kontan.co.id/news/jumlah-investor-pasar-modal-tembus-27-juta-per-13-mei-2026)
  - 30.27–30.30M (7 Aug 2026; +48.78% YTD) — [Bisnis](https://market.bisnis.com/read/20260810/7/1994994/hut-ke-49-pasar-modal-total-investor-tembus-3030-juta-sid); [JawaPos](https://jawapos.com/ekonomi/2608100083/jumlah-investor-pasar-modal-tembus-30-juta-sid-investor-saham-10-juta)
  - 31.13–31.14M (end-Aug 2026) — [Antara](https://www.antaranews.com/berita/5767080/ksei-catat-investor-pasar-modal-nasional-3113-juta); [Katadata](https://katadata.co.id/finansial/bursa/6a9e8f4143b18/ojk-investor-ri-tembus-31-14-juta-per-agustus-2026-ihsg-masih-koreksi-23-ytd)
  - 32.17M (end-Sep 2026, OJK) — [Bisnis 2026-10-14](https://market.bisnis.com/read/20261014/7/2012642/investor-pasar-modal-tembus-32-juta-bei-tekankan-penguatan-literasi)
- **Stock investors specifically:** 5.2M (end-2023) → 6.3M (end-2024) → 9.73M (end-May 2026) → 10.05M (7 Aug 2026) → 10.36M (29 Oct 2026). — [Investortrust (May 2026)](https://investortrust.id/market/107727/investor-saham-tembus-9-73-juta-stockbit-tingkatkan-sistem-keamanan-digital); [BCA Sekuritas (Aug 2026)](https://bcasekuritas.co.id/latest-news/news/bei-catat-investor-saham-tumbuh-1683-persen-capai-1005-juta-sid); [Timex Kupang (Oct 2026)](https://timexkupang.fajar.co.id/2026/11/10/investor-pasar-modal-tembus-335-juta-naik-65-persen/)
- **Retail investors:** 21.3M "investor ritel", contributing about Rp 16T/day in transactions (date per the Detik article). — [Detik Finance](https://finance.detik.com/bursa-dan-valas/d-8352602/investor-ritel-pasar-modal-tembus-21-3-juta-sumbang-transaksi-harian-rp-16-t)

**Monthly active stock investors** (definitions inconsistent)
- About 901k SIDs/month on average actively transacting (BEI, as of 29 Dec 2025). — [Investortrust](https://investortrust.id/market/90148/bei-kembali-bidik-tambahan-2-juta-investor-di-tahun-2026)
- "1.4M stock investors active each month" (Infobank, undated, in a 2026 article). — [Infobank](https://infobanknews.com/bei-dorong-keterbukaan-informasi-emiten-lewat-public-expose-live-2026)
- Another Infobank piece: active transacting investors rose from 260k (2025) to 620k (2026), with period and definition unclear. — [Infobank](https://infobanknews.com/awal-2026-jumlah-investor-pasar-modal-ri-melonjak-signifikan/)
- A broker (Surya Fajar Sekuritas) highlights account activation as the problem once SIDs pass 30M. — [Kontan](https://keuangan.kontan.co.id/news/investor-pasar-modal-tembus-30-juta-surya-fajar-sekuritas-soroti-aktivasi-nasabah)

**Demographics**
- **Age (end-Aug 2026, 31.14M SID):** 55.25% under 30; under 30 plus 31–40 together make up 80.64% (OJK, 14 Oct 2026). — [RCTI+/IDX Channel](https://www.rctiplus.com/news/detail/idxchannel/5493985/ojk-sebut-gen-z-dan-milenial-dominasi-pasar-modal--jumlah-investor-tembus-32-juta); [BCA Sekuritas](https://bcasekuritas.co.id/latest-news/news/ojk-cermati-generasi-muda-kian-minati-investasi-di-pasar-modal); [Databoks Aug 2026](https://databoks.katadata.co.id/datapublish/2026/09/29/investor-muda-mendominasi-pasar-modal-indonesia-pada-agustus-2026)
- **Assets by age:** investors aged 30 and under hold about 3.87% of individual investor assets; those over 60 hold 48.65% (Rp 1,104T). — [Warta Ekonomi](https://wartaekonomi.co.id/read594816/aset-investor-usia-60-tahun-capai-rp1104-triliun-jauh-ungguli-generasi-muda); [Warta Ekonomi](https://wartaekonomi.co.id/read594799/jumlah-investor-tembus-2012-juta-orang-kaya-usia-60-tahun-ke-atas-kuasai-pasar-modal)
- **Stock investors:** nearly 80% are under 40 (May 2026). — [Investortrust](https://investortrust.id/market/107727/investor-saham-tembus-9-73-juta-stockbit-tingkatkan-sistem-keamanan-digital)
- KSEI publishes a demographics statistics page. — [KSEI investor demographics](https://www.ksei.co.id/en/publication/data-and-statistics/investor-demographics)

**Stockbit scale**
- Bibit and Stockbit together "serve more than 10 million users", nearly 90% millennial or Gen Z (2026). — [Bisnis 2026-06-27](https://teknologi.bisnis.com/read/20260627/84/1983754/investor-saham-ri-meningkat-stockbit-waspadai-risiko-serangan-siber); [Metro TV](https://www.metrotvnews.com/read/NxGCPzVZ-stockbit-dan-bibit-perluas-inklusi-finansial-dan-bangun-ekosistem-investasi-digital)
- 3.6M Bank Jago customers were connected to the Bibit and Stockbit ecosystem by Jul 2026. About 2M Jago RDN accounts are linked. Stock transactions are 88% of their investment activity. — [Bisnis 2026-08-06](https://finansial.bisnis.com/read/20260806/90/1994320/pengguna-bank-jago-arto-di-bibit-dan-stockbit-capai-36-juta); [Kontan](https://keuangan.kontan.co.id/news/per-juli-2026-sebanyak-36-juta-pengguna-bank-jago-terhubung-ke-ekosistem-investasi); [KabarBursa](https://www.kabarbursa.com/market-hari-ini/transaksi-saham-dominasi-88-persen-investasi-nasabah-bank-jago-arto-di-ekosistem-bibit-stockbit)
- Stockbit stock transaction value grew from Rp 17T to Rp 107T in one year (JawaPos, date per the article). Stockbit claims about 1M transactions/day even during an IHSG decline (Kontan). — [JawaPos](https://www.jawapos.com/finance/2603070331/masyarakat-indonesia-makin-melek-investasi-transaksi-saham-di-stockbit-melonjak-dari-rp-17-triliun-jadi-rp-107-triliun-dalam-setahun); [Kontan](https://keuangan.kontan.co.id/news/meski-ihsg-turun-dalam-stockbit-klaim-transaksi-tetap-tumbuh-capai-1-juta-per-hari)
- The Stockbit iOS app has about 36k ratings (4.7) as of Nov 2026. — [App Store](https://apps.apple.com/id/app/id1184800207)

**Willingness to pay (price points observed)**
- **Stockbit Pro:** Rp 200k–330k/month (official web "from Rp 200k", iOS monthly Rp 330k), Rp 15k/day. — [stockbit.com/shop](https://stockbit.com/shop); [App Store](https://apps.apple.com/id/app/id1184800207)
- **Invezgo:** Rp 39.9k / 79.9k / 149.9k / 299.9k per month. — [Invezgo pricing](https://invezgo.com/id/pricing)
- **Sectors.app:** about $49–53/mo. — [Sectors](https://sectors.app/pricing)
- **Bisnis ePaper and BIGPro:** about Rp 190–220k/month. **Kontan ePaper:** about Rp 80k/month on an annual plan (old). — [Toko Bisnis](https://toko.bisnis.com/bigpro); [Kontan ePaper](https://epaper.kontan.co.id/)
- **Paid Telegram stock groups:** Rp 75–100k/month (old list); Rp 100–500k typical (guide). — [dudadidu](https://dudadidu.my.id/artikel/rekomendasi-16-grup-vip-telegram-untuk-sinyal-saham/); [Metricgram](https://metricgram.com/id/blog/monetisasi-grup-telegram)
- I found no public Stockbit Pro subscriber count, and no paid-subscriber counts for any Indonesian stock tool or newsletter.

**Freemium conversion benchmarks**
- RevenueCat State of Subscription Apps 2025 (75k+ apps): median day-35 download-to-paid conversion is 2.2% for freemium (top 10%: 7.9%) and 12.1% for a hard paywall (P90 39.0%). The 2026 edition: freemium 2.1%, hard paywall 10.7%. — [RevenueCat 2025](https://www.revenuecat.com/state-of-subscription-apps-2025?lang=en-US); [RevenueCat 2026 benchmarks](https://www.revenuecat.com/blog/growth/subscription-app-trends-benchmarks-2026.md); [Airbridge summary](https://www.airbridge.io/en/blog/hard-paywall-vs-freemium-2026)
- Adapty: freemium median 2.18%, hard paywall 12.11%. Self-serve SaaS freemium is 3–5% (good) and 6–8% (great). Refund rates are 5.8% for a hard paywall and 3.4% for freemium. — [Adapty](https://adapty.io/blog/freemium-app-monetization-strategies/)
- These are global and app-centric benchmarks, not Indonesia- or Telegram-specific.

### Inferences (estimates, not facts)
- **Addressable pool, as a funnel:**
  - 33.5M SIDs (most are mutual-fund-only accounts) → 10.36M stock SIDs (Oct 2026) → about 0.9–1.4M monthly-active stock traders.
  - Within that, a narrower slice reads news per ticker and uses Telegram. If 10–30% of monthly actives are reachable news-driven traders (assumption), that is about 100k–400k people.
- **Paid base:**
  - At 2–5% freemium conversion of a free audience the product actually reaches, say 10k–50k free followers or subscribers (assumption; the biggest free stock channels are about 50k–200k), paying users would number roughly 200–2,500.
  - At Rp 49–99k/month, that is roughly Rp 10M–250M/month gross, about US$600–15,000/month at about Rp 16.5k/US$. The exchange rate is an assumption and was not sourced here.
  - The lower half of that range is more likely without paid acquisition.
- **Headwinds:**
  - The young majority is asset-poor (under-30s hold under 4% of assets), which caps willingness to pay. Rp 49k is near the floor of observed paid stock-tool prices.
  - The 2026 drawdown (IHSG −23% YTD by Aug) may depress trading activity and new paid sign-ups, though volatility raises the need to ask "why did it move".
  - Free substitutes are strong: in-app news at Stockbit and Ajaib, and daily media top-gainer lists.
- **Tailwinds:**
  - Stock SIDs nearly doubled from 6.3M (end-2024) to 10.36M (Oct 2026), so new, inexperienced investors are arriving fast. That is the audience most likely to want plain "what happened to my stock" alerts.
  - The pump-and-dump risk in the small-caps that dominate top-gainer lists makes "no news found" a valued safety signal.

### Gaps
- I found no official KSEI or BEI monthly-active percentage. The active figures (901k, 1.4M, 620k) conflict and are not clearly defined.
- I found no Stockbit-only user count. Only the combined "Bibit + Stockbit >10M" figure exists.
- **Pricing not found:** Stockbit Pro subscriber counts, paid newsletter subscriber counts in Indonesia, and verified current prices of named paid Telegram stock groups.
- **Indonesian conversion data:** I found no Indonesia-specific or Telegram-bot-specific freemium conversion data.
- **Usage overlap:** I found no data on what share of Indonesian stock investors use Telegram for market information.
