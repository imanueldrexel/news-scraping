# Payments for a solo Indonesian developer: paid Telegram watchlist bot + web (Rp 49-99k/month)

Research date: 2026-11-29. All fees are as stated by the cited page on the date given; anything not confirmed on a primary page is flagged **[unverified]**. FX used for illustration only: ~Rp 16,500 per USD **[assumption, not sourced]**.

## Q1. Indonesian payment providers: individual sign-up, fees, recurring, API/webhooks, payout, content restrictions

### Takeaway
Of the eleven names, only **Mayar** is confirmed in this session to have all four things this product needs: QRIS + e-wallet + VA, a membership product with tiers and grace periods, a full REST API (v2) with membership endpoints, and payment webhooks. Its fees run ~4.7% (QRIS) to ~5.5% (e-wallet) on the "membership/SaaS" product type. **Xendit does not accept individuals** (minimum is a PT Perorangan). Midtrans, Duitku, iPaymu and Tripay accept personal merchants with KTP (+NPWP for all but Tripay), but none of them handles membership/renewal logic for you; you build that yourself on top of their webhooks. Creator platforms (Lynk.id, Trakteer, Saweria, KaryaKarsa) are easy to start with but take 5-10%, and none was confirmed to offer a webhook/API for automatic unlocking.

### Cited Findings

