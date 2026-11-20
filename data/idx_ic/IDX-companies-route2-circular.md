# IDX company → IDX-IC mapping — Route 2: the JATS "Remarks2" circular (SE-00010 / SE-00012)

**Finding: this route does not contain a company list.** The circular defines the *format* of the JATS Remarks2 field; it does not list which company has which code.

- **Checked:** 2026-11-20 (Asia/Jakarta)
- **Documents (both read with `pdftotext`, 27 pages each, `pdfdetach -list` = 0 embedded files):**
  - SE-00010/BEI/07-2026, dated 31 Jul 2026, effective 3 Aug 2026 — https://www.idx.co.id/Media/nauhx32e/signed_se_00010_bei_2026_tampilan_informasi_perusahaan_tercatat_pada_kolom_remarks_dalam_jats.pdf (local: `raw/route2_signed_se_00010_bei_2026_remarks_jats.pdf`)
  - SE-00012/BEI/10-2026, dated 30 Oct 2026, effective 30 Oct 2026 — https://www.idx.co.id/Media/gekit4ls/signed_se_00012_bei_2026_tampilan_informasi_perusahaan_tercatat_pada_kolom_remarks_dalam_jats.pdf (local: `raw/route2_signed_se_00012_bei_2026_remarks_jats.pdf`)
  - Circular index page: https://www.idx.co.id/id/peraturan/surat-edaran
- **Replacement note:** SE-00012 explicitly revokes ("dicabut dan dinyatakan tidak berlaku lagi") SE-00010. SE-00010 had itself revoked SE-00002/BEI.PB2/01-2025. **SE-00012 is the current one.**

## What SE-00012 changes versus SE-00010

- Adds one index to the Remarks2 index table: **Indeks33 = IDX Commodity 20** (rationale: index variety by economic cycle / passive-product base). Nothing else of substance was changed: a text diff of the two PDFs shows only the dates, the preamble wording, the new index row, and a reworded transition paragraph ("masa peralihan").
- The IDX-IC table (Lampiran 3) is **identical**: same 130 codes in both (the diff of the extracted text shows no difference there).
- Transition dates carried over: special notation digits 20, 21, 23 keep the old rules until 30 Nov 2026; new digit 28 applies to Papan Akselerasi from 30 Nov 2026 and to Papan Utama/Pengembangan from 30 Apr 2027.
- SE-00010's own reason was the amendment of Rule I-A (Kep-00045/BEI/03-2026, 31 Mar 2026), which is why it was reissued in July.

## Attachments (identical structure in both; exactly 4 each)

| Lampiran | Remarks2 digits | Content | Company-specific? |
|---|---|---|---|
| 1 | 1–5 | Company/trading info codes: corporate action (CD, CB, CR, CA, XD, XB, XR, XA, SS, RS), margin/short-sell eligibility (M, S, U, D), pre-opening eligibility (O / -), listing board (1 Utama, 2 Pengembangan, 3 Akselerasi, 4 Pemantauan Khusus, 5 Ekonomi Baru) | No – code legend |
| 2 | 6–14 | Index-membership encoding: how digits combine Indeks1–Indeks5 etc., plus the Tabel Indeks of index names (SE-00010: Indeks1–Indeks32; SE-00012: Indeks1–Indeks33, e.g. Indeks1 IDX Composite, Indeks2 LQ45, Indeks9 IDX30, Indeks31 IDX Cyclical Economy 30, Indeks32 IDX-Infovesta Multi-Factor 28, Indeks33 IDX Commodity 20; Indeks6 is "-") | No – code legend |
| 3 | 15–18 | **IDX-IC taxonomy**: 130 rows of code, sector, sub-sector, industry, sub-industry (this is the source of `IDX-IC.md` / `IDX-IC.csv`) | No – taxonomy only |
| 4 | 19–30 | Special notations: bankruptcy/PKPU (digit 19), late financial statements (22), material legal events (24), regulator business restriction (25), AGM overdue (26), OJK sanctions light/medium/severe (27), free-float non-compliance (28), multiple-voting-right shares / New Economy board (29), Special Monitoring Board (30) | No – code legend |

Verified: no attachment lists tickers or companies; the PDFs have no embedded/attached files (`pdfdetach -list` → 0), and the only per-company data in the whole circular is the *format* of the 30-character field.

## Where the per-company Remarks2 string would come from

The actual per-company Remarks2 value (e.g. digits 15–18 = the IDX-IC code) is only shown live in the JATS trading terminal / IDX datafeed, which this route cannot reach. The announcement search (idx.co.id news/announcements) returned no company list either.
Practical substitutes: **Route 1** (stock screener, official codes, 960 records) and **Route 3** (company profiles, Indonesian names, 944 companies) — see `IDX-companies-route1-screener.md` and `IDX-companies-route3-profiles.md`.

## Side note on the taxonomy spelling

SE-00010/SE-00012 write sub-industry B113 as `Specialty Chemical` in the extracted text (singular), whereas the 2020 circular and IDX's 2025 announcement say `Specialty Chemicals`; `IDX-IC.md` uses the plural. The 2026 text also uses `Aluminium` and `Copper` (2020: `Aluminum`, `Cooper`).
