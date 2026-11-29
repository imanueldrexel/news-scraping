# Distribution-channel limits and hosting costs for an Indonesian stock-news product (researched 2026-11-29)

Exchange rate used for IDR conversions: **Rp18,250 per USD**, the Bisnis.com close of 19 Nov 2026 ([Bisnis.com](https://market.bisnis.com/read/20261119/93/2022767/rupiah-ditutup-melemah-ke-rp18255-per-dolar-as-hari-ini-1911): Rp18,255; the JISDOR rate on 12 Nov 2026 was Rp18,232, [Katadata](https://databoks.katadata.co.id/datapublish/2026/11/12/nilai-tukar-rupiah-jisdor-per-dolar-as)). The rupiah was at an all-time low in November 2026, so IDR figures move with it.

## Telegram Bot API: rate limits, paid broadcasts, message features, 2025-2026 changes, channel growth

### Takeaway
At a few thousand users, the free limits (about 30 msg/s overall, 1 msg/s per chat, 20 msg/min per group or channel) are enough for watchlist alerts if a queue paces them. Paid broadcasts (up to 1000 msg/s at 0.1 Star per message above the free 30/s) are **not available** at this scale: per the FAQ they need 100,000 Stars on the bot's balance and 100,000 monthly active users. Telegram has no algorithmic feed. Channels are found through "Similar Channels" (based on subscriber overlap), global search, and links shared from elsewhere.

### Cited Findings
- **Per-chat limit:** "In a single chat, avoid sending more than one message per second." Short bursts may pass, but "eventually you'll begin receiving 429 errors." — [Telegram Bots FAQ](https://core.telegram.org/bots/faq)
- **Group limit:** "In a group, bots are not be able to send more than 20 messages per minute." — [Telegram Bots FAQ](https://core.telegram.org/bots/faq)
- **Free broadcast ceiling:** bots "are not able to broadcast more than about 30 messages per second" unless paid broadcasts are enabled. — [Telegram Bots FAQ](https://core.telegram.org/bots/faq)
- **Paid broadcasts:**
  - Enabling them in @BotFather "allows a bot to broadcast up to 1000 messages per second."
  - Messages above the free 30/s cost "0.1 Stars per message," paid from the bot's balance, and only successfully sent messages are charged.
  - The bot "must have at least 100,000 Stars on its balance and at least 100,000 monthly active users."
  — [Telegram Bots FAQ](https://core.telegram.org/bots/faq)
- **Where the parameter came from:** `allow_paid_broadcast` was added in Bot API 7.11 on 31 Oct 2024. No changelog entry from Jan 2025 to Nov 2026 changes paid broadcasting. — [Bot API changelog](https://core.telegram.org/bots/api-changelog)
- **File limits:** bots can upload files "of any type of up to 50 MB" and download files up to 20 MB via getFile. `getUpdates` returns "the earliest 100 unconfirmed updates." — [Telegram Bots FAQ](https://core.telegram.org/bots/faq)
- **Current API version:** Bot API 10.5, dated 22 Nov 2026. — [Bot API](https://core.telegram.org/bots/api)
- **2025-2026 releases:** 8.2 (1 Jan 2025), 8.3 (12 Feb 2025), 9.0 (11 Apr 2025), 9.1 (3 Jul 2025), 9.2 (15 Aug 2025), 9.3 (31 Dec 2025), 9.4 (9 Feb 2026), 9.5 (1 Mar 2026), 9.6 (3 Apr 2026), 10.0 (8 May 2026), 10.1 (11 Jun 2026), 10.2 (14 Jul 2026), 10.3 (24 Aug 2026), 10.4 (9 Nov 2026), 10.5 (22 Nov 2026). — [Bot API changelog](https://core.telegram.org/bots/api-changelog)
- **Changes relevant to this product:**
  - 9.4 (Feb 2026): buttons gained style and custom-emoji icon options.
  - 10.3 (Aug 2026): a disabled button type was added, plus a `force_reply` option for keyboard markups.
  - 10.1 (Jun 2026): "Rich Messages" launched, with rich text and block types; 10.2 to 10.5 added compact tables, expandable block quotations and documents.
  - 9.5 (Mar 2026): a formatted `date_time` entity.
  - 9.2 (Aug 2025): channel direct-messages chats, suggested posts, and paid-post identification.
  - 10.5 (Nov 2026): "bot owners [can] invite up to 10 users at once to private chats with the bot."
  - No changelog entry from 2025 to 2026 changes message or caption length limits, or link previews.
  — [Bot API changelog](https://core.telegram.org/bots/api-changelog); [Bot API](https://core.telegram.org/bots/api)
- **Features relevant to a paid tier:**
  - 9.0 (Apr 2025): maximum subscription and paid-media prices raised to 10,000 Stars, and bots can gift Premium.
  - 9.1: a method to read the bot's Star balance.
  - 9.3 (Dec 2025): maximum paid-media price raised to 25,000 Stars.
  - 10.2 (Jul 2026): subscription update events.
  — [Bot API changelog](https://core.telegram.org/bots/api-changelog)
- **Formatting entities:** the API's message entity types include bold, italic, underline, strikethrough, spoiler, code, pre and text_link, and messages carry `link_preview_options` and an inline-keyboard `reply_markup`. — [Bot API](https://core.telegram.org/bots/api)
- **Channel discovery:**
  - "Similar Channels" launched in late 2023. Recommendations come from overlap between subscriber bases and appear when a user joins a channel and on a channel's profile. Only public channels are recommended. — [Telegram blog: Similar Channels](https://telegram.org/blog/similar-channels/ko?setln=en); [TechCrunch 2023-12-01](https://techcrunch.com/2023/12/01/telegram-spruces-up-its-channels-with-new-discovery-and-customization-features/embed/); [core.telegram.org/api/recommend](https://core.telegram.org/api/recommend); [Nerdschalk](https://nerdschalk.com/find-similar-channels-telegram/)
  - Global search has a Channels section and a Posts tab that searches posts in public channels the user has not joined. — [Analytics Insight](https://www.analyticsinsight.net/apps/telegram-guide-8-ways-to-find-useful-channels-and-avoid-clutter)
  - The recommendation criteria are not fully disclosed ("dark metrics"). — [SAGE paper](https://sage.cnpereading.com/doi/10.1177/29768624261421758); [SPLC](https://splcenter.org/hatewatch/2024/12/13/telegrams-toxic-recommendations-perpetuate-extremism)

### Inferences
- **Alert load at the target scale:**
  - 3,000 users × 30 alerts a day is 90,000 messages a day. At 30 msg/s that is about 50 minutes of sending, spread across market hours, which is well inside the free tier.
  - The worst case is one burst: news on a widely held ticker (for example BBCA) reaching 1,000 watchers takes about 33 s at 30 msg/s.
  - Best practice: a single global token-bucket queue at about 25 to 30 msg/s, at most 1 msg/s per chat, retry on 429 using the `retry_after` value, and fold several tickers or news items into one message per user per minute. Folding cuts the message count and respects the per-chat limit.
- **Paid broadcasts are irrelevant until the bot has 100k MAU.** If it ever qualifies, the cost would be about 0.1 Star per message above 30/s.
- **The channel's own limit:** the 20 msg/min group limit very probably also applies to posts in the bot's own channel. That is irrelevant for one daily post, but rules out using the public channel as a live alert firehose.
- **Growth:** channel growth is off-platform (X, Threads and web pages linking to t.me/…, cross-promotion with other channels), plus Similar Channels once the channel shares subscribers with established Indonesian stock channels. Telegram offers no organic push.

### Gaps
- Not re-verified in this session, because the 640 KB API page was read only in part:
  - the exact `sendMessage` text limit (widely documented as 1 to 4096 characters after entity parsing);
  - the media caption limit (widely documented as 0 to 1024 characters);
  - the full `LinkPreviewOptions` fields (`is_disabled`, `url`, `prefer_small_media`, `prefer_large_media`, `show_above_text`);
  - the maximum inline-keyboard size;
  - the `parse_mode` values (HTML, MarkdownV2, legacy Markdown).
  The writer should flag these as "standard Bot API values, not re-checked 2026-11."
- The FAQ's paid-broadcast requirement says 100,000 Stars. It was not cross-checked against a second source, and older third-party write-ups may quote a different Stars threshold.
- No data was found on how many subscribers a channel gains from being listed under Similar Channels.
- The FAQ does not state a separate limit for posting to channels. The 20/min figure is stated for groups only.

## Threads API: publishing requirements, limits, links, images, automation

### Takeaway
Threads publishing needs a Meta app with `threads_basic` and `threads_content_publish`. Until the app has Advanced Access (app review and a published app), it can post only for Threads testers on that app. A solo developer posting to their own account can stay in tester mode. Limits are generous for a daily post: 250 posts per rolling 24 h, 500 characters, at most 5 links, and JPEG/PNG images up to 8 MB.

### Cited Findings
- **Permissions:** `threads_basic` is "Required for making any calls to all Threads API endpoints"; `threads_content_publish` is "Required for Threads publishing endpoints only." — [Threads API: Posts](https://developers.facebook.com/docs/threads/posts)
- **Tester mode:** apps without advanced access for `threads_content_publish` can post only for Threads testers on the app. Publishing for any user requires the app to be published and approved. — [Threads API: Posts](https://developers.facebook.com/docs/threads/posts)
- **Rate limit:** "Profiles are limited to 250 published posts within a rolling 24-hour period"; a carousel counts as one post. The document gives no separate limit for replies. — [Threads API: Posts](https://developers.facebook.com/docs/threads/posts)
- **Text:** a post holds at most 500 characters, and emojis count as their UTF-8 byte length. — [Threads API: Posts](https://developers.facebook.com/docs/threads/posts)
- **Links:**
  - "The number of links is restricted to 5 or fewer." Each unique URL in the text counts, and a `link_attachment` counts too unless it repeats a URL already in the text.
  - Link attachments (preview cards) work only on text-only posts.
  - Since 22 Dec 2025, a post with more than 5 links fails at media creation with `THREADS_API__LINK_LIMIT_EXCEEDED`.
  — [Threads API: Posts](https://developers.facebook.com/docs/threads/posts)
- **Images:** JPEG and PNG; at most 8 MB; aspect ratio up to 10:1; minimum width 320 px (smaller images are upscaled); images above 4096×4096 are downscaled; sRGB. — [Threads API: Posts](https://developers.facebook.com/docs/threads/posts)
- **Video:** MOV/MP4 with H264/HEVC, up to 5 minutes and 1 GB. — [Threads API: Posts](https://developers.facebook.com/docs/threads/posts)
- **Carousels:** 2 to 20 items, published in three steps (item containers, then the carousel container, then publish). — [Threads API: Posts](https://developers.facebook.com/docs/threads/posts)
- **Publishing flow:** create a media container, wait about 30 s for processing, then publish. — [Threads API: Posts](https://developers.facebook.com/docs/threads/posts)
- **AI label:** an `is_made_with_ai` parameter labels AI-generated content. It is set on the container (on the parent only, for a carousel). — [Threads API: Posts](https://developers.facebook.com/docs/threads/posts)

### Inferences
- **Fit for a daily movers post:** a 500-character limit fits "top 5 movers + 1 link" but not a full list with many links. The workable format is an image card plus a text post with at most 5 links, or a short thread of replies.
- **Card or link preview, not both:** a post with an image cannot carry a `link_attachment` preview card, because preview cards are for text-only posts.
- **App review:** posting only to the owner's own account works in tester mode, so app review is probably needed only if other users' accounts ever publish through the app.

### Gaps
- No official Threads statement was found on whether fully automated, labelled accounts are allowed, or on rules specific to financial or stock content. The Meta Community Standards and Threads Terms were not fetched.
- The account-type requirement is unconfirmed: the Posts page does not say whether a business or creator Instagram account is needed for a Threads profile used via the API.
- Reply and API-call rate limits (other than the 250 posts) were not documented on the fetched page.

## X API pay-per-use (2026): post prices, caps, free tier, automation rules, financial content

### Takeaway
The X API is pay-per-use as of 2026: **$0.015 per post, but $0.20 per post that contains a URL**, prepaid in the Developer Console. Several third-party sources say the free tier ended on 6 Feb 2026. A daily post with a link costs about $6/month (Rp109,500). Linking every news item on X would be expensive, so links belong on Telegram, the web and Threads. Automated accounts must turn on the "Automated" label and be linked to a human-run account. No rules specific to cashtags were found.

### Cited Findings
- **Official prices (docs.x.com):**

  | Operation | Price |
  |---|---|
  | Post: Create | $0.015 per request (Rp274) |
  | Post: Create (with URL) | $0.200 per request (Rp3,650) |
  | Post: Create (summoned) | $0.010 per request |
  | Posts: Read | $0.005 per resource |
  | Media Metadata | $0.005 per request (no separate media-upload price listed) |
  | Owned Reads | $0.001 per resource |
  | User reads | $0.010 per resource |
  | DM and user-interaction creates | $0.015 per request |

  The page adds that "Prices are subject to change." — [X API pricing](https://docs.x.com/x-api/getting-started/pricing)
- **Cap:** "Pay-per-usage plans are capped at 3 million Post reads per monthly billing cycle," and higher volume needs Enterprise. Earlier third-party write-ups say 2 million, so the cap was apparently raised. — [X API pricing](https://docs.x.com/x-api/getting-started/pricing); [Outstand](https://www.outstand.so/blog/x-api-pricing)
- **Free tier (third-party, unverified):** pay-per-use launched on 6 Feb 2026 with prepaid credits and the legacy Free tier ended. Recently active users reportedly got a one-time $10 voucher. Legacy Basic was reportedly deprecated, with subscribers moved to pay-per-use from 1 Jun 2026. Most sources say there is no free tier. — [Postproxy](https://postproxy.dev/blog/x-api-pricing-2026/); [DEV Community](https://dev.to/xcropio/twitter-x-api-pricing-2026-pay-per-use-rates-enterprise-and-cost-per-tweet-2eam); [Socialync](https://www.socialync.io/blog/x-api-pricing-and-posting-2026); [Futuretweets](https://futuretweets.com/x-api-pricing-explained/)
- **Automation label:**
  - Bots using the X API must enable the "Automated" profile label, which shows under the name and handle, and must be connected to a human-managed account.
  - A bio disclosure is expected (for example "Automated account managed by …").
  - Bots must stop when a user asks, and must not mislead people about being a bot.
  — [X Help: About automated account labels](https://help.x.com/en/using-x/automated-account-labels); [X Developer Guidelines](https://docs.x.com/developer-guidelines); [Platform usage guidelines](https://developer.x.com/en/developer-terms/policy/platform-usage-guidelines)
- **Enforcement:** automated activity falls under the X Rules and the Developer Agreement, and X may filter posts from search or suspend the account. The automation rules page (help.x.com/rules-and-policies/x-automation) returned HTTP 403 to the fetcher, so its detailed bans on duplicate posts, trending-topic abuse and multiple accounts were not re-read. — [Automation rules](https://help.x.com/rules-and-policies/x-automation)
- **Financial content:**
  - The only finance item in the developer guidelines is an example: a user-initiated crypto tip bot is fine if it complies with financial regulations.
  - X's Financial Scam policy exists.
  - X has a "Smart Cashtags" feature for tagging assets. No automation rules specific to cashtags were found.
  — [X Developer Guidelines](https://docs.x.com/developer-guidelines); [Financial scam policy](https://help.x.com/en/rules-and-policies/financial-scam)
- **Paid promotions (secondary, unverified):** from late Feb 2026 X reportedly requires paid promotional content to be labelled. — [KuCoin news](https://www.kucoin.com/news/articles/x-platform-new-promotion-disclosure-rules-compliance-shift-for-decentralized-content-crypto-marketing)

### Inferences
- **Monthly costs:**
  - One daily post with a URL: about $6/month (Rp109,500).
  - One post without a URL (image card, "link in bio" or a pinned post): about $0.45/month.
  - 20 news-link posts a day: about $120/month (Rp2.19M), which is uneconomic for a solo product.
- **URL work-around:** a URL placed in a self-reply probably also counts as a "Create with URL" request, so it does not avoid the $0.20. This is unverified.
- **Cashtags:** IDX tickers as cashtags (for example $BBCA) carry no documented special restriction. Spam-like repeated cashtag lists in automated posts are still risky under the general rules.

### Gaps
- No official confirmation on docs.x.com that the free tier is gone. The pricing page simply does not list one.
- No media-upload price is published. Whether a post with an image costs more than $0.015 is unknown.
- The full text of the automation rules page was not fetched (HTTP 403).

## Instagram Graph API content publishing (brief)

### Takeaway
Publishing needs an Instagram professional account and `instagram_business_content_publish` (Instagram Login) or `instagram_content_publish` (Facebook Login), with Advanced or Standard Access. The cap is 100 API-published posts per rolling 24 h, though one section of the same page says 50. Images must be JPEG on a public URL. Captions cannot carry clickable links (a known Instagram property, not stated on the page).

### Cited Findings
- **Account:** an Instagram professional account is required. If the account is linked to a Page that needs Page Publishing Authorization, publishing is blocked until that is done. — [IG Content Publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing)
- **Logins and permissions:**
  - Instagram Login: `instagram_business_basic` and `instagram_business_content_publish`, on graph.instagram.com.
  - Facebook Login: `instagram_basic`, `instagram_content_publish` and `pages_read_engagement`.
  - All logins need Advanced or Standard Access.
  — [IG Content Publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing)
- **Limit:** "100 API-published posts within a 24-hour moving period," with a carousel counting as one; the carousel section says 50, which conflicts. Usage is checked with `GET /<IG_ID>/content_publishing_limit`. — [IG Content Publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing)
- **Media:** JPEG only, hosted on a public server because Meta fetches it by URL. Carousels hold up to 20 items. `alt_text` was added on 24 Mar 2025, and an `is_ai_generated` flag exists. — [IG Content Publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing)

### Inferences
- Instagram suits a daily image card of the movers, but not news links. It would need the web pages to host the JPEG anyway.

### Gaps
- The caption length limit (commonly 2,200 characters) and the link behaviour were not stated on the fetched page.

## Hosting: VPS prices in Singapore/Jakarta, bandwidth, and bot-protection blocking

### Takeaway
The workload needs a 16 GB box: peak RAM is 9 to 10 GB, e5-large is about 2.2 GB, and a flat FAISS index of 2.4M × 384 float32 is about 3.7 GB of raw vectors. Mainstream options:

- **About $74 to $96/month (Rp1.35M to 1.75M):** AWS Lightsail 16 GB, DigitalOcean Basic 16 GB, Vultr High Performance 16 GB.
- **About $77/month:** Hetzner CPX42, but Hetzner raised prices up to three times in 2026, Singapore included, and Singapore traffic is only 0.5 to 5 TB.
- **Much cheaper Indonesian or budget hosts:** IDCloudHost from about Rp410k ($22) for 16 GB, Contabo Singapore €10.55 for 12 GB. These are aggregator figures and should be verified.

The biggest risk is not price but **datacenter IPs and Cloudflare**. Two of this project's own sources (BISNIS, TEMPO) already block every automated client even from a home connection, and datacenter ASNs are widely reported as a negative bot signal.

### Cited Findings
- **DigitalOcean (official; the page does not say whether SGP1 is priced differently):**

  | Plan | RAM | vCPU | SSD | Transfer | USD/month | IDR/month |
  |---|---|---|---|---|---|---|
  | Basic | 8 GiB | 4 | 160 GiB | 5,000 GiB | $48 | Rp876k |
  | Basic | 16 GiB | 8 | 320 GiB | 6,000 GiB | $96 | Rp1.75M |
  | General Purpose (dedicated) | 8 GiB | 2 | 25 GiB NVMe | 4,000 GiB | $63 | — |
  | General Purpose (dedicated) | 16 GiB | 4 | 50 GiB NVMe | 5,000 GiB | $126 | — |

  — [DigitalOcean Droplet pricing](https://www.digitalocean.com/pricing/droplets). A third-party tracker lists DO s-8vcpu-16gb-amd in Singapore at $112 (320 GB, 6 TB). — [ServerSearcher, Oct 2026](https://www.serversearcher.com/servers/answers/cheapest-8-vcpu-vps-in-sg-singapore/)
- **AWS Lightsail (official, Linux with IPv4):**

  | Plan | RAM | vCPU | SSD | Transfer | USD/month | IDR/month |
  |---|---|---|---|---|---|---|
  | General Purpose | 8 GB | 2 | 160 GB | 5 TB | $44 | Rp803k |
  | General Purpose | 16 GB | 4 | 320 GB | 6 TB | $84 | Rp1.53M |
  | Memory-optimized | 16 GB | 2 | 160 GB | 5 TB | $74 | Rp1.35M |
  | Compute-optimized | 8 GB | 4 | 320 GB | 6 TB | $84 | — |
  | Compute-optimized | 16 GB | 8 | 640 GB | 7 TB | $168 | — |

  IPv6-only bundles cost $4 less: $40 / $80. **Jakarta includes half the standard transfer allowance.** Outbound overage is $0.12/GB in Singapore and $0.132/GB in Jakarta. — [Lightsail pricing](https://aws.amazon.com/lightsail/pricing/)
- **Vultr (vultr.com returned HTTP 403):**
  - vhp-8c-16gb (High Performance, Intel or AMD): 8 vCPU, 16 GB, 350 GB SSD, 8 TB, in Singapore, **$96/month** (Rp1.75M). — [ServerSearcher, Oct 2026](https://www.serversearcher.com/servers/answers/cheapest-8-vcpu-vps-in-sg-singapore/)
  - Shared 8 GB/4 vCPU: $40. CPU-Optimized 16 GB/8 vCPU: $160. — [GetDeploying, updated 17 Nov 2026](https://getdeploying.com/reference/compute-prices)
- **Akamai/Linode (the Akamai pricing page lacked plan tables):** Shared 8 GB/4 vCPU $48 (Rp876k); Dedicated 16 GB/8 vCPU $144 (Rp2.63M). — [GetDeploying, 17 Nov 2026](https://getdeploying.com/reference/compute-prices). Akamai says older plans bundle 0 to 20 TB of transfer, and G8 plans bundle none. — [Akamai Cloud pricing](https://www.akamai.com/cloud/pricing)
- **Hetzner:**
  - Cloud has run in Singapore since 2024. Plans start at €5.49 (Regular Performance), €5.99 (Cost-Optimized) and €36.99 (General Purpose, dedicated vCPU), excluding VAT. — [Hetzner Cloud](https://www.hetzner.com/cloud)
  - CPX32 (4 vCPU/8 GB) is $39.43 and CPX42 (8 vCPU/16 GB) is $76.69, not region-specific. — [GetDeploying, 17 Nov 2026](https://getdeploying.com/reference/compute-prices)
  - Singapore CPX32 went from €32.49 to **€48.99**/month (×1.51). — [Northflank](https://northflank.com/blog/hetzner-cloud-server-price-increases)
  - Heise reports an average Singapore increase of just under 78% in a later round. — [heise](https://heise.de/-11333037)
  - Price adjustments took effect from 1 Apr 2026, with another for new orders and rescales from 15 Jun 2026. Outlets count up to three rounds in 2026 and disagree on the number. — [Hetzner docs: price adjustment](https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/?mode=reply); [Tom's Hardware](https://www.tomshardware.com/tech-industry/hetzner-to-raise-prices-by-up-to-37-percent-from-april-1); [The Register](https://theregister.com/on-prem/2026/02/24/hetzner-50-price-hike-no-fooling-from-april-1st/4547119)
  - **Singapore includes only 0.5 to 5 TB of traffic per plan, against 20 TB in the EU.** Singapore overage is "notably higher." — [Better Stack review](https://betterstack.com/community/guides/web-servers/hetzner-cloud-review/); [Findstack](https://findstack.com/resources/hetzner-price-increase-2026)
  - In late June 2026 Hetzner restricted new cloud server creation for some new customers because of hardware supply. — [Better Stack review](https://betterstack.com/community/guides/web-servers/hetzner-cloud-review/)
- **Google Cloud (not Jakarta-specific):** E2 custom 4 vCPU/8 GB $94.20; n4-highcpu-8 $220.44. — [GetDeploying, 17 Nov 2026](https://getdeploying.com/reference/compute-prices). The same source lists AWS EC2 c6a.xlarge at $110.16 and c6a.2xlarge at $220.32.
- **Contabo:**
  - The Singapore page lists Cloud VPS 20 at 6 vCPU/12 GB for **€10.55/month**. There is no exact 16 GB tier; the next step up is much larger. — [Contabo Singapore](https://contabo.com/en/vps-singapore)
  - A tracker logs 2026 Q2 price hikes on Cloud VPS 10/20 and a later 5 to 11% cut. — [PricingSaaS](https://pricingsaas.com/companies/contabo.main/diffs/2026Q2)
  - A setup fee applies only to Cloud VPS 10 on 1- and 6-month terms. — [Contabo FAQ](https://contabo.freshdesk.com/en/support/solutions/articles/103000398194-why-is-there-a-setup-fee-on-my-cloud-vps-10-order-)
- **IDCloudHost (aggregator listings, dates mixed, conflicting):**

  | Plan | Spec | Price |
  |---|---|---|
  | Rocket VPS 7 | 16 core, 16 GB, 120 GB | Rp410,000/month (about $22) |
  | eXtreme 7 | 8 core, 16 GB, 250 GB | Rp1,400,000/month (about $77) |
  | VPS Pro + 4 | 6 core, 16 GB, 320 GB SSD RAID10, 16 TB | Rp1,000,000/month; another listing says Rp750,000 |

  — [whtop: Rocket VPS 7](https://www.whtop.com/id/plans/idcloudhost.com/148744); [whtop: eXtreme 7](https://www.whtop.com/id/plans/idcloudhost.com/148740); [whtop: VPS Pro + 4](https://www.whtop.com/id/plans/idcloudhost.com/148729)
- **Other low-cost 16 GB listings (location unstated):** Hostinger KVM 4 (4 vCPU, 16 GB, 200 GB NVMe, 16 TB) from $11.69/month on promotion; a Singapore VPSLS plan with 16 GB, 8 cores, 120 GB and 6 TB at $38.88. — [Cybernews, Nov 2026](https://cybernews.com/vps/best-singapore-vps-services/); [VPSLS](https://vpsls.com/en/docs/vps-by-region/singapore-vps/)
- **Bot protection and datacenter IPs:**
  - Cloudflare's v8 bot model detects residential-proxy abuse "without resorting to IP blocking." Cloudflare found 4 of 5 requests from residential-proxy IPs are real household traffic. This implies the scoring is behavioural and fingerprint-based, not purely IP-based. — [Cloudflare blog](https://blog.cloudflare.com/residential-proxy-bot-detection-using-machine-learning/); [Cloudflare docs: additional detections](https://developers.cloudflare.com/bots/additional-configurations/detection-ids/additional-detections)
  - IPinfo calls ASN ownership "the strongest place to start" in classifying datacenter traffic. — [IPinfo](https://ipinfo.io/blog/detect-datacenter-proxies)
  - Scraping vendors list AWS, Google Cloud, DigitalOcean and Linode ASNs as flagged ranges. This is a vendor claim with no Cloudflare confirmation. — [MrScraper](https://mrscraper.com/blog/residential-vs-datacenter-proxy-scraping)
  - **This project's own evidence, from a residential Indonesian connection:**
    - BISNIS: every URL returns 403 behind a Cloudflare managed challenge (`cf-mitigated: challenge`), and headless Chrome cannot pass it (2026-09-26).
    - TEMPO: since 2026-09-30 it blocks automated clients "by fingerprint, not by IP." Real browsers on the same network get in; `requests`, curl and headless Chrome get Cloudflare's block page.
    - investor.id: CloudFront returns 403 to the bot UA and 200 to a browser UA.
    — local `EXPERIMENTS.md` (entries 2026-09-26 SRC-03, 2026-10-03 SRC-56, Traps line 156)

### Inferences
- **Sizing:** 16 GB is the realistic minimum. 8 GB would need a separate, smaller crawler (no e5-large in the same process) and the FAISS index memory-mapped or moved to an on-disk/IVF-PQ index. It is too tight for current peaks of 9 to 10 GB.
- **Best-value mainstream picks in Singapore:**
  - **AWS Lightsail Memory-optimized 16 GB at $74** (only 2 vCPU; e5-large batch embedding would be slow).
  - **Lightsail General Purpose 16 GB/4 vCPU/320 GB at $84** (Rp1.53M).
  - **DigitalOcean or Vultr 16 GB/8 vCPU at $96** (Rp1.75M).
  - Hetzner Singapore is no longer the bargain it was before 2026. Verify the current CPX42 Singapore price in the console.
- **Bandwidth:** crawler egress and Telegram traffic are small, at most tens of GB a month, so 5 TB allowances never bind. Hetzner Singapore's 0.5 to 5 TB is also enough.
- **Moving to a datacenter IP:** the move is likely to increase blocking on Cloudflare- or CloudFront-protected portals. That is unproven, because no Indonesian-portal-specific evidence was found.
- **Recommendation:** run `scripts/check_crawlers.py` from a trial VM (most providers bill hourly) before migrating, and compare per-source health with the home PC. A hybrid setup (crawler at home, product serving on the VPS) is the fallback.
- **Jakarta-hosted options** (Lightsail ap-southeast-3, GCP asia-southeast2, IDCloudHost, Biznet Gio) give Indonesian IPs. Lightsail Jakarta still uses Amazon's ASN, while Indonesian hosters' ASNs may be scored more leniently by local portals. This is unverified.

### Gaps
- **Biznet Gio NEO Lite:** no 2026 price was found.
- **Google Cloud Jakarta (asia-southeast2):** no exact 16 GB e2-standard-4 / e2-highmem-2 monthly price was found. Global figures only; Jakarta is typically priced above Iowa.
- **Official Vultr and Linode Singapore prices:** both pages were unfetchable (403 / redirect without tables), so their figures come from aggregators.
- **Hetzner Singapore:** the exact CPX42 price after the June 2026 round is unverified. Plan availability for new customers may be restricted.
- **Contabo:** the exact Singapore surcharge and a 16 GB-class price were not confirmed.
- **Blocking evidence:** no measured evidence was found that Indonesian news portals specifically block DigitalOcean, Hetzner, AWS or other cloud IP ranges. The risk is inferred from general bot-management practice and this project's own Cloudflare blocks.
