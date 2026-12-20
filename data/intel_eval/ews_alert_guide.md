# Composite Early-Warning Score (`ews_alert`) judging guide (SYS-330, ADR-045 / ADR-035)

Each item shows an Indonesian news alert emitted by the Composite Early-Warning Score (`EWS`) engine for a watched company or conglomerate group. You are given:
- The alert tier (`WATCH`, `ELEVATED`, or `CRITICAL`), `EWS` score, novelty z-score (semantic distance from the entity's 8-medoid baseline), blast score, and independent media-group count (`velocity_groups`) with the list of covering outlets and their parent media groups.
- The watched entity (name, ticker, watchlist name, provenance) and the alert's headline + lead excerpt.

The question: is this alert a **valid, actionable early-warning alert** (`correct`) for the watched entity/group, or is it a **false-positive / noisy alert** (`wrong`)?

## Definitions

**`correct` (valid early-warning alert):**
- The story reports a **genuine, material, or notable corporate, financial, regulatory, legal, operational, or strategic development** directly affecting the watched entity or its conglomerate group — for example:
  - Financial results / earnings surprises, dividends, rights issue (`HMETD`), private placement, bond/sukuk issuance, buyback, credit rating change, debt restructuring (`PKPU`/default), or IDX trading suspension/`UMA`.
  - M&A, acquisitions, divestments, joint ventures, major capex/expansion, major contracts, strategic partnerships, or board/C-suite changes (`RUPS`).
  - Regulatory actions, policy shocks, subsidies/tariffs, tax/licensing rulings (`OJK`, `BI`, `BEI`, ministries), or legal/corruption/court proceedings (`KPK`, `Kejagung`, lawsuits, investigations).
  - Major operational disruptions, disasters, cyber incidents, product recalls, labor strikes, or major government-mandated program disbursements/mandates involving the entity.
- AND the story is genuinely about (or materially impacts) the watched entity/group (not a passing name-drop in an unrelated list).
- AND it is corroborated across independent media groups (`velocity_groups >= 2`) OR is a clearly material breaking scoop (`velocity_groups == 1` only if unambiguously major breaking corporate/legal/regulatory news, NOT a single-group mirror burst of routine news).

**`wrong` (false-positive / noisy alert):**
- **Recurring daily price / market recap:** Routine daily commodity price tables (e.g., daily Antam gold price updates), daily IHSG opening/closing roundups, daily Rupiah exchange-rate recaps, "rekomendasi saham hari ini / saham pilihan", or "top gainers / top losers" stock lists.
- **Single-conglomerate mirror echo (`velocity_groups == 1`):** Multiple portals from the **same** parent media group (e.g., `INEWS` + `SINDONEWS` + `OKEZONE` + `IDXCHANNEL` all `MNC`; or `DETIK` + `CNBC` + `CNN` all `CT Corp`) echoing routine or low-novelty coverage without independent media-group corroboration.
- **Incidental / peripheral mention or ticker collision:** The watched entity is only mentioned in passing (e.g., a minor line in a multi-stock list, holiday traffic note, or unrelated macro/sports/lifestyle piece) or is a ticker-word collision (`NATO`, `NASA`, `BALI`, etc.) rather than the actual listed company.
- **Low-novelty routine fluff / how-to / promo:** Routine how-to guides ("cara daftar", "tabel angsuran KUR", "syarat pengajuan"), consumer promos/discounts, routine CSR/charity photo-ops, award ceremonies, or generic event sponsorships with no material business or risk impact.

Rules: strict. Judge using the watched entity context, headline, lead, and media-group diversity together. Answer `unsure` only when the headline and lead are too truncated or empty to tell whether the story is material to the watched entity.