**Regulatory backdrop: QRIS MDR (merchant fee)**
- Bank Indonesia changed the QRIS MDR from 1 Oct 2026 (Siaran Pers BI No. 28/159/DKom, 17 Aug 2026): micro merchants pay 0% up to Rp500,000 and 0.3% above; small, medium and large merchants pay 0% up to Rp100,000 and 0.7% above. Before 1 Oct 2026, small merchants and up paid 0.7% on any amount. The BI QRIS main page still showed the old table when checked on 20 Oct 2026 — [NeonWebId, updated 20 Oct 2026](https://neon.web.id/payment-gateway-indonesia/); headline corroboration "MDR QRIS 0%…" — [Bisnis.com, 20 Aug 2026](https://teknologi.bisnis.com/read/20260820/266/1997750/mdr-qris-0-tekan-komisi-linkaja-bidik-potensi-pengisian-saldo)
- BI rules say the QRIS MDR is borne by the merchant, not the buyer — [BI QRIS page via search snippet](https://www.bi.go.id/id/fungsi-utama/sistem-pembayaran/ritel/kanal-layanan/qris/default.aspx)
- Midtrans's fee page still listed QRIS at 0.7% when checked on 5 Oct 2026; it did not yet show the new BI rate — [NeonWebId](https://neon.web.id/payment-gateway-indonesia/). Mayar's pricing page (metadata date 10 Nov 2026) also still lists QRIS at 0.7% — [mayar.id/pricing](https://mayar.id/pricing)

**Mayar.id** (pricing page, published 10 Nov 2026)
- Plans: Starter Rp0/month, Business Rp349k/month, Enterprise custom — [mayar.id/pricing](https://mayar.id/pricing)
- Platform fee by product type (Starter / Business / Enterprise): payment links, invoicing, PayMe, pay requests 1.5% / 1% / 0%; **"Fundraising, online classes, membership, SaaS" 4% / 3% / 0%**; digital products 4% / 3% / 0% — [mayar.id/pricing](https://mayar.id/pricing)
- Payment channel fees, tax excluded: **QRIS 0.7%**; **e-wallets (GoPay, OVO, DANA, ShopeePay) 1.5%**; Jenius 2%; **bank transfer/VA Rp4,000**; credit card 2.6% + Rp2,000; minimarket Rp5,000-7,500; Akulaku 1.7%. Fees can be passed on to the customer as a platform/admin fee, and channels can be switched on or off individually — [mayar.id/pricing](https://mayar.id/pricing)
- Membership product: tiers priced for 1, 3, 6 or 12 months or lifetime; a "Membership Payment Duration (Months)" field; a configurable grace period "before the account is deactivated if payment is not received"; an optional one-month trial; a post-payment redirect URL — [Mayar docs: Membership](https://docs.mayar.id/features/productpage/membership.md)
- API v2 has membership endpoints (Get Membership Tiers/Members/Member Detail, Register/Update/Cancel Membership Member, **Create Membership Invoice**), SaaS license verification ("Verify License SaaS Subscription"), Create Payment Link, Create Invoice, customer endpoints, a Customer Portal, and **webhooks** (Register URL Hook, Test URL Hook, Get History, Retry History) — [docs.mayar.id/llms.txt](https://docs.mayar.id/llms.txt)
- API base URLs are `https://api.mayar.id/hl/v1` (production) and `https://api.mayar.io/hl/v1` (sandbox). V1 was deprecated on 1 Oct 2026, and integrations should use API V2 — [Mayar API intro](https://docs.mayar.id/api-reference/introduction)
- Individual sign-up: the pricing page talks to "anda dan bisnis anda" and states no individual-account policy — [mayar.id/pricing](https://mayar.id/pricing) **[individual KYC requirements unverified]**

**Lynk.id**
- Basic plan: no subscription, 5% transaction fee, Rp5,000 per withdrawal. Pro plan: Rp99,000/month, 3% transaction fee, free withdrawals. Prices exclude tax. Withdrawal needs a Rp100,000 minimum balance and takes up to 2 business days (secondary source, checked 12 Nov 2026) — [Quasa.io comparison](https://quasa.io/id/media/lynkid-atau-sid-shop-biaya-mana-yang-paling-terasa-saat-jualan)
- A 2026 guide citing the official FAQ also gives 5% free / 3% PRO — [Linkreator blog](https://blog.linkreator.id/apa-itu-lynk-id/). An older 2025 review gives a similar PRO price — [SoftwareSeni](https://www.softwareseni.co.id/blog/review-lynk-id)
- No source found on Lynk.id auto-renewal, webhooks or a public API **[gap]**

**Trakteer / Saweria / KaryaKarsa**
- Trakteer: no monthly fee and a 5% platform fee, with the payment gateway fee charged separately (July 2026 table) — [Avora blog](https://avora.id/blog/berapa-persen-potongan-platform-creator)
- Saweria: 5-6%, figures conflict between its homepage and FAQ (flagged as needing verification by the source) — [Avora blog](https://avora.id/blog/berapa-persen-potongan-platform-creator); another source gives a flat 5% plus channel fees — [GGWP.ID](https://www.ggwp.id/streamer/indonesia/trakteer-vs-saweria-lebih-worth-it-yang-mana-00-c57ll-rtwx47)
- KaryaKarsa: several sources list a 10% platform cut — [SitusBisnis comparison](https://blog.situsbisnis.com/posts/perbandingan-biaya-platform-jual-produk-digital-indonesia/). A 2026 case study describes its model as built on e-wallets and one-off purchases rather than recurring subscriptions — [Ayoayo case study](https://rizkiagus.com/case-studies/ayoayo/)
- These are donation/tip and creator platforms. No source confirmed a membership webhook/API suitable for unlocking a bot account automatically **[gap]**

**Midtrans**
- Individual: the docs list owner KTP and NPWP for the "Individu" entity (checked 5 Oct 2026) — [NeonWebId](https://neon.web.id/payment-gateway-indonesia/). Another source says "Bisnis individu diterima", with NPWP needed only for methods other than GoPay, QRIS and bank transfer (read 3 Nov 2026) — [Kasera Pay guide](https://pay.kasera.id/panduan/payment-gateway-tanpa-pt). **The two sources conflict on NPWP.**
- Fees (checked 5 Oct 2026): QRIS 0.7% (incl. VAT, before the new BI rate); GoPay and ShopeePay 2% (incl. VAT); DANA and OVO 1.5% (excl. VAT); VA Rp4,000 flat; card 2.9% + Rp2,000. No sign-up, integration or monthly fee. Payout at least 3 business days after a successful transaction — [NeonWebId](https://neon.web.id/payment-gateway-indonesia/); Midtrans fee docs — [docs.midtrans.com/docs/biaya](https://docs.midtrans.com/docs/biaya)
- Another blog repeats VA Rp4,000 and QRIS 0.7% as of Nov 2026 — [NasionalPay comparison](https://nasionalpay.com/blog/perbandingan-payment-gateway-indonesia)

**Xendit**
- Does not accept individual business accounts. Only legal entities, including a *perseroan perorangan*, are accepted (checked 5 Oct 2026) — [NeonWebId](https://neon.web.id/payment-gateway-indonesia/). Another source says that from Sept 2026 it does not accept *usaha perorangan* and requires at least a Perseroan Perorangan — [search summary of 2026 comparisons](https://ordero.id/blog/review-payment-gateway-terbaik-tanpa-komisi)
- Settlement: VA instant, except BCA at T+2. Recurring is supported. Its API docs are described as among the tidiest of the local gateways (checked 5 Oct 2026) — [NeonWebId](https://neon.web.id/payment-gateway-indonesia/)
- Per-method fees were not retrieved in this session **[gap]**

**Tripay**
- Personal account needs only a KTP; NPWP and a deed are needed for a business account (checked 5 Oct 2026). It is the only gateway in that comparison with this rule. No monthly fee, per-transaction pricing. **Not on BI's list of licensed payment service providers (PJP)**; it describes itself as a Penyelenggara Sistem Elektronik — [NeonWebId](https://neon.web.id/payment-gateway-indonesia/)
- Per-channel fees were not retrieved: tripay.co.id/page/payment-channels returned 404 on 29 Nov 2026 **[gap]**

**Duitku**
- Merchant Personal: KTP, NPWP and proof of a bank account in the same name; students may use a student card instead of NPWP. The policy "often changes" (checked 5 Oct 2026). **Registered with BI as a PJP** — [NeonWebId](https://neon.web.id/payment-gateway-indonesia/)
- Fees, recurring and webhook details were not retrieved **[gap]**

**iPaymu**
- Merchant Personal: KTP, NPWP, a selfie with the KTP, the front page of a bank book in the same name, and a testable website or online shop. No business licence needed (checked 5 Oct 2026). Not on BI's PJP list — [NeonWebId](https://neon.web.id/payment-gateway-indonesia/); also confirmed as accepting individuals (3 Nov 2026) — [Kasera Pay guide](https://pay.kasera.id/panduan/payment-gateway-tanpa-pt)
- Fees not retrieved **[gap]**

**Flip for Business**: not covered by any source retrieved **[gap]**.

**Other (individual-friendly) gateways seen in passing**
- Kasera Pay: individuals with KTP + selfie, no NPWP; QRIS 0.7% + Rp250 up to Rp1m; VA Rp5,000; e-wallets not yet live; Rp3,000 per withdrawal (article updated 16 Nov 2026) — [Kasera Pay guide](https://pay.kasera.id/panduan/payment-gateway-tanpa-pt). This is a vendor's own page.
- DOKU: listed as PT/CV-only by one source — [NasionalPay comparison](https://nasionalpay.com/blog/perbandingan-payment-gateway-indonesia)

### Inferences
- Mayar is the best fit for "no code for billing logic": membership tiers, a grace period and member status are managed by Mayar, and the webhook tells the bot about payment. Linking a payment to a Telegram user can go through the post-payment redirect URL or a custom checkout field. The exact webhook event names for membership renewals are not confirmed (see Gaps).
- A cheaper Mayar route is plausible: create a per-user payment link or invoice through the API each month, which is the 1.5% "payment link/invoicing" product type, not 4% "membership". But Mayar decides how a product is classified, so this is **[unverified]** and might be reclassified.
- For a raw gateway (Midtrans, Duitku, iPaymu, Tripay), "recurring" in practice means the bot sends a new QRIS/VA invoice each month and extends access on the webhook. Auto-debit of e-wallets and QRIS is generally not available to small merchants **[not verified this session]**.
- If the developer is willing to form a **PT Perorangan** (a single-founder PT, which Indonesian law allows), Xendit becomes an option. This is a structure choice, not a requirement for the other providers.
- Tripay and iPaymu are not BI-licensed PJPs. That does not make them illegal (they operate as PSE aggregators on top of licensed partners), but it is a counterparty-risk point to note.

### Gaps
- Mayar: individual KYC (KTP vs KTP+NPWP), payout/withdrawal timing and fee, the exact webhook event names for membership renewal and expiry, and whether membership renewal is a reminder-plus-invoice or an automatic charge. None of these was on the pages fetched.
- Whether Mayar and Midtrans pass the 1 Oct 2026 BI 0% MDR (transactions of Rp100k or less) on to merchants. Both pages still showed 0.7% on the last check (Midtrans 5 Oct, Mayar 10 Nov 2026).
- Fees and API/webhook details for Xendit, Tripay, Duitku, iPaymu and Flip for Business. Midtrans recurring support (its Subscription API works for cards/GoPay tokenisation from prior knowledge) **[unverified]**.
- Provider rules on selling investment-related information: no provider restriction page found for any of the eleven. Merchant categories (MCC) and prohibited-goods lists were not retrieved.

## Q2. Telegram's rules: Stars requirement scope, subscription features, Stars economics, enforcement

### Takeaway
Telegram's Developer Terms require that **any digital goods or services sold in a bot be paid only in Stars, "regardless of any other web portals, apps, services or payment providers"**. A paid tier that unlocks more tickers and faster alerts inside the bot is a digital service, and a bot that sends users to an external checkout is the "alternative payment system" case the terms warn about. The sanction is a notice, then making the bot inaccessible in app-store versions of Telegram, or termination. Stars subscriptions exist natively (30-day period only, at most 10,000 Stars). The developer receives a fixed **$0.013 per Star**, withdrawable through Fragment (in TON/"Gram") after a **21-day hold**, with a **1,000-Star minimum**. The net is roughly **65% of what the buyer pays via an app store** and ~87% via Fragment, before crypto off-ramp costs.

### Cited Findings
**Scope**
- "Payments for digital goods and services must be carried out exclusively in Telegram Stars." All such transactions use currency `XTR`. Stars are required to keep bots and mini apps compliant with Apple/Google rules — [core.telegram.org/bots/payments-stars](https://core.telegram.org/bots/payments-stars)
- If digital goods are sold in other currencies or through third-party providers, Telegram "cannot display your bot or mini-app to mobile users". Stars are required "regardless of any other web portals, apps, services or payment providers" set up outside Telegram — [core.telegram.org/bots/payments-stars](https://core.telegram.org/bots/payments-stars)
- Third-party payment providers are "only needed for sales of physical goods and services" — [core.telegram.org/bots/payments-stars](https://core.telegram.org/bots/payments-stars)
- Developer Terms §6.2: "transactions pertaining to digital goods and services must be executed exclusively through the exchange of Telegram Stars"; digital goods "cannot be processed through third-party payment providers". If a third-party app uses alternative payment systems for digital goods, the developer "may receive a notice", and failure to comply may lead to the app being made inaccessible from store versions of Telegram, or terminated — [telegram.org/tos/bot-developers](https://telegram.org/tos/bot-developers)
- §6.1: Telegram does not process payments for physical goods and services; for those, third-party providers are the developer's responsibility — [telegram.org/tos/bot-developers](https://telegram.org/tos/bot-developers)
- No section specifically addresses a bot that only posts an external payment link. The closest provisions are §6.2 and its notice mechanism — [telegram.org/tos/bot-developers](https://telegram.org/tos/bot-developers)
- Bots must handle `/paysupport`. The developer is "solely responsible" for disputes and can refund through `refundStarPayment` — [core.telegram.org/bots/payments-stars](https://core.telegram.org/bots/payments-stars)

**Subscription features**
- Bots and channels can create subscriptions that periodically charge users Stars — [core.telegram.org/api/stars](https://core.telegram.org/api/stars); details at [core.telegram.org/api/subscriptions](https://core.telegram.org/api/subscriptions)
- `subscription_period` must currently be 2,592,000 seconds (30 days), the currency must be `XTR`, and the price must not exceed 10,000 Stars. It is created through `createInvoiceLink`, with an empty provider token — [core.telegram.org/api/subscriptions](https://core.telegram.org/api/subscriptions); [aiogram createInvoiceLink source](https://docs.aiogram.dev/en/v3.28.2/_modules/aiogram/methods/create_invoice_link.html)
- The bot can cancel a subscription with `payments.botCancelStarsSubscription`. A renewal arrives as a `successful_payment` with the expiry date, and when it stops arriving the subscription has lapsed — [core.telegram.org/api/subscriptions](https://core.telegram.org/api/subscriptions); [Habr developer write-up](https://habr.com/en/posts/876440)
- Paid channel subscriptions via invite links (Aug 2024) and bot subscriptions (Bot API 8.0, Nov 2024): launch dates are from prior knowledge **[unverified this session]**

**Economics**
- Developers "can receive an equivalent of 0.013 USD worth of rewards for each Telegram Star" (§6.2.4). Reward processing is outsourced to Fragment (§6.2.4.1). Stars on the balance "are owned by Telegram and have no inherent value beyond our good-faith commitment" (§6.2.2). A **non-refundable 15% fee** applies to Star purchases in a third-party app under §6.2.6, whose trigger relates to "topics" and whose exact condition was not captured — [telegram.org/tos/bot-developers](https://telegram.org/tos/bot-developers) **[§6.2.6 trigger unclear]**
- Withdrawal goes through a Fragment URL to a TON wallet. Minimum and maximum are config values (`stars_revenue_withdrawal_min/max`) — [core.telegram.org/api/stars](https://core.telegram.org/api/stars). Telegram Wallet help: minimum 1,000 Stars, and 2FA is required — [Wallet help: DeFi Account and Fragment](https://help.wallet.tg/article/1004-ton-wallet-and-fragment)
- Stars can be withdrawn 21 days after they are earned (Telegram blog). The creator terms say Star balance rewards need 21 days, while "Gram" balance rewards need 2 days — [Telegram blog](https://telegram.org/blog/star-messages-gateway-2-0-and-more/ko?setln=en); [Content Creator ToS](https://telegram.org/tos/content-creator-rewards?setln=ar)
- Buyer price: ~$0.02 per Star in the US app stores (1,000 Stars at $19.99), though some packs are ~$0.015. Fragment ~$0.014-0.015 per Star. Earned Stars pay out ~$0.013, and bought Stars cannot be withdrawn (third-party guides, 2026) — [Telesuite price chart](https://telesuite.io/blog/telegram-stars-price-chart-usd); [GiftClub, Nov 2026](https://giftclub.app/blog/telegram-stars-price); [AdsGram](https://adsgram.ai/blog/adsgram/telegram-stars-explained-price-in-usd-how-to-earn-and-withdraw-)
- Third-party estimates of total cash-out loss conflict: ~5.1% — [dev.to guide](https://dev.to/starsearn/how-telegram-creators-cash-out-stars-the-complete-2026-withdrawal-guide-dko) — vs 30-40% including spread — [vc.ru](https://vc.ru/services/2946546-kak-vyvesti-zvezdy-telegram) **[both unverified]**
- Channel paid reactions: owners receive 100% of the Stars and can convert them to "Gram" rewards or use them for ads at a 30% discount — [core.telegram.org/api/stars](https://core.telegram.org/api/stars). Note: the current docs use "Gram" where TON was used before; this looks like a 2026 renaming **[unverified]**

### Inferences
- **Effective net per Rp 1 the buyer spends** (assuming ~Rp16,500/USD and a US-like $0.02 app-store price): ~Rp0.65 before off-ramp, then minus TON→IDR exchange spread and fees (exchange, not quantified). Via Fragment ($0.015) ~Rp0.87. Indonesian app-store Star prices are regionally set and were not found, so the IDR figure is **[unverified]**.
- Worked example: a Rp49k plan is ~$2.97, about 150 Stars at $0.02. The developer receives 150 × $0.013 ≈ $1.95 ≈ Rp32k, 21+ days later, in crypto. At Rp99k it is ~300 Stars → ≈ Rp64k. For a solo developer in IDR that is a ~35% haircut plus a crypto off-ramp, versus ~2-6% for local QRIS.
- The paid tier (more tickers, faster alerts in the bot) is plainly a "digital service" under §6.2. Selling it through an external QRIS link posted by the bot is the pattern the terms forbid. The risk is concrete (delisting from iOS/Android Telegram clients) but enforced by notice first.
- A defensible split: sell the subscription on the **web service** (account login and checkout on the website, with the website as the product). The Telegram bot is then a delivery channel linked to the web account, and the bot itself shows **no price and no payment link**. Whether Telegram treats "linking an account paid for elsewhere" as compliant is not stated anywhere. The wording "regardless of any other web portals" suggests Telegram may still expect a Stars option inside the bot. The cautious option is to offer **both**: Stars inside the bot, and local payment on the web.

### Gaps
- No documented enforcement cases (bots warned or delisted over external payment links) were found.
- §6.2.6's 15% fee trigger needs a direct read.
- IDR Star prices in the Indonesian Play Store and App Store were not found.
- Official confirmation of the Aug 2024 channel-subscription and Nov 2024 bot-subscription launch posts was not fetched.

## Q3. What Indonesian paid stock Telegram groups / newsletters use to collect money

### Takeaway
The one confirmed example, **PintarSaham**, sells a Priority Telegram group membership through **Lynk.id** (bank transfer, e-wallet, QRIS) and sends the invite link after payment is confirmed. Large brokers (Stockbit, IPOT) run free communities. No group using Mayar or Trakteer was found.

### Cited Findings
- PintarSaham's membership page sells 6-month, 12-month and 3-year packages that include a Priority Telegram group, swing and high-risk watchlists, analysis of 800+ issuers and a quarterly ebook. Payment goes through lynk.id (transfer bank, e-wallet, QRIS), and the group link is sent after confirmation. A free public community also exists — [PintarSaham membership](https://pintarsaham.id/membership/); [PintarSaham komunitas](https://pintarsaham.id/komunitas/)
- Stockbit says it does not create paid groups and keeps an official free external community — [Stockbit post](https://stockbit.com/post/14037406). IPOT Smart Money Circle is free for verified IPOT clients — [Indo Premier](https://indopremier.com/xdir/marketing/ipot-smart-money-circle/)
- Some groups recruit through Google Forms or Tally sign-ups, with payment arranged off-platform — [Google Form example](https://docs.google.com/forms/d/e/1FAIpQLSepCHXCll6862uvephWK3El6CSuqeePsdIODpA0BAeNlsXMXw/viewform); [Tally example](https://tally.so/r/9qrDRE)
- **Regulatory note:** OJK's Satgas PASTI stopped Ahmad Rafif Raya's stock offers because the entity lacked OJK licences as an investment manager and investment adviser (*penasihat investasi*), and asked Kominfo to block the related sites and social accounts. Satgas PASTI also warns about investment impersonation on Telegram — [OJK press release](https://ojk.go.id/id/berita-dan-kegiatan/info-terkini/Pages/Satgas-PASTI-Menghentikan-Kegiatan-Penawaran-Investasi-Penghimpunan-dan-Pengelolaan-Dana-Masyarakat-Tanpa-Izin.aspx); [Investortrust](https://investortrust.id/financial/32611/satgas-pasti-hentikan-penawaran-investasi-ilegal-oleh-ahmad-rafif-raya). In Nov 2026 Satgas PASTI stopped 16 entities, including stock-trading deposit schemes — [Bisnis.com, 10 Nov 2026](https://finansial.bisnis.com/read/20261110/55/2020074/satgas-pasti-hentikan-16-entitas-ilegal-dari-modus-deposit-hingga-impersonasi)

### Inferences
- A paid *news alert* service (aggregated public news on the user's own tickers, no buy/sell calls) is plausibly outside "investment advice". Adding recommendations, target prices or "watchlist picks" moves it toward the licensed *penasihat investasi* activity that OJK has acted against. Positioning and copy ("informasi, bukan rekomendasi") matter more than the choice of payment rail.
- The Lynk.id + manual invite pattern is common because it needs no code. It does not give the automatic webhook-based unlock this product needs.

### Gaps
- Only one confirmed example. No survey of how many paid stock groups use Lynk.id, Mayar, Trakteer or plain bank transfer.
- No specific OJK rule or enforcement on paid Telegram stock-*news* (as opposed to advice) services was found. The P2SK law and the OJK investment-adviser rules were not read directly.

## Q4. Simplest compliant setup and effective fee on Rp 49k and Rp 99k

### Takeaway
Recommended: **sell the paid plan on the website through Mayar (Starter, membership or payment-link product) with QRIS as the default channel, and use Mayar's webhook to flip the user's tier in Postgres; the bot reads the tier.** Keep the bot itself free of prices and payment links. Optionally add a Stars subscription inside the bot as the Telegram-compliant in-app path. On Mayar's published Nov 2026 rates, QRIS costs ~4.7% on the membership product type (Rp2,303 on Rp49k; Rp4,653 on Rp99k), or ~2.2% if billed as API payment links (unverified classification). Stars nets only ~65% before crypto off-ramp.

### Cited Findings (fee inputs)
- Mayar Starter: membership/SaaS platform fee 4%; payment link/invoice 1.5%; QRIS 0.7%; e-wallet 1.5%; VA Rp4,000; channel fees exclude tax (10 Nov 2026) — [mayar.id/pricing](https://mayar.id/pricing)
- Lynk.id Basic 5% + Rp5,000 per withdrawal; Pro Rp99k/month + 3% (12 Nov 2026, secondary) — [Quasa.io](https://quasa.io/id/media/lynkid-atau-sid-shop-biaya-mana-yang-paling-terasa-saat-jualan)
- Midtrans QRIS 0.7%, GoPay/ShopeePay 2%, DANA/OVO 1.5% + VAT, VA Rp4,000 (5 Oct 2026) — [NeonWebId](https://neon.web.id/payment-gateway-indonesia/)
- Telegram Stars: developer gets $0.013 per Star; buyer pays ~$0.015-0.02 — [Bot Developer ToS](https://telegram.org/tos/bot-developers); [Telesuite](https://telesuite.io/blog/telegram-stars-price-chart-usd)

### Inferences: effective fee table (computed from the rates above; tax on fees excluded)

| Route | Rp 49,000 fee | % | Rp 99,000 fee | % |
|---|---|---|---|---|
| Mayar Starter, membership (4%) + QRIS 0.7% | Rp2,303 | 4.7% | Rp4,653 | 4.7% |
| Mayar Starter, membership + e-wallet 1.5% | Rp2,695 | 5.5% | Rp5,445 | 5.5% |
| Mayar Starter, membership + VA Rp4,000 | Rp5,960 | 12.2% | Rp7,960 | 8.0% |
| Mayar Starter, payment link (1.5%) + QRIS 0.7% **[classification unverified]** | Rp1,078 | 2.2% | Rp2,178 | 2.2% |
| Midtrans direct, QRIS 0.7% (0% if BI's ≤Rp100k rule is passed on) | Rp343 (or 0) | 0.7% | Rp693 (or 0) | 0.7% |
| Midtrans direct, GoPay 2% | Rp980 | 2.0% | Rp1,980 | 2.0% |
| Lynk.id Basic 5% (+Rp5,000 per withdrawal, not per sale) | Rp2,450 | 5.0% | Rp4,950 | 5.0% |
| Telegram Stars via app store ($0.02 → $0.013) | ~Rp17,150 | ~35% | ~Rp34,650 | ~35% |

- Mayar's channel fees exclude tax, so add VAT on the fee (for example ~11-12% of Rp343 ≈ Rp40) **[VAT rate on fees not confirmed]**.
- The Midtrans direct route is the cheapest per transaction, but the developer must build invoice generation, renewal reminders, expiry and the webhook handler, and payout takes ≥3 business days. Mayar's extra ~2.5-4 points buy the membership/grace-period logic and a customer portal.
- Renewal model: neither Mayar nor the local gateways were confirmed to auto-debit QRIS or e-wallets. Plan for monthly "renewal invoice → pay by QRIS → webhook extends `paid_until`", with a grace period. Mayar's membership grace period does this natively.
- Encourage QRIS: at these ticket sizes VA's flat Rp4,000 is 8-12%. Mayar lets you disable channels or pass fees to the buyer.
- Annual plans (e.g., Rp490k/year) cut the per-transaction cost and renewal friction, but above Rp100k the BI 0% QRIS tier no longer applies (0.7%).

### Gaps
- The real Mayar payout fee and timing, and individual KYC, were not confirmed. These are needed for the final net.
- It is unverified whether billing a subscription through Mayar's 1.5% payment-link type is allowed, or whether Mayar applies the 4% membership rate.
- Telegram's acceptance of a web-only checkout with bot-side entitlement is untested and not documented either way.
