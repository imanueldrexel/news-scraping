# IDX company → IDX-IC mapping — Route 1: IDX Stock Screener API

- **Retrieved:** 2026-11-20 (Asia/Jakarta)
- **Source:** IDX Stock Screener API `https://www.idx.co.id/support/stock-screener/api/v1/stock-screener/get` (the data behind the IDX website stock screener). Raw JSON: `raw/route1_stock-screener_api_v1_get.json` (`resultCount` = 960).
- **Listed-stock reference:** IDX Stock List export dated 2026-11-20 (`raw/route1_stock_list_20261120.xlsx`, 944 stocks, no sector column).
- **Taxonomy validated against:** `IDX-IC.csv` (SE-00010/BEI/07-2026 Lampiran 3; identical in SE-00012/BEI/10-2026).

## Coverage

| Item | Count |
|---|---|
| Screener records | 960 |
| Currently listed (IDX Stock List 2026-11-20) | 944 |
| Screener ∩ listed | 940 |
| Screener records **not** on the 944 list | 20 |
| Listed stocks **missing** from screener | 4 |
| Screener records with a valid IDX-IC code | 958 |
| Screener records with no code | 2 |
| Distinct sub-industry codes used | 104 of 130 |
| Listed stocks with a usable code in this route | 938 |

### Caveats

- **No code:** KETR, VICI. KETR is labelled `No Sector / No Subsector`; VICI still carries a pre-2021 JASICA label (`CONSUMER GOODS INDUSTRY / Cosmetics and Household`). Neither is mapped here (not guessed); Route 3 profiles give KETR = Jasa Telekomunikasi Kabel (J311) and VICI = Produk Perawatan Tubuh (D421) by name match.
- **Listed but missing from the screener:** INCF (Indo Komoditi Korpora Tbk.), INRU (Toba Pulp Lestari Tbk.), ITMA (Sumber Energi Andalan Tbk.), KIAS (Keramika Indonesia Assosiasi T). Route 3 has them (see Route 3 doc).
- **In screener but not on the current 944 list (20):** COWL, DUCK, ENVY, FREN, GOLL, GOTOM, LCGP, LMAS, MABA, MTRA, PLAS, SBAT, SKYB, SRIL, SUGI, TDPM, TELE, TOYS, TRIL, UNIT. Likely delisted/suspended/relisted codes; the `corpAction` value from the screener is shown in the table flags where present (e.g. SRIL = Delisting). They are kept in the table, flagged, not deleted.
- **Language:** the request used `lang=id` but the response names are English.
- `GOTO` (I131 Software) differs from the company-profile route (see Route 3 reconciliation); the separate MVS line `GOTOM` is I111.

## Validation against IDX-IC.csv taxonomy

- Codes not found in taxonomy: **0**; rows with empty code: **2**.
- Rows with a code whose four names all equal the taxonomy: **950** of 958.
- Rows with name-spelling variants only (code valid, sector/sub-sector/industry/sub-industry spelling differs): **8**:

| Ticker | Code | Level | Screener name | Taxonomy name |
|---|---|---|---|---|
| ALKA | B141 | subIndustry | Aluminum | Aluminium |
| ALMI | B141 | subIndustry | Aluminum | Aluminium |
| AMMN | B142 | subIndustry | Cooper | Copper |
| CITA | B141 | subIndustry | Aluminum | Aluminium |
| HKMU | B141 | subIndustry | Aluminum | Aluminium |
| INAI | B141 | subIndustry | Aluminum | Aluminium |
| MREI | G414 | subIndustry | Reasurance | Reinsurance |
| TBMS | B142 | subIndustry | Cooper | Copper |

These are old spellings that match the 2020 circular (`Aluminum`, `Cooper`) or a typo (`Reasurance`); the taxonomy file uses the 2026 spellings (`Aluminium`, `Copper`, `Reinsurance`). No code/level conflicts: every code's sector, sub-sector and industry equal the taxonomy.

Taxonomy codes with **no** company in the screener (26): B145, B147, C111, C132, C142, D411, E121, E122, E511, E721, E744, F221, G221, G222, G313, G314, G411, I232, J431, K121, K131, Z111, Z112, Z113, Z211, Z212.

## Stocks table

Flags: `NOT_ON_944_LIST`, `NO_CODE`, `NAME_VARIANT`. Listed stocks missing from the screener are appended at the end.

