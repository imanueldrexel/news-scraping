# IDX company → IDX-IC mapping — Route 3: Company Profiles API

- **Retrieved:** 2026-11-20 (Asia/Jakarta)
- **Source:** IDX Company Profiles API `https://www.idx.co.id/primary/ListedCompany/GetCompanyProfiles?emitenType=s&start=0&length=9999` (same data as https://www.idx.co.id/en/listed-companies/company-profiles/<CODE>). Raw: `raw/route3_GetCompanyProfiles_all.json`.
- The API gives the four classification levels as **Indonesian names, no codes**. The `IDX-IC code` column below is therefore **derived by me** by matching the Indonesian sub-industry name to the Indonesian names in `IDX-IC.csv` (those Indonesian names come from the eddyelly.com mirror of IDX's list, so they are not themselves official). It is not an IDX-published code.
- Ticker set equals the IDX Stock List of 2026-11-20 (944; zero differences).

## Summary

| Item | Count |
|---|---|
| Companies | 944 |
| Mapped to an IDX-IC code by name | 919 |
|   - exact (case/space-insensitive) | 887 |
|   - punctuation-insensitive only | 32 |
| UNMATCHED / unmapped | 25 |
| Mapped but sector name disagrees with the code's sector | 0 |
| Boards | Pengembangan 547, Utama 294, Pemantauan Khusus 60, Akselerasi 42, Ekonomi Baru 1 |

### Matching rules and ambiguities

1. Exact match after lower-casing and collapsing whitespace. Every Indonesian sub-industry name in `IDX-IC.csv` is unique, so no match was ambiguous.
2. Fallback: match ignoring punctuation (commas, hyphens, ampersand spacing). Applied to these variants:

| Profile name | Matched taxonomy name |
|---|---|
| Jasa & Perlengkapan Minyak, Gas & Batu Bara | Jasa, Perlengkapan Minyak, Gas & Batu Bara |
| Pakaian, Aksesoris, & Tas | Pakaian, Aksesoris & Tas |
| Perusahaan Holding Multi-sektor | Perusahaan Holding Multi Sektor |

3. Everything else is left **UNMATCHED** (no fuzzy guessing). Unmatched strings and, for information only, what Route 1 says for those same tickers (not used to fill the code column):

| Profile sub-industry | Rows | Route 1 code(s) for these tickers |
|---|---|---|
| (empty — AGII) | 1 | {'B111': 1} |
| Alumunium | 5 | {'B141': 5} |
| Aplikasi & Jasa Internet | 19 | {'I111': 18, 'I131': 1} |

Reading: `Alumunium` is evidently a variant spelling of `Aluminium` (B141) and `Aplikasi & Jasa Internet` of `Aplikasi & Jasa Internet Online` (I111), since Route 1 agrees with that for every row; AGII's profile is a pre-2021 JASICA label (`BASIC INDUSTRY AND CHEMICALS / CHEMICALS`), with Route 1 giving B111. I kept them unmapped in the code column so the name-matching stays rule-based; apply those two aliases if you accept them.

## Reconciliation: Route 1 (screener, official code) vs Route 3 (profile, name-matched code)

| Status | Count |
|---|---|
| AGREE | 897 |
| DISAGREE | 16 |
| ROUTE3_UNMAPPED | 25 |
| ROUTE1_NO_CODE | 2 |
| NOT_IN_ROUTE1 | 4 |

Comparable (both have a code): 913; agreement rate 98.2%.

### Disagreements

| Ticker | Company | Route 1 code (name) | Route 3 code (name) | Route 3 profile sub-industry | Note |
|---|---|---|---|---|---|
| ABMM | ABM Investama Tbk | C311 Multi-sector Holdings | A121 Coal Production | Produksi Batu Bara |  |
| ARGO | Argo Pantes Tbk | E413 Textiles | H111 Real Estate Development & Management | Pengembang & Operator Real Estat | IDX announced ARGO E413→H111 (Peng-00100/BEI.POP/06-2026): Route 3 shows the new class, Route 1 the old one |
| BANK | PT Bank Aladin Syariah Tbk | B153 Diversified Forest | G111 Banks | Bank | Route 1 code implausible for a bank (looks like a screener data error) |
| BMTR | PT Global Mediacom Tbk | C311 Multi-sector Holdings | E611 Advertising | Periklanan |  |
| ETWA | Eterindo Wahanatama Tbk | A221 Alternative Fuels | B111 Basic Chemicals | Barang Kimia Dasar | Route 1 code implausible for company/profile (A221 Alternative Fuels); unverified |
| FWCT | PT Wijaya Cahaya Timber Tbk | A111 Oil & Gas Production & Refinery | B151 Timber | Kayu | Route 1 code implausible (A111 Oil & Gas for a timber company); unverified |
| HRUM | Harum Energy Tbk | A121 Coal Production | B146 Diversified Metals & Minerals | Logam & Mineral Lainnya | IDX announced HRUM A121→B146 (Peng-00100/BEI.POP/06-2026): Route 3 new, Route 1 old |
| IBOS | PT Indo Boga Sukses Tbk | D232 Plantations & Crops | D222 Processed Foods | Makanan Olahan |  |
| IRRA | PT Itama Ranoraya Tbk. | F111 Healthcare Equipment | F112 Healthcare Supplies & Distributions | Penyedia & Distribusi Perlengkapan Kesehatan | Consistent with 2025 IDX announcement F112→F111 for some company: Route 1 may be newer; unverified for IRRA specifically |
| MGNA | PT Magna Investama Mandiri Tbk | G512 Investment Companies | E512 Hotels, Resorts & Cruise Lines | Hotel, Resor & Kapal Pesiar | IDX annual-review announcement (Indo Premier mirror) moved MGNA from IDXFINANCE to IDXCYCLIC: Route 3 new, Route 1 old |
| MLPL | Multipolar Tbk | C311 Multi-sector Holdings | D113 Supermarkets & Convenience Store | Supermarket |  |
| OKAS | Ancora Indonesia Resources Tbk | B113 Specialty Chemicals | B111 Basic Chemicals | Barang Kimia Dasar | Consistent with 2025 IDX announcement B111→B113 for some company: Route 1 may be newer; unverified for OKAS specifically |
| PACK | PT Abadi Nusantara Hijau Investama Tbk | B131 Containers & Packaging | B146 Diversified Metals & Minerals | Logam & Mineral Lainnya | IDX announced PACK B131→B146 (Peng-00100/BEI.POP/06-2026): Route 3 new, Route 1 old |
| PALM | PT Provident Investasi Bersama Tbk | D232 Plantations & Crops | G512 Investment Companies | Perusahaan Investasi | Route 1 D232 Plantations vs profile Investment Companies; unverified |
| WINR | PT Winner Nusantara Jaya Tbk | H112 Real Estate Services | H111 Real Estate Development & Management | Pengembang & Operator Real Estat |  |
| YELO | PT Yelooo Integra Datanet Tbk. | E522 Consumer Support Services | E711 Consumer Distributors | Distributor Barang Konsumen |  |

If the two aliases (Alumunium→B141, Aplikasi & Jasa Internet→I111) are accepted, they add 23 more agreements and 1 disagreement(s): GOTO (Route 1 I131, Route 3 I111). GOTO is the one flagged in the brief: Route 1 = I131 Software, profile = 'Aplikasi & Jasa Internet' (I111 Online Applications & Services); its separate MVS line GOTOM is I111 in Route 1.

### Other non-agreements

| Ticker | Status | Detail |
|---|---|---|
| AGII | ROUTE3_UNMAPPED | Route 1 code B111; profile sub-industry '' |
| ALKA | ROUTE3_UNMAPPED | Route 1 code B141; profile sub-industry 'Alumunium' |
| ALMI | ROUTE3_UNMAPPED | Route 1 code B141; profile sub-industry 'Alumunium' |
| AWAN | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| BELI | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| BUKA | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| CASH | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| CITA | ROUTE3_UNMAPPED | Route 1 code B141; profile sub-industry 'Alumunium' |
| DIVA | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| EMTK | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| GOTO | ROUTE3_UNMAPPED | Route 1 code I131; profile sub-industry 'Aplikasi & Jasa Internet' |
| HDIT | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| HKMU | ROUTE3_UNMAPPED | Route 1 code B141; profile sub-industry 'Alumunium' |
| INAI | ROUTE3_UNMAPPED | Route 1 code B141; profile sub-industry 'Alumunium' |
| INCF | NOT_IN_ROUTE1 | missing from screener; Route 3 → B153 (Produk Hutan Lainnya) |
| INRU | NOT_IN_ROUTE1 | missing from screener; Route 3 → B152 (Kertas) |
| ITMA | NOT_IN_ROUTE1 | missing from screener; Route 3 → A132 (Jasa & Perlengkapan Minyak, Gas & Batu Bara) |
| JATI | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| KETR | ROUTE1_NO_CODE | Route 1 has no code; Route 3 sub-industry 'Jasa Telekomunikasi Kabel' → J311 |
| KIAS | NOT_IN_ROUTE1 | missing from screener; Route 3 → C121 (Produk & Perlengkapan Bangunan) |
| KIOS | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| KREN | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| MCAS | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| MPIX | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| NFCX | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| PGJO | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| TFAS | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| TOSK | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| UVCR | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |
| VICI | ROUTE1_NO_CODE | Route 1 has no code; Route 3 sub-industry 'Produk Perawatan Tubuh' → D421 |
| WIFI | ROUTE3_UNMAPPED | Route 1 code I111; profile sub-industry 'Aplikasi & Jasa Internet' |

## Companies table

`IDX-IC code` = name-matched (see rules). `R1` = Route 1 code. Classification columns are Indonesian exactly as given by the API.

| Ticker | Company | Board | Sector | Sub-sector | Industry | Sub-industry | IDX-IC code | R1 | R1 vs R3 |
|---|---|---|---|---|---|---|---|---|---|
| AADI | PT Adaro Andalan Indonesia Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| AALI | Astra Agro Lestari Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| ABBA | Mahaka Media Tbk | Pemantauan Khusus | Barang Konsumen Non-Primer | Media & Hiburan | Media | Penerbitan | E614 | E614 | AGREE |
| ABDA | PT Asuransi Bina Dana Arta Tbk | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| ABMM | ABM Investama Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | C311 | DISAGREE |
| ACES | PT Aspirasi Hidup Indonesia Tbk | Utama | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Barang Rumah Tangga | E743 | E743 | AGREE |
| ACRO | PT Samcro Hyosung Adilestari Tbk. | Pengembangan | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Tekstil | E413 | E413 | AGREE |
| ACST | PT Acset Indonusa Tbk. | Pemantauan Khusus | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| ADCP | PT Adhi Commuter Properti Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| ADES | Akasha Wira International Tbk  Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Minuman | Minuman Ringan | D212 | D212 | AGREE |
| ADHI | PT Adhi Karya (Persero) Tbk. | Utama | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| ADMF | Adira Dinamika Multi Finance Tbk | Pengembangan | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| ADMG | Polychem Indonesia Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| ADMR | PT Alamtri Minerals Indonesia Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| ADRO | Alamtri Resources Indonesia Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| AEGS | PT Anugerah Spareparts Sejahtera Tbk. | Akselerasi | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Suku Cadang Otomotif | E111 | E111 | AGREE |
| AGAR | PT Asia Sejahtera Mina Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| AGII | PT Aneka Gas Industri Tbk. | Utama | BASIC INDUSTRY AND CHEMICALS | CHEMICALS |  |  | UNMATCHED | B111 | ROUTE3_UNMAPPED |
| AGRO | PT Bank Raya Indonesia Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| AGRS | PT Bank IBK Indonesia Tbk. | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| AHAP | Asuransi Harta Aman Pratama Tbk | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| AIMS | PT Artha Mahiya Investama Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| AISA | PT FKS Food Sejahtera Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| AKKU | PT Anugerah Kagum Karya Utama Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| AKPI | Argha Karya Prima Ind. Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Khusus | B113 | B113 | AGREE |
| AKRA | PT AKR Corporindo Tbk. | Utama | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| AKSI | PT Mineral Sumberdaya Mandiri Tbk | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| ALDO | Alkindo Naratama Tbk | Utama | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| ALII | PT Ancara Logistics Indonesia Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| ALKA | Alakasa Industrindo Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Alumunium | UNMATCHED | B141 | ROUTE3_UNMAPPED |
| ALMI | Alumindo Light Metal Industry Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Alumunium | UNMATCHED | B141 | ROUTE3_UNMAPPED |
| ALTO | Tri Banyan Tirta Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Minuman | Minuman Ringan | D212 | D212 | AGREE |
| AMAG | Asuransi Multi Artha Guna Tbk | Utama | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| AMAN | PT Makmur Berkah Amanda Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| AMAR | PT Bank Amar Indonesia Tbk. | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| AMFG | Asahimas Flat Glass Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| AMIN | PT Ateliers Mecaniques D Indonesie Tbk. | Pengembangan | Perindustrian | Barang Perindustrian | Mesin | Mesin & Komponen Perindustrian | C143 | C143 | AGREE |
| AMMN | PT Amman Mineral Internasional Tbk. | Utama | Barang Baku | Barang Baku | Logam & Mineral | Tembaga | B142 | B142 | AGREE |
| AMMS | PT Agung Menjangan Mas Tbk | Akselerasi | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| AMOR | PT Ashmore Asset Management Indonesia Tbk. | Pengembangan | Keuangan | Jasa Investasi | Jasa Investasi | Manajemen Investasi | G311 | G311 | AGREE |
| AMRT | PT Sumber Alfaria Trijaya Tbk. | Utama | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Supermarket | D113 | D113 | AGREE |
| ANDI | PT Andira Agro Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| ANJT | PT Austindo Nusantara Jaya Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| ANTM | PT ANTAM (Persero) Tbk | Utama | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| APEX | Apexindo Pratama Duta Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa Pengeboran Minyak & Gas | A131 | A131 | AGREE |
| APIC | PACIFIC STRATEGIC FINANCIAL Tbk | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| APII | PT Arita Prima Indonesia Tbk. | Pengembangan | Perindustrian | Barang Perindustrian | Mesin | Mesin & Komponen Perindustrian | C143 | C143 | AGREE |
| APLI | Asiaplast Industries Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Khusus | B113 | B113 | AGREE |
| APLN | PT Agung Podomoro Land Tbk. | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| ARCI | PT Archi Indonesia Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Emas | B143 | B143 | AGREE |
| AREA | PT Dunia Virtual Online Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Jasa & Konsultan TI | Jasa & Konsultan TI | I121 | I121 | AGREE |
| ARGO | Argo Pantes Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | E413 | DISAGREE |
| ARII | Atlas Resources Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| ARKA | PT Arkha Jayanti Persada Tbk. | Pengembangan | Perindustrian | Barang Perindustrian | Mesin | Mesin & Komponen Perindustrian | C143 | C143 | AGREE |
| ARKO | PT Arkora Hydro Tbk. | Pengembangan | Infrastruktur | Utilitas | Utilitas Listrik | Utilitas Listrik | J411 | J411 | AGREE |
| ARMY | PT Armidian Karyatama Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| ARNA | Arwana Citramulia Tbk | Utama | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| ARTA | Arthavest Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| ARTI | Ratu Prabu Energi Tbk | Pemantauan Khusus | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| ARTO | PT Bank Jago Tbk. | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| ASBI | Asuransi Bintang Tbk | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| ASDM | Asuransi Dayin Mitra Tbk | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| ASGR | Astra Graphia Tbk | Utama | Perindustrian | Jasa Perindustrian | Jasa Komersial | Jasa Pendukung Bisnis | C224 | C224 | AGREE |
| ASHA | PT Cilacap Samudera Fishing Industry Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| ASII | Astra International Tbk | Utama | Perindustrian | Perusahaan Holding Multi Sektor | Perusahaan Holding Multi-sektor | Perusahaan Holding Multi-sektor | C311 | C311 | AGREE |
| ASJT | Asuransi Jasa Tania Tbk | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| ASLC | PT Autopedia Sukses Lestari Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Otomotif | E745 | E745 | AGREE |
| ASLI | PT Asri Karya Lestari Tbk. | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| ASMI | PT Asuransi Maximus Graha Persada Tbk. | Utama | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| ASPI | PT Andalan Sakti Primaindo Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| ASPR | PT Asia Pramulia Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| ASRI | ALAM SUTERA REALTY Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| ASRM | Asuransi Ramayana Tbk | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| ASSA | Adi Sarana Armada Tbk | Utama | Transportasi & Logistik | Transportasi | Pengangkutan Darat Penumpang | Transportasi Jalanan | K132 | K132 | AGREE |
| ATAP | PT Trimitra Prawara Goldland Tbk  | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| ATIC | PT Anabatic Technologies Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Jasa & Konsultan TI | Jasa & Konsultan TI | I121 | I121 | AGREE |
| ATLA | PT Atlantis Subsea Indonesia Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| AUTO | Astra Otoparts Tbk | Utama | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Suku Cadang Otomotif | E111 | E111 | AGREE |
| AVIA | PT Avia Avian Tbk | Utama | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Khusus | B113 | B113 | AGREE |
| AWAN | PT Era Digital Media Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| AXIO | PT Tera Data Indonusa Tbk | Pengembangan | Teknologi | Perangkat Keras & Peralatan Teknologi | Perangkat Komputer | Perangkat Komputer | I221 | I221 | AGREE |
| AYAM | PT Janu Putra Sejahtera Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| AYLS | PT Arkayana Lestari Grup Tbk | Pengembangan | Barang Baku | Barang Baku | Material Konstruksi | Material Konstruksi | B121 | B121 | AGREE |
| BABP | PT Bank MNC Internasional Tbk. | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BABY | PT Multitrend Indo Tbk. | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Pakaian & Tekstil | E741 | E741 | AGREE |
| BACA | PT Bank Capital Indonesia Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BACH | PT Bach Multi Global Tbk | Utama | Perindustrian | Jasa Perindustrian | Perdagangan Aneka Barang Perindustrian | Perdagangan Aneka Barang Perindustrian | C211 | C211 | AGREE |
| BAIK | PT Bersama Mencapai Puncak Tbk. | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Rumah Makan | E515 | E515 | AGREE |
| BAJA | Saranacentral Bajatama Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Baja & Besi | B144 | B144 | AGREE |
| BALI | PT Bali Towerindo Sentra Tbk.  | Utama | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| BANK | PT Bank Aladin Syariah Tbk | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | B153 | DISAGREE |
| BAPA | Bekasi Asri Pemula Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| BAPI | PT Bhakti Agung Propertindo Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| BATA | Sepatu Bata Tbk | Pemantauan Khusus | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Alas Kaki | E412 | E412 | AGREE |
| BATR | PT Benteng Api Technic Tbk | Pengembangan | Barang Baku | Barang Baku | Material Konstruksi | Material Konstruksi | B121 | B121 | AGREE |
| BAUT | PT Mitra Angkasa Sejahtera Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Barang Rumah Tangga | E743 | E743 | AGREE |
| BAYU | Bayu Buana Tbk | Utama | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Agen Perjalanan | E513 | E513 | AGREE |
| BBCA | PT Bank Central Asia Tbk. | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BBHI | PT Allo Bank Indonesia Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BBKP | PT Bank KB Indonesia Tbk | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BBLD | Buana Finance Tbk | Pengembangan | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| BBMD | PT Bank Mestika Dharma Tbk. | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BBNI | PT Bank Negara Indonesia (Persero) Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BBRI | PT Bank Rakyat Indonesia (Persero) Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BBRM | Pelayaran Nasional Bina Buana Raya Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| BBSI | PT Krom Bank Indonesia Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BBSS | PT Bumi Benowo Sukses Sejahtera Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| BBTN | PT Bank Tabungan Negara (Persero) Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BBYB | PT Bank Neo Commerce Tbk. | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BCAP | MNC Kapital Indonesia Tbk | Utama | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| BCIC | PT Bank JTrust Indonesia Tbk.  | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BCIP | Bumi Citra Permai Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| BDKR | PT Berdikari Pondasi Perkasa Tbk. | Utama | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| BDMN | PT Bank Danamon Indonesia Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BEBS | PT Berkah Beton Sadaya Tbk | Pengembangan | Barang Baku | Barang Baku | Material Konstruksi | Material Konstruksi | B121 | B121 | AGREE |
| BEEF | PT Estika Tata Tiara Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| BEER | PT Jobubu Jarum Minahasa Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Minuman | Minuman Keras | D211 | D211 | AGREE |
| BEKS | PT Bank Pembangunan Daerah Banten Tbk. | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BELI | PT Global Digital Niaga Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| BELL | PT Trisula Textile Industries Tbk | Pengembangan | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Tekstil | E413 | E413 | AGREE |
| BESS | PT Batulicin Nusantara Maritim Tbk. | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| BEST | Bekasi Fajar Industrial Estate Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| BFIN | BFI Finance Indonesia Tbk | Utama | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| BGTG | PT Bank Ganesha Tbk. | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BHAT | PT Bhakti Multi Artha Tbk. | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Jiwa | G413 | G413 | AGREE |
| BHIT | PT MNC Asia Holding Tbk | Utama | Perindustrian | Perusahaan Holding Multi Sektor | Perusahaan Holding Multi-sektor | Perusahaan Holding Multi-sektor | C311 | C311 | AGREE |
| BIKA | PT Binakarya Jaya Abadi Tbk. | Pemantauan Khusus | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| BIKE | PT Bhineka Inovasi Ketahanan Energi Tbk | Pengembangan | Barang Konsumen Non-Primer | Barang Rekreasi | Peralatan Olah Raga & Barang Hobi | Peralatan Olah Raga & Barang Hobi | E321 | E321 | AGREE |
| BIMA | Primarindo Asia Infrastructure Tbk | Pemantauan Khusus | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Alas Kaki | E412 | E412 | AGREE |
| BINA | PT Bank Ina Perdana Tbk. | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BINO | PT Perma Plasindo Tbk  | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Komersial | Peralatan Kantor | C223 | C223 | AGREE |
| BIPI | PT Astrindo Nusantara Infrastruktur Tbk. | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| BIPP | Bhuwanatala Indah Permai Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| BIRD | PT Blue Bird Tbk | Utama | Transportasi & Logistik | Transportasi | Pengangkutan Darat Penumpang | Transportasi Jalanan | K132 | K132 | AGREE |
| BISI | BISI INTERNATIONAL Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| BJBR | Bank Pembangunan Daerah Jawa Barat dan Banten Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BJTM | Bank Pembangunan Daerah Jawa Timur Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BKDP | Bukit Darmo Property Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| BKSL | Sentul City Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| BKSW | PT Bank QNB Indonesia Tbk | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BLES | PT Superior Prima Sukses Tbk | Pengembangan | Barang Baku | Barang Baku | Material Konstruksi | Material Konstruksi | B121 | B121 | AGREE |
| BLOG | PT Trimitra Trans Persada Tbk | Utama | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| BLTA | Berlian Laju Tanker Tbk | Utama | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| BLTZ | PT Graha Layar Prima Tbk. | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Fasilitas Rekreasi & Olah Raga | E514 | E514 | AGREE |
| BLUE | PT Berkah Prima Perkasa Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Komersial | Peralatan Kantor | C223 | C223 | AGREE |
| BMAS | PT Bank Kasikorn Indonesia Tbk | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BMBL | PT Lavender Bina Cendikia Tbk | Akselerasi | Barang Konsumen Non-Primer | Jasa Konsumen | Pendidikan & Jasa Penunjang | Jasa Pendidikan | E521 | E521 | AGREE |
| BMHS | PT Bundamedik Tbk | Utama | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| BMRI | PT Bank Mandiri (Persero) Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BMSR | Bintang Mitra Semestaraya Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| BMTR | PT Global Mediacom Tbk | Utama | Barang Konsumen Non-Primer | Media & Hiburan | Media | Periklanan | E611 | C311 | DISAGREE |
| BNBA | Bank Bumi Arta Tbk | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BNBR | Bakrie & Brothers Tbk | Pengembangan | Perindustrian | Perusahaan Holding Multi Sektor | Perusahaan Holding Multi-sektor | Perusahaan Holding Multi-sektor | C311 | C311 | AGREE |
| BNGA | PT Bank CIMB Niaga Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BNII | PT Bank Maybank Indonesia Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BNLI | Bank Permata Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BOAT | PT Newport Marine Services Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| BOBA | PT Formosa Ingredient Factory Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| BOGA | PT Apollo Global Interactive Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Otomotif | E745 | E745 | AGREE |
| BOLA | PT Bali Bintang Sejahtera Tbk. | Utama | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Fasilitas Rekreasi & Olah Raga | E514 | E514 | AGREE |
| BOLT | PT Garuda Metalindo Tbk. | Pengembangan | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Suku Cadang Otomotif | E111 | E111 | AGREE |
| BOSS | PT Borneo Olah Sarana Sukses Tbk. | Pemantauan Khusus | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| BPFI | PT Woori Finance Indonesia Tbk | Pengembangan | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| BPII | PT Batavia Prosperindo Internasional Tbk. | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| BPTR | PT Batavia Prosperindo Trans Tbk. | Pengembangan | Transportasi & Logistik | Transportasi | Pengangkutan Darat Penumpang | Transportasi Jalanan | K132 | K132 | AGREE |
| BRAM | Indo Kordsa Tbk | Pengembangan | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Ban | E112 | E112 | AGREE |
| BREN | PT Barito Renewables Energy Tbk. | Utama | Infrastruktur | Utilitas | Utilitas Listrik | Utilitas Listrik | J411 | J411 | AGREE |
| BRIS | PT Bank Syariah Indonesia (Persero) Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BRMS | Bumi Resources Minerals Tbk | Utama | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| BRNA | Berlina Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| BRPT | Barito Pacific Tbk | Utama | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| BRRC | PT Raja Roti Cemerlang Tbk | Pemantauan Khusus | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| BSBK | PT Wulandari Bangun Laksana Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| BSDE | PT Bumi Serpong Damai Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| BSIM | Bank Sinarmas Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BSML | PT Bintang Samudera Mandiri Lines Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| BSSR | Baramulti Suksessarana Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| BSWD | Bank of India Indonesia Tbk | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BTEK | Bumi Teknokultura Unggul Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| BTEL | Bakrie Telecom Tbk | Pemantauan Khusus | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| BTON | Betonjaya Manunggal Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Baja & Besi | B144 | B144 | AGREE |
| BTPN | PT Bank SMBC Indonesia Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BTPS | PT Bank BTPN Syariah Tbk. | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BUAH | PT Segar Kumala Indonesia Tbk | Pengembangan | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Ritel & Distributor Makanan | D112 | D112 | AGREE |
| BUDI | PT Budi Starch & Sweetener Tbk. | Utama | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| BUKA | PT Bukalapak.com Tbk | Ekonomi Baru | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| BUKK | Bukaka Teknik Utama Tbk | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| BULL | PT Buana Lintas Lautan Tbk. | Pengembangan | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| BUMI | Bumi Resources Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| BUVA | PT Bukit Uluwatu Villa Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| BVIC | Bank Victoria International Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| BWPT | Eagle High Plantations Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| BYAN | Bayan Resources Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| CAKK | PT Cahayaputra Asa Keramik Tbk. | Pengembangan | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| CAMP | PT Campina Ice Cream Industry Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Produk Susu Olahan | D221 | D221 | AGREE |
| CANI | PT Capitol Nusantara Indonesia Tbk. | Pemantauan Khusus | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| CARE | PT Metro Healthcare Indonesia Tbk | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| CARS | PT Industri dan Perdagangan Bintraco Dharma Tbk | Utama | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Otomotif | E745 | E745 | AGREE |
| CASA | PT Capital Financial Indonesia Tbk | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| CASH | PT Cashlez Worldwide Indonesia Tbk. | Akselerasi | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| CASS | Cahaya Aero Services Tbk | Utama | Infrastruktur | Infrastruktur Transportasi | Operator Infrastruktur Transportasi | Operator Bandar Udara | J111 | J111 | AGREE |
| CBDK | PT Bangun Kosambi Sukses Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| CBMF | PT Cahaya Bintang Medan Tbk | Pengembangan | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Produsen Furnitur Rumah | E211 | E211 | AGREE |
| CBPE | PT Citra Buana Prasida Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| CBRE | PT Cakra Buana Resources Energi Tbk | Pemantauan Khusus | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| CBUT | PT Citra Borneo Utama Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| CCSI | PT Communication Cable Systems Indonesia Tbk. | Pengembangan | Perindustrian | Barang Perindustrian | Kelistrikan | Komponen & Peralatan Kelistrikan | C131 | C131 | AGREE |
| CDIA | PT Chandra Daya Investasi Tbk | Pengembangan | Infrastruktur | Utilitas | Utilitas Listrik | Utilitas Listrik | J411 | J411 | AGREE |
| CEKA | PT Wilmar Cahaya Indonesia Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| CENT | PT Centratama Telekomunikasi Indonesia Tbk. | Pengembangan | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| CFIN | Clipan Finance Indonesia Tbk | Utama | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| CGAS | PT Citra Nusantara Gemilang Tbk. | Pengembangan | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| CHEK | PT Diastika Biotekindo Tbk | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Peralatan & Perlengkapan Kesehatan | Penyedia & Distribusi Perlengkapan Kesehatan | F112 | F112 | AGREE |
| CHEM | PT Chemstar Indonesia Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| CHIP | PT Pelita Teknologi Global Tbk | Akselerasi | Teknologi | Perangkat Keras & Peralatan Teknologi | Perangkat, Instrumen & Komponen Elektronik | Perangkat & Instrumen Elektronik | I231 | I231 | AGREE |
| CINT | PT Chitose Internasional Tbk | Pengembangan | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Produsen Furnitur Rumah | E211 | E211 | AGREE |
| CITA | Cita Mineral Investindo Tbk | Utama | Barang Baku | Barang Baku | Logam & Mineral | Alumunium | UNMATCHED | B141 | ROUTE3_UNMAPPED |
| CITY | PT Natura City Developments Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| CLAY | PT Citra Putra Realty Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| CLEO | PT Sariguna Primatirta Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Minuman | Minuman Ringan | D212 | D212 | AGREE |
| CLPI | Colorpak Indonesia Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Khusus | B113 | B113 | AGREE |
| CMNP | Citra Marga Nusaphala Persada Tbk | Utama | Infrastruktur | Infrastruktur Transportasi | Operator Infrastruktur Transportasi | Operator Jalan Tol & Rel | J112 | J112 | AGREE |
| CMNT | PT Cemindo Gemilang Tbk | Pengembangan | Barang Baku | Barang Baku | Material Konstruksi | Material Konstruksi | B121 | B121 | AGREE |
| CMPP | PT AirAsia Indonesia Tbk | Pemantauan Khusus | Transportasi & Logistik | Transportasi | Maskapai Penerbangan | Maskapai Penerbangan | K111 | K111 | AGREE |
| CMRY | PT Cisarua Mountain Dairy Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Produk Susu Olahan | D221 | D221 | AGREE |
| CNKO | Exploitasi Energi Indonesia Tbk | Pemantauan Khusus | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| CNMA | PT Nusantara Sejahtera Raya Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Fasilitas Rekreasi & Olah Raga | E514 | E514 | AGREE |
| COAL | PT Black Diamond Resources Tbk | Pemantauan Khusus | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| COCO | PT Wahana Interfood Nusantara Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| COIN | PT Indokripto Koin Semesta Tbk | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| CPIN | Charoen Pokphand Indonesia Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| CPRI | PT Capri Nusa Satu Properti Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| CPRO | Central Proteina Prima Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| CRAB | PT Toba Surimi Industries Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| CRSN | PT Carsurin Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Profesional | Jasa Penelitian & Konsultasi | C232 | C232 | AGREE |
| CSAP | Catur Sentosa Adiprana Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Barang Rumah Tangga | E743 | E743 | AGREE |
| CSIS | PT Cahayasakti Investindo Sukses Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| CSMI | PT Cipta Selera Murni Tbk. | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Rumah Makan | E515 | E515 | AGREE |
| CSRA | PT Cisadane Sawit Raya Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| CTBN | Citra Tubindo Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Baja & Besi | B144 | B144 | AGREE |
| CTRA | Ciputra Development Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| CTTH | Citatah Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| CUAN | PT Petrindo Jaya Kreasi Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| CYBR | PT ITSEC Asia Tbk. | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Jasa & Konsultan TI | Jasa & Konsultan TI | I121 | I121 | AGREE |
| DAAZ | PT Daaz Bara Lestari Tbk | Utama | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| DADA | PT Diamond Citra Propertindo Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| DART | Duta Anggada Realty Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| DATA | PT Remala Abadi Tbk | Pengembangan | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi | Jasa Telekomunikasi Kabel | J311 | J311 | AGREE |
| DAYA | PT Duta Intidaya Tbk. | Pengembangan | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Ritel & Distributor Obat-obatan | D111 | D111 | AGREE |
| DCII | PT DCI Indonesia Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Jasa & Konsultan TI | Jasa & Konsultan TI | I121 | I121 | AGREE |
| DEAL | PT Dewata Freightinternational Tbk. | Pemantauan Khusus | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| DEFI | Danasupra Erapacific Tbk | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Investasi | G512 | G512 | AGREE |
| DEPO | PT Caturkarda Depo Bangunan Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Barang Rumah Tangga | E743 | E743 | AGREE |
| DEWA | Darma Henwa Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| DEWI | PT Dewi Shri Farmindo Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| DFAM | PT Dafam Property Indonesia Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| DGIK | Nusa Konstruksi Enjiniring  Tbk | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| DGNS | PT Diagnos Laboratorium Utama Tbk | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| DGWG | PT Delta Giri Wacana Tbk | Utama | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Pertanian | B112 | B112 | AGREE |
| DIGI | PT Arkadia Digital Media Tbk | Pemantauan Khusus | Barang Konsumen Non-Primer | Media & Hiburan | Media | Penerbitan | E614 | E614 | AGREE |
| DILD | Intiland Development Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| DIVA | PT Distribusi Voucher Nusantara Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| DKFT | Central Omega Resources Tbk | Utama | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| DKHH | PT Cipta Sarana Medika Tbk | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| DLTA | Delta Djakarta Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Minuman | Minuman Keras | D211 | D211 | AGREE |
| DMAS | PT Puradelta Lestari Tbk. | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| DMMX | PT Digital Mediatama Maxima Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Jasa & Konsultan TI | Jasa & Konsultan TI | I121 | I121 | AGREE |
| DMND | PT Diamond Food Indonesia Tbk. | Utama | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Ritel & Distributor Makanan | D112 | D112 | AGREE |
| DNAR | PT Bank Oke Indonesia Tbk. | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| DNET | PT Indoritel Makmur Internasional Tbk. | Utama | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Investasi | G512 | G512 | AGREE |
| DOID | PT BUMA Internasional Grup Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| DOOH | PT Era Media Sejahtera Tbk | Pengembangan | Barang Konsumen Non-Primer | Media & Hiburan | Media | Periklanan | E611 | E611 | AGREE |
| DOSS | PT Global Sukses Digital Tbk | Pengembangan | Barang Konsumen Non-Primer | Barang Rekreasi | Barang Elektronik Konsumen | Barang Elektronik Konsumen | E311 | E311 | AGREE |
| DPNS | Duta Pertiwi Nusantara Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Khusus | B113 | B113 | AGREE |
| DPUM | PT Dua Putra Utama Makmur Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| DRMA | PT Dharma Polimetal Tbk | Utama | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Suku Cadang Otomotif | E111 | E111 | AGREE |
| DSFI | Dharma Samudera Fishing Ind. Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| DSNG | PT Dharma Satya Nusantara Tbk. | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| DSSA | Dian Swastatika Sentosa Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| DUTI | Duta Pertiwi Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| DVLA | Darya-Varia Laboratoria Tbk | Pengembangan | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| DWGL | PT Dwi Guna Laksana Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| DYAN | PT Dyandra Media International Tbk. | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Komersial | Jasa Pendukung Bisnis | C224 | C224 | AGREE |
| EAST | PT Eastparc Hotel Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| ECII | PT Electronic City Indonesia Tbk. | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Elektronik | E742 | E742 | AGREE |
| EDGE | PT Indointernet Tbk. | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Jasa & Konsultan TI | I121 | I121 | AGREE |
| EKAD | Ekadharma International Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Khusus | B113 | B113 | AGREE |
| ELIT | PT Data Sinergitama Jaya Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Jasa & Konsultan TI | Jasa & Konsultan TI | I121 | I121 | AGREE |
| ELPI | PT Pelayaran Nasional Ekalya Purnamasari Tbk | Utama | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| ELSA | Elnusa Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa Pengeboran Minyak & Gas | A131 | A131 | AGREE |
| ELTY | Bakrieland Development Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| EMAS | PT Merdeka Gold Resources Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Emas | B143 | B143 | AGREE |
| EMDE | Megapolitan Developments Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| EMMI | PT Esa Medika Mandiri Tbk | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Peralatan & Perlengkapan Kesehatan | Peralatan Kesehatan | F111 | F111 | AGREE |
| EMTK | Elang Mahkota Teknologi Tbk | Utama | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| ENAK | PT Champ Resto Indonesia Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Rumah Makan | E515 | E515 | AGREE |
| ENRG | Energi Mega Persada Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Produksi & Penyulingan Minyak & Gas | A111 | A111 | AGREE |
| ENZO | PT Morenzo Abadi Perkasa Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| EPAC | PT Megalestari Epack Sentosaraya Tbk. | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| EPMT | Enseval Putera Megatrading Tbk | Utama | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Ritel & Distributor Obat-obatan | D111 | D111 | AGREE |
| ERAA | Erajaya Swasembada Tbk | Utama | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Elektronik | E742 | E742 | AGREE |
| ERAL | PT Sinar Eka Selaras Tbk | Utama | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Elektronik | E742 | E742 | AGREE |
| ERTX | Eratex Djaja Tbk | Pengembangan | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Pakaian, Aksesoris, & Tas | E411 | E411 | AGREE |
| ESIP | PT Sinergi Inti Plastindo Tbk. | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| ESSA | ESSA Industries Indonesia Tbk | Utama | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| ESTA | PT Esta Multi Usaha Tbk. | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| ESTI | Ever Shine Textile Industry Tbk | Pengembangan | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Tekstil | E413 | E413 | AGREE |
| ETWA | Eterindo Wahanatama Tbk | Pemantauan Khusus | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | A221 | DISAGREE |
| EURO | PT Estee Gold Feet Tbk | Akselerasi | Barang Konsumen Primer | Produk Rumah Tangga Tidak Tahan Lama | Produk Perawatan Tubuh | Produk Perawatan Tubuh | D421 | D421 | AGREE |
| EXCL | PT XLSMART Telecom Sejahtera Tbk | Utama | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| FAPA | PT FAP Agri Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| FAST | PT Fast Food Indonesia Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Rumah Makan | E515 | E515 | AGREE |
| FASW | Fajar Surya Wisesa Tbk | Utama | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| FILM | PT MD Entertainment Tbk | Utama | Barang Konsumen Non-Primer | Media & Hiburan | Hiburan & Film | Hiburan & Film | E621 | E621 | AGREE |
| FIMP | PT Fimperkasa Utama Tbk | Akselerasi | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| FIRE | PT Alfa Energi Investama Tbk. | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| FISH | FKS Multi Agro Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| FITT | PT Fortune Resources Investment Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| FLMC | PT Falmaco Nonwoven Industri Tbk | Pemantauan Khusus | Barang Konsumen Primer | Produk Rumah Tangga Tidak Tahan Lama | Produk Perawatan Tubuh | Produk Perawatan Tubuh | D421 | D421 | AGREE |
| FMII | Fortune Mate Indonesia Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| FOLK | PT Multi Garam Utama Tbk. | Pengembangan | Perindustrian | Perusahaan Holding Multi Sektor | Perusahaan Holding Multi-sektor | Perusahaan Holding Multi-sektor | C311 | C311 | AGREE |
| FOOD | PT Sentra Food Indonesia Tbk. | Pemantauan Khusus | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| FORE | PT Fore Kopi Indonesia Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Minuman | Minuman Ringan | D212 | D212 | AGREE |
| FORU | Fortune Indonesia Tbk | Pengembangan | Barang Konsumen Non-Primer | Media & Hiburan | Media | Periklanan | E611 | E611 | AGREE |
| FPNI | PT Lotte Chemical Titan Tbk. | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| FUJI | PT Fuji Finance Indonesia Tbk. | Pengembangan | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| FUTR | PT Futura Energi Global Tbk | Pengembangan | Barang Konsumen Non-Primer | Media & Hiburan | Media | Periklanan | E611 | E611 | AGREE |
| FWCT | PT Wijaya Cahaya Timber Tbk | Pengembangan | Barang Baku | Barang Baku | Perhutanan & Kertas | Kayu | B151 | A111 | DISAGREE |
| GAMA | Aksara Global Development Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| GDST | Gunawan Dianjaya Steel Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Baja & Besi | B144 | B144 | AGREE |
| GDYR | Goodyear Indonesia Tbk | Pengembangan | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Ban | E112 | E112 | AGREE |
| GEMA | Gema Grahasarana Tbk | Pengembangan | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Produsen Furnitur Rumah | E211 | E211 | AGREE |
| GEMS | Golden Energy Mines Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| GGRM | Gudang Garam Tbk | Utama | Barang Konsumen Primer | Rokok | Rokok | Rokok | D311 | D311 | AGREE |
| GGRP | PT Gunung Raja Paksi Tbk. | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Baja & Besi | B144 | B144 | AGREE |
| GHON | PT Gihon Telekomunikasi Indonesia Tbk | Pengembangan | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| GIAA | Garuda Indonesia (Persero) Tbk | Pemantauan Khusus | Transportasi & Logistik | Transportasi | Maskapai Penerbangan | Maskapai Penerbangan | K111 | K111 | AGREE |
| GJTL | Gajah Tunggal Tbk | Utama | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Ban | E112 | E112 | AGREE |
| GLOB | PT Globe Kita Terang Tbk | Pemantauan Khusus | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Elektronik | E742 | E742 | AGREE |
| GLVA | PT Galva Technologies Tbk | Utama | Teknologi | Perangkat Keras & Peralatan Teknologi | Perangkat, Instrumen & Komponen Elektronik | Perangkat & Instrumen Elektronik | I231 | I231 | AGREE |
| GMFI | PT Garuda Maintenance Facility Aero Asia Tbk. | Pengembangan | Infrastruktur | Infrastruktur Transportasi | Operator Infrastruktur Transportasi | Operator Bandar Udara | J111 | J111 | AGREE |
| GMTD | Gowa Makassar Tourism Development Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| GOLD | PT Visi Telekomunikasi Infrastruktur Tbk. | Pengembangan | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| GOLF | PT Intra GolfLink Resorts Tbk | Utama | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Fasilitas Rekreasi & Olah Raga | E514 | E514 | AGREE |
| GOOD | PT Garudafood Putra Putri Jaya Tbk. | Utama | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| GOTO | PT GoTo Gojek Tokopedia Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I131 | ROUTE3_UNMAPPED |
| GPRA | Perdana Gapura Prima Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| GPSO | PT Geoprima Solusi Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Mesin | Mesin & Komponen Perindustrian | C143 | C143 | AGREE |
| GRIA | PT Ingria Pratama Capitalindo Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| GRPH | PT Griptha Putra Persada Tbk. | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| GRPM | PT Graha Prima Mentari Tbk. | Akselerasi | Barang Konsumen Primer | Makanan & Minuman | Minuman | Minuman Ringan | D212 | D212 | AGREE |
| GSMF | Equity Development Investment Tbk | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| GTBO | Garda Tujuh Buana Tbk | Pemantauan Khusus | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| GTRA | PT Grahaprima Suksesmandiri Tbk | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| GTSI | PT GTS Internasional Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| GULA | PT Aman Agrindo Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| GUNA | PT Gunanusa Eramandiri Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| GWSA | PT Greenwood Sejahtera Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| GZCO | Gozco Plantations Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| HADE | PT Himalaya Energi Perkasa Tbk | Pengembangan | Infrastruktur | Utilitas | Utilitas Gas | Utilitas Gas | J421 | J421 | AGREE |
| HAIS | PT Hasnur Internasional Shipping Tbk | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| HAJJ | PT Arsy Buana Travelindo Tbk | Akselerasi | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Agen Perjalanan | E513 | E513 | AGREE |
| HALO | PT Haloni Jane Tbk | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Peralatan & Perlengkapan Kesehatan | Penyedia & Distribusi Perlengkapan Kesehatan | F112 | F112 | AGREE |
| HATM | PT Habco Trans Maritima Tbk | Utama | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| HBAT | PT Minahasa Membangun Hebat Tbk | Akselerasi | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| HDFA | Radana Bhaskara Finance Tbk | Pengembangan | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| HDIT | PT Hensel Davest Indonesia Tbk | Utama | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| HEAL | PT Medikaloka Hermina Tbk. | Utama | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| HELI | PT Jaya Trishindo Tbk | Pengembangan | Transportasi & Logistik | Transportasi | Maskapai Penerbangan | Maskapai Penerbangan | K111 | K111 | AGREE |
| HERO | PT DFI Retail Nusantara Tbk | Utama | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Supermarket | D113 | D113 | AGREE |
| HEXA | Hexindo Adiperkasa Tbk | Utama | Perindustrian | Barang Perindustrian | Mesin | Mesin Konstruksi & Kendaraan Berat | C141 | C141 | AGREE |
| HGII | PT Hero Global Investment Tbk | Pengembangan | Infrastruktur | Utilitas | Utilitas Listrik | Utilitas Listrik | J411 | J411 | AGREE |
| HILL | PT Hillcon Tbk | Pemantauan Khusus | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| HITS | Humpuss Intermoda Transportasi Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| HKMU | PT HK Metals Utama Tbk | Pemantauan Khusus | Barang Baku | Barang Baku | Logam & Mineral | Alumunium | UNMATCHED | B141 | ROUTE3_UNMAPPED |
| HMSP | HM Sampoerna Tbk | Utama | Barang Konsumen Primer | Rokok | Rokok | Rokok | D311 | D311 | AGREE |
| HOKI | PT Buyung Poetra Sembada Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| HOME | Hotel Mandarine Regency Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| HOMI | PT Grand House Mulia Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| HOPE | PT Harapan Duta Pertiwi Tbk. | Pengembangan | Perindustrian | Barang Perindustrian | Mesin | Mesin Konstruksi & Kendaraan Berat | C141 | C141 | AGREE |
| HOTL | Saraswati Griya Lestari Tbk | Pemantauan Khusus | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| HRME | PT Menteng Heritage Realty Tbk. | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| HRTA | PT Hartadinata Abadi Tbk | Utama | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Pakaian, Aksesoris, & Tas | E411 | E411 | AGREE |
| HRUM | Harum Energy Tbk | Utama | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | A121 | DISAGREE |
| HUMI | PT Humpuss Maritim Internasional Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| HYGN | PT Ecocare Indo Pasifik Tbk. | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Komersial | Jasa Pengelolaan Lingkungan & Sarana | C222 | C222 | AGREE |
| IATA | PT Karya Pacific Energy Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| IBFN | PT Intan Baru Prana Tbk | Pemantauan Khusus | Perindustrian | Barang Perindustrian | Mesin | Mesin Konstruksi & Kendaraan Berat | C141 | C141 | AGREE |
| IBOS | PT Indo Boga Sukses Tbk | Akselerasi | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D232 | DISAGREE |
| IBST | Inti Bangun Sejahtera Tbk | Utama | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| ICBP | Indofood CBP Sukses Makmur Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| ICON | Island Concepts Indonesia Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Komersial | Jasa Pendukung Bisnis | C224 | C224 | AGREE |
| IDEA | PT Idea Indonesia Akademi Tbk | Akselerasi | Barang Konsumen Non-Primer | Jasa Konsumen | Pendidikan & Jasa Penunjang | Jasa Pendidikan | E521 | E521 | AGREE |
| IDPR | PT Indonesia Pondasi Raya Tbk. | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| IFII | PT Indonesia Fibreboard Industry Tbk | Pengembangan | Barang Baku | Barang Baku | Perhutanan & Kertas | Kayu | B151 | B151 | AGREE |
| IFSH | PT Ifishdeco Tbk. | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| IGAR | Champion Pacific Indonesia Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| IIKP | Inti Agri Resources Tbk | Pengembangan | Barang Konsumen Non-Primer | Barang Rekreasi | Peralatan Olah Raga & Barang Hobi | Peralatan Olah Raga & Barang Hobi | E321 | E321 | AGREE |
| IKAI | Intikeramik Alamasri Industri Tbk | Utama | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| IKAN | PT Era Mandiri Cemerlang Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| IKBI | Sumi Indo Kabel Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Kelistrikan | Komponen & Peralatan Kelistrikan | C131 | C131 | AGREE |
| IKPM | PT Ikapharmindo Putramas Tbk. | Pengembangan | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| IMAS | Indomobil Sukses Internasional Tbk | Utama | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Otomotif | E745 | E745 | AGREE |
| IMJS | PT Indomobil Multi Jasa Tbk. | Pengembangan | Transportasi & Logistik | Transportasi | Pengangkutan Darat Penumpang | Transportasi Jalanan | K132 | K132 | AGREE |
| IMPC | PT Impack Pratama Industri Tbk | Utama | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| INAF | Indofarma Tbk. | Pemantauan Khusus | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| INAI | Indal Aluminium Industry Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Alumunium | UNMATCHED | B141 | ROUTE3_UNMAPPED |
| INCF | PT Indo Komoditi Korpora Tbk | Pengembangan | Barang Baku | Barang Baku | Perhutanan & Kertas | Produk Hutan Lainnya | B153 |  | NOT_IN_ROUTE1 |
| INCI | Intanwijaya Internasional Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| INCO | Vale Indonesia Tbk | Utama | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| INDF | Indofood Sukses Makmur Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| INDO | PT Royalindo Investa Wijaya Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Jasa Real Estat | H112 | H112 | AGREE |
| INDR | PT Indo-Rama Synthetics Tbk | Pengembangan | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Tekstil | E413 | E413 | AGREE |
| INDS | Indospring Tbk | Pengembangan | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Suku Cadang Otomotif | E111 | E111 | AGREE |
| INDX | Tanah Laut Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Profesional | Jasa Penelitian & Konsultasi | C232 | C232 | AGREE |
| INDY | Indika Energy Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| INET | PT Sinergi Inti Andalan Prima Tbk. | Pengembangan | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi | Jasa Telekomunikasi Kabel | J311 | J311 | AGREE |
| INKP | Indah Kiat Pulp & Paper Tbk | Utama | Barang Baku | Barang Baku | Perhutanan & Kertas | Kertas | B152 | B152 | AGREE |
| INOV | PT Inocycle Technology Group Tbk. | Pengembangan | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Tekstil | E413 | E413 | AGREE |
| INPC | Bank Artha Graha Internasional Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| INPP | Indonesian Paradise Property Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| INPS | PT Indah Prakasa Sentosa Tbk. | Pemantauan Khusus | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| INRU | Toba Pulp Lestari Tbk | Pengembangan | Barang Baku | Barang Baku | Perhutanan & Kertas | Kertas | B152 |  | NOT_IN_ROUTE1 |
| INTA | Intraco Penta Tbk | Pemantauan Khusus | Perindustrian | Barang Perindustrian | Mesin | Mesin Konstruksi & Kendaraan Berat | C141 | C141 | AGREE |
| INTD | Inter-Delta Tbk | Pengembangan | Barang Baku | Barang Baku | Perhutanan & Kertas | Kertas | B152 | B152 | AGREE |
| INTP | Indocement Tunggal Prakarsa Tbk | Utama | Barang Baku | Barang Baku | Material Konstruksi | Material Konstruksi | B121 | B121 | AGREE |
| IOTF | PT Sumber Sinergi Makmur Tbk | Pengembangan | Teknologi | Perangkat Keras & Peralatan Teknologi | Perangkat, Instrumen & Komponen Elektronik | Perangkat & Instrumen Elektronik | I231 | I231 | AGREE |
| IPAC | PT Era Graharealty Tbk | Akselerasi | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| IPCC | PT Indonesia Kendaraan Terminal Tbk. | Utama | Infrastruktur | Infrastruktur Transportasi | Operator Infrastruktur Transportasi | Operator Pelabuhan | J113 | J113 | AGREE |
| IPCM | PT Jasa Armada Indonesia Tbk. | Utama | Infrastruktur | Infrastruktur Transportasi | Operator Infrastruktur Transportasi | Operator Pelabuhan | J113 | J113 | AGREE |
| IPOL | Indopoly Swakarsa Industry Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| IPPE | PT Indo Pureco Pratama Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| IPTV | PT MNC Vision Networks Tbk. | Utama | Barang Konsumen Non-Primer | Media & Hiburan | Media | Penyiaran Berbayar | E613 | E613 | AGREE |
| IRRA | PT Itama Ranoraya Tbk. | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Peralatan & Perlengkapan Kesehatan | Penyedia & Distribusi Perlengkapan Kesehatan | F112 | F111 | DISAGREE |
| IRSX | PT Folago Global Nusantara Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Perangkat Lunak | Perangkat Lunak | I131 | I131 | AGREE |
| ISAP | PT Isra Presisi Indonesia Tbk | Akselerasi | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Suku Cadang Otomotif | E111 | E111 | AGREE |
| ISAT | PT Indosat Tbk | Utama | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| ISEA | PT Indo American Seafoods Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| ISSP | PT Steel Pipe Industry of Indonesia Tbk | Utama | Barang Baku | Barang Baku | Logam & Mineral | Baja & Besi | B144 | B144 | AGREE |
| ITIC | PT Indonesian Tobacco Tbk. | Pengembangan | Barang Konsumen Primer | Rokok | Rokok | Rokok | D311 | D311 | AGREE |
| ITMA | SUMBER ENERGI ANDALAN Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 |  | NOT_IN_ROUTE1 |
| ITMG | Indo Tambangraya Megah Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| JARR | PT Jhonlin Agro Raya Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| JAST | PT Jasnita Telekomindo Tbk.  | Pengembangan | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi | Jasa Telekomunikasi Kabel | J311 | J311 | AGREE |
| JATI | PT Informasi Teknologi Indonesia Tbk. | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| JAWA | Jaya Agra Wattie Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| JAYA | PT Armada Berjaya Trans Tbk. | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| JECC | Jembo Cable Company Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Kelistrikan | Komponen & Peralatan Kelistrikan | C131 | C131 | AGREE |
| JECX | PT Nitrasanata Dharma Tbk | Utama | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| JELI | PT Niramas Utama Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| JGLE | PT Graha Andrasentra Propertindo Tbk. | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| JIHD | Jakarta International Hotels & Development Tbk | Utama | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| JKON | Jaya Konstruksi Manggala Pratama Tbk | Utama | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| JMAS | PT Asuransi Jiwa Syariah Jasa Mitra Abadi Tbk | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Jiwa | G413 | G413 | AGREE |
| JPFA | JAPFA Comfeed Indonesia Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| JRPT | Jaya Real Property Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| JSKY | PT Sky Energy Indonesia Tbk. | Pemantauan Khusus | Energi | Energi Alternatif | Peralatan Energi Alternatif | Peralatan Energi Alternatif | A211 | A211 | AGREE |
| JSMR | PT Jasa Marga Tbk | Utama | Infrastruktur | Infrastruktur Transportasi | Operator Infrastruktur Transportasi | Operator Jalan Tol & Rel | J112 | J112 | AGREE |
| JSPT | Jakarta Setiabudi Internasional Tbk | Utama | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| JTPE | Jasuindo Tiga Perkasa Tbk | Utama | Perindustrian | Jasa Perindustrian | Jasa Komersial | Percetakan Komersial | C221 | C221 | AGREE |
| KAEF | PT Kimia Farma (Persero) Tbk | Pengembangan | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| KAQI | PT Jantra Grupo Indonesia Tbk | Pengembangan | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Suku Cadang Otomotif | E111 | E111 | AGREE |
| KARW | Meratus Jasa Prima Tbk | Pemantauan Khusus | Infrastruktur | Infrastruktur Transportasi | Operator Infrastruktur Transportasi | Operator Pelabuhan | J113 | J113 | AGREE |
| KAYU | PT Darmi Bersaudara Tbk. | Pemantauan Khusus | Barang Baku | Barang Baku | Perhutanan & Kertas | Kayu | B151 | B151 | AGREE |
| KBAG | PT Karya Bersama Anugerah Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| KBLI | KMI Wire and Cable Tbk | Utama | Perindustrian | Barang Perindustrian | Kelistrikan | Komponen & Peralatan Kelistrikan | C131 | C131 | AGREE |
| KBLM | Kabelindo Murni Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Kelistrikan | Komponen & Peralatan Kelistrikan | C131 | C131 | AGREE |
| KBLV | First Media Tbk | Pengembangan | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi | Jasa Telekomunikasi Kabel | J311 | J311 | AGREE |
| KBRI | Kertas Basuki Rachmat Indonesia Tbk | Pemantauan Khusus | Barang Baku | Barang Baku | Perhutanan & Kertas | Kertas | B152 | B152 | AGREE |
| KDSI | Kedawung Setia Industrial Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| KDTN | PT Puri Sentul Permai Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| KEEN | PT Kencana Energi Lestari Tbk.  | Utama | Infrastruktur | Utilitas | Utilitas Listrik | Utilitas Listrik | J411 | J411 | AGREE |
| KEJU | PT Mulia Boga Raya Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Produk Susu Olahan | D221 | D221 | AGREE |
| KETR | PT Ketrosden Triasmitra Tbk | Pengembangan | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi | Jasa Telekomunikasi Kabel | J311 |  | ROUTE1_NO_CODE |
| KIAS | Keramika Indonesia Assosiasi Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 |  | NOT_IN_ROUTE1 |
| KICI | Kedaung Indah Can Tbk | Pengembangan | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Perlengkapan Rumah Tangga | E213 | E213 | AGREE |
| KIJA | Kawasan Industri Jababeka Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| KING | PT Hoffmen Cleanindo Tbk | Akselerasi | Perindustrian | Jasa Perindustrian | Jasa Profesional | Jasa Personalia | C231 | C231 | AGREE |
| KINO | PT Kino Indonesia Tbk | Pengembangan | Barang Konsumen Primer | Produk Rumah Tangga Tidak Tahan Lama | Produk Perawatan Tubuh | Produk Perawatan Tubuh | D421 | D421 | AGREE |
| KIOS | PT Kioson Komersial Indonesia Tbk. | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| KJEN | PT Krida Jaringan Nusantara Tbk. | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| KKES | PT Kusuma Kemindo Sentosa Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| KKGI | Resource Alam Indonesia Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| KLAS | PT Pelayaran Kurnia Lautan Semesta Tbk | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| KLBF | Kalbe Farma Tbk | Utama | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| KLIN | PT Klinko Karya Imaji Tbk | Akselerasi | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Barang Rumah Tangga | E743 | E743 | AGREE |
| KMDS | PT Kurniamitra Duta Sentosa Tbk. | Pengembangan | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Ritel & Distributor Makanan | D112 | D112 | AGREE |
| KMTR | PT Kirana Megatara Tbk. | Pengembangan | Barang Baku | Barang Baku | Perhutanan & Kertas | Produk Hutan Lainnya | B153 | B153 | AGREE |
| KOBX | Kobexindo Tractors Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Mesin | Mesin Konstruksi & Kendaraan Berat | C141 | C141 | AGREE |
| KOCI | PT Kokoh Exa Nusantara | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| KOIN | Kokoh Inti Arebama Tbk | Pemantauan Khusus | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| KOKA | PT Koka Indonesia Tbk. | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| KONI | Perdana Bangun Pusaka Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Komersial | Peralatan Kantor | C223 | C223 | AGREE |
| KOPI | PT Mitra Energi Persada Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| KOTA | PT DMS Propertindo Tbk. | Utama | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| KPIG | MNC Tourism Indonesia Tbk | Utama | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| KRAS | Krakatau Steel (Persero) Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Baja & Besi | B144 | B144 | AGREE |
| KREN | PT Quantum Clovera Investama Tbk. | Utama | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| KRYA | PT Bangun Karya Perkasa Jaya Tbk | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| KSIX | PT Kentanix Supra International Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| KUAS | PT Ace Oldfields Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| LABA | PT Green Power Group Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Mesin | Mesin & Komponen Perindustrian | C143 | C143 | AGREE |
| LABS | PT UBC Medical Indonesia Tbk | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Peralatan & Perlengkapan Kesehatan | Penyedia & Distribusi Perlengkapan Kesehatan | F112 | F112 | AGREE |
| LAJU | PT Jasa Berdikari Logistics Tbk | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| LAND | PT Trimitra Propertindo Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| LAPD | PT JSI Sinergi Internasional Tbk | Pemantauan Khusus | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Supermarket | D113 | D113 | AGREE |
| LCKM | PT LCK Global Kedaton Tbk | Pemantauan Khusus | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| LEAD | PT Logindo Samudramakmur Tbk. | Pengembangan | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| LFLO | PT Imago Mulia Persada Tbk | Akselerasi | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Produsen Furnitur Rumah | E211 | E211 | AGREE |
| LIFE | PT MSIG Life Insurance Indonesia Tbk. | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Jiwa | G413 | G413 | AGREE |
| LINK | PT Link Net Tbk. | Pengembangan | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi | Jasa Telekomunikasi Kabel | J311 | J311 | AGREE |
| LION | Lion Metal Works Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Komersial | Peralatan Kantor | C223 | C223 | AGREE |
| LIVE | PT Homeco Victoria Makmur Tbk | Pengembangan | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Perlengkapan Rumah Tangga | E213 | E213 | AGREE |
| LMAX | PT Lupromax Pelumas Indonesia Tbk. | Akselerasi | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Suku Cadang Otomotif | E111 | E111 | AGREE |
| LMPI | Langgeng Makmur Industri Tbk | Pengembangan | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Perlengkapan Rumah Tangga | E213 | E213 | AGREE |
| LMSH | Lionmesh Prima Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Baja & Besi | B144 | B144 | AGREE |
| LOPI | PT Logisticsplus International Tbk | Akselerasi | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| LPCK | Lippo Cikarang Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| LPGI | Lippo General Insurance Tbk | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| LPIN | Multi Prima Sejahtera Tbk | Pengembangan | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Suku Cadang Otomotif | E111 | E111 | AGREE |
| LPKR | Lippo Karawaci Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| LPLI | Star Pacific Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| LPPF | PT MDS Retailing Tbk | Utama | Barang Konsumen Non-Primer | Perdagangan Ritel | Department Store | Department Store | E731 | E731 | AGREE |
| LPPS | PT Lenox Pasifik Investama Tbk | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Investasi | G512 | G512 | AGREE |
| LRNA | PT Eka Sari Lorena Transport Tbk. | Pengembangan | Transportasi & Logistik | Transportasi | Pengangkutan Darat Penumpang | Transportasi Jalanan | K132 | K132 | AGREE |
| LSIP | PP London Sumatra Indonesia Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| LTLS | PT Lautan Luas Tbk | Utama | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| LUCK | PT Sentral Mitra Informatika Tbk. | Pengembangan | Teknologi | Perangkat Keras & Peralatan Teknologi | Perangkat Komputer | Perangkat Komputer | I221 | I221 | AGREE |
| LUCY | PT Lima Dua Lima Tiga Tbk | Akselerasi | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Rumah Makan | E515 | E515 | AGREE |
| MAGP | Multi Agro Gemilang Plantation Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| MAHA | PT Mandiri Herindo Adiperkasa Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| MAIN | Malindo Feedmill Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| MANG | PT Manggung Polahraya Tbk | Akselerasi | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| MAPA | PT Map Aktif Adiperkasa Tbk | Utama | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Pakaian & Tekstil | E741 | E741 | AGREE |
| MAPB | PT Map Boga Adiperkasa Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Rumah Makan | E515 | E515 | AGREE |
| MAPI | PT Mitra Adiperkasa Tbk | Utama | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Pakaian & Tekstil | E741 | E741 | AGREE |
| MARI | PT Mahaka Radio Integra Tbk. | Pemantauan Khusus | Barang Konsumen Non-Primer | Media & Hiburan | Media | Penyiaran | E612 | E612 | AGREE |
| MARK | PT Mark Dynamics Indonesia Tbk. | Utama | Perindustrian | Barang Perindustrian | Mesin | Mesin & Komponen Perindustrian | C143 | C143 | AGREE |
| MASB | PT Bank Multiarta Sentosa Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| MAXI | PT Maxindo Karya Anugerah Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| MAYA | PT Bank Mayapada Internasional Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| MBAP | PT Mitrabara Adiperdana Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| MBMA | PT Merdeka Battery Materials Tbk | Utama | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| MBSS | Mitrabahtera Segara Sejati Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| MBTO | Martina Berto Tbk | Pengembangan | Barang Konsumen Primer | Produk Rumah Tangga Tidak Tahan Lama | Produk Perawatan Tubuh | Produk Perawatan Tubuh | D421 | D421 | AGREE |
| MCAS | PT M Cash Integrasi Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| MCOL | PT Prima Andalan Mandiri Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| MCOR | PT Bank China Construction Bank Indonesia Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| MDIA | PT Intermedia Capital Tbk. | Pengembangan | Barang Konsumen Non-Primer | Media & Hiburan | Media | Penyiaran | E612 | E612 | AGREE |
| MDIY | PT Daya Intiguna Yasa Tbk | Utama | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Barang Rumah Tangga | E743 | E743 | AGREE |
| MDKA | PT Merdeka Copper Gold Tbk. | Utama | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| MDKI | PT Emdeki Utama Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| MDLA | PT Medela Potentia Tbk | Utama | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| MDLN | PT Modernland Realty Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| MDRN | Modern Internasional Tbk | Pemantauan Khusus | Perindustrian | Jasa Perindustrian | Jasa Komersial | Peralatan Kantor | C223 | C223 | AGREE |
| MEDC | PT Medco Energi Internasional Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Produksi & Penyulingan Minyak & Gas | A111 | A111 | AGREE |
| MEDS | PT Hetzer Medical Indonesia Tbk | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Peralatan & Perlengkapan Kesehatan | Penyedia & Distribusi Perlengkapan Kesehatan | F112 | F112 | AGREE |
| MEGA | Bank Mega Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| MEJA | PT Harta Djaya Karya Tbk | Akselerasi | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Produsen Furnitur Rumah | E211 | E211 | AGREE |
| MENN | PT Menn Teknologi Indonesia Tbk. | Pemantauan Khusus | Teknologi | Perangkat Keras & Peralatan Teknologi | Perangkat, Instrumen & Komponen Elektronik | Perangkat & Instrumen Elektronik | I231 | I231 | AGREE |
| MERI | PT Merry Riana Edukasi Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pendidikan & Jasa Penunjang | Jasa Pendidikan | E521 | E521 | AGREE |
| MERK | Merck Tbk | Utama | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| META | Nusantara Infrastructure Tbk | Pengembangan | Infrastruktur | Infrastruktur Transportasi | Operator Infrastruktur Transportasi | Operator Jalan Tol & Rel | J112 | J112 | AGREE |
| MFMI | Multifiling Mitra Indonesia Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Komersial | Jasa Pendukung Bisnis | C224 | C224 | AGREE |
| MGLV | PT NexAI Digital Infrastruktur Tbk | Akselerasi | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Produsen Furnitur Rumah | E211 | E211 | AGREE |
| MGNA | PT Magna Investama Mandiri Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | G512 | DISAGREE |
| MGRO | PT Mahkota Group Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| MHKI | PT Multi Hanna Kreasindo Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Komersial | Jasa Pengelolaan Lingkungan & Sarana | C222 | C222 | AGREE |
| MICE | Multi Indocitra Tbk | Pengembangan | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Perlengkapan Rumah Tangga | E213 | E213 | AGREE |
| MIDI | Midi Utama Indonesia Tbk | Utama | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Supermarket | D113 | D113 | AGREE |
| MIKA | PT Mitra Keluarga Karyasehat Tbk. | Utama | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| MINA | PT Sanurhasta Mitra Tbk. | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| MINE | PT Sinar Terang Mandiri Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| MIRA | Mitra International Resources Tbk | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| MITI | Mitra Investindo Tbk | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| MKAP | PT Multikarya Asia Pasifik Raya Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| MKNT | PT Remitra Global International Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Distributor Barang Konsumen | Distributor Barang Konsumen | E711 | E711 | AGREE |
| MKPI | Metropolitan Kentjana Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| MKTR | PT Menthobi Karyatama Raya Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| MLBI | Multi Bintang Indonesia Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Minuman | Minuman Keras | D211 | D211 | AGREE |
| MLIA | Mulia Industrindo Tbk | Utama | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| MLPL | Multipolar Tbk | Utama | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Supermarket | D113 | C311 | DISAGREE |
| MLPT | PT Multipolar Technology Tbk. | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Jasa & Konsultan TI | Jasa & Konsultan TI | I121 | I121 | AGREE |
| MMIX | PT Multi Medika Internasional Tbk | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Peralatan & Perlengkapan Kesehatan | Penyedia & Distribusi Perlengkapan Kesehatan | F112 | F112 | AGREE |
| MMLP | PT Mega Manunggal Property Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| MNCN | Media Nusantara Citra Tbk | Utama | Barang Konsumen Non-Primer | Media & Hiburan | Media | Penyiaran | E612 | E612 | AGREE |
| MOLI | PT Madusari Murni Indah Tbk. | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| MORA | PT Ekamas Mora Republik Tbk | Utama | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi | Jasa Telekomunikasi Kabel | J311 | J311 | AGREE |
| MPIX | PT Mitra Pedagang Indonesia Tbk. | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| MPMX | PT Mitra Pinasthika Mustika Tbk. | Utama | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Otomotif | E745 | E745 | AGREE |
| MPOW | PT Megapower Makmur Tbk. | Pengembangan | Infrastruktur | Utilitas | Utilitas Listrik | Utilitas Listrik | J411 | J411 | AGREE |
| MPPA | Matahari Putra Prima Tbk | Pengembangan | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Supermarket | D113 | D113 | AGREE |
| MPRO | PT Maha Properti Indonesia Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| MPXL | PT MPX Logistics International Tbk | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| MRAT | Mustika Ratu Tbk | Pengembangan | Barang Konsumen Primer | Produk Rumah Tangga Tidak Tahan Lama | Produk Perawatan Tubuh | Produk Perawatan Tubuh | D421 | D421 | AGREE |
| MREI | Maskapai Reasuransi Indonesia Tbk | Pengembangan | Keuangan | Asuransi | Asuransi | Reasuransi | G414 | G414 | AGREE |
| MSIE | PT Multisarana Intan Eduka Tbk | Akselerasi | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| MSIN | PT MNC Digital Entertainment Tbk | Utama | Barang Konsumen Non-Primer | Media & Hiburan | Hiburan & Film | Hiburan & Film | E621 | E621 | AGREE |
| MSJA | PT Multi Spunindo Jaya Tbk. | Pengembangan | Barang Konsumen Primer | Produk Rumah Tangga Tidak Tahan Lama | Produk Perawatan Tubuh | Produk Perawatan Tubuh | D421 | D421 | AGREE |
| MSKY | MNC Sky Vision Tbk | Pengembangan | Barang Konsumen Non-Primer | Media & Hiburan | Media | Penyiaran Berbayar | E613 | E613 | AGREE |
| MSTI | PT Mastersystem Infotama Tbk. | Utama | Teknologi | Perangkat Keras & Peralatan Teknologi | Peralatan Jaringan | Peralatan Jaringan | I211 | I211 | AGREE |
| MTDL | Metrodata Electronics Tbk | Utama | Teknologi | Perangkat Keras & Peralatan Teknologi | Perangkat Komputer | Perangkat Komputer | I221 | I221 | AGREE |
| MTEL | PT Dayamitra Telekomunikasi Tbk | Utama | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| MTFN | Capitalinc Investment Tbk | Pemantauan Khusus | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| MTLA | Metropolitan Land Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| MTMH | PT Murni Sadar Tbk | Utama | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| MTPS | PT Meta Epsi Tbk. | Pemantauan Khusus | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| MTSM | Metro Realty Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| MTWI | PT Malacca Trust Wuwungan Insurance Tbk. | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| MUTU | PT Mutuagung Lestari Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Profesional | Jasa Penelitian & Konsultasi | C232 | C232 | AGREE |
| MYOH | Samindo Resources Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| MYOR | Mayora Indah Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| MYTX | PT Asia Pacific Investama Tbk. | Pemantauan Khusus | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Tekstil | E413 | E413 | AGREE |
| NAIK | PT Adiwarna Anugerah Abadi Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Perdagangan Aneka Barang Perindustrian | Perdagangan Aneka Barang Perindustrian | C211 | C211 | AGREE |
| NANO | PT Nanotech Indonesia Global Tbk | Akselerasi | Barang Konsumen Primer | Produk Rumah Tangga Tidak Tahan Lama | Produk Perawatan Tubuh | Produk Perawatan Tubuh | D421 | D421 | AGREE |
| NASA | PT Andalan Perkasa Abadi Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| NASI | PT Wahana Inti Makmur Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| NATO | PT Olympus Strategic Indonesia Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| NAYZ | PT Hassana Boga Sejahtera Tbk | Akselerasi | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| NCKL | PT Trimegah Bangun Persada Tbk. | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| NELY | Pelayaran Nelly Dwi Putri Tbk | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| NEST | PT Esta Indonesia Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| NETV | PT MDTV Media Technologies Tbk | Pengembangan | Barang Konsumen Non-Primer | Media & Hiburan | Media | Penyiaran | E612 | E612 | AGREE |
| NFCX | PT NFC Indonesia Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| NICE | PT Adhi Kartiko Pratama Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| NICK | PT Charnic Capital Tbk. | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Investasi | G512 | G512 | AGREE |
| NICL | PT PAM Mineral Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| NIKL | Pelat Timah Nusantara Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| NINE | PT Techno9 Indonesia Tbk | Akselerasi | Teknologi | Perangkat Keras & Peralatan Teknologi | Perangkat Komputer | Perangkat Komputer | I221 | I221 | AGREE |
| NIRO | City Retail Developments Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| NISP | PT Bank OCBC NISP Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| NOBU | PT Bank Nationalnobu Tbk. | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| NPGF | PT Nusa Palapa Gemilang Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Pertanian | B112 | B112 | AGREE |
| NRCA | PT Nusa Raya Cipta Tbk. | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| NSSS | PT Nusantara Sawit Sejahtera Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| NTBK | PT Nusatama Berkah Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Mesin | Mesin Konstruksi & Kendaraan Berat | C141 | C141 | AGREE |
| NUSA | PT Sinergi Megah Internusa Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| NZIA | PT Nusantara Almazia, Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| OASA | PT Maharaksa Biru Energi Tbk | Pengembangan | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| OBAT | PT Brigit Biofarmaka Teknologi Tbk | Pengembangan | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| OBMD | PT OBM Drilchem Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Khusus | B113 | B113 | AGREE |
| OCAP | ONIX CAPITAL Tbk | Pemantauan Khusus | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| OILS | PT Indo Oil Perkasa Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| OKAS | Ancora Indonesia Resources Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B113 | DISAGREE |
| OLIV | PT Atlas Nexus Group Tbk | Akselerasi | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Produsen Furnitur Rumah | E211 | E211 | AGREE |
| OMED | PT Jayamas Medica Industri Tbk | Utama | Kesehatan | Jasa & Peralatan Kesehatan | Peralatan & Perlengkapan Kesehatan | Penyedia & Distribusi Perlengkapan Kesehatan | F112 | F112 | AGREE |
| OMRE | Indonesia Prima Property Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| OPMS | PT Optima Prima Metal Sinergi Tbk. | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Baja & Besi | B144 | B144 | AGREE |
| PACK | PT Abadi Nusantara Hijau Investama Tbk | Akselerasi | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B131 | DISAGREE |
| PADA | PT Personel Alih Daya Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Profesional | Jasa Personalia | C231 | C231 | AGREE |
| PADI | Minna Padi Investama Sekuritas Tbk | Utama | Keuangan | Jasa Investasi | Jasa Investasi | Bank Investasi & Perantara Perdagangan | G312 | G312 | AGREE |
| PALM | PT Provident Investasi Bersama Tbk | Utama | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Investasi | G512 | D232 | DISAGREE |
| PAMG | PT Bima Sakti Pertiwi Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| PANI | PT Pantai Indah Kapuk Dua Tbk. | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| PANR | Panorama Sentrawisata Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Agen Perjalanan | E513 | E513 | AGREE |
| PANS | Panin Sekuritas Tbk | Utama | Keuangan | Jasa Investasi | Jasa Investasi | Bank Investasi & Perantara Perdagangan | G312 | G312 | AGREE |
| PART | PT Cipta Perdana Lancar Tbk | Pengembangan | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Suku Cadang Otomotif | E111 | E111 | AGREE |
| PBID | PT Panca Budi Idaman Tbk | Utama | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| PBRX | Pan Brothers Tbk | Utama | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Pakaian, Aksesoris, & Tas | E411 | E411 | AGREE |
| PBSA | PT Paramita Bangun Sarana Tbk | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| PCAR | PT Prima Cakrawala Abadi Tbk | Pengembangan | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Ritel & Distributor Makanan | D112 | D112 | AGREE |
| PDES | Destinasi Tirta Nusantara Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Agen Perjalanan | E513 | E513 | AGREE |
| PDPP | PT Primadaya Plastisindo Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| PEGE | PT Panca Global Kapital Tbk. | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| PEHA | PT Phapros Tbk | Pengembangan | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| PEVE | PT Penta Valent Tbk | Pengembangan | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| PGAS | PT Perusahaan Gas Negara (Persero) Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| PGEO | PT Pertamina Geothermal Energy Tbk | Utama | Infrastruktur | Utilitas | Utilitas Listrik | Utilitas Listrik | J411 | J411 | AGREE |
| PGJO | PT Bahtera Bumi Raya Tbk | Akselerasi | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| PGLI | Pembangunan Graha Lestari Indah Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Rumah Makan | E515 | E515 | AGREE |
| PGUN | PT Pradiksi Gunatama Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| PICO | Pelangi Indah Canindo Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| PIPA | PT Oxala Energy International Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| PJAA | Pembangunan Jaya Ancol Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Fasilitas Rekreasi & Olah Raga | E514 | E514 | AGREE |
| PJHB | PT Pelayaran Jaya Hidup Baru Tbk | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| PKPK | Paragon Karya Perkasa Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| PLAN | PT Planet Properindo Jaya Tbk | Akselerasi | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| PLIN | Plaza Indonesia Realty Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| PMJS | PT Putra Mandiri Jembar Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Otomotif | E745 | E745 | AGREE |
| PMMP | PT Panca Mitra Multiperdana Tbk. | Pemantauan Khusus | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| PMUI | PT Prima Multi Usaha Indonesia Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Distributor Barang Konsumen | Distributor Barang Konsumen | E711 | E711 | AGREE |
| PNBN | Bank Pan Indonesia Tbk | Utama | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| PNBS | PT Bank Panin Dubai Syariah Tbk. | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| PNGO | PT AEP Pinago Plantations Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| PNIN | Paninvest Tbk | Utama | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| PNLF | Panin Financial Tbk | Utama | Keuangan | Asuransi | Asuransi | Asuransi Jiwa | G413 | G413 | AGREE |
| PNSE | Pudjiadi & Sons Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| POLA | PT Pool Advista Finance Tbk. | Pengembangan | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| POLI | PT Pollux Hotels Group Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| POLL | PT Pollux Properties Indonesia Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| POLU | PT Golden Flower Tbk. | Pengembangan | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Pakaian, Aksesoris, & Tas | E411 | E411 | AGREE |
| POLY | Asia Pacific Fibers Tbk | Pemantauan Khusus | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Tekstil | E413 | E413 | AGREE |
| POOL | Pool Advista Indonesia Tbk | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| PORT | PT Nusantara Pelabuhan Handal Tbk. | Utama | Infrastruktur | Infrastruktur Transportasi | Operator Infrastruktur Transportasi | Operator Pelabuhan | J113 | J113 | AGREE |
| POSA | PT Bliss Properti Indonesia Tbk. | Pemantauan Khusus | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| POWR | PT Cikarang Listrindo Tbk. | Utama | Infrastruktur | Utilitas | Utilitas Listrik | Utilitas Listrik | J411 | J411 | AGREE |
| PPGL | PT Prima Globalindo Logistik Tbk. | Akselerasi | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| PPRE | PT PP Presisi Tbk. | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| PPRI | PT Paperocks Indonesia Tbk. | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| PPRO | PT PP Properti Tbk. | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| PRAY | PT Famon Awal Bros Sedaya Tbk | Utama | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| PRDA | PT Prodia Widyahusada Tbk. | Utama | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| PRDL | PT Prodia Diagnostic Line Tbk | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Peralatan & Perlengkapan Kesehatan | Penyedia & Distribusi Perlengkapan Kesehatan | F112 | F112 | AGREE |
| PRIM | PT Royal Prima Tbk. | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| PSAB | J RESOURCES ASIA PASIFIK Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Emas | B143 | B143 | AGREE |
| PSAT | PT Pancaran Samudera Transport Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| PSDN | Prasidha Aneka Niaga Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| PSGO | PT Palma Serasih Tbk. | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| PSKT | PT Red Planet Indonesia Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| PSSI | PT IMC Pelita Logistik Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| PTBA | PT Bukit Asam (Persero) Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| PTDU | PT Djasa Ubersakti Tbk | Pemantauan Khusus | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| PTIS | Indo Straits Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| PTMP | PT Mitra Pack Tbk. | Pengembangan | Perindustrian | Barang Perindustrian | Mesin | Mesin & Komponen Perindustrian | C143 | C143 | AGREE |
| PTMR | PT Master Print Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| PTPP | PP (Persero) Tbk | Utama | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| PTPS | PT Pulau Subur Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| PTPW | PT Pratama Widya Tbk. | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| PTRO | Petrosea Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| PTSN | Sat Nusapersada Tbk | Pengembangan | Teknologi | Perangkat Keras & Peralatan Teknologi | Peralatan Jaringan | Peralatan Jaringan | I211 | I211 | AGREE |
| PTSP | Pioneerindo Gourmet International Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Rumah Makan | E515 | E515 | AGREE |
| PUDP | Pudjiadi Prestige Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| PURA | PT Putra Rajawali Kencana Tbk. | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| PURE | PT Trinitan Metals and Minerals Tbk | Pemantauan Khusus | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| PURI | PT Puri Global Sukses Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| PWON | Pakuwon Jati Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| PYFA | PT Pyridam Farma Tbk | Pengembangan | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| PZZA | PT Sarimelati Kencana Tbk. | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Rumah Makan | E515 | E515 | AGREE |
| RAAM | PT Tripar Multivision Plus Tbk. | Utama | Barang Konsumen Non-Primer | Media & Hiburan | Hiburan & Film | Hiburan & Film | E621 | E621 | AGREE |
| RAFI | PT Sari Kreasi Boga Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Rumah Makan | E515 | E515 | AGREE |
| RAJA | Rukun Raharja Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| RALS | Ramayana Lestari Sentosa Tbk | Utama | Barang Konsumen Non-Primer | Perdagangan Ritel | Department Store | Department Store | E731 | E731 | AGREE |
| RANC | Supra Boga Lestari Tbk | Pengembangan | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Supermarket | D113 | D113 | AGREE |
| RANS | PT Rans Entertainmen Indonesia Tbk | Pengembangan | Barang Konsumen Non-Primer | Media & Hiburan | Hiburan & Film | Hiburan & Film | E621 | E621 | AGREE |
| RATU | PT Raharja Energi Cepu Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Produksi & Penyulingan Minyak & Gas | A111 | A111 | AGREE |
| RBMS | Ristia Bintang Mahkotasejati Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| RCCC | PT Utama Radar Cahaya Tbk | Akselerasi | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| RDTX | Roda Vivatex Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| REAL | PT Repower Asia Indonesia Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| RELF | PT Graha Mitra Asia Tbk.  | Akselerasi | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| RELI | Reliance Sekuritas Indonesia Tbk | Pengembangan | Keuangan | Jasa Investasi | Jasa Investasi | Bank Investasi & Perantara Perdagangan | G312 | G312 | AGREE |
| RGAS | PT Kian Santang Muliatama Tbk. | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| RICY | Ricky Putra Globalindo Tbk | Pengembangan | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Pakaian, Aksesoris, & Tas | E411 | E411 | AGREE |
| RIGS | Rig Tenders Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| RIMO | PT Rimo International Lestari Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| RISE | PT Jaya Sukses Makmur Sentosa Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| RLCO | PT Abadi Lestari Indonesia Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| RMKE | PT RMK Energy Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| RMKO | PT Royaltama Mulia Kontraktorindo Tbk. | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| ROCK | PT Rockfields Properti Indonesia Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| RODA | Pikko Land Development Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| RONY | PT Aracord Nusantara Group Tbk | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| ROTI | PT Nippon Indosari Corpindo Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| RSCH | PT Charlie Hospital Semarang Tbk. | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| RSGK | PT Kedoya Adyaraya Tbk | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| RUIS | Radiant Utama Interinsco Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| RUNS | PT Global Sukses Solusi Tbk | Akselerasi | Teknologi | Perangkat Lunak & Jasa TI | Perangkat Lunak | Perangkat Lunak | I131 | I131 | AGREE |
| SAFE | Steady Safe Tbk | Pengembangan | Transportasi & Logistik | Transportasi | Pengangkutan Darat Penumpang | Transportasi Jalanan | K132 | K132 | AGREE |
| SAGE | PT Saptausaha Gemilangindah Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| SAME | Sarana Meditama Metropolitan Tbk | Utama | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| SAMF | PT Saraswanti Anugerah Makmur Tbk. | Utama | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Pertanian | B112 | B112 | AGREE |
| SAPX | PT Satria Antaran Prima Tbk. | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| SATU | PT Kota Satu Properti Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| SBMA | PT Surya Biru Murni Acetylene Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| SCCO | PT Supreme Cable Manufacturing & Commerce Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Kelistrikan | Komponen & Peralatan Kelistrikan | C131 | C131 | AGREE |
| SCMA | Surya Citra Media Tbk | Utama | Barang Konsumen Non-Primer | Media & Hiburan | Media | Penyiaran | E612 | E612 | AGREE |
| SCNP | PT Selaras Citra Nusantara Perkasa Tbk | Pengembangan | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Peralatan Rumah Tangga | E212 | E212 | AGREE |
| SCPI | PT Organon Pharma Indonesia Tbk | Pengembangan | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| SDMU | Sidomulyo Selaras Tbk | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| SDPC | Millennium Pharmacon International Tbk | Pengembangan | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Ritel & Distributor Obat-obatan | D111 | D111 | AGREE |
| SDRA | PT Bank Woori Saudara Indonesia 1906 Tbk | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| SEMA | PT Semacom Integrated Tbk | Pengembangan | Energi | Energi Alternatif | Peralatan Energi Alternatif | Peralatan Energi Alternatif | A211 | A211 | AGREE |
| SFAN | PT Surya Fajar Capital Tbk | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| SGER | PT Sumber Global Energy Tbk. | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| SGRO | PT Prime Agri Resources Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| SHID | Hotel Sahid Jaya Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| SHIP | PT Sillo Maritime Perdana Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| SICO | PT Sigma Energy Compressindo Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| SIDO | PT Industri Jamu Dan Farmasi Sido Muncul Tbk | Utama | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| SILO | PT Siloam International Hospitals Tbk. | Utama | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| SIMA | Siwani Makmur Tbk | Pemantauan Khusus | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| SIMP | Salim Ivomas Pratama Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| SINI | PT Singaraja Putra Tbk. | Pengembangan | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| SIPD | PT Sreeya Sewu Indonesia Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| SKBM | Sekar Bumi Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| SKLT | Sekar Laut Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| SKRN | PT Superkrane Mitra Utama Tbk | Utama | Perindustrian | Barang Perindustrian | Mesin | Mesin Konstruksi & Kendaraan Berat | C141 | C141 | AGREE |
| SLIS | PT Gaya Abadi Sempurna Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Elektronik | E742 | E742 | AGREE |
| SMAR | PT Sinar Mas Agro Resources and Technology Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| SMBR | PT Semen Baturaja (Persero) Tbk | Utama | Barang Baku | Barang Baku | Material Konstruksi | Material Konstruksi | B121 | B121 | AGREE |
| SMCB | PT Solusi Bangun Indonesia Tbk | Utama | Barang Baku | Barang Baku | Material Konstruksi | Material Konstruksi | B121 | B121 | AGREE |
| SMDM | Suryamas Dutamakmur Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| SMDR | Samudera Indonesia Tbk | Utama | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| SMGA | PT Sumber Mineral Global Abadi Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| SMGR | Semen Indonesia (Persero) Tbk | Utama | Barang Baku | Barang Baku | Material Konstruksi | Material Konstruksi | B121 | B121 | AGREE |
| SMIL | PT Sarana Mitra Luas Tbk | Utama | Perindustrian | Barang Perindustrian | Mesin | Mesin Konstruksi & Kendaraan Berat | C141 | C141 | AGREE |
| SMKL | PT Satyamitra Kemas Lestari Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| SMKM | PT Sumber Mas Konstruksi Tbk | Akselerasi | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| SMLE | PT Sinergi Multi Lestarindo Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| SMMA | PT Sinar Mas Multiartha Tbk | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| SMMT | GOLDEN EAGLE ENERGY Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| SMRA | PT Summarecon Agung Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| SMRU | SMR Utama Tbk | Pemantauan Khusus | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| SMSM | Selamat Sempurna Tbk | Utama | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Suku Cadang Otomotif | E111 | E111 | AGREE |
| SNLK | PT Sunter Lakeside Hotel Tbk. | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| SOCI | PT Soechi Lines Tbk.  | Pengembangan | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Penyimpanan & Distribusi Minyak & Gas | A112 | A112 | AGREE |
| SOFA | PT Solusi Environment Asia Tbk | Akselerasi | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Produsen Furnitur Rumah | E211 | E211 | AGREE |
| SOHO | PT Soho Global Health Tbk | Pengembangan | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| SOLA | PT Xolare RCR Energy Tbk | Pengembangan | Barang Baku | Barang Baku | Material Konstruksi | Material Konstruksi | B121 | B121 | AGREE |
| SONA | Sona Topas Tourism Industry Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Department Store | Department Store | E731 | E731 | AGREE |
| SOSS | PT ALSOK Indonesia Services Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Profesional | Jasa Personalia | C231 | C231 | AGREE |
| SOTS | PT Satria Mega Kencana Tbk. | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| SOUL | PT Mitra Tirta Buwana Tbk | Akselerasi | Barang Konsumen Primer | Makanan & Minuman | Minuman | Minuman Ringan | D212 | D212 | AGREE |
| SPMA | Suparma Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| SPRE | PT Soraya Berjaya Indonesia Tbk | Akselerasi | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Tekstil | E413 | E413 | AGREE |
| SPTO | PT Surya Pertiwi Tbk | Utama | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| SQMI | Wilton Makmur Indonesia Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Emas | B143 | B143 | AGREE |
| SRAJ | Sejahteraraya Anugrahjaya Tbk | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Penyedia Jasa Kesehatan | Penyedia Jasa Kesehatan | F121 | F121 | AGREE |
| SRSN | Indo Acidatama Tbk | Pengembangan | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| SRTG | PT Saratoga Investama Sedaya Tbk. | Utama | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Investasi | G512 | G512 | AGREE |
| SSIA | PT Surya Semesta Internusa Tbk | Utama | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| SSMS | PT Sawit Sumbermas Sarana Tbk.  | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| SSTM | Sunson Textile Manufacturer Tbk | Pengembangan | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Tekstil | E413 | E413 | AGREE |
| STAA | PT Sumber Tani Agung Resources Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| STAR | PT Buana Artha Anugerah Tbk. | Pengembangan | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| STRK | PT Lovina Beach Brewery Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Minuman | Minuman Keras | D211 | D211 | AGREE |
| STTP | PT Siantar Top Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| SULI | PT SLJ Global Tbk | Pengembangan | Barang Baku | Barang Baku | Perhutanan & Kertas | Kayu | B151 | B151 | AGREE |
| SUNI | PT Sunindo Pratama Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| SUPA | PT Super Bank Indonesia Tbk | Pengembangan | Keuangan | Bank | Bank | Bank | G111 | G111 | AGREE |
| SUPR | Solusi Tunas Pratama Tbk | Pengembangan | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| SURE | PT Super Energy Tbk. | Pengembangan | Energi | Minyak, Gas & Batu Bara | Minyak & Gas | Produksi & Penyulingan Minyak & Gas | A111 | A111 | AGREE |
| SURI | PT Maja Agung Latexindo Tbk. | Pengembangan | Kesehatan | Jasa & Peralatan Kesehatan | Peralatan & Perlengkapan Kesehatan | Penyedia & Distribusi Perlengkapan Kesehatan | F112 | F112 | AGREE |
| SWAT | PT Sriwahana Adityakarta Tbk. | Pemantauan Khusus | Barang Baku | Barang Baku | Perhutanan & Kertas | Kertas | B152 | B152 | AGREE |
| SWID | PT Saraswanti Indoland Development Tbk | Pengembangan | Barang Konsumen Non-Primer | Jasa Konsumen | Pariwisata & Rekreasi | Hotel, Resor & Kapal Pesiar | E512 | E512 | AGREE |
| TALF | PT Tunas Alfin Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| TAMA | PT Lancartama Sejati Tbk. | Pemantauan Khusus | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| TAMU | PT Pelayaran Tamarin Samudra Tbk. | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| TAPG | PT Triputra Agro Persada Tbk. | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| TARA | PT Agung Semesta Sejahtera Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| TAXI | Express Transindo Utama Tbk | Utama | Transportasi & Logistik | Transportasi | Pengangkutan Darat Penumpang | Transportasi Jalanan | K132 | K132 | AGREE |
| TAYS | PT Jaya Swarasa Agung Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| TBIG | PT Tower Bersama Infrastructure Tbk | Utama | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| TBLA | Tunas Baru Lampung Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| TBMS | Tembaga Mulia Semanan Tbk | Pengembangan | Barang Baku | Barang Baku | Logam & Mineral | Tembaga | B142 | B142 | AGREE |
| TCID | Mandom Indonesia Tbk | Pengembangan | Barang Konsumen Primer | Produk Rumah Tangga Tidak Tahan Lama | Produk Perawatan Tubuh | Produk Perawatan Tubuh | D421 | D421 | AGREE |
| TCPI | PT Transcoal Pacific Tbk. | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| TEBE | PT Dana Brata Luhur Tbk. | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| TECH | PT Indosterling Technomedia Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Jasa & Konsultan TI | Jasa & Konsultan TI | I121 | I121 | AGREE |
| TFAS | PT Telefast Indonesia Tbk. | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| TFCO | Tifico Fiber Indonesia Tbk | Pengembangan | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Tekstil | E413 | E413 | AGREE |
| TGKA | Tigaraksa Satria Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| TGRA | PT Terregra Asia Energy | Pemantauan Khusus | Infrastruktur | Utilitas | Utilitas Listrik | Utilitas Listrik | J411 | J411 | AGREE |
| TGUK | PT Platinum Wahab Nusantara Tbk. | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Produk Susu Olahan | D221 | D221 | AGREE |
| TIFA | KDB Tifa Finance Tbk | Pengembangan | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| TINS | PT TIMAH (Persero) Tbk | Utama | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| TIRA | Tira Austenite Tbk | Pengembangan | Perindustrian | Jasa Perindustrian | Perdagangan Aneka Barang Perindustrian | Perdagangan Aneka Barang Perindustrian | C211 | C211 | AGREE |
| TIRT | Tirta Mahakam Resources Tbk | Pemantauan Khusus | Barang Baku | Barang Baku | Perhutanan & Kertas | Kayu | B151 | B151 | AGREE |
| TKIM | Pabrik Kertas Tjiwi Kimia Tbk | Utama | Barang Baku | Barang Baku | Perhutanan & Kertas | Kertas | B152 | B152 | AGREE |
| TLDN | PT Teladan Prima Agro Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| TLKM | PT Telkom Indonesia (Persero) Tbk | Utama | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi | Jasa Telekomunikasi Terintegrasi | J312 | J312 | AGREE |
| TMAS | PT Temas Tbk. | Utama | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| TMPO | Tempo Inti Media Tbk | Pengembangan | Barang Konsumen Non-Primer | Media & Hiburan | Media | Penerbitan | E614 | E614 | AGREE |
| TNCA | PT Trimuda Nuansa Citra Tbk. | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| TOBA | PT TBS Energi Utama Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| TOOL | PT Rohartindo Nusantara Luas Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Barang Rumah Tangga | E743 | E743 | AGREE |
| TOPS | PT Totalindo Eka Persada Tbk. | Pemantauan Khusus | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| TOSK | PT Topindo Solusi Komunika Tbk. | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| TOTL | Total Bangun Persada Tbk | Utama | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| TOTO | Surya Toto Indonesia Tbk | Utama | Perindustrian | Barang Perindustrian | Produk & Perlengkapan Bangunan | Produk & Perlengkapan Bangunan | C121 | C121 | AGREE |
| TOWR | Sarana Menara Nusantara Tbk | Utama | Infrastruktur | Telekomunikasi | Jasa Telekomunikasi Nirkabel | Jasa Telekomunikasi Nirkabel | J321 | J321 | AGREE |
| TPIA | PT Chandra Asri Pacific Tbk | Utama | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| TPMA | Trans Power Marine Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Batu Bara | Distribusi Batu Bara | A122 | A122 | AGREE |
| TRAM | Trada Alam Minera Tbk. | Pengembangan | Energi | Minyak, Gas & Batu Bara | Batu Bara | Produksi Batu Bara | A121 | A121 | AGREE |
| TRGU | PT Cerestar Indonesia Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| TRIM | PT Trimegah Sekuritas Indonesia Tbk | Utama | Keuangan | Jasa Investasi | Jasa Investasi | Bank Investasi & Perantara Perdagangan | G312 | G312 | AGREE |
| TRIN | PT Perintis Triniti Properti Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| TRIO | Trikomsel Oke Tbk | Pemantauan Khusus | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Elektronik | E742 | E742 | AGREE |
| TRIS | Trisula International Tbk | Pengembangan | Barang Konsumen Non-Primer | Pakaian & Barang Mewah | Pakaian & Barang Mewah | Pakaian, Aksesoris, & Tas | E411 | E411 | AGREE |
| TRJA | PT Transkon Jaya Tbk. | Pengembangan | Transportasi & Logistik | Transportasi | Pengangkutan Darat Penumpang | Transportasi Jalanan | K132 | K132 | AGREE |
| TRON | PT Teknologi Karya Digital Nusa Tbk. | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Perangkat Lunak | Perangkat Lunak | I131 | I131 | AGREE |
| TRST | Trias Sentosa Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| TRUE | PT Triniti Dinamik Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| TRUK | PT Guna Timur Raya Tbk. | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| TRUS | Trust Finance Indonesia Tbk | Pengembangan | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| TSPC | Tempo Scan Pacific Tbk | Utama | Kesehatan | Farmasi & Riset Kesehatan | Farmasi | Farmasi | F211 | F211 | AGREE |
| TUGU | PT Asuransi Tugu Pratama Indonesia Tbk | Utama | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| TYRE | PT King Tire Indonesia Tbk. | Pengembangan | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Ban | E112 | E112 | AGREE |
| UANG | PT Pakuan Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| UCID | PT Uni-Charm Indonesia Tbk. | Utama | Barang Konsumen Primer | Produk Rumah Tangga Tidak Tahan Lama | Produk Perawatan Tubuh | Produk Perawatan Tubuh | D421 | D421 | AGREE |
| UDNG | PT Agro Bahari Nusantara Tbk | Akselerasi | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| UFOE | PT Damai Sejahtera Abadi Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Elektronik | E742 | E742 | AGREE |
| ULTJ | PT Ultrajaya Milk Industry & Trading Company Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Produk Susu Olahan | D221 | D221 | AGREE |
| UNIC | Unggul Indah Cahaya Tbk | Utama | Barang Baku | Barang Baku | Barang Kimia | Barang Kimia Dasar | B111 | B111 | AGREE |
| UNIQ | PT Ulima Nitra Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| UNSP | Bakrie Sumatera Plantations Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| UNTD | PT Terang Dunia Internusa Tbk. | Pengembangan | Barang Konsumen Non-Primer | Barang Rekreasi | Peralatan Olah Raga & Barang Hobi | Peralatan Olah Raga & Barang Hobi | E321 | E321 | AGREE |
| UNTR | United Tractors Tbk | Utama | Perindustrian | Barang Perindustrian | Mesin | Mesin Konstruksi & Kendaraan Berat | C141 | C141 | AGREE |
| UNVR | Unilever Indonesia Tbk | Utama | Barang Konsumen Primer | Produk Rumah Tangga Tidak Tahan Lama | Produk Perawatan Tubuh | Produk Perawatan Tubuh | D421 | D421 | AGREE |
| URBN | PT Urban Jakarta Propertindo Tbk. | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| UVCR | PT Trimegah Karya Pratama Tbk. | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| VAST | PT Vastland Indonesia Tbk | Pengembangan | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H111 | AGREE |
| VERN | PT Verona Indah Pictures Tbk | Pengembangan | Barang Konsumen Non-Primer | Media & Hiburan | Hiburan & Film | Hiburan & Film | E621 | E621 | AGREE |
| VICI | PT Victoria Care Indonesia Tbk | Utama | Barang Konsumen Primer | Produk Rumah Tangga Tidak Tahan Lama | Produk Perawatan Tubuh | Produk Perawatan Tubuh | D421 |  | ROUTE1_NO_CODE |
| VICO | PT Victoria Investama Tbk. | Utama | Keuangan | Perusahaan Holding & Investasi | Perusahaan Holding & Investasi | Perusahaan Holding Keuangan | G511 | G511 | AGREE |
| VINS | PT Victoria Insurance Tbk. | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| VISI | PT Satu Visi Putra Tbk. | Pengembangan | Perindustrian | Jasa Perindustrian | Jasa Komersial | Peralatan Kantor | C223 | C223 | AGREE |
| VIVA | PT Visi Media Asia Tbk | Pengembangan | Barang Konsumen Non-Primer | Media & Hiburan | Media | Penyiaran | E612 | E612 | AGREE |
| VKTR | PT VKTR Teknologi Mobilitas Tbk | Pengembangan | Barang Konsumen Non-Primer | Otomotif & Komponen Otomotif | Komponen Otomotif | Suku Cadang Otomotif | E111 | E111 | AGREE |
| VOKS | Voksel Electric Tbk | Pengembangan | Perindustrian | Barang Perindustrian | Kelistrikan | Komponen & Peralatan Kelistrikan | C131 | C131 | AGREE |
| VRNA | PT Mizuho Leasing Indonesia Tbk | Pengembangan | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| VTNY | PT Venteny Fortuna International Tbk | Pengembangan | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| WAPO | Wahana Pronatural Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Perkebunan & Tanaman Pangan | D232 | D232 | AGREE |
| WBSA | PT BSA Logistics Indonesia Tbk | Pengembangan | Transportasi & Logistik | Logistik & Pengantaran | Logistik & Pengantaran | Logistik & Pengantaran | K211 | K211 | AGREE |
| WEGE | PT Wijaya Karya Bangunan Gedung Tbk. | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| WEHA | PT WEHA Transportasi Indonesia Tbk | Pengembangan | Transportasi & Logistik | Transportasi | Pengangkutan Darat Penumpang | Transportasi Jalanan | K132 | K132 | AGREE |
| WGSH | PT Wira Global Solusi Tbk | Akselerasi | Teknologi | Perangkat Lunak & Jasa TI | Perangkat Lunak | Perangkat Lunak | I131 | I131 | AGREE |
| WICO | Wicaksana Overseas International Tbk | Pemantauan Khusus | Barang Konsumen Primer | Perdagangan Ritel Barang Primer | Perdagangan Ritel Barang Primer | Ritel & Distributor Makanan | D112 | D112 | AGREE |
| WIDI | PT Widiant Jaya Krenindo Tbk. | Akselerasi | Perindustrian | Barang Perindustrian | Mesin | Mesin Konstruksi & Kendaraan Berat | C141 | C141 | AGREE |
| WIFI | PT Solusi Sinergi Digital Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Aplikasi & Jasa Internet | Aplikasi & Jasa Internet | UNMATCHED | I111 | ROUTE3_UNMAPPED |
| WIIM | Wismilak Inti Makmur Tbk | Utama | Barang Konsumen Primer | Rokok | Rokok | Rokok | D311 | D311 | AGREE |
| WIKA | PT Wijaya Karya (Persero) Tbk | Pengembangan | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| WINE | PT Hatten Bali Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Minuman | Minuman Keras | D211 | D211 | AGREE |
| WINR | PT Winner Nusantara Jaya Tbk | Utama | Properti & Real Estat | Properti & Real Estat | Pengelola & Pengembang Real Estat | Pengembang & Operator Real Estat | H111 | H112 | DISAGREE |
| WINS | Wintermar Offshore Marine Tbk | Utama | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| WIRG | PT WIR ASIA Tbk | Pengembangan | Teknologi | Perangkat Lunak & Jasa TI | Perangkat Lunak | Perangkat Lunak | I131 | I131 | AGREE |
| WMPP | PT Widodo Makmur Perkasa Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| WMUU | PT Widodo Makmur Unggas Tbk | Pengembangan | Barang Konsumen Primer | Makanan & Minuman | Produk Makanan Pertanian | Ikan, Daging & Produk Unggas | D231 | D231 | AGREE |
| WOMF | PT Wahana Ottomitra Multiartha Tbk | Pengembangan | Keuangan | Jasa Pembiayaan | Pembiayaan Konsumen | Pembiayaan Konsumen | G211 | G211 | AGREE |
| WOOD | PT Integra Indocabinet Tbk | Utama | Barang Konsumen Non-Primer | Barang Rumah Tangga | Barang Rumah Tangga | Produsen Furnitur Rumah | E211 | E211 | AGREE |
| WOWS | PT Ginting Jaya Energi Tbk | Pengembangan | Energi | Minyak, Gas & Batu Bara | Pendukung Minyak, Gas & Batu Bara | Jasa & Perlengkapan Minyak, Gas & Batu Bara | A132 | A132 | AGREE |
| WSBP | PT Waskita Beton Precast Tbk. | Pemantauan Khusus | Barang Baku | Barang Baku | Material Konstruksi | Material Konstruksi | B121 | B121 | AGREE |
| WSKT | PT Waskita Karya (Persero) Tbk | Utama | Infrastruktur | Konstruksi Bangunan | Konstruksi Bangunan | Konstruksi Bangunan | J211 | J211 | AGREE |
| WTON | Wijaya Karya Beton | Utama | Barang Baku | Barang Baku | Material Konstruksi | Material Konstruksi | B121 | B121 | AGREE |
| YELO | PT Yelooo Integra Datanet Tbk. | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Distributor Barang Konsumen | Distributor Barang Konsumen | E711 | E522 | DISAGREE |
| YOII | PT Asuransi Digital Bersama Tbk | Pengembangan | Keuangan | Asuransi | Asuransi | Asuransi Umum | G412 | G412 | AGREE |
| YPAS | Yanaprima Hastapersada Tbk | Pengembangan | Barang Baku | Barang Baku | Wadah & Kemasan | Wadah & Kemasan | B131 | B131 | AGREE |
| YULE | Yulie Sekuritas Indonesia Tbk | Pengembangan | Keuangan | Jasa Investasi | Jasa Investasi | Bank Investasi & Perantara Perdagangan | G312 | G312 | AGREE |
| YUPI | PT Yupi Indo Jelly Gum Tbk | Utama | Barang Konsumen Primer | Makanan & Minuman | Makanan Olahan | Makanan Olahan | D222 | D222 | AGREE |
| ZATA | PT Bersama Zatta Jaya Tbk | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Pakaian & Tekstil | E741 | E741 | AGREE |
| ZBRA | PT Dosni Roha Indonesia Tbk | Pemantauan Khusus | Perindustrian | Perusahaan Holding Multi Sektor | Perusahaan Holding Multi-sektor | Perusahaan Holding Multi-sektor | C311 | C311 | AGREE |
| ZINC | PT Kapuas Prima Coal Tbk | Pemantauan Khusus | Barang Baku | Barang Baku | Logam & Mineral | Logam & Mineral Lainnya | B146 | B146 | AGREE |
| ZONE | PT Mega Perintis Tbk. | Pengembangan | Barang Konsumen Non-Primer | Perdagangan Ritel | Ritel Khusus | Ritel Pakaian & Tekstil | E741 | E741 | AGREE |
| ZYRX | PT Zyrexindo Mandiri Buana Tbk | Pengembangan | Teknologi | Perangkat Keras & Peralatan Teknologi | Perangkat Komputer | Perangkat Komputer | I221 | I221 | AGREE |
