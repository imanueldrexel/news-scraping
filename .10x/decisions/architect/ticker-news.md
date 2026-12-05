# ticker-news — architecture (CTO + principal architect, 2026-11-29)

**Status:** ADR-037 accepted 2026-11-30 in the owner's revised form. **The amendments below override the sections they name.** Product scope: `../product-manager/ticker-news.md`. Strategy, costs, gates: `../cto/ticker-news.md`. External research: `reports/Ticker news feasibility Indonesia.md`. Measurements: EXPERIMENTS.md 2026-11-29 "ticker-news feasibility" entries.

**Owner decisions in this round:**
- **D1, price-free v1 (2026-11-29).** No IDX price or % change is shown anywhere. Movers appear only as the outlets' own top-gainer articles, linked and attributed. An IDX EOD licence comes later, once MRR > ~Rp 4M.
- **D2, both payment paths (2026-11-29).** Telegram Stars in the bot, plus a web checkout. The section 6.2 risk on the web path is accepted.


## Amendments 2026-11-30 (the owner's ADR-037 revision; these win over sections 3-6 where they differ)

**3.1 tagger:**
- **Tier F** (fluff/analyst opinion: `rekomendasi`, `saham pilihan`, `target harga`, `layak dikoleksi`, `prospek saham` in the headline) goes to the digest and history only.
- **Tier L** = >= 3 distinct tickers in the lead + first 2 paragraphs, replacing the headline >= 4 / body >= 8 rule. Recall bar R3.
- **Event badges** (`[DIVIDEN]`, `[LABA/LK]`, `[RIGHTS ISSUE/PP]`, `[SUSPENSI/UMA]`, `[M&A]`, `[INSIDER]`, `[Paywall]`) come from deterministic rules in `core/ticker_badges.py`, one pure function. Each badge needs precision LB >= 0.95 in E1 or it is dropped from v1.