| Ticker | Company | Code | Sector | Sub-sector | Industry | Sub-industry | Flags |
|---|---|---|---|---|---|---|---|
| AADI | Adaro Andalan Indonesia Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| AALI | Astra Agro Lestari Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| ABBA | Mahaka Media Tbk. | E614 | Consumer Cyclicals | Media & Entertainment | Media | Consumer Publishing |  |
| ABDA | Asuransi Bina Dana Arta Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| ABMM | ABM Investama Tbk. | C311 | Industrials | Multi-sector Holdings | Multi-sector Holdings | Multi-sector Holdings |  |
| ACES | Aspirasi Hidup Indonesia Tbk. | E743 | Consumer Cyclicals | Retailing | Specialty Retail | Home Improvement Retail |  |
| ACRO | Samcro Hyosung Adilestari Tbk. | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles |  |
| ACST | Acset Indonusa Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| ADCP | Adhi Commuter Properti Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| ADES | Akasha Wira International Tbk. | D212 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Soft Drinks |  |
| ADHI | Adhi Karya (Persero) Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| ADMF | Adira Dinamika Multi Finance Tbk. | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| ADMG | Polychem Indonesia Tbk | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| ADMR | Alamtri Minerals Indonesia Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| ADRO | Alamtri Resources Indonesia Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| AEGS | Anugerah Spareparts Sejahtera Tbk. | E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment |  |
| AGAR | Asia Sejahtera Mina Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| AGII | Samator Indo Gas Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| AGRO | Bank Raya Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| AGRS | Bank IBK Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| AHAP | Asuransi Harta Aman Pratama Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| AIMS | Artha Mahiya Investama Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| AISA | FKS Food Sejahtera Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| AKKU | Anugerah Kagum Karya Utama Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| AKPI | Argha Karya Prima Industry Tbk. | B113 | Basic Materials | Basic Materials | Chemicals | Specialty Chemicals |  |
| AKRA | AKR Corporindo Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| AKSI | Mineral Sumberdaya Mandiri Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| ALDO | Alkindo Naratama Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| ALII | Ancara Logistics Indonesia Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| ALKA | Alakasa Industrindo Tbk | B141 | Basic Materials | Basic Materials | Metals & Minerals | Aluminum | NAME_VARIANT subIndustry: 'Aluminum' vs taxonomy 'Aluminium' |
| ALMI | Alumindo Light Metal Industry Tbk. | B141 | Basic Materials | Basic Materials | Metals & Minerals | Aluminum | NAME_VARIANT subIndustry: 'Aluminum' vs taxonomy 'Aluminium' |
| ALTO | Tri Banyan Tirta Tbk. | D212 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Soft Drinks |  |
| AMAG | Asuransi Multi Artha Guna Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| AMAN | Makmur Berkah Amanda Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| AMAR | Bank Amar Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| AMFG | Asahimas Flat Glass Tbk. | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| AMIN | Ateliers Mecaniques D Indonesie Tbk. | C143 | Industrials | Industrial Goods | Machinery | Industrial Machinery & Components |  |
| AMMN | Amman Mineral Internasional Tbk. | B142 | Basic Materials | Basic Materials | Metals & Minerals | Cooper | NAME_VARIANT subIndustry: 'Cooper' vs taxonomy 'Copper' |
| AMMS | Agung Menjangan Mas Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| AMOR | Ashmore Asset Management Indonesia Tbk. | G311 | Financials | Investment Service | Investment Services | Investment Management |  |
| AMRT | Sumber Alfaria Trijaya Tbk. | D113 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Supermarkets & Convenience Store |  |
| ANDI | Andira Agro Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| ANJT | Austindo Nusantara Jaya Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| ANTM | ANTAM (Persero) Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| APEX | Apexindo Pratama Duta Tbk. | A131 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil & Gas Drilling Service |  |
| APIC | Pacific Strategic Financial Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| APII | Arita Prima Indonesia Tbk. | C143 | Industrials | Industrial Goods | Machinery | Industrial Machinery & Components |  |
| APLI | Asiaplast Industries Tbk. | B113 | Basic Materials | Basic Materials | Chemicals | Specialty Chemicals |  |
| APLN | Agung Podomoro Land Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| ARCI | Archi Indonesia Tbk. | B143 | Basic Materials | Basic Materials | Metals & Minerals | Gold |  |
| AREA | Dunia Virtual Online Tbk. | I121 | Technology | Software & IT Services | IT Services & Consulting | IT Services & Consulting |  |
| ARGO | Argo Pantes Tbk | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles |  |
| ARII | Atlas Resources Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| ARKA | Arkha Jayanti Persada Tbk. | C143 | Industrials | Industrial Goods | Machinery | Industrial Machinery & Components |  |
| ARKO | Arkora Hydro Tbk. | J411 | Infrastructures | Utilities | Electric Utilities | Electric Utilities |  |
| ARMY | Armidian Karyatama Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| ARNA | Arwana Citramulia Tbk. | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| ARTA | Arthavest Tbk | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| ARTI | Ratu Prabu Energi Tbk | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| ARTO | Bank Jago Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| ASBI | Asuransi Bintang Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| ASDM | Asuransi Dayin Mitra Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| ASGR | Astra Graphia Tbk. | C224 | Industrials | Industrial Services | Commercial Services | Business Support Services |  |
| ASHA | Cilacap Samudera Fishing Industry Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| ASII | Astra International Tbk. | C311 | Industrials | Multi-sector Holdings | Multi-sector Holdings | Multi-sector Holdings |  |
| ASJT | Asuransi Jasa Tania Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| ASLC | Autopedia Sukses Lestari Tbk. | E745 | Consumer Cyclicals | Retailing | Specialty Retail | Automotive Retail |  |
| ASLI | Asri Karya Lestari Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| ASMI | Asuransi Maximus Graha Persada Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| ASPI | Andalan Sakti Primaindo Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| ASPR | Asia Pramulia Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| ASRI | Alam Sutera Realty Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| ASRM | Asuransi Ramayana Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| ASSA | Adi Sarana Armada Tbk. | K132 | Transportation & Logistic | Transportation | Passenger Land Transportation | Road Transportation |  |
| ATAP | Trimitra Prawara Goldland Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| ATIC | Anabatic Technologies Tbk. | I121 | Technology | Software & IT Services | IT Services & Consulting | IT Services & Consulting |  |
| ATLA | Atlantis Subsea Indonesia Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| AUTO | Astra Otoparts Tbk. | E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment |  |
| AVIA | Avia Avian Tbk. | B113 | Basic Materials | Basic Materials | Chemicals | Specialty Chemicals |  |
| AWAN | Era Digital Media Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| AXIO | Tera Data Indonusa Tbk. | I221 | Technology | Technology Hardware & Equipment | Computer Hardware | Computer Hardware |  |
| AYAM | Janu Putra Sejahtera Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| AYLS | Arkayana Lestari Grup Tbk. | B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials |  |
| BABP | Bank MNC Internasional Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BABY | Multitrend Indo Tbk. | E741 | Consumer Cyclicals | Retailing | Specialty Retail | Apparel & Textile Retail |  |
| BACA | Bank Capital Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BACH | Bach Multi Global Tbk. | C211 | Industrials | Industrial Services | Diversified Industrial Trading | Diversified Industrial Trading |  |
| BAIK | Bersama Mencapai Puncak Tbk. | E515 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Restaurants |  |
| BAJA | Saranacentral Bajatama Tbk. | B144 | Basic Materials | Basic Materials | Metals & Minerals | Iron & Steel |  |
| BALI | Bali Towerindo Sentra Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| BANK | Bank Aladin Syariah Tbk. | B153 | Basic Materials | Basic Materials | Forestry & Paper | Diversified Forest |  |
| BAPA | Bekasi Asri Pemula Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| BAPI | Bhakti Agung Propertindo Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| BATA | Sepatu Bata Tbk. | E412 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Footwear |  |
| BATR | Benteng Api Technic Tbk. | B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials |  |
| BAUT | Mitra Angkasa Sejahtera Tbk. | E743 | Consumer Cyclicals | Retailing | Specialty Retail | Home Improvement Retail |  |
| BAYU | Bayu Buana Tbk | E513 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Travel Agencies |  |
| BBCA | Bank Central Asia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BBHI | Allo Bank Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BBKP | Bank KB Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BBLD | Buana Finance Tbk. | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| BBMD | Bank Mestika Dharma Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BBNI | Bank Negara Indonesia (Persero) Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BBRI | Bank Rakyat Indonesia (Persero) Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BBRM | Pelayaran Nasional Bina Buana Raya Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| BBSI | Krom Bank Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BBSS | Bumi Benowo Sukses Sejahtera Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| BBTN | Bank Tabungan Negara (Persero) Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BBYB | Bank Neo Commerce Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BCAP | MNC Kapital Indonesia Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| BCIC | Bank JTrust Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BCIP | Bumi Citra Permai Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| BDKR | Berdikari Pondasi Perkasa Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| BDMN | Bank Danamon Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BEBS | Berkah Beton Sadaya Tbk. | B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials |  |
| BEEF | Estika Tata Tiara Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| BEER | Jobubu Jarum Minahasa Tbk. | D211 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Liquors |  |
| BEKS | Bank Pembangunan Daerah Banten Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BELI | Global Digital Niaga Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| BELL | Trisula Textile Industries Tbk. | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles |  |
| BESS | Batulicin Nusantara Maritim Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| BEST | Bekasi Fajar Industrial Estate Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| BFIN | BFI Finance  Indonesia Tbk. | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| BGTG | Bank Ganesha Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BHAT | Bhakti Multi Artha Tbk. | G413 | Financials | Insurance | Insurance | Life Insurance |  |
| BHIT | MNC Asia Holding Tbk. | C311 | Industrials | Multi-sector Holdings | Multi-sector Holdings | Multi-sector Holdings |  |
| BIKA | Binakarya Jaya Abadi Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| BIKE | Sepeda Bersama Indonesia Tbk. | E321 | Consumer Cyclicals | Leisure Goods | Sport Equipment & Hobbies Goods | Sport Equipment & Hobbies Goods |  |
| BIMA | Primarindo Asia Infrastructure Tbk. | E412 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Footwear |  |
| BINA | Bank Ina Perdana Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BINO | Perma Plasindo Tbk. | C223 | Industrials | Industrial Services | Commercial Services | Office Supplies |  |
| BIPI | Astrindo Nusantara Infrastruktur Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| BIPP | Bhuwanatala Indah Permai Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| BIRD | Blue Bird Tbk. | K132 | Transportation & Logistic | Transportation | Passenger Land Transportation | Road Transportation |  |
| BISI | BISI International Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| BJBR | Bank Pembangunan Daerah Jawa Barat dan Banten Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BJTM | Bank Pembangunan Daerah Jawa Timur Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BKDP | Bukit Darmo Property Tbk | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| BKSL | Sentul City Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| BKSW | Bank QNB Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BLES | Superior Prima Sukses Tbk. | B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials |  |
| BLOG | Trimitra Trans Persada Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| BLTA | Berlian Laju Tanker Tbk | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| BLTZ | Graha Layar Prima Tbk. | E514 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Recreational & Sports Facilities |  |
| BLUE | Berkah Prima Perkasa Tbk. | C223 | Industrials | Industrial Services | Commercial Services | Office Supplies |  |
| BMAS | Bank Kasikorn Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BMBL | Lavender Bina Cendikia Tbk. | E521 | Consumer Cyclicals | Consumer Services | Education & Support Services | Education Services |  |
| BMHS | Bundamedik Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| BMRI | Bank Mandiri (Persero) Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BMSR | Bintang Mitra Semestaraya Tbk | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| BMTR | Global Mediacom Tbk. | C311 | Industrials | Multi-sector Holdings | Multi-sector Holdings | Multi-sector Holdings |  |
| BNBA | Bank Bumi Arta Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BNBR | Bakrie & Brothers Tbk | C311 | Industrials | Multi-sector Holdings | Multi-sector Holdings | Multi-sector Holdings |  |
| BNGA | Bank CIMB Niaga Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BNII | Bank Maybank Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BNLI | Bank Permata Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BOAT | Newport Marine Services Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| BOBA | Formosa Ingredient Factory Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| BOGA | Apollo Global Interactive Tbk. | E745 | Consumer Cyclicals | Retailing | Specialty Retail | Automotive Retail |  |
| BOLA | Bali Bintang Sejahtera Tbk. | E514 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Recreational & Sports Facilities |  |
| BOLT | Garuda Metalindo Tbk. | E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment |  |
| BOSS | Borneo Olah Sarana Sukses Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| BPFI | Woori Finance Indonesia Tbk. | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| BPII | Batavia Prosperindo Internasional Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| BPTR | Batavia Prosperindo Trans Tbk. | K132 | Transportation & Logistic | Transportation | Passenger Land Transportation | Road Transportation |  |
| BRAM | Indo Kordsa Tbk. | E112 | Consumer Cyclicals | Automobiles & Components | Auto Components | Tires |  |
| BREN | Barito Renewables Energy Tbk. | J411 | Infrastructures | Utilities | Electric Utilities | Electric Utilities |  |
| BRIS | Bank Syariah Indonesia (Persero) Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BRMS | Bumi Resources Minerals Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| BRNA | Berlina Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| BRPT | Barito Pacific Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| BRRC | Raja Roti Cemerlang Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| BSBK | Wulandari Bangun Laksana Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| BSDE | Bumi Serpong Damai Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| BSIM | Bank Sinarmas Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BSML | Bintang Samudera Mandiri Lines Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| BSSR | Baramulti Suksessarana Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| BSWD | Bank Of India Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BTEK | Bumi Teknokultura Unggul Tbk | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| BTEL | Bakrie Telecom Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| BTON | Betonjaya Manunggal Tbk. | B144 | Basic Materials | Basic Materials | Metals & Minerals | Iron & Steel |  |
| BTPN | Bank SMBC Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BTPS | Bank BTPN Syariah Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BUAH | Segar Kumala Indonesia Tbk. | D112 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Food Retail & Distributors |  |
| BUDI | Budi Starch & Sweetener Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| BUKA | Bukalapak.com Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| BUKK | Bukaka Teknik Utama Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| BULL | Buana Lintas Lautan Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| BUMI | Bumi Resources Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| BUVA | Bukit Uluwatu Villa Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| BVIC | Bank Victoria International Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| BWPT | Eagle High Plantations Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| BYAN | Bayan Resources Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| CAKK | Cahayaputra Asa Keramik Tbk. | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| CAMP | Campina Ice Cream Industry Tbk. | D221 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Dairy Products |  |
| CANI | Capitol Nusantara Indonesia Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| CARE | Metro Healthcare Indonesia Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| CARS | Industri dan Perdagangan Bintraco Dharma Tbk. | E745 | Consumer Cyclicals | Retailing | Specialty Retail | Automotive Retail |  |
| CASA | Capital Financial Indonesia Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| CASH | Cashlez Worldwide Indonesia Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| CASS | Cahaya Aero Services Tbk. | J111 | Infrastructures | Transportation Infrastructure | Transport Infrastructure Operator | Airport Operators |  |
| CBDK | Bangun Kosambi Sukses Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| CBMF | Cahaya Bintang Medan Tbk. | E211 | Consumer Cyclicals | Household Goods | Household Goods | Home Furnishings |  |
| CBPE | Citra Buana Prasida Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| CBRE | Cakra Buana Resources Energi Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| CBUT | Citra Borneo Utama Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| CCSI | Communication Cable Systems Indonesia Tbk. | C131 | Industrials | Industrial Goods | Electrical | Electrical Components & Equipment |  |
| CDIA | Chandra Daya Investasi Tbk. | J411 | Infrastructures | Utilities | Electric Utilities | Electric Utilities |  |
| CEKA | Wilmar Cahaya Indonesia Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| CENT | Centratama Telekomunikasi Indonesia Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| CFIN | Clipan Finance Indonesia Tbk. | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| CGAS | Citra Nusantara Gemilang Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| CHEK | Diastika Biotekindo Tbk. | F112 | Healthcare | Healthcare Equipment & Providers | Healthcare Equipment & Supplies | Healthcare Supplies & Distributions |  |
| CHEM | Chemstar Indonesia Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| CHIP | Pelita Teknologi Global Tbk. | I231 | Technology | Technology Hardware & Equipment | Electronic Equipment, Instruments & Components | Electronic Equipment & Instruments |  |
| CINT | Chitose Internasional Tbk. | E211 | Consumer Cyclicals | Household Goods | Household Goods | Home Furnishings |  |
| CITA | Cita Mineral Investindo Tbk. | B141 | Basic Materials | Basic Materials | Metals & Minerals | Aluminum | NAME_VARIANT subIndustry: 'Aluminum' vs taxonomy 'Aluminium' |
| CITY | Natura City Developments Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| CLAY | Citra Putra Realty Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| CLEO | Sariguna Primatirta Tbk. | D212 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Soft Drinks |  |
| CLPI | Colorpak Indonesia Tbk. | B113 | Basic Materials | Basic Materials | Chemicals | Specialty Chemicals |  |
| CMNP | Citra Marga Nusaphala Persada Tbk. | J112 | Infrastructures | Transportation Infrastructure | Transport Infrastructure Operator | Highways & Railtracks |  |
| CMNT | Cemindo Gemilang Tbk. | B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials |  |
| CMPP | AirAsia Indonesia Tbk. | K111 | Transportation & Logistic | Transportation | Airlines | Airlines |  |
| CMRY | Cisarua Mountain Dairy Tbk. | D221 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Dairy Products |  |
| CNKO | Exploitasi Energi Indonesia Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| CNMA | Nusantara Sejahtera Raya Tbk. | E514 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Recreational & Sports Facilities |  |
| COAL | Black Diamond Resources Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| COCO | Wahana Interfood Nusantara Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| COIN | Indokripto Koin Semesta Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| COWL | Cowell Development Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management | NOT_ON_944_LIST (corpAction=Delisting) |
| CPIN | Charoen Pokphand Indonesia Tbk | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| CPRI | Capri Nusa Satu Properti Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| CPRO | Central Proteina Prima Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| CRAB | Toba Surimi Industries Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| CRSN | Carsurin Tbk. | C232 | Industrials | Industrial Services | Professional Services | Research & Consulting Services |  |
| CSAP | Catur Sentosa Adiprana Tbk. | E743 | Consumer Cyclicals | Retailing | Specialty Retail | Home Improvement Retail |  |
| CSIS | Cahayasakti Investindo Sukses Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| CSMI | Cipta Selera Murni Tbk. | E515 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Restaurants |  |
| CSRA | Cisadane Sawit Raya Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| CTBN | Citra Tubindo Tbk. | B144 | Basic Materials | Basic Materials | Metals & Minerals | Iron & Steel |  |
| CTRA | Ciputra Development Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| CTTH | Citatah Tbk. | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| CUAN | Petrindo Jaya Kreasi Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| CYBR | ITSEC Asia Tbk. | I121 | Technology | Software & IT Services | IT Services & Consulting | IT Services & Consulting |  |
| DAAZ | Daaz Bara Lestari Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| DADA | Diamond Citra Propertindo Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| DART | Duta Anggada Realty Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| DATA | Remala Abadi Tbk. | J311 | Infrastructures | Telecommunication | Telecommunication Service | Wired Telecommunication Service |  |
| DAYA | Duta Intidaya Tbk. | D111 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Drug Retail & Distributors |  |
| DCII | DCI Indonesia Tbk. | I121 | Technology | Software & IT Services | IT Services & Consulting | IT Services & Consulting |  |
| DEAL | Dewata Freightinternational Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| DEFI | Danasupra Erapacific Tbk. | G512 | Financials | Holding & Investment Companies | Holding & Investment Companies | Investment Companies |  |
| DEPO | Caturkarda Depo Bangunan Tbk. | E743 | Consumer Cyclicals | Retailing | Specialty Retail | Home Improvement Retail |  |
| DEWA | Darma Henwa Tbk | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| DEWI | Dewi Shri Farmindo Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| DFAM | Dafam Property Indonesia Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| DGIK | Nusa Konstruksi Enjiniring Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| DGNS | Diagnos Laboratorium Utama Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| DGWG | Delta Giri Wacana Tbk. | B112 | Basic Materials | Basic Materials | Chemicals | Agricultural Chemicals |  |
| DIGI | Arkadia Digital Media Tbk. | E614 | Consumer Cyclicals | Media & Entertainment | Media | Consumer Publishing |  |
| DILD | Intiland Development Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| DIVA | Distribusi Voucher Nusantara Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| DKFT | Central Omega Resources Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| DKHH | Cipta Sarana Medika Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| DLTA | Delta Djakarta Tbk. | D211 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Liquors |  |
| DMAS | Puradelta Lestari Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| DMMX | Digital Mediatama Maxima Tbk. | I121 | Technology | Software & IT Services | IT Services & Consulting | IT Services & Consulting |  |
| DMND | Diamond Food Indonesia Tbk. | D112 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Food Retail & Distributors |  |
| DNAR | Bank Oke Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| DNET | Indoritel Makmur Internasional Tbk. | G512 | Financials | Holding & Investment Companies | Holding & Investment Companies | Investment Companies |  |
| DOID | BUMA Internasional Grup Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| DOOH | Era Media Sejahtera Tbk. | E611 | Consumer Cyclicals | Media & Entertainment | Media | Advertising |  |
| DOSS | Global Sukses Digital Tbk. | E311 | Consumer Cyclicals | Leisure Goods | Consumer Electronics | Consumer Electronics |  |
| DPNS | Duta Pertiwi Nusantara Tbk. | B113 | Basic Materials | Basic Materials | Chemicals | Specialty Chemicals |  |
| DPUM | Dua Putra Utama Makmur Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| DRMA | Dharma Polimetal Tbk. | E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment |  |
| DSFI | Dharma Samudera Fishing Industries Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| DSNG | Dharma Satya Nusantara Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| DSSA | Dian Swastatika Sentosa Tbk | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| DUCK | Jaya Bersama Indo Tbk. | E515 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Restaurants | NOT_ON_944_LIST (corpAction=Delisting) |
| DUTI | Duta Pertiwi Tbk | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| DVLA | Darya-Varia Laboratoria Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| DWGL | Dwi Guna Laksana Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| DYAN | Dyandra Media International Tbk. | C224 | Industrials | Industrial Services | Commercial Services | Business Support Services |  |
| EAST | Eastparc Hotel Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| ECII | Electronic City Indonesia Tbk. | E742 | Consumer Cyclicals | Retailing | Specialty Retail | Electronics Retail |  |
| EDGE | Indointernet Tbk. | I121 | Technology | Software & IT Services | IT Services & Consulting | IT Services & Consulting |  |
| EKAD | Ekadharma International Tbk. | B113 | Basic Materials | Basic Materials | Chemicals | Specialty Chemicals |  |
| ELIT | Data Sinergitama Jaya Tbk. | I121 | Technology | Software & IT Services | IT Services & Consulting | IT Services & Consulting |  |
| ELPI | Pelayaran Nasional Ekalya Purnamasari Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| ELSA | Elnusa Tbk. | A131 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil & Gas Drilling Service |  |
| ELTY | Bakrieland Development Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| EMAS | Merdeka Gold Resources Tbk. | B143 | Basic Materials | Basic Materials | Metals & Minerals | Gold |  |
| EMDE | Megapolitan Developments Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| EMMI | Esa Medika Mandiri Tbk. | F111 | Healthcare | Healthcare Equipment & Providers | Healthcare Equipment & Supplies | Healthcare Equipment |  |
| EMTK | Elang Mahkota Teknologi Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| ENAK | Champ Resto Indonesia Tbk. | E515 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Restaurants |  |
| ENRG | Energi Mega Persada Tbk. | A111 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Production & Refinery |  |
| ENVY | Envy Technologies Indonesia Tbk. | I121 | Technology | Software & IT Services | IT Services & Consulting | IT Services & Consulting | NOT_ON_944_LIST (corpAction=Delisting) |
| ENZO | Morenzo Abadi Perkasa Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| EPAC | Megalestari Epack Sentosaraya Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| EPMT | Enseval Putera Megatrading Tbk. | D111 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Drug Retail & Distributors |  |
| ERAA | Erajaya Swasembada Tbk. | E742 | Consumer Cyclicals | Retailing | Specialty Retail | Electronics Retail |  |
| ERAL | Sinar Eka Selaras Tbk. | E742 | Consumer Cyclicals | Retailing | Specialty Retail | Electronics Retail |  |
| ERTX | Eratex Djaja Tbk. | E411 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Clothing, Accessories & Bags |  |
| ESIP | Sinergi Inti Plastindo Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| ESSA | ESSA Industries Indonesia Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| ESTA | Esta Multi Usaha Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| ESTI | Ever Shine Tex Tbk. | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles |  |
| ETWA | Eterindo Wahanatama Tbk | A221 | Energy | Alternative Energy | Alternative Fuels | Alternative Fuels |  |
| EURO | Estee Gold Feet Tbk. | D421 | Consumer Non-Cyclicals | Nondurable Household Products | Personal Care Products | Personal Care Products |  |
| EXCL | XLSMART Telecom Sejahtera Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| FAPA | FAP Agri Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| FAST | Fast Food Indonesia Tbk. | E515 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Restaurants |  |
| FASW | Fajar Surya Wisesa Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| FILM | MD Entertainment Tbk. | E621 | Consumer Cyclicals | Media & Entertainment | Entertainment & Movie Production | Entertainment & Movie Production |  |
| FIMP | Fimperkasa Utama Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| FIRE | Alfa Energi Investama Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| FISH | FKS Multi Agro Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| FITT | Hotel Fitra International Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| FLMC | Falmaco Nonwoven Industri Tbk. | D421 | Consumer Non-Cyclicals | Nondurable Household Products | Personal Care Products | Personal Care Products |  |
| FMII | Fortune Mate Indonesia Tbk | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| FOLK | Multi Garam Utama Tbk. | C311 | Industrials | Multi-sector Holdings | Multi-sector Holdings | Multi-sector Holdings |  |
| FOOD | Sentra Food Indonesia Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| FORE | Fore Kopi Indonesia Tbk. | D212 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Soft Drinks |  |
| FORU | Fortune Indonesia Tbk | E611 | Consumer Cyclicals | Media & Entertainment | Media | Advertising |  |
| FPNI | Lotte Chemical Titan Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| FREN | Smartfren Telecom Tbk | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services | NOT_ON_944_LIST (corpAction=Delisting) |
| FUJI | Fuji Finance Indonesia Tbk. | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| FUTR | Futura Energi Global Tbk. | E611 | Consumer Cyclicals | Media & Entertainment | Media | Advertising |  |
| FWCT | Wijaya Cahaya Timber Tbk. | A111 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Production & Refinery |  |
| GAMA | Aksara Global Development Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| GDST | Gunawan Dianjaya Steel Tbk. | B144 | Basic Materials | Basic Materials | Metals & Minerals | Iron & Steel |  |
| GDYR | Goodyear Indonesia Tbk. | E112 | Consumer Cyclicals | Automobiles & Components | Auto Components | Tires |  |
| GEMA | Gema Grahasarana Tbk. | E211 | Consumer Cyclicals | Household Goods | Household Goods | Home Furnishings |  |
| GEMS | Golden Energy Mines Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| GGRM | Gudang Garam Tbk. | D311 | Consumer Non-Cyclicals | Tobacco | Tobacco | Tobacco |  |
| GGRP | Gunung Raja Paksi Tbk. | B144 | Basic Materials | Basic Materials | Metals & Minerals | Iron & Steel |  |
| GHON | Gihon Telekomunikasi Indonesia Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| GIAA | Garuda Indonesia (Persero) Tbk. | K111 | Transportation & Logistic | Transportation | Airlines | Airlines |  |
| GJTL | Gajah Tunggal Tbk. | E112 | Consumer Cyclicals | Automobiles & Components | Auto Components | Tires |  |
| GLOB | Globe Kita Terang Tbk. | E742 | Consumer Cyclicals | Retailing | Specialty Retail | Electronics Retail |  |
| GLVA | Galva Technologies Tbk. | I231 | Technology | Technology Hardware & Equipment | Electronic Equipment, Instruments & Components | Electronic Equipment & Instruments |  |
| GMFI | Garuda Maintenance Facility Aero Asia Tbk. | J111 | Infrastructures | Transportation Infrastructure | Transport Infrastructure Operator | Airport Operators |  |
| GMTD | Gowa Makassar Tourism Development Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| GOLD | Visi Telekomunikasi Infrastruktur Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| GOLF | Intra Golflink Resorts Tbk. | E514 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Recreational & Sports Facilities |  |
| GOLL | Golden Plantation Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops | NOT_ON_944_LIST (corpAction=Delisting) |
| GOOD | Garudafood Putra Putri Jaya Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| GOTO | GoTo Gojek Tokopedia Tbk. | I131 | Technology | Software & IT Services | Software | Software |  |
| GOTOM | MVS GoTo Gojek Tokopedia Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services | NOT_ON_944_LIST |
| GPRA | Perdana Gapuraprima Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| GPSO | Geoprima Solusi Tbk. | C143 | Industrials | Industrial Goods | Machinery | Industrial Machinery & Components |  |
| GRIA | Ingria Pratama Capitalindo Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| GRPH | Griptha Putra Persada Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| GRPM | Graha Prima Mentari Tbk. | D212 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Soft Drinks |  |
| GSMF | Equity Development Investment Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| GTBO | Garda Tujuh Buana Tbk | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| GTRA | Grahaprima Suksesmandiri Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| GTSI | GTS Internasional Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| GULA | Aman Agrindo Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| GUNA | Gunanusa Eramandiri Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| GWSA | Greenwood Sejahtera Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| GZCO | Gozco Plantations Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| HADE | Himalaya Energi Perkasa Tbk. | J421 | Infrastructures | Utilities | Gas Utilities | Gas Utilities |  |
| HAIS | Hasnur Internasional Shipping Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| HAJJ | Arsy Buana Travelindo Tbk. | E513 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Travel Agencies |  |
| HALO | Haloni Jane Tbk. | F112 | Healthcare | Healthcare Equipment & Providers | Healthcare Equipment & Supplies | Healthcare Supplies & Distributions |  |
| HATM | Habco Trans Maritima Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| HBAT | Minahasa Membangun Hebat Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| HDFA | Radana Bhaskara Finance Tbk. | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| HDIT | Hensel Davest Indonesia Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| HEAL | Medikaloka Hermina Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| HELI | Jaya Trishindo Tbk. | K111 | Transportation & Logistic | Transportation | Airlines | Airlines |  |
| HERO | DFI Retail Nusantara Tbk. | D113 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Supermarkets & Convenience Store |  |
| HEXA | Hexindo Adiperkasa Tbk. | C141 | Industrials | Industrial Goods | Machinery | Construction Machinery & Heavy Vehicles |  |
| HGII | Hero Global Investment Tbk. | J411 | Infrastructures | Utilities | Electric Utilities | Electric Utilities |  |
| HILL | Hillcon Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| HITS | Humpuss Intermoda Transportasi Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| HKMU | HK Metals Utama Tbk. | B141 | Basic Materials | Basic Materials | Metals & Minerals | Aluminum | NAME_VARIANT subIndustry: 'Aluminum' vs taxonomy 'Aluminium' |
| HMSP | H.M. Sampoerna Tbk. | D311 | Consumer Non-Cyclicals | Tobacco | Tobacco | Tobacco |  |
| HOKI | Buyung Poetra Sembada Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| HOME | Hotel Mandarine Regency Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| HOMI | Grand House Mulia Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| HOPE | Harapan Duta Pertiwi Tbk. | C141 | Industrials | Industrial Goods | Machinery | Construction Machinery & Heavy Vehicles |  |
| HOTL | Saraswati Griya Lestari Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| HRME | Menteng Heritage Realty Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| HRTA | Hartadinata Abadi Tbk. | E411 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Clothing, Accessories & Bags |  |
| HRUM | Harum Energy Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| HUMI | Humpuss Maritim Internasional Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| HYGN | Ecocare Indo Pasifik Tbk. | C222 | Industrials | Industrial Services | Commercial Services | Environmental & Facilities Services |  |
| IATA | Karya Pacific Energy Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| IBFN | Intan Baru Prana Tbk. | C141 | Industrials | Industrial Goods | Machinery | Construction Machinery & Heavy Vehicles |  |
| IBOS | Indo Boga Sukses Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| IBST | Inti Bangun Sejahtera Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| ICBP | Indofood CBP Sukses Makmur Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| ICON | Island Concepts Indonesia Tbk. | C224 | Industrials | Industrial Services | Commercial Services | Business Support Services |  |
| IDEA | Idea Indonesia Akademi Tbk. | E521 | Consumer Cyclicals | Consumer Services | Education & Support Services | Education Services |  |
| IDPR | Indonesia Pondasi Raya Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| IFII | Indonesia Fibreboard Industry Tbk. | B151 | Basic Materials | Basic Materials | Forestry & Paper | Timber |  |
| IFSH | Ifishdeco Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| IGAR | Champion Pacific Indonesia Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| IIKP | Inti Agri Resources Tbk | E321 | Consumer Cyclicals | Leisure Goods | Sport Equipment & Hobbies Goods | Sport Equipment & Hobbies Goods |  |
| IKAI | Intikeramik Alamasri Industri Tbk. | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| IKAN | Era Mandiri Cemerlang Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| IKBI | Sumi Indo Kabel Tbk. | C131 | Industrials | Industrial Goods | Electrical | Electrical Components & Equipment |  |
| IKPM | Ikapharmindo Putramas Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| IMAS | Indomobil Sukses Internasional Tbk. | E745 | Consumer Cyclicals | Retailing | Specialty Retail | Automotive Retail |  |
| IMJS | Indomobil Multi Jasa Tbk. | K132 | Transportation & Logistic | Transportation | Passenger Land Transportation | Road Transportation |  |
| IMPC | Impack Pratama Industri Tbk. | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| INAF | Indofarma Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| INAI | Indal Aluminium Industry Tbk. | B141 | Basic Materials | Basic Materials | Metals & Minerals | Aluminum | NAME_VARIANT subIndustry: 'Aluminum' vs taxonomy 'Aluminium' |
| INCI | Intanwijaya Internasional Tbk | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| INCO | Vale Indonesia Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| INDF | Indofood Sukses Makmur Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| INDO | Royalindo Investa Wijaya Tbk. | H112 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Services |  |
| INDR | Indo-Rama Synthetics Tbk. | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles |  |
| INDS | Indospring Tbk. | E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment |  |
| INDX | Tanah Laut Tbk | C232 | Industrials | Industrial Services | Professional Services | Research & Consulting Services |  |
| INDY | Indika Energy Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| INET | Sinergi Inti Andalan Prima Tbk. | J311 | Infrastructures | Telecommunication | Telecommunication Service | Wired Telecommunication Service |  |
| INKP | Indah Kiat Pulp & Paper Tbk. | B152 | Basic Materials | Basic Materials | Forestry & Paper | Paper |  |
| INOV | Inocycle Technology Group Tbk. | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles |  |
| INPC | Bank Artha Graha Internasional Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| INPP | Indonesian Paradise Property Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| INPS | Indah Prakasa Sentosa Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| INTA | Intraco Penta Tbk. | C141 | Industrials | Industrial Goods | Machinery | Construction Machinery & Heavy Vehicles |  |
| INTD | Inter Delta Tbk | B152 | Basic Materials | Basic Materials | Forestry & Paper | Paper |  |
| INTP | Indocement Tunggal Prakarsa Tbk. | B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials |  |
| IOTF | Sumber Sinergi Makmur Tbk. | I231 | Technology | Technology Hardware & Equipment | Electronic Equipment, Instruments & Components | Electronic Equipment & Instruments |  |
| IPAC | Era Graharealty Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| IPCC | Indonesia Kendaraan Terminal Tbk. | J113 | Infrastructures | Transportation Infrastructure | Transport Infrastructure Operator | Marine Ports & Services |  |
| IPCM | Jasa Armada Indonesia Tbk. | J113 | Infrastructures | Transportation Infrastructure | Transport Infrastructure Operator | Marine Ports & Services |  |
| IPOL | Indopoly Swakarsa Industry Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| IPPE | Indo Pureco Pratama Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| IPTV | MNC Vision Networks Tbk. | E613 | Consumer Cyclicals | Media & Entertainment | Media | Cable & Satellite |  |
| IRRA | Itama Ranoraya Tbk. | F111 | Healthcare | Healthcare Equipment & Providers | Healthcare Equipment & Supplies | Healthcare Equipment |  |
| IRSX | Folago Global Nusantara Tbk. | I131 | Technology | Software & IT Services | Software | Software |  |
| ISAP | Isra Presisi Indonesia Tbk. | E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment |  |
| ISAT | Indosat Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| ISEA | Indo American Seafoods Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| ISSP | Steel Pipe Industry of Indonesia Tbk. | B144 | Basic Materials | Basic Materials | Metals & Minerals | Iron & Steel |  |
| ITIC | Indonesian Tobacco Tbk. | D311 | Consumer Non-Cyclicals | Tobacco | Tobacco | Tobacco |  |
| ITMG | Indo Tambangraya Megah Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| JARR | Jhonlin Agro Raya Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| JAST | Jasnita Telekomindo Tbk. | J311 | Infrastructures | Telecommunication | Telecommunication Service | Wired Telecommunication Service |  |
| JATI | Informasi Teknologi Indonesia Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| JAWA | Jaya Agra Wattie Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| JAYA | Armada Berjaya Trans Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| JECC | Jembo Cable Company Tbk. | C131 | Industrials | Industrial Goods | Electrical | Electrical Components & Equipment |  |
| JECX | Nitrasanata Dharma Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| JELI | Niramas Utama Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| JGLE | Graha Andrasentra Propertindo Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| JIHD | Jakarta International Hotels & Development Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| JKON | Jaya Konstruksi Manggala Pratama Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| JMAS | Asuransi Jiwa Syariah Jasa Mitra Abadi Tbk. | G413 | Financials | Insurance | Insurance | Life Insurance |  |
| JPFA | Japfa Comfeed Indonesia Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| JRPT | Jaya Real Property Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| JSKY | Sky Energy Indonesia Tbk. | A211 | Energy | Alternative Energy | Alternative Energy Equipment | Alternative Energy Equipment |  |
| JSMR | Jasa Marga (Persero) Tbk. | J112 | Infrastructures | Transportation Infrastructure | Transport Infrastructure Operator | Highways & Railtracks |  |
| JSPT | Jakarta Setiabudi Internasional Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| JTPE | Jasuindo Tiga Perkasa Tbk. | C221 | Industrials | Industrial Services | Commercial Services | Commercial Printing |  |
| KAEF | Kimia Farma Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| KAQI | Jantra Grupo Indonesia Tbk. | E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment |  |
| KARW | Meratus Jasa Prima Tbk. | J113 | Infrastructures | Transportation Infrastructure | Transport Infrastructure Operator | Marine Ports & Services |  |
| KAYU | Darmi Bersaudara Tbk. | B151 | Basic Materials | Basic Materials | Forestry & Paper | Timber |  |
| KBAG | Karya Bersama Anugerah Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| KBLI | KMI Wire & Cable Tbk. | C131 | Industrials | Industrial Goods | Electrical | Electrical Components & Equipment |  |
| KBLM | Kabelindo Murni Tbk. | C131 | Industrials | Industrial Goods | Electrical | Electrical Components & Equipment |  |
| KBLV | First Media Tbk. | J311 | Infrastructures | Telecommunication | Telecommunication Service | Wired Telecommunication Service |  |
| KBRI | Kertas Basuki Rachmat Indonesia Tbk. | B152 | Basic Materials | Basic Materials | Forestry & Paper | Paper |  |
| KDSI | Kedawung Setia Industrial Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| KDTN | Puri Sentul Permai Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| KEEN | Kencana Energi Lestari Tbk. | J411 | Infrastructures | Utilities | Electric Utilities | Electric Utilities |  |
| KEJU | Mulia Boga Raya Tbk. | D221 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Dairy Products |  |
| KETR | Ketrosden Triasmitra Tbk. |  | No Sector | No Subsector |  |  | NO_CODE (screener has no IDX-IC code) |
| KICI | Kedaung Indah Can Tbk | E213 | Consumer Cyclicals | Household Goods | Household Goods | Housewares & Specialties |  |
| KIJA | Kawasan Industri Jababeka Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| KING | Hoffmen Cleanindo Tbk. | C231 | Industrials | Industrial Services | Professional Services | Human Resource & Employment Services |  |
| KINO | Kino Indonesia Tbk. | D421 | Consumer Non-Cyclicals | Nondurable Household Products | Personal Care Products | Personal Care Products |  |
| KIOS | Kioson Komersial Indonesia Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| KJEN | Krida Jaringan Nusantara Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| KKES | Kusuma Kemindo Sentosa Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| KKGI | Resource Alam Indonesia Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| KLAS | Pelayaran Kurnia Lautan Semesta Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| KLBF | Kalbe Farma Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| KLIN | Klinko Karya Imaji Tbk. | E743 | Consumer Cyclicals | Retailing | Specialty Retail | Home Improvement Retail |  |
| KMDS | Kurniamitra Duta Sentosa Tbk. | D112 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Food Retail & Distributors |  |
| KMTR | Kirana Megatara Tbk. | B153 | Basic Materials | Basic Materials | Forestry & Paper | Diversified Forest |  |
| KOBX | Kobexindo Tractors Tbk. | C141 | Industrials | Industrial Goods | Machinery | Construction Machinery & Heavy Vehicles |  |
| KOCI | Kokoh Exa Nusantara Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| KOIN | Kokoh Inti Arebama Tbk | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| KOKA | Koka Indonesia Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| KONI | Perdana Bangun Pusaka Tbk | C223 | Industrials | Industrial Services | Commercial Services | Office Supplies |  |
| KOPI | Mitra Energi Persada Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| KOTA | DMS Propertindo Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| KPIG | MNC Tourism Indonesia Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| KRAS | Krakatau Steel (Persero) Tbk. | B144 | Basic Materials | Basic Materials | Metals & Minerals | Iron & Steel |  |
| KREN | Quantum Clovera Investama Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| KRYA | Bangun Karya Perkasa Jaya Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| KSIX | Kentanix Supra International Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| KUAS | Ace Oldfields Tbk. | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| LABA | Green Power Group Tbk. | C143 | Industrials | Industrial Goods | Machinery | Industrial Machinery & Components |  |
| LABS | UBC Medical Indonesia Tbk. | F112 | Healthcare | Healthcare Equipment & Providers | Healthcare Equipment & Supplies | Healthcare Supplies & Distributions |  |
| LAJU | Jasa Berdikari Logistics Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| LAND | Trimitra Propertindo Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| LAPD | Leyand International Tbk. | D113 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Supermarkets & Convenience Store |  |
| LCGP | Eureka Prima Jakarta Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management | NOT_ON_944_LIST (corpAction=Delisting) |
| LCKM | LCK Global Kedaton Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| LEAD | Logindo Samudramakmur Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| LFLO | Imago Mulia Persada Tbk. | E211 | Consumer Cyclicals | Household Goods | Household Goods | Home Furnishings |  |
| LIFE | MSIG Life Insurance Indonesia Tbk. | G413 | Financials | Insurance | Insurance | Life Insurance |  |
| LINK | Link Net Tbk. | J311 | Infrastructures | Telecommunication | Telecommunication Service | Wired Telecommunication Service |  |
| LION | Lion Metal Works Tbk. | C223 | Industrials | Industrial Services | Commercial Services | Office Supplies |  |
| LIVE | Homeco Victoria Makmur Tbk. | E213 | Consumer Cyclicals | Household Goods | Household Goods | Housewares & Specialties |  |
| LMAS | Limas Indonesia Makmur Tbk | I121 | Technology | Software & IT Services | IT Services & Consulting | IT Services & Consulting | NOT_ON_944_LIST (corpAction=Delisting) |
| LMAX | Lupromax Pelumas Indonesia Tbk. | E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment |  |
| LMPI | Langgeng Makmur Industri Tbk. | E213 | Consumer Cyclicals | Household Goods | Household Goods | Housewares & Specialties |  |
| LMSH | Lionmesh Prima Tbk. | B144 | Basic Materials | Basic Materials | Metals & Minerals | Iron & Steel |  |
| LOPI | Logisticsplus International Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| LPCK | Lippo Cikarang Tbk | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| LPGI | Lippo General Insurance Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| LPIN | Multi Prima Sejahtera Tbk | E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment |  |
| LPKR | Lippo Karawaci Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| LPLI | Star Pacific Tbk | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| LPPF | MDS Retailing Tbk. | E731 | Consumer Cyclicals | Retailing | Department Stores | Department Stores |  |
| LPPS | Lenox Pasifik Investama Tbk. | G512 | Financials | Holding & Investment Companies | Holding & Investment Companies | Investment Companies |  |
| LRNA | Eka Sari Lorena Transport Tbk. | K132 | Transportation & Logistic | Transportation | Passenger Land Transportation | Road Transportation |  |
| LSIP | PP London Sumatra Indonesia Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| LTLS | Lautan Luas Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| LUCK | Sentral Mitra Informatika Tbk. | I221 | Technology | Technology Hardware & Equipment | Computer Hardware | Computer Hardware |  |
| LUCY | Lima Dua Lima Tiga Tbk. | E515 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Restaurants |  |
| MABA | Marga Abhinaya Abadi Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines | NOT_ON_944_LIST (corpAction=Delisting) |
| MAGP | Multi Agro Gemilang Plantation Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| MAHA | Mandiri Herindo Adiperkasa Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| MAIN | Malindo Feedmill Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| MANG | Manggung Polahraya Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| MAPA | Map Aktif Adiperkasa Tbk. | E741 | Consumer Cyclicals | Retailing | Specialty Retail | Apparel & Textile Retail |  |
| MAPB | MAP Boga Adiperkasa Tbk. | E515 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Restaurants |  |
| MAPI | Mitra Adiperkasa Tbk. | E741 | Consumer Cyclicals | Retailing | Specialty Retail | Apparel & Textile Retail |  |
| MARI | Mahaka Radio Integra Tbk. | E612 | Consumer Cyclicals | Media & Entertainment | Media | Broadcasting |  |
| MARK | Mark Dynamics Indonesia Tbk. | C143 | Industrials | Industrial Goods | Machinery | Industrial Machinery & Components |  |
| MASB | Bank Multiarta Sentosa Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| MAXI | Maxindo Karya Anugerah Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| MAYA | Bank Mayapada Internasional Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| MBAP | Mitrabara Adiperdana Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| MBMA | Merdeka Battery Materials Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| MBSS | Mitrabahtera Segara Sejati Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| MBTO | Martina Berto Tbk. | D421 | Consumer Non-Cyclicals | Nondurable Household Products | Personal Care Products | Personal Care Products |  |
| MCAS | M Cash Integrasi Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| MCOL | Prima Andalan Mandiri Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| MCOR | Bank China Construction Bank Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| MDIA | Intermedia Capital Tbk. | E612 | Consumer Cyclicals | Media & Entertainment | Media | Broadcasting |  |
| MDIY | Daya Intiguna Yasa Tbk. | E743 | Consumer Cyclicals | Retailing | Specialty Retail | Home Improvement Retail |  |
| MDKA | Merdeka Copper Gold Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| MDKI | Emdeki Utama Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| MDLA | Medela Potentia Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| MDLN | Modernland Realty Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| MDRN | Modern Internasional Tbk. | C223 | Industrials | Industrial Services | Commercial Services | Office Supplies |  |
| MEDC | Medco Energi Internasional Tbk. | A111 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Production & Refinery |  |
| MEDS | Hetzer Medical Indonesia Tbk. | F112 | Healthcare | Healthcare Equipment & Providers | Healthcare Equipment & Supplies | Healthcare Supplies & Distributions |  |
| MEGA | Bank Mega Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| MEJA | Harta Djaya Karya Tbk. | E211 | Consumer Cyclicals | Household Goods | Household Goods | Home Furnishings |  |
| MENN | Menn Teknologi Indonesia Tbk. | I231 | Technology | Technology Hardware & Equipment | Electronic Equipment, Instruments & Components | Electronic Equipment & Instruments |  |
| MERI | Merry Riana Edukasi Tbk. | E521 | Consumer Cyclicals | Consumer Services | Education & Support Services | Education Services |  |
| MERK | Merck Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| META | Nusantara Infrastructure Tbk. | J112 | Infrastructures | Transportation Infrastructure | Transport Infrastructure Operator | Highways & Railtracks |  |
| MFMI | Multifiling Mitra Indonesia Tbk. | C224 | Industrials | Industrial Services | Commercial Services | Business Support Services |  |
| MGLV | NexAI Digital Infrastruktur Tbk. | E211 | Consumer Cyclicals | Household Goods | Household Goods | Home Furnishings |  |
| MGNA | Magna Investama Mandiri Tbk. | G512 | Financials | Holding & Investment Companies | Holding & Investment Companies | Investment Companies |  |
| MGRO | Mahkota Group Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| MHKI | Multi Hanna Kreasindo Tbk. | C222 | Industrials | Industrial Services | Commercial Services | Environmental & Facilities Services |  |
| MICE | Multi Indocitra Tbk. | E213 | Consumer Cyclicals | Household Goods | Household Goods | Housewares & Specialties |  |
| MIDI | Midi Utama Indonesia Tbk. | D113 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Supermarkets & Convenience Store |  |
| MIKA | Mitra Keluarga Karyasehat Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| MINA | Sanurhasta Mitra Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| MINE | Sinar Terang Mandiri Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| MIRA | Mitra International Resources Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| MITI | Mitra Investindo Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| MKAP | Multikarya Asia Pasifik Raya Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| MKNT | Mitra Komunikasi Nusantara Tbk. | E711 | Consumer Cyclicals | Retailing | Consumer Distributors | Consumer Distributors |  |
| MKPI | Metropolitan Kentjana Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| MKTR | Menthobi Karyatama Raya Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| MLBI | Multi Bintang Indonesia Tbk. | D211 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Liquors |  |
| MLIA | Mulia Industrindo Tbk | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| MLPL | Multipolar Tbk. | C311 | Industrials | Multi-sector Holdings | Multi-sector Holdings | Multi-sector Holdings |  |
| MLPT | Multipolar Technology Tbk. | I121 | Technology | Software & IT Services | IT Services & Consulting | IT Services & Consulting |  |
| MMIX | Multi Medika Internasional Tbk. | F112 | Healthcare | Healthcare Equipment & Providers | Healthcare Equipment & Supplies | Healthcare Supplies & Distributions |  |
| MMLP | Mega Manunggal Property Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| MNCN | Media Nusantara Citra Tbk. | E612 | Consumer Cyclicals | Media & Entertainment | Media | Broadcasting |  |
| MOLI | Madusari Murni Indah Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| MORA | Ekamas Mora Republik Tbk. | J311 | Infrastructures | Telecommunication | Telecommunication Service | Wired Telecommunication Service |  |
| MPIX | Mitra Pedagang Indonesia Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| MPMX | Mitra Pinasthika Mustika Tbk. | E745 | Consumer Cyclicals | Retailing | Specialty Retail | Automotive Retail |  |
| MPOW | Megapower Makmur Tbk. | J411 | Infrastructures | Utilities | Electric Utilities | Electric Utilities |  |
| MPPA | Matahari Putra Prima Tbk. | D113 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Supermarkets & Convenience Store |  |
| MPRO | Maha Properti Indonesia Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| MPXL | MPX Logistics International Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| MRAT | Mustika Ratu Tbk. | D421 | Consumer Non-Cyclicals | Nondurable Household Products | Personal Care Products | Personal Care Products |  |
| MREI | Maskapai Reasuransi Indonesia Tbk. | G414 | Financials | Insurance | Insurance | Reasurance | NAME_VARIANT subIndustry: 'Reasurance' vs taxonomy 'Reinsurance' |
| MSIE | Multisarana Intan Eduka Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| MSIN | MNC Digital Entertainment Tbk. | E621 | Consumer Cyclicals | Media & Entertainment | Entertainment & Movie Production | Entertainment & Movie Production |  |
| MSJA | Multi Spunindo Jaya Tbk. | D421 | Consumer Non-Cyclicals | Nondurable Household Products | Personal Care Products | Personal Care Products |  |
| MSKY | MNC Sky Vision Tbk. | E613 | Consumer Cyclicals | Media & Entertainment | Media | Cable & Satellite |  |
| MSTI | Mastersystem Infotama Tbk. | I211 | Technology | Technology Hardware & Equipment | Networking Equipment | Networking Equipment |  |
| MTDL | Metrodata Electronics Tbk. | I221 | Technology | Technology Hardware & Equipment | Computer Hardware | Computer Hardware |  |
| MTEL | Dayamitra Telekomunikasi Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| MTFN | Capitalinc Investment Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| MTLA | Metropolitan Land Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| MTMH | Murni Sadar Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| MTPS | Meta Epsi Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| MTRA | Mitra Pemuda Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | NOT_ON_944_LIST (corpAction=Delisting) |
| MTSM | Metro Realty Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| MTWI | Malacca Trust Wuwungan Insurance Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| MUTU | Mutuagung Lestari Tbk. | C232 | Industrials | Industrial Services | Professional Services | Research & Consulting Services |  |
| MYOH | Samindo Resources Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| MYOR | Mayora Indah Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| MYTX | Asia Pacific Investama Tbk. | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles |  |
| NAIK | Adiwarna Anugerah Abadi Tbk. | C211 | Industrials | Industrial Services | Diversified Industrial Trading | Diversified Industrial Trading |  |
| NANO | Nanotech Indonesia Global Tbk. | D421 | Consumer Non-Cyclicals | Nondurable Household Products | Personal Care Products | Personal Care Products |  |
| NASA | Andalan Perkasa Abadi Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| NASI | Wahana Inti Makmur Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| NATO | Olympus Strategic Indonesia Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| NAYZ | Hassana Boga Sejahtera Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| NCKL | Trimegah Bangun Persada Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| NELY | Pelayaran Nelly Dwi Putri Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| NEST | Esta Indonesia Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| NETV | MDTV Media Technologies Tbk. | E612 | Consumer Cyclicals | Media & Entertainment | Media | Broadcasting |  |
| NFCX | NFC Indonesia Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| NICE | Adhi Kartiko Pratama Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| NICK | Charnic Capital Tbk. | G512 | Financials | Holding & Investment Companies | Holding & Investment Companies | Investment Companies |  |
| NICL | PAM Mineral Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| NIKL | Pelat Timah Nusantara Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| NINE | Techno9 Indonesia Tbk. | I221 | Technology | Technology Hardware & Equipment | Computer Hardware | Computer Hardware |  |
| NIRO | City Retail Developments Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| NISP | Bank OCBC NISP Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| NOBU | Bank Nationalnobu Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| NPGF | Nusa Palapa Gemilang Tbk. | B112 | Basic Materials | Basic Materials | Chemicals | Agricultural Chemicals |  |
| NRCA | Nusa Raya Cipta Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| NSSS | Nusantara Sawit Sejahtera Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| NTBK | Nusatama Berkah Tbk. | C141 | Industrials | Industrial Goods | Machinery | Construction Machinery & Heavy Vehicles |  |
| NUSA | Sinergi Megah Internusa Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| NZIA | Nusantara Almazia Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| OASA | Maharaksa Biru Energi Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| OBAT | Brigit Biofarmaka Teknologi Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| OBMD | OBM Drilchem Tbk. | B113 | Basic Materials | Basic Materials | Chemicals | Specialty Chemicals |  |
| OCAP | Onix Capital Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| OILS | Indo Oil Perkasa Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| OKAS | Ancora Indonesia Resources Tbk. | B113 | Basic Materials | Basic Materials | Chemicals | Specialty Chemicals |  |
| OLIV | Atlas Nexus Group Tbk. | E211 | Consumer Cyclicals | Household Goods | Household Goods | Home Furnishings |  |
| OMED | Jayamas Medica Industri Tbk. | F112 | Healthcare | Healthcare Equipment & Providers | Healthcare Equipment & Supplies | Healthcare Supplies & Distributions |  |
| OMRE | Indonesia Prima Property Tbk | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| OPMS | Optima Prima Metal Sinergi Tbk. | B144 | Basic Materials | Basic Materials | Metals & Minerals | Iron & Steel |  |
| PACK | Abadi Nusantara Hijau Investama Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| PADA | Personel Alih Daya Tbk. | C231 | Industrials | Industrial Services | Professional Services | Human Resource & Employment Services |  |
| PADI | Minna Padi Investama Sekuritas Tbk. | G312 | Financials | Investment Service | Investment Services | Investment Banking & Brokerage Services |  |
| PALM | Provident Investasi Bersama Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| PAMG | Bima Sakti Pertiwi Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| PANI | Pantai Indah Kapuk Dua Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| PANR | Panorama Sentrawisata Tbk. | E513 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Travel Agencies |  |
| PANS | Panin Sekuritas Tbk. | G312 | Financials | Investment Service | Investment Services | Investment Banking & Brokerage Services |  |
| PART | Cipta Perdana Lancar Tbk. | E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment |  |
| PBID | Panca Budi Idaman Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| PBRX | Pan Brothers Tbk. | E411 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Clothing, Accessories & Bags |  |
| PBSA | Paramita Bangun Sarana Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| PCAR | Prima Cakrawala Abadi Tbk. | D112 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Food Retail & Distributors |  |
| PDES | Destinasi Tirta Nusantara Tbk | E513 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Travel Agencies |  |
| PDPP | Primadaya Plastisindo Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| PEGE | Panca Global Kapital Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| PEHA | Phapros Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| PEVE | Penta Valent Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| PGAS | Perusahaan Gas Negara (Persero) Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| PGEO | Pertamina Geothermal Energy Tbk. | J411 | Infrastructures | Utilities | Electric Utilities | Electric Utilities |  |
| PGJO | Bahtera Bumi Raya Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| PGLI | Pembangunan Graha Lestari Indah Tbk. | E515 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Restaurants |  |
| PGUN | Pradiksi Gunatama Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| PICO | Pelangi Indah Canindo Tbk | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| PIPA | Multi Makmur Lemindo Tbk. | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| PJAA | Pembangunan Jaya Ancol Tbk. | E514 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Recreational & Sports Facilities |  |
| PJHB | Pelayaran Jaya Hidup Baru Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| PKPK | Paragon Karya Perkasa Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| PLAN | Planet Properindo Jaya Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| PLAS | Polaris Investama Tbk | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings | NOT_ON_944_LIST (corpAction=Delisting) |
| PLIN | Plaza Indonesia Realty Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| PMJS | Putra Mandiri Jembar Tbk. | E745 | Consumer Cyclicals | Retailing | Specialty Retail | Automotive Retail |  |
| PMMP | Panca Mitra Multiperdana Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| PMUI | Prima Multi Usaha Indonesia Tbk. | E711 | Consumer Cyclicals | Retailing | Consumer Distributors | Consumer Distributors |  |
| PNBN | Bank Pan Indonesia Tbk | G111 | Financials | Banks | Banks | Banks |  |
| PNBS | Bank Panin Dubai Syariah Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| PNGO | AEP Pinago Plantations Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| PNIN | Paninvest Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| PNLF | Panin Financial Tbk. | G413 | Financials | Insurance | Insurance | Life Insurance |  |
| PNSE | Pudjiadi & Sons Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| POLA | Pool Advista Finance Tbk. | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| POLI | Pollux Hotels Group Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| POLL | Pollux Properties Indonesia Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| POLU | Golden Flower Tbk. | E411 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Clothing, Accessories & Bags |  |
| POLY | Asia Pacific Fibers Tbk | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles |  |
| POOL | Pool Advista Indonesia Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| PORT | Nusantara Pelabuhan Handal Tbk. | J113 | Infrastructures | Transportation Infrastructure | Transport Infrastructure Operator | Marine Ports & Services |  |
| POSA | Bliss Properti Indonesia Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| POWR | Cikarang Listrindo Tbk. | J411 | Infrastructures | Utilities | Electric Utilities | Electric Utilities |  |
| PPGL | Prima Globalindo Logistik Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| PPRE | PP Presisi Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| PPRI | Paperocks Indonesia Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| PPRO | PP Properti Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| PRAY | Famon Awal Bros Sedaya Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| PRDA | Prodia Widyahusada Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| PRDL | Prodia Diagnostic Line Tbk. | F112 | Healthcare | Healthcare Equipment & Providers | Healthcare Equipment & Supplies | Healthcare Supplies & Distributions |  |
| PRIM | Royal Prima Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| PSAB | J Resources Asia Pasifik Tbk. | B143 | Basic Materials | Basic Materials | Metals & Minerals | Gold |  |
| PSAT | Pancaran Samudera Transport Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| PSDN | Prasidha Aneka Niaga Tbk | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| PSGO | Palma Serasih Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| PSKT | Red Planet Indonesia Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| PSSI | IMC Pelita Logistik Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| PTBA | Bukit Asam (Persero) Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| PTDU | Djasa Ubersakti Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| PTIS | Indo Straits Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| PTMP | Mitra Pack Tbk. | C143 | Industrials | Industrial Goods | Machinery | Industrial Machinery & Components |  |
| PTMR | Master Print Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| PTPP | PP (Persero) Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| PTPS | Pulau Subur Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| PTPW | Pratama Widya Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| PTRO | Petrosea Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| PTSN | Sat Nusapersada Tbk | I211 | Technology | Technology Hardware & Equipment | Networking Equipment | Networking Equipment |  |
| PTSP | Pioneerindo Gourmet International Tbk. | E515 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Restaurants |  |
| PUDP | Pudjiadi Prestige Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| PURA | Putra Rajawali Kencana Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| PURE | Trinitan Metals and Minerals Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| PURI | Puri Global Sukses Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| PWON | Pakuwon Jati Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| PYFA | Pyridam Farma Tbk | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| PZZA | Sarimelati Kencana Tbk. | E515 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Restaurants |  |
| RAAM | Tripar Multivision Plus Tbk. | E621 | Consumer Cyclicals | Media & Entertainment | Entertainment & Movie Production | Entertainment & Movie Production |  |
| RAFI | Sari Kreasi Boga Tbk. | E515 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Restaurants |  |
| RAJA | Rukun Raharja Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| RALS | Ramayana Lestari Sentosa Tbk. | E731 | Consumer Cyclicals | Retailing | Department Stores | Department Stores |  |
| RANC | Supra Boga Lestari Tbk. | D113 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Supermarkets & Convenience Store |  |
| RANS | Rans Entertainmen Indonesia Tbk. | E621 | Consumer Cyclicals | Media & Entertainment | Entertainment & Movie Production | Entertainment & Movie Production |  |
| RATU | Raharja Energi Cepu Tbk. | A111 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Production & Refinery |  |
| RBMS | Ristia Bintang Mahkotasejati Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| RCCC | Utama Radar Cahaya Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| RDTX | Roda Vivatex Tbk | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| REAL | Repower Asia Indonesia Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| RELF | Graha Mitra Asia Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| RELI | Reliance Sekuritas Indonesia Tbk. | G312 | Financials | Investment Service | Investment Services | Investment Banking & Brokerage Services |  |
| RGAS | Kian Santang Muliatama Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| RICY | Ricky Putra Globalindo Tbk | E411 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Clothing, Accessories & Bags |  |
| RIGS | Rig Tenders Indonesia Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| RIMO | Rimo International Lestari Tbk | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| RISE | Jaya Sukses Makmur Sentosa Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| RLCO | Abadi Lestari Indonesia Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| RMKE | RMK Energy Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| RMKO | Royaltama Mulia Kontraktorindo Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| ROCK | Rockfields Properti Indonesia Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| RODA | Pikko Land Development Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| RONY | Aracord Nusantara Group Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| ROTI | Nippon Indosari Corpindo Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| RSCH | Charlie Hospital Semarang Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| RSGK | Kedoya Adyaraya Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| RUIS | Radiant Utama Interinsco Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| RUNS | Global Sukses Solusi Tbk. | I131 | Technology | Software & IT Services | Software | Software |  |
| SAFE | Steady Safe Tbk | K132 | Transportation & Logistic | Transportation | Passenger Land Transportation | Road Transportation |  |
| SAGE | Saptausaha Gemilangindah Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| SAME | Sarana Meditama Metropolitan Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| SAMF | Saraswanti Anugerah Makmur Tbk. | B112 | Basic Materials | Basic Materials | Chemicals | Agricultural Chemicals |  |
| SAPX | Satria Antaran Prima Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| SATU | Kota Satu Properti Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| SBAT | Sejahtera Bintang Abadi Textile Tbk. | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles | NOT_ON_944_LIST (corpAction=Delisting) |
| SBMA | Surya Biru Murni Acetylene Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| SCCO | Supreme Cable Manufacturing & Commerce Tbk. | C131 | Industrials | Industrial Goods | Electrical | Electrical Components & Equipment |  |
| SCMA | Surya Citra Media Tbk. | E612 | Consumer Cyclicals | Media & Entertainment | Media | Broadcasting |  |
| SCNP | Selaras Citra Nusantara Perkasa Tbk. | E212 | Consumer Cyclicals | Household Goods | Household Goods | Household Appliances |  |
| SCPI | Organon Pharma Indonesia Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| SDMU | Sidomulyo Selaras Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| SDPC | Millennium Pharmacon International Tbk. | D111 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Drug Retail & Distributors |  |
| SDRA | Bank Woori Saudara Indonesia 1906 Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| SEMA | Semacom Integrated Tbk. | A211 | Energy | Alternative Energy | Alternative Energy Equipment | Alternative Energy Equipment |  |
| SFAN | Surya Fajar Capital Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| SGER | Sumber Global Energy Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| SGRO | Prime Agri Resources Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| SHID | Hotel Sahid Jaya International Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| SHIP | Sillo Maritime Perdana Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| SICO | Sigma Energy Compressindo Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| SIDO | Industri Jamu dan Farmasi Sido Muncul Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| SILO | Siloam International Hospitals Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| SIMA | Siwani Makmur Tbk | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| SIMP | Salim Ivomas Pratama Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| SINI | Singaraja Putra Tbk. | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| SIPD | Sreeya Sewu Indonesia Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| SKBM | Sekar Bumi Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| SKLT | Sekar Laut Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| SKRN | Superkrane Mitra Utama Tbk. | C141 | Industrials | Industrial Goods | Machinery | Construction Machinery & Heavy Vehicles |  |
| SKYB | Northcliff Citranusa Indonesia Tbk. | I131 | Technology | Software & IT Services | Software | Software | NOT_ON_944_LIST (corpAction=Delisting) |
| SLIS | Gaya Abadi Sempurna Tbk. | E742 | Consumer Cyclicals | Retailing | Specialty Retail | Electronics Retail |  |
| SMAR | Sinar Mas Agro Resources and Technology Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| SMBR | Semen Baturaja (Persero) Tbk. | B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials |  |
| SMCB | Solusi Bangun Indonesia Tbk. | B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials |  |
| SMDM | Suryamas Dutamakmur Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| SMDR | Samudera Indonesia  Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| SMGA | Sumber Mineral Global Abadi Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| SMGR | Semen Indonesia (Persero) Tbk. | B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials |  |
| SMIL | Sarana Mitra Luas Tbk. | C141 | Industrials | Industrial Goods | Machinery | Construction Machinery & Heavy Vehicles |  |
| SMKL | Satyamitra Kemas Lestari Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| SMKM | Sumber Mas Konstruksi Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| SMLE | Sinergi Multi Lestarindo Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| SMMA | Sinarmas Multiartha Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| SMMT | Golden Eagle Energy Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| SMRA | Summarecon Agung Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| SMRU | SMR Utama Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| SMSM | Selamat Sempurna Tbk. | E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment |  |
| SNLK | Sunter Lakeside Hotel Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| SOCI | Soechi Lines Tbk. | A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution |  |
| SOFA | Solusi Environment Asia Tbk. | E211 | Consumer Cyclicals | Household Goods | Household Goods | Home Furnishings |  |
| SOHO | Soho Global Health Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| SOLA | Xolare RCR Energy Tbk. | B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials |  |
| SONA | Sona Topas Tourism Industry Tbk. | E731 | Consumer Cyclicals | Retailing | Department Stores | Department Stores |  |
| SOSS | ALSOK Indonesia Services Tbk. | C231 | Industrials | Industrial Services | Professional Services | Human Resource & Employment Services |  |
| SOTS | Satria Mega Kencana Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| SOUL | Mitra Tirta Buwana Tbk. | D212 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Soft Drinks |  |
| SPMA | Suparma Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| SPRE | Soraya Berjaya Indonesia Tbk. | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles |  |
| SPTO | Surya Pertiwi Tbk. | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| SQMI | Wilton Makmur Indonesia Tbk. | B143 | Basic Materials | Basic Materials | Metals & Minerals | Gold |  |
| SRAJ | Sejahteraraya Anugrahjaya Tbk. | F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers |  |
| SRIL | Sri Rejeki Isman Tbk. | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles | NOT_ON_944_LIST (corpAction=Delisting) |
| SRSN | Indo Acidatama Tbk | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| SRTG | Saratoga Investama Sedaya Tbk. | G512 | Financials | Holding & Investment Companies | Holding & Investment Companies | Investment Companies |  |
| SSIA | Surya Semesta Internusa Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| SSMS | Sawit Sumbermas Sarana Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| SSTM | Sunson Textile Manufacture Tbk | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles |  |
| STAA | Sumber Tani Agung Resources Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| STAR | Calculus Global Ventures Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| STRK | Lovina Beach Brewery Tbk. | D211 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Liquors |  |
| STTP | Siantar Top Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| SUGI | Sugih Energy Tbk. | A111 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Production & Refinery | NOT_ON_944_LIST (corpAction=Delisting) |
| SULI | SLJ Global Tbk. | B151 | Basic Materials | Basic Materials | Forestry & Paper | Timber |  |
| SUNI | Sunindo Pratama Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| SUPA | Super Bank Indonesia Tbk. | G111 | Financials | Banks | Banks | Banks |  |
| SUPR | Solusi Tunas Pratama Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| SURE | Super Energy Tbk. | A111 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Production & Refinery |  |
| SURI | Maja Agung Latexindo Tbk. | F112 | Healthcare | Healthcare Equipment & Providers | Healthcare Equipment & Supplies | Healthcare Supplies & Distributions |  |
| SWAT | Sriwahana Adityakarta Tbk. | B152 | Basic Materials | Basic Materials | Forestry & Paper | Paper |  |
| SWID | Saraswanti Indoland Development Tbk. | E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines |  |
| TALF | Tunas Alfin Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| TAMA | Lancartama Sejati Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| TAMU | Pelayaran Tamarin Samudra Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| TAPG | Triputra Agro Persada Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| TARA | Agung Semesta Sejahtera Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| TAXI | Express Transindo Utama Tbk. | K132 | Transportation & Logistic | Transportation | Passenger Land Transportation | Road Transportation |  |
| TAYS | Jaya Swarasa Agung Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| TBIG | Tower Bersama Infrastructure Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| TBLA | Tunas Baru Lampung Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| TBMS | Tembaga Mulia Semanan Tbk. | B142 | Basic Materials | Basic Materials | Metals & Minerals | Cooper | NAME_VARIANT subIndustry: 'Cooper' vs taxonomy 'Copper' |
| TCID | Mandom Indonesia Tbk. | D421 | Consumer Non-Cyclicals | Nondurable Household Products | Personal Care Products | Personal Care Products |  |
| TCPI | Transcoal Pacific Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| TDPM | Tianrong Chemicals Industry Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals | NOT_ON_944_LIST (corpAction=Delisting) |
| TEBE | Dana Brata Luhur Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| TECH | Indosterling Technomedia Tbk. | I121 | Technology | Software & IT Services | IT Services & Consulting | IT Services & Consulting |  |
| TELE | Omni Inovasi Indonesia Tbk. | E711 | Consumer Cyclicals | Retailing | Consumer Distributors | Consumer Distributors | NOT_ON_944_LIST (corpAction=Delisting) |
| TFAS | Telefast Indonesia Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| TFCO | Tifico Fiber Indonesia Tbk. | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles |  |
| TGKA | Tigaraksa Satria Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| TGRA | Terregra Asia Energy Tbk. | J411 | Infrastructures | Utilities | Electric Utilities | Electric Utilities |  |
| TGUK | Platinum Wahab Nusantara Tbk. | D221 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Dairy Products |  |
| TIFA | KDB Tifa Finance Tbk. | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| TINS | TIMAH (Persero) Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| TIRA | Tira Austenite Tbk | C211 | Industrials | Industrial Services | Diversified Industrial Trading | Diversified Industrial Trading |  |
| TIRT | Tirta Mahakam Resources Tbk | B151 | Basic Materials | Basic Materials | Forestry & Paper | Timber |  |
| TKIM | Pabrik Kertas Tjiwi Kimia Tbk. | B152 | Basic Materials | Basic Materials | Forestry & Paper | Paper |  |
| TLDN | Teladan Prima Agro Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| TLKM | Telkom Indonesia (Persero) Tbk. | J312 | Infrastructures | Telecommunication | Telecommunication Service | Integrated Telecommunication Service |  |
| TMAS | Temas Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| TMPO | Tempo Intimedia Tbk. | E614 | Consumer Cyclicals | Media & Entertainment | Media | Consumer Publishing |  |
| TNCA | Trimuda Nuansa Citra Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| TOBA | TBS Energi Utama Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| TOOL | Rohartindo Nusantara Luas Tbk. | E743 | Consumer Cyclicals | Retailing | Specialty Retail | Home Improvement Retail |  |
| TOPS | Totalindo Eka Persada Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| TOSK | Topindo Solusi Komunika Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| TOTL | Total Bangun Persada Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| TOTO | Surya Toto Indonesia Tbk. | C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures |  |
| TOWR | Sarana Menara Nusantara Tbk. | J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services |  |
| TOYS | Sunindo Adipersada Tbk. | E321 | Consumer Cyclicals | Leisure Goods | Sport Equipment & Hobbies Goods | Sport Equipment & Hobbies Goods | NOT_ON_944_LIST (corpAction=Delisting) |
| TPIA | Chandra Asri Pacific Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| TPMA | Trans Power Marine Tbk. | A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution |  |
| TRAM | Trada Alam Minera Tbk. | A121 | Energy | Oil, Gas & Coal | Coal | Coal Production |  |
| TRGU | Cerestar Indonesia Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| TRIL | Triwira Insanlestari Tbk. | C211 | Industrials | Industrial Services | Diversified Industrial Trading | Diversified Industrial Trading | NOT_ON_944_LIST (corpAction=Delisting) |
| TRIM | Trimegah Sekuritas Indonesia Tbk. | G312 | Financials | Investment Service | Investment Services | Investment Banking & Brokerage Services |  |
| TRIN | Perintis Triniti Properti Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| TRIO | Trikomsel Oke Tbk. | E742 | Consumer Cyclicals | Retailing | Specialty Retail | Electronics Retail |  |
| TRIS | Trisula International Tbk. | E411 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Clothing, Accessories & Bags |  |
| TRJA | Transkon Jaya Tbk. | K132 | Transportation & Logistic | Transportation | Passenger Land Transportation | Road Transportation |  |
| TRON | Teknologi Karya Digital Nusa Tbk. | I131 | Technology | Software & IT Services | Software | Software |  |
| TRST | Trias Sentosa Tbk. | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| TRUE | Triniti Dinamik Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| TRUK | Guna Timur Raya Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| TRUS | Trust Finance Indonesia Tbk | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| TSPC | Tempo Scan Pacific Tbk. | F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals |  |
| TUGU | Asuransi Tugu Pratama Indonesia Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| TYRE | King Tire Indonesia Tbk. | E112 | Consumer Cyclicals | Automobiles & Components | Auto Components | Tires |  |
| UANG | Pakuan Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| UCID | Uni-Charm Indonesia Tbk. | D421 | Consumer Non-Cyclicals | Nondurable Household Products | Personal Care Products | Personal Care Products |  |
| UDNG | Agro Bahari Nusantara Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| UFOE | Damai Sejahtera Abadi Tbk. | E742 | Consumer Cyclicals | Retailing | Specialty Retail | Electronics Retail |  |
| ULTJ | Ultrajaya Milk Industry & Trading Company Tbk. | D221 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Dairy Products |  |
| UNIC | Unggul Indah Cahaya Tbk. | B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals |  |
| UNIQ | Ulima Nitra Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| UNIT | Nusantara Inti Corpora Tbk | E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles | NOT_ON_944_LIST (corpAction=Delisting) |
| UNSP | Bakrie Sumatera Plantations Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| UNTD | Terang Dunia Internusa Tbk. | E321 | Consumer Cyclicals | Leisure Goods | Sport Equipment & Hobbies Goods | Sport Equipment & Hobbies Goods |  |
| UNTR | United Tractors Tbk. | C141 | Industrials | Industrial Goods | Machinery | Construction Machinery & Heavy Vehicles |  |
| UNVR | Unilever Indonesia Tbk. | D421 | Consumer Non-Cyclicals | Nondurable Household Products | Personal Care Products | Personal Care Products |  |
| URBN | Urban Jakarta Propertindo Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| UVCR | Trimegah Karya Pratama Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| VAST | Vastland Indonesia Tbk. | H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management |  |
| VERN | Verona Indah Pictures Tbk. | E621 | Consumer Cyclicals | Media & Entertainment | Entertainment & Movie Production | Entertainment & Movie Production |  |
| VICI | Victoria Care Indonesia Tbk. |  | CONSUMER GOODS INDUSTRY | Cosmetics and Household |  |  | NO_CODE (screener has no IDX-IC code) |
| VICO | Victoria Investama Tbk. | G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings |  |
| VINS | Victoria Insurance Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| VISI | Satu Visi Putra Tbk. | C223 | Industrials | Industrial Services | Commercial Services | Office Supplies |  |
| VIVA | Visi Media Asia Tbk. | E612 | Consumer Cyclicals | Media & Entertainment | Media | Broadcasting |  |
| VKTR | VKTR Teknologi Mobilitas Tbk. | E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment |  |
| VOKS | Voksel Electric Tbk. | C131 | Industrials | Industrial Goods | Electrical | Electrical Components & Equipment |  |
| VRNA | Mizuho Leasing Indonesia Tbk. | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| VTNY | Venteny Fortuna International Tbk. | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| WAPO | Wahana Pronatural Tbk. | D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops |  |
| WBSA | BSA Logistics Indonesia Tbk. | K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries |  |
| WEGE | Wijaya Karya Bangunan Gedung Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| WEHA | WEHA Transportasi Indonesia Tbk. | K132 | Transportation & Logistic | Transportation | Passenger Land Transportation | Road Transportation |  |
| WGSH | Wira Global Solusi Tbk. | I131 | Technology | Software & IT Services | Software | Software |  |
| WICO | Wicaksana Overseas International Tbk. | D112 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Food Retail & Distributors |  |
| WIDI | Widiant Jaya Krenindo Tbk. | C141 | Industrials | Industrial Goods | Machinery | Construction Machinery & Heavy Vehicles |  |
| WIFI | Solusi Sinergi Digital Tbk. | I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services |  |
| WIIM | Wismilak Inti Makmur Tbk. | D311 | Consumer Non-Cyclicals | Tobacco | Tobacco | Tobacco |  |
| WIKA | Wijaya Karya (Persero) Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| WINE | Hatten Bali Tbk. | D211 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Liquors |  |
| WINR | Winner Nusantara Jaya Tbk. | H112 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Services |  |
| WINS | Wintermar Offshore Marine Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| WIRG | WIR ASIA Tbk. | I131 | Technology | Software & IT Services | Software | Software |  |
| WMPP | Widodo Makmur Perkasa Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| WMUU | Widodo Makmur Unggas Tbk. | D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry |  |
| WOMF | Wahana Ottomitra Multiartha Tbk. | G211 | Financials | Financing Service | Consumer Financing | Consumer Financing |  |
| WOOD | Integra Indocabinet Tbk. | E211 | Consumer Cyclicals | Household Goods | Household Goods | Home Furnishings |  |
| WOWS | Ginting Jaya Energi Tbk. | A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services |  |
| WSBP | Waskita Beton Precast Tbk. | B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials |  |
| WSKT | Waskita Karya (Persero) Tbk. | J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering |  |
| WTON | Wijaya Karya Beton Tbk. | B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials |  |
| YELO | Yelooo Integra Datanet Tbk. | E522 | Consumer Cyclicals | Consumer Services | Education & Support Services | Consumer Support Services |  |
| YOII | Asuransi Digital Bersama Tbk. | G412 | Financials | Insurance | Insurance | General Insurance |  |
| YPAS | Yanaprima Hastapersada Tbk | B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging |  |
| YULE | Yulie Sekuritas Indonesia Tbk. | G312 | Financials | Investment Service | Investment Services | Investment Banking & Brokerage Services |  |
| YUPI | Yupi Indo Jelly Gum Tbk. | D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods |  |
| ZATA | Bersama Zatta Jaya Tbk. | E741 | Consumer Cyclicals | Retailing | Specialty Retail | Apparel & Textile Retail |  |
| ZBRA | Dosni Roha Indonesia Tbk. | C311 | Industrials | Multi-sector Holdings | Multi-sector Holdings | Multi-sector Holdings |  |
| ZINC | Kapuas Prima Coal Tbk. | B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals |  |
| ZONE | Mega Perintis Tbk. | E741 | Consumer Cyclicals | Retailing | Specialty Retail | Apparel & Textile Retail |  |
| ZYRX | Zyrexindo Mandiri Buana Tbk. | I221 | Technology | Technology Hardware & Equipment | Computer Hardware | Computer Hardware |  |
| INCF | Indo Komoditi Korpora Tbk. | | | | | | MISSING_FROM_SCREENER (listed 2026-11-20, no classification in this source) |
| INRU | Toba Pulp Lestari Tbk. | | | | | | MISSING_FROM_SCREENER (listed 2026-11-20, no classification in this source) |
| ITMA | Sumber Energi Andalan Tbk. | | | | | | MISSING_FROM_SCREENER (listed 2026-11-20, no classification in this source) |
| KIAS | Keramika Indonesia Assosiasi T | | | | | | MISSING_FROM_SCREENER (listed 2026-11-20, no classification in this source) |