**3.2 fast lane:**
- The window is 06:30-20:00 WIB: a 5-min cadence from 07:00 to 17:30, 15 min otherwise inside the window, idle outside it.
- Prefer a source's RSS/Atom feed where one exists. Each source's feed is verified before it replaces sitemap listing.
- Python 3.9 (A1; DBT-87 #548 for the repo).
- No corpus reuse (A2).

**3.3 story grouping:** title Jaccard >= 0.45 after stripping Indonesian stopwords, ticker codes, company aliases and currency/period boilerplate (or body MinHash). The final threshold comes from E4.

**3.4 dispatcher:**
- Per-user quiet hours (default 21:00-06:30 WIB, held and sent at 06:30) and a daily cap (default 20 instant alerts; the rest roll into the digest).
- Alert text: `[BADGE] headline - outlet [Paywall] / HH:MM WIB / link`.

**3.5/3.6 payments:**
- The web side sells a **web membership** with Telegram as a linked notification channel: `/connect <token>` replaces `/kode`.
- The bot renders no Mayar link or external checkout pitch.
- `/pro` inside the bot offers Stars only.

**3.7 daily post:**
- score = outlets_today / (median_20d + 1), with a floor of >= 2 distinct tier-A outlets.
- The free 17:30 digest carries a teaser ("N alert untuk watchlist Anda terbit lebih awal hari ini").

**3.9 metrics (in addition):**
- end-to-end sent - published p50/p95;
- median alerts/user/day (target 1-5);
- 403 bot-block rate;
- 24 h activation (% of /start users with >= 3 tickers);
- digest link CTR;
- upgrade-teaser CTR.

Link CTR needs a redirect endpoint on the VPS (phase 2): `/r/<delivery_id>` logs the click and 302s to the outlet. In phase 1 CTR is not measured.

**5 research:**
- E1 adds tier-A recall >= 0.75 on material single-ticker articles (judge-panel labels on a draw of all fast-lane-source articles) and badge precision.
- **E2 is scheduled:** Task Scheduler "NewsAggregator E2 sitemap freshness 2026-11-30" and "... 2026-12-01", 06:30, 13.5 h, `logs/e2_sitemap_freshness.cmd`, output `reports/sitemap_freshness_<date>.json`, split by pre-market/market/post-close.

---

## 1. What the measurements say (the design follows from these)

| # | Question | Result (live DB / lake, 2026-11-29) | Design consequence |
|---|---|---|---|
| M1 | How late do articles reach us today? | Publish to fetch: median ~7.5 h, p90 ~12 h (KOMPAS 7.5/15.4, CNBC 7.8/12.0, KONTAN 4.4/11.7). Fetch to extraction (21:00): median 13.3 h, p90 50 h. **End to end ~20 h.** | An alert can never ride the 07:00/19:00 crawl and the 21:00 LLM extraction. It needs its own **fast lane**. |
| M2 | Can the crawl just run hourly? | One source = ~2 min worker model load + ~20 s sitemap + ~140 s full text. The fleet run takes 3-3.5 h. | No. The fast lane must not load e5-large, MiniLM or FAISS. It only lists, fetches, extracts text and tags. |
| M3 | Cost of one listing pass (smoke test, 23:00) | CNBC 10 s / 1,000 links; KONTAN 25 s / 1,678; IDXCHANNEL 10 s / 1,028. | Polling 8 business portals every 5 min is ~2 min of work per cycle: cheap. |
| M4 | Are the LLM's ticker links "about the company"? | 8.4% of articles carry an LLM ticker; only **54.4%** of LLM (article, ticker) pairs have a code anchor. Clear false links: NATO (the alliance), JSMR (toll-road traffic), ANTM (illegal gold miners), SMRA (a KPK case), BUMI in market recaps. | LLM links are **mentions**, not aboutness. Alerts use a deterministic, evidence-tiered tagger. The LLM link is at most a recall/silver signal. |
| M5 | Does a code-in-text regex work alone? | 4.4% of articles; it also catches acronyms (KONI, CSIS, KBRI, GOOD) and index-list articles ("109 saham keluar"). | Code anchors need finance context, an acronym-collision list built from the corpus (like ADR-032), and list-article detection. |
| M6 | How many alertable articles (headline-anchored) per day? | Weekdays 68-103 articles over 42-66 tickers; weekends 23-32; 253 tickers in 12 days. Only 5 headlines named > 3 tickers. **80% come from KONTAN 265, IDXCHANNEL 181, KOMPAS 95, CNBC 85, WARTAEKONOMI 84** (of 968). | The fast lane needs ~8 sources, not 27. A user with 10 tickers gets a few alerts a day: no flood. |
| M7 | Do top movers have news? (Nov 3-27, 19 days) | Top 10 up + 10 down, value >= Rp 1 bn, same-day window to 17:30: headline-anchored 15.5%, focused body 3.9%, only in market-list articles 31.3%, **none 49.2%**. Liquid (>= Rp 20 bn, top 5): 32.6 / 8.9 / 28.9 / 29.5%. Window to next day 12:00: liquid headline-anchored 38.4%, none 16.8%. | "Why it moved" mostly can't say why on the same day. Even with a price licence, a movers post would read "no news found" for 50-80% of rows. This confirms D1: the hook is **coverage**, not price. |
| M8 | Can movers be named without a price feed? | IDXCHANNEL "10 Saham Top Gainer Perdagangan <day>" at 16:30-17:50 and KONTAN "... Top Gainers/Losers LQ45" at ~16:10 on most trading days since 11-16. Some days have none. | The daily post may link the outlets' own recap ("Rekap top gainer menurut IDX Channel: [judul](link)") and attach our per-ticker stories for the tickers named in that headline. It never re-types the outlet's table. |
| M9 | Price lake | Yahoo-sourced, written ~17:33 WIB by Springboard; 934 tickers. | Personal-use data: **never read by any ticker-news code path** (D1). |
| M10 | Data bug found | DETIK `sitemaps.published_at` is ~+7 h off: 49.7% of DETIK rows look fetched before they were published. | SRC-66 #547 filed (the source labels WIB as +00:00; 1,124 of 12,740 November rows also carry the next day's posted_at). The fast lane records its own `first_seen_at`; latency metrics use it, never DETIK's published_at, until the fix lands. |

## 2. Shape: two lanes that never share a write path

```
                    EXISTING (unchanged)                                  NEW: ticker-news
 07:00/19:00  run_scheduled_crawl -> sitemaps/articles/chunks/FAISS     fastlane worker (always on, light)
 21:00        extraction (LLM)    -> entities/mentions                    every 5 min (08:00-17:30 WIB weekdays),
 12:00        newsletter                                                  30 min otherwise:
                                                                           list sitemaps (8 sources)
                                                                           -> new links -> fetch + extract text
                                                                           -> ticker_tagger (pure, $0)
                                                                           -> ticker_items / tags / stories
                                                                           -> dispatcher -> Telegram (paid: now,
                                                                              free: 17:30 digest)
                                                                         bot (long polling): /start /tambah ...
                                                                         17:30 daily post -> channel + /saham pages
```

- **The fast lane never writes `sitemaps`, `articles`, `chunks` or FAISS,** and imports nothing that loads them. So it needs no run lock (OPS-26). It stays off DBT-43's writer list, which detects writers by usage; the AC below pins that. It can't stale the indexes (SYS-53) and can't race the scheduled crawl. The corpus pipeline picks up the same links later, as it does today.
- **Why not have the fast lane insert `sitemaps` rows?** Because then two writers share the dedup key (SYS-29), and in phase 2 the fast lane runs on another machine. Its own `ticker_items.link` (unique) is the key. Re-fetching ~100 links/day twice costs nothing measurable.
- **It reuses the crawler classes as libraries:**
  - `Crawler.get_news_in_bulk()` lists;
  - `Crawler._fetch_news_details(SitemapDTO)` fetches and extracts (site selector, then trafilatura, then newspaper);
  - `RequestsPageLoader` does retries, host gates and UA.
  - It does not call `batch_crawling_details` or anything in `CrawlerServiceImpl`.
- **Phase 1 (free) runs on the PC** against the same Postgres, in new tables.
- **Phase 2 (paid) moves the fast lane, bot, dispatcher, webhook and `/saham` pages to a small VPS** with its own Postgres holding only the ticker-news tables. It needs no models and no corpus, ~1 GB RAM: a 2-4 GB VPS, about Rp 200-450k/month, not the 16 GB one (Rp 1.35-1.75M). The private RAG UI and the corpus pipeline stay on the PC. E3 (datacenter-IP crawl check) must pass first.

## 3. Components

### 3.1 `newscrawler/core/ticker_tagger.py` (pure, no I/O)
`tag(headline, body, source, category, universe) -> List[TickerTag(ticker, tier, evidence)]`
- **Universe:** `listed_companies` (no `delisting_date`) and `listed_company_aliases`. It is loaded once by the caller and passed in.
- **Evidence kinds:**
  - `code_head`: a 4-letter uppercase code in the headline. Needs finance context in the head or body: `saham|emiten|tbk|perseroan|bursa|IHSG`.
  - `alias_head`: a multi-word legal/short alias (normalised, >= 6 chars, contains a space) as a whole phrase in the headline.
  - `code_anchor`: `Tbk (XXXX)`, `(XXXX)` right after an alias, `kode saham/emiten XXXX`, `emiten XXXX`, `saham XXXX`, `$XXXX`.
  - `alias_body`: an alias in the body.
  - `lead`: any of the above in the first two paragraphs.
- **Tiers:**
  - `A` (alertable): `code_head` or `alias_head`; or `code_anchor` in the lead plus >= 2 body occurrences.
  - `M` (mention): body evidence only. Shown on `/saham/<T>` history, never alerted.
  - `L` (list article): the headline names >= 4 tickers or the body has code anchors for >= 8. Every tag becomes `L`; never alerted. Used only to say "named in a market recap".
- **Collision list** (`core/reference/ticker_collisions.txt`, built by a script, ADR-032 style): codes that appear in uppercase in >= N non-finance-topic articles per month without finance context (KONI, CSIS, KBRI, NATO, GOOD, BANK ...). For those codes `code_head` needs `code_anchor` too. The list is regenerated from the corpus, never hand-grown (ADR-031/032 lesson).
- **Deliberately not used:** the LLM's `entity_mentions` (M4), embeddings, sector words.
- **Gate G-T1 (E1)** measures tier A's precision before any alert ships.

### 3.2 `newscrawler/fastlane/` (new package; process entry `scripts/run_fastlane.py`)
- `sources.py`: `FASTLANE_SOURCES` (default `KONTAN,IDXCHANNEL,KOMPAS,CNBC,WARTAEKONOMI,EMITENNEWS,INVESTORID,BERITASATU`).
  - Each source has an optional branch allowlist: `FASTLANE_BRANCHES_<SRC>` limits DETIK and KOMPAS to their money/business branches, so a pass stays at ~10-25 s.
  - DETIK is added only after its published_at fix and E2.
  - KUMPARAN is excluded (1 req/s gate).
- `poller.py`: one cycle = for each source, `get_news_in_bulk()`, then drop known links (`ticker_items.link`, plus an in-memory LRU of links already rejected as too old).
  - Freshness filter: listing `published_at` within `FASTLANE_MAX_AGE_H` (default 36). A missing published_at means first-seen within this process's run.
  - Then `_fetch_news_details`, then `tag`, then write in one transaction.
  - Per-source failures go to the cycle record; a source failing 3 cycles in a row produces an ops alert.
- **Cadence:**
  - `FASTLANE_INTERVAL_S` = 300 in market hours (08:00-17:30 WIB, IDX trading days from Springboard's `config/idx_holidays.yaml` logic, re-implemented as a plain date list `core/reference/idx_holidays.txt` because ticker-news must not read the Springboard repo);
  - 1800 otherwise;
  - weekends 3600.
- **Page-loader coexistence:** host gates are per process. During the 07:00 crawl (07:00-~10:30 WIB, overlapping market open) both processes hit KONTAN/CNBC.
  - The fast lane's request volume is ~1 listing + ~2-5 article fetches per source per 5 min, under 1% of the crawl's.
  - E2 records 403/429 per host; if any appear, `FASTLANE_HOST_MIN_INTERVAL_S` doubles that host's interval.
- **Process model:** a Windows Task Scheduler task "NewsAggregator Fast Lane" at logon, `MultipleInstances=IgnoreNew` and restart on failure (the same pattern as the web server task). Phase 2: a systemd unit.
  - Heartbeat: a row in `fastlane_cycles` every cycle.
  - The 07:00/19:00 crawl summary reports "fast lane last cycle N min ago" (dead-man from outside, Springboard #22 lesson).

### 3.3 Story grouping (one alert per story, not per outlet)
- `ticker_stories`: an item joins an open story of the same ticker when it was published within 24 h of the story's first item **and** either
  - its body MinHash Jaccard >= the syndication threshold (`core/syndication.py`, SYS-240's minhash rule), or
  - title word-Jaccard >= 0.35 after stopwords.
- Otherwise it opens a new story.
- **Cost of a mistake:**
  - A wrong merge hides one alert. That is the worse failure, so the threshold favours splitting.
  - A wrong split sends two alerts.
  - E4 measures the merge precision on dev data; the bar is >= 0.95 LB.
- Paid alert UX: the first item sends a message; later items **edit** it ("+2 portal: Kontan, CNBC") inside a 6 h edit window (Telegram `editMessageText`), so the edit adds no new notification. After 6 h a new item sends a fresh message.

### 3.4 Dispatcher (`newscrawler/fastlane/dispatch.py`)
- **Input:** tier-A tags committed since the last dispatch. **Output:** `deliveries` rows.
- **Who gets it:** watchers of the ticker. Entitlement active, so paid: immediately. Free: queued for the 17:30 digest (one message, up to 10 stories, grouped by ticker).
- **Rate limiter:** <= 25 msg/s global and <= 1 msg/s per chat (Telegram: 30/s and 1/s). It honours `retry_after` on 429.
  - Worst case measured: a ticker with 1,000 watchers takes ~40 s.
  - Paid broadcast (1,000/s) is out of reach (needs 100k Stars and 100k MAU) and unnecessary.
- **Idempotency:** `unique (tg_user_id, story_id, kind)`. A crash between send and insert re-sends at most one message (send first, then insert with the returned `message_id`, never the reverse).
- **Failure handling:**
  - 403 "bot was blocked by the user": mark the user `blocked_at`, stop sending.
  - 400 with entity errors: the dead-letter row raises an ops alert (Springboard #28 lesson: a rejected message must never block the queue).
- **Alert text** (all copy in `core/ticker_copy.py`, the web_copy/newsletter_copy rule):
  ```
  BBCA · Bank Central Asia
  <headline>  — Kontan, 10:42 WIB
  <link>
  (+2 portal: CNBC Indonesia, IDX Channel)
  Info, bukan rekomendasi.
  ```
  - **No LLM summary in v1.** This is a CTO change from the PM's "1-2 line own summary". The research's main Pasal 93 exposure is an LLM summary that gets a material fact wrong. Headline + outlet + time + link is copyright-safe under 43(c) and costs $0. Summaries return only with a faithfulness check, as a separate ticket.

### 3.5 Bot (`newscrawler/fastlane/bot.py`, long polling `getUpdates`, same process as the dispatcher)
- **Commands (Indonesian):**
  - `/start`: the privacy notice (the 7 PDP elements), an 18+ statement and consent stamp, then a short how-to.
  - `/tambah BBCA BMRI`, `/hapus BBCA`, `/daftar`.
  - `/pro`: plan, price, and a Stars invoice.
  - `/status`.
  - `/hapusdata`: deletes the user, watchlist, deliveries and entitlement references (keeps only payment refs a law requires, nulling user ids).
  - `/kode <code>`: links a web purchase.
  - `/bantuan`.
- **Validation:** a ticker must be in the universe. Free limit `FREE_TICKER_LIMIT` = 3. Paid is unlimited (soft cap 100).
- **Implementation:** plain HTTPS calls through a `TelegramClient` with timeouts and retries (the `scripts/notify_telegram.py` style). No new framework dependency: python-telegram-bot is not needed for ~10 commands, and the venv is Python 3.9.
- **Stars (D2):**
  - `createInvoiceLink(currency="XTR", prices=[{"amount": STARS_PRICE}], subscription_period=2592000)`.
  - `pre_checkout_query` → `answerPreCheckoutQuery(ok=True)`.
  - `successful_payment` → `entitlements` row (`source='stars'`, `external_ref=telegram_payment_charge_id`, `paid_until = now + 30 d`). A renewal arrives as a new `successful_payment` with `is_recurring`.
  - `refundStarPayment` stays available to the operator via a script.
  - `STARS_PRICE` is the owner's call, e.g. 199 Stars ≈ Rp 49k to the buyer.

### 3.6 Web checkout (D2, phase 2, on the VPS)
- A Mayar membership product. Webhook `POST /hooks/mayar`, HMAC/secret-checked and idempotent on Mayar's transaction id, creates `entitlements(source='mayar', paid_until)` and a one-time `link_code` shown on the thank-you page and emailed by Mayar. The user sends `/kode XXXX` to the bot.
- Midtrans is the fallback if Mayar refuses an individual account (M2 in the CTO file).
- **Risk accepted by the owner (D2):** Telegram ToS 6.2 targets exactly this. The bot never shows a price or a web link for the paid tier; `/pro` offers Stars only. The web path is advertised on the website. If Telegram issues a notice, the response is to switch the web path off (one flag `WEB_CHECKOUT=0`) and honour existing web entitlements until they expire.

### 3.7 Daily post and `/saham` pages
- **17:30 WIB on trading days:** "Saham paling ramai diberitakan hari ini".
  - Rank tickers by today's distinct outlets with tier-A stories, minus their 20-trading-day median: a coverage **spike**, our own data.
  - Top 10, each with up to 2 story headlines + outlet count + links.
  - Then the line "Rekap top gainer hari ini menurut <outlet>: <headline> (link)" when M8's recap exists; tickers named in that headline get their story line if they have one.
  - Footer: "Berdasarkan N portal yang kami pantau · Info, bukan rekomendasi."
  - Posted by the bot as admin of the public channel. **No price, no % change, no "naik/turun karena".**
- **`/saham/<TICKER>`** (FastAPI + Jinja, the existing web-app rules: no `| safe`, copy in a copy module): the last 30 days of stories (tier A, plus tier M collapsed under "disebut juga"), headline/outlet/time/link only.
  - Phase 1 serves it from the PC's web app, privately.
  - It goes public only with phase 2 on the VPS. SEO needs a public host, and the RAG UI stays private.
- **Threads/X (P1/P2):** the same daily text.
  - X without a URL: $0.015/post, "Automated" label, linked to the owner's account.
  - Threads: one post per day with a link (text-only, so the link card shows; 250/24 h cap irrelevant).

### 3.8 Store (one migration `scripts/migrate_ticker_news.sql`, registered in `scripts/migrate.py`; DBT-22 applies)
```
ticker_items(item_id bigserial pk, link text unique not null, source text not null, headline text not null,
             published_at timestamptz, first_seen_at timestamptz not null, fetched_at timestamptz,
             fetch_error text, extractor text, body_minhash bytea, created_at timestamptz default now())
ticker_item_tags(item_id fk, ticker text not null, tier char(1) check (tier in ('A','M','L')),
             evidence text[] not null, primary key(item_id, ticker))
ticker_stories(story_id bigserial pk, ticker text not null, first_item_id fk, opened_at timestamptz,
             last_item_at timestamptz, outlets int not null default 1)
ticker_story_items(story_id fk, item_id fk, primary key(story_id, item_id))
tg_users(tg_user_id bigint pk, chat_id bigint not null, consent_at timestamptz not null, adult_confirmed bool,
             created_at timestamptz default now(), blocked_at timestamptz, deleted_at timestamptz)
watchlists(tg_user_id fk, ticker text not null, added_at timestamptz default now(), primary key(tg_user_id, ticker))
entitlements(entitlement_id bigserial pk, tg_user_id bigint, source text check (source in ('stars','mayar','grant')),
             external_ref text not null, paid_from timestamptz, paid_until timestamptz not null, link_code text unique,
             raw jsonb, created_at timestamptz default now(), unique(source, external_ref))
deliveries(tg_user_id bigint, story_id bigint, kind text check (kind in ('instant','digest','edit')),
             message_id bigint, sent_at timestamptz, status text, primary key(tg_user_id, story_id, kind))
fastlane_cycles(cycle_id bigserial pk, started_at, finished_at, per_source jsonb, new_items int, alerts int)
channel_posts(post_date date, channel text, message_id bigint, payload jsonb, primary key(post_date, channel))
```
- **Data minimisation (PDP):** no username, no name, no phone. `chat_id` equals `tg_user_id` for private chats and is kept for clarity.
- **Indexes:** `ticker_item_tags(ticker, tier)`, `ticker_items(first_seen_at)`, `watchlists(ticker)`, `entitlements(tg_user_id, paid_until)`.
- The SQLAlchemy models are not needed; this lane reads and writes with `text()` SQL like most of the repo. If a model is added, the table.py drift rule applies.

### 3.9 Observability and SLOs
- **SLO-1 latency (the paid promise):** `sent_at - published_at`, using `first_seen_at` when published_at is missing or the source is DETIK. Target p90 <= 60 min in market hours. Reported daily in the operator's Telegram line, `fastlane p50/p90`.
- **SLO-2 freshness:** in market hours, every fast-lane source has >= 1 new item per 60 min, otherwise an ops alert ("CNBC: 0 new links for 75 min").
- **SLO-3 delivery:** a dead-letter count above 0 raises an alert. Send success >= 99%.
- **Cost line:** $0 LLM by construction. Any LLM use is a new ticket with a cap.

## 4. Failure modes

| Failure | Detection | Behaviour |
|---|---|---|
| A source changes its sitemap | SLO-2 alert; `check_crawlers.py` | Other sources continue. The source's poll is logged failing; nothing silent. |
| Fast lane process dies | Heartbeat age reported by the scheduled crawl + the 17:30 post job | Task Scheduler restart; missed links are picked up next cycle (36 h age window). |
| Telegram 429 / outage | Retry-After; outbox | Queue, re-send in order; digests are re-sent idempotently. |
| Wrong tag (false alert) | E1 before launch; `/lapor` button later (P2) | Tier rules + collision list; the precision gate re-runs on any tagger change. |
| Story mis-merge hides news | E4 | Thresholds favour splitting. |
| PC off (phase 1) | Heartbeat | Free product only; documented. |
| VPS IP blocked by a portal (phase 2) | E3 before the move; SLO-2 | Keep that source on the PC lane, or drop it. |
| Telegram 6.2 notice on the web path | Owner email/notice | `WEB_CHECKOUT=0`; honour existing entitlements. |
| User data request / deletion | `/hapusdata` | Hard delete; audit row without the user id. |

## 5. Research lane before the build (ADR-035: bars measured before the build ticket)
- **E1, tagger precision** (G-T1). The OPS-53 judge panel on a frozen dev draw of tier-A tags, stratified by evidence kind and source; ~400 tags.
  - Question: "Is this article materially about <company> (<ticker>), or about its business, not merely naming it?"
  - **Bar:** tier-A precision Wilson LB >= 0.95.
  - Recall is reported against the union silver (tier A ∪ LLM tickers judged "about" on a 150-tag sample); no bar.
  - Cost: ~400 × 2 judges × ~$0.0001 ≈ $0.10.
- **E2, latency floor** (G-T2). `scripts/experiments/probe_sitemap_freshness.py` on 2 trading days, 09:00-16:00 WIB, 300 s interval, the 8 sources.
  - **Bar:** for the sources holding >= 80% of tier-A volume (M6), listing lag p90 <= 30 min, so an alert lands at p90 <= 60 min with a 5-min poll and a ~1-min fetch and tag.
  - Also report 403/429 per host. $0.
- **E3, datacenter IP** (before phase 2). `check_crawlers.py --website <fast-lane sources> --sample-size 3` from an hourly-billed VM in Singapore (~$0.05). **Bar:** every fast-lane source is HEALTHY.
- **E4, story merge precision.** Judge panel, ~200 merged pairs. **Bar:** LB >= 0.95; ~$0.05.
- **E5, recap coverage.** $0 SQL: share of trading days with an outlet top-gainer recap headline by 17:30 (M8). No bar; it decides whether the recap line is a fixed post element or an optional one.

## 6. Build tickets (drafts; filed with /write-ticket after the owner's alignment and the timeline lane, owner's order)

| Draft | What | Needs |
|---|---|---|
| T0 | SRC-66 #547: DETIK labels WIB as +00:00 (published_at +7 h; evening rows get the next day's posted_at) | — |
| T1 | E1 + E2 + E5 research | — |
| T2 | `ticker_tagger` + collision list builder + unit tests on M4/M5 cases (NATO, KONI, JSMR toll, BUMI list) | E1 pass |
| T3 | migration + fastlane poller + `fastlane_cycles` + Task Scheduler + heartbeat in the crawl summary | E2 pass |
| T4 | story grouping | E4 pass |
| T5 | bot (free tier: /start consent, watchlist, 17:30 digest, /hapusdata) + dispatcher | T2, T3 |
| T6 | daily channel post + `/saham` pages (private) | T2, T3 |
| T7 | phase 2: VPS split + public `/saham` + NIB/PSE registration + privacy notice | E3, owner |
| T8 | Stars subscription + entitlement + instant alerts and edits | T5, T7 |
| T9 | Mayar web checkout + `/kode` linking + `WEB_CHECKOUT` flag | T8, Mayar account |
| T10 | Threads/X daily post | T6 |

## 7. Explicitly not in this design
- Price data of any kind (D1).
- LLM summaries in alerts.
- The LLM link graph.
- Intraday anything.
- Email/WhatsApp delivery.
- A mobile app.
- Sentiment.
- The "who's behind it" group view (scope C).
- Paid broadcast.
- IDX disclosures: idx.co.id forbids scraping and commercial reuse and sits behind Cloudflare 403. No bot-protection circumvention (CTO 2026-10-04). The licensed "IDX Data Reference" (Rp 4.5-18M/month) is a later decision.

## Amendments 2026-11-30 (later): ADR-037 revision 2 with CTO verdicts V1-V7 (these win over the earlier amendments)
- **3.1 Tier F:** Tier F wins over badges. A story alerts if any member item is non-F tier A (V2).
- **3.1 Tier L:** demote when the ticker is absent from the headline and >= 3 tickers appear in the opening; or when >= 5 appear; or when the headline is a top gainer/loser recap. Exempt when a SUSPENSI/UMA or RIGHTS ISSUE/PP badge matches (V3).
- **3.1 badges:** `[INSIDER]` is dropped from v1: 35 headlines ever, so it cannot reach LB 0.95. E1b draws 150 positives per badge (<= 2 errors allowed). SUSPENSI/UMA has only 89 ever, so it passes only with 0 errors (V5).
- **3.2 sources:**
  - IDX Channel via its RSS (`sindikasi.idxchannel.com/rss`) once E2 compares it with the sitemap.
  - The other 7 via news sitemaps.
  - No category-listing scrapers unless a sitemap fails E2 (V4).
- **5 E3:** every fast-lane source HEALTHY from the VM + 0 HTTP 403/429 over a 2 h, 5-min poll (V6).

## Amendments 2026-11-30 (revision 3, verdicts V8-V12; these win over earlier amendments)
- **3.3 story schema:** `ticker_stories.primary_item_id` (fk `ticker_items`, nullable) = the first non-F tier-A member; null means digest-only. `deliveries` keeps the per-user state.
  - **Send:** the first non-F tier-A member triggers `sendMessage` to each eligible watcher.
  - **Hold:** inside the user's quiet hours the row is `status='held'` and is rewritten in place until it is sent at 06:30.
  - **Edit:** later members `editMessageText` inside 6 h.
  - **After 6 h:** a new non-F member sends a new message.
- **Edit rendering (V12):** the primary headline, then the top 5 outlets by first-seen time, then "+N sumber lainnya". It must stay under 4,096 characters; a unit test pins this with 40 outlets.
- **E4 bars (owner, V8):** merge precision Wilson LB >= 0.90 and duplicate-collapse recall >= 0.70 on OPS-53 same-story pairs. At 0.90, ~2-5 merges/day may hide a new event as a silent edit. The trade-off is accepted by the owner and recorded.
- **`[SUSPENSI/UMA]` (owner, V9):**
  - covers a suspension, a lifting (`cabut suspensi`, `suspensi dicabut`) and an UMA notice;
  - requires a tier-A ticker with finance context;
  - E1b counts tier-A positives across all sources and history first, and drops the badge below 73.

## Amendment 2026-12-04 (architect): recommendation for SYS-276 AC5 (E2 FAIL). The owner decides.
Evidence: EXPERIMENTS 2026-12-04 "E2 follow-up"; `scripts/experiments/probe_e2_page_published.py`.

| Source (tier-A share) | SYS-276 status | What the follow-up found | Recommendation |
|---|---|---|---|
| INVESTORID (16.66%) | UNMEASURED | It is undated, not slow. Page `datePublished` gives p90 8.0/9.4 min (283/283 found). | **Keep the news sitemap. Instant alerts are eligible, with no 2-hour promise.** The fast lane takes `published_at` from the fetched page (it fetches every new item anyway), so SLO-1 is measurable. |
| EMITENNEWS (4.08%) | UNMEASURED | Also undated, not slow. `span.time-posted` gives p90 6.7/15.4 min on 70 of 85 sightings; 15 are edit-stamped (lag < -1 min). | **Keep the news sitemap, eligible for instant alerts.** For SLO-1, use `first_seen_at` when the page time is later than first sight. |
| WARTAEKONOMI (6.68%) | FAIL (p90 ~1,180 min) | The sitemap lags 7-20 h; the homepage lists within minutes (0.1 min for the newest). | **Faster index:** a homepage listing parser (V4 already allows one for a source that fails E2). Gate it with a 2-day E2-style poll before it carries instant alerts. **Until then, digest-only.** |

Why not a 2-hour promise anywhere:
- It fits none of the three sources. Two are fast already, and WARTAEKONOMI's sitemap misses 2 hours too (p50 7-14 h).
- It would split the paid product into two promises for 6.68% of the volume.

The bar:
- With the two undated sources measured from their pages, the passing share is 74.24%. Only WARTAEKONOMI's faster index reaches 80.91%.
- If the owner chose digest-only for any source, E2 could never pass as written. Then the owner would be re-scoping the 80% bar, not choosing a delivery mode.

Build impact:
- T3 needs `published_at` from the page for sitemap-undated sources: the crawler's extractor, or a small per-source time reader.
- WARTAEKONOMI's listing parser is a new SRC ticket gated on its own 2-day freshness poll.
- SYS-277/278 are unaffected.

## Amendment 2026-12-05 (architect): assessment for SYS-277 AC5 (E1 FAIL). The owner names the method search.
Evidence: EXPERIMENTS 2026-12-05 "SYS-277 (#585) AC5 sizing"; `scripts/experiments/probe_e1_levers.py`, `reports/ticker_eval/e1_lever_sizing.json`.

**Where E1 stands (dev window Nov 2026, frozen guide `dc825c39...`):**
- **Precision:** 131-132/150 tier-A pairs `about`, LB 0.82-0.83 against a 0.95 bar. The 19 failures are 10 multi-ticker market-flow/index recaps, 3 subsidiary/parent anchors, 2 collisions (INDX = the place "Tanah Laut", INAI = IPOT's AI), 1 deep-body list, 2 indirect/CSR, 1 roundup.
- **Recall:** 0.765 against 0.75. The headroom is ~61 about pairs of ~4,025.
- **Calibration:** the panel calibrates (60/60, kappa 1.000).

**What the sizing shows:**
- **Demotion-only rules cannot pass.** Seven levers written from these 19 failures, stacked and measured on the same draw (optimistic): 3 failures of 123 kept, LB 0.9405, recall 0.7069.
- **Precision and recall trade one for one here.** The flow-headline lever alone removes 10 failures and costs 0.04 recall.
- **What is left is semantic, not lexical:** a subsidiary named in the source's own `(BNII)`, a CSR story, a speculative "Dampaknya ke Saham BBCA?".
- **The bar needs ~0.99 true precision.** At n = 150 it allows <= 3 failures (the ticket's "<= 2" is off by one). Pass probability is 0.34 / 0.65 / 0.94 at true precision 0.97 / 0.98 / 0.99.

**Options for the method search (the bar stays LB >= 0.95 and recall >= 0.75; owner 11-23):**

| Option | What it is | Runtime cost / dependency | Odds (architect's read) | Main risk |
|---|---|---|---|---|
| **A. Two-sided rules** | Precision levers L1-L7, plus recall levers: R1 the 25 single-word `short` aliases (BCA, BRI, BSI, Telkom ...) in the headline with finance context and a brand-collision list (e.g. "BRI Liga 1"); R2 re-admit a headline-named ticker demoted by `open>=5` when the headline names <= 2 tickers. | $0, no new dependency. ADR-037 unchanged in kind. | Low to medium: it needs about +0.05 recall while keeping <= 3 failures. | Hand-grown word lists (the ADR-031/032 lesson); fitted to dev. |
| **B. Rules + verifier on the ambiguous band** (recommended) | Rules settle the clear cases: one ticker in the headline with a strong anchor and no flow word -> A; flow/roundup/body-list headline -> L. Every other headline+lead candidate (multi-ticker headline, lead-only anchor, alias-only, single-word brand, rule-demoted L) gets one verifier call on the frozen guide, from a model family **outside the panel** (not deepseek/glm). | ~3k calls/month, < $1/month, +1-3 s per item. **Fail-closed:** verifier down or over its daily cap -> the item goes to the digest, never an alert. | Medium to high: the panel itself separates these classes (60/60). The remaining doubt is a cheap model's agreement on real borderline items. | Changes ADR-037's "LLM $0 by construction" in the alert path (owner/CTO). A SumoPod outage (12-01 422) silences ambiguous alerts. Verifier and judges must not share a family, or E1 grades its own answers. |
| **C. Verifier on every candidate** | No tier rules for alerting; one verifier call per headline+lead candidate. | ~6k calls/month, every alert depends on the LLM. | Similar to B. | Larger dependency for little gain over B. B's rules already settle the clear cases. |

Ruled out: lowering the bar, or alerts that are digest-only (owner 11-23: a failed check starts a method search, not a fallback).

**Recommendation: run A and B as two arms of one method search, B preferred.**
- Score both on dev with the frozen panel (cached verdicts make rule candidates ~$0).
- A winner needs <= 1 failure per 150 and recall >= 0.78 on dev (margin for the held-out draw).
- If A wins, take A ($0, no dependency). Otherwise take B.
- The build ticket (T2) confirms the winner once on a fresh held-out window.

**Measurement fixes for the search and the build ticket, whichever arm wins:**
1. **Freeze the draw.** Store the sampled `(sitemap_id, ticker)` keys and the pool's max `sitemap_id`. `rng.sample` over a live pool drifts: the 12-05 re-run had 4 more articles and a different 150 (QA N1).
2. **State the bar as the LB, never as a failure count.**
3. **Use n = 300 for the held-out confirm.** The bar is unchanged and the measurement tighter: P(pass) 0.85 at true precision 0.98, against 0.65 at n = 150. Cost ~ +$0.06.
4. **B's verifier:** a different model family from both judges, a daily cap in `api_usage_log` under its own `ticker-verify:` prefix, and fail-closed.
5. **Spend:** <= $3 for the whole search (dev arms + held-out).

**Build impact:**
- T2 (`ticker_tagger`) carries the winner.
- With B, T3's poller calls the verifier after `tag`, and `ticker_item_tags.evidence` records `verifier:<model>:<label>`.
- SYS-278 (E1b badges) is independent of the arm, except that its positives must be tier A under the winning rules.

**Owner decision 2026-12-05 (SYS-277 AC5):**
- **Method search:** arms A (two-sided rules) and B (rules + an out-of-family verifier on the ambiguous band, fail-closed to the digest), B preferred. A is taken if it passes on dev with <= 1 failure per 150 and recall >= 0.78; otherwise B. Spend <= $3 for the whole search.
- **Held-out confirm in T2:** n = 300; the bar stays Wilson LB >= 0.95 and recall >= 0.75.
- **The owner accepts an LLM in the alert path for arm B.** This amends ADR-037 §3.9's "$0 LLM by construction" for B only, under its own daily cap.

## Amendment 2026-12-05 (architect, later): SYS-286 AC5 (WINNER: NONE). Owner decided: one tightening round.
Evidence: EXPERIMENTS 2026-12-05 "SYS-286 (#597)"; `data/ticker_eval/e1_dev_20261205_arm_b.json`.

**Where it stands:** Arm A 14/150 (LB 0.860, recall 0.704) is out. Arm B (`qwen3.8-flash`, `enable_thinking=False`) is 3/150, LB 0.951, recall 0.836. It meets T2's bar on dev but misses the dev selection bar (<= 1/150) by 2.

**Odds of T2 passing (n = 300, LB >= 0.95 allows <= 8 failures):** 0.85 at a true precision of 0.98, 0.45 at 0.97. The Jeffreys posterior from 3/150 gives **~0.69** (and less, since the rules were fitted to November). From 1/150 it gives ~0.94. A T2 fail costs $0.50 and uses up the December held-out window.

**The failures:** `PORT` "4 Emiten Cum Date Dividen" (listicle) and `ASII` "... Saham KDTN, ASII, BMRI" (watchlist) are one class, list headlines. The same class failed in SYS-277 (roundup, body list) and in Arm A (watchlist). B's design already routes roundup/list headlines to `clear_L`, so this is a hole in B's own rule, not a new lever. `BRMS` is a strict-AND judge split: noise that cannot be fixed.

**Owner decision 2026-12-05 (SYS-286 AC5): one bounded tightening round (B'), then T2.**
- **B' = B + a rule-side list-headline demotion.** A headline that names >= 3 tickers, or counts stocks (`N Emiten` / `N Saham`), goes to `clear_L` before the verifier. The verifier model, its prompt and every other rule are unchanged.
- **Measured on a fresh draw:** 150 tier-A pairs from Nov 2026 under B', disjoint from SYS-286's used 150 (exclude its keys), frozen (keys + max `sitemap_id`). Recall comes from the frozen 200-pair draw. December stays untouched for T2.
- **The bar is unchanged:** LB >= 0.965 (<= 1/150) and recall >= 0.78.
- **Cost:** ~$0.04. The verifier verdicts for the Nov ambiguous band are cached, so only the panel is charged on the new pairs. The $0.50 for T2 stays reserved. The search total so far is $0.24 of $3.
- **No loop:** whichever way it comes out, the better of B and B' (by LB on its own draw) is frozen for T2: rules, `qwen3.8-flash` and the prompt. There is no second tightening round. Arm A, option C and the verifier prompt/model are not reopened.
- **Not changed:** the T2 bar (n = 300, LB >= 0.95, recall >= 0.75), the panel, the frozen guide `dc825c39...`, fail-closed to the digest, and the `ticker-verify:` daily cap.
- **Needs a ticket (PM, `/write-ticket`):** the B' round as its own SYS ticket. SYS-286's AC5 is answered by this decision.
