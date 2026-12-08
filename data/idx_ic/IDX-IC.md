# IDX Industrial Classification (IDX-IC)

Four-level classification used by the Indonesia Stock Exchange (IDX / BEI) since 25 January 2021: **Sector → Sub-Sector → Industry → Sub-Industry**.
Code format: letter = Sector (`A`), then one digit each for Sub-Sector (`A1`), Industry (`A11`) and Sub-Industry (`A111`).

- **Retrieved:** 2026-11-20 (Asia/Jakarta)
- **Primary source (official, English names + codes):** IDX Circular SE-00010/BEI/07-2026 (31 Jul 2026, effective 3 Aug 2026), Attachment 3 – https://www.idx.co.id/Media/nauhx32e/signed_se_00010_bei_2026_tampilan_informasi_perusahaan_tercatat_pada_kolom_remarks_dalam_jats.pdf
- **Cross-checks (official):** SE-00006/BEI/10-2020 original IDX-IC list – https://www.idx.co.id/media/9263/se_00006_bei_10_2020_perubahan_tampilan_informasi_klasifikasi_industri_kolom_remarks_dalam_jats.pdf ; IDX Go Public sector/industry list – https://gopublic.idx.co.id/media/1404/daftar-sektor_web-go-public_en.pdf
- **Indonesian names (unofficial mirror of IDX's published Indonesian list):** https://www.eddyelly.com/2024/01/daftar-sektor-idx-industrial.html (marked "Sumber BEI"). Industry-level (3-char) Indonesian names are not given by the mirror and are omitted; the mirror is a scraped web page, so a few ID strings may carry typos (e.g. I111). Indonesian names are in *italics*.
- **Annual re-classifications** (company moves, e.g. HRUM, PACK, ARGO in 2026) change which company sits in which sub-industry, not the taxonomy itself; no code was added/removed in the sources checked.

## Summary

| Level | Code pattern | Count |
|---|---|---|
| Sector | `A` | 12 |
| Sub-Sector | `A1` | 35 |
| Industry | `A11` | 69 |
| Sub-Industry | `A111` | 130 |

| Sector | Sub-sectors | Industries | Sub-industries | Sector index |
|---|---|---|---|---|
| A Energy | 2 | 5 | 8 | IDXENERGY |
| B Basic Materials | 1 | 5 | 15 | IDXBASIC |
| C Industrials | 3 | 8 | 15 | IDXINDUST |
| D Consumer Non-Cyclicals | 4 | 7 | 12 | IDXNONCYC |
| E Consumer Cyclicals | 7 | 14 | 32 | IDXCYCLIC |
| F Healthcare | 2 | 4 | 5 | IDXHEALTH |
| G Financials | 5 | 6 | 14 | IDXFINANCE |
| H Properties & Real Estate | 1 | 1 | 2 | IDXPROPERT |
| I Technology | 2 | 6 | 7 | IDXTECHNO |
| J Infrastructures | 4 | 7 | 10 | IDXINFRA |
| K Transportation & Logistic | 2 | 4 | 5 | IDXTRANS |
| Z Listed Investment Product | 2 | 2 | 5 | – |

## Hierarchy

### A — Energy (*Energi*)

#### A1 — Oil, Gas & Coal (*Minyak, Gas & Batu Bara*)

- **A11** — Oil & Gas
  - `A111` — Oil & Gas Production & Refinery (*Produksi & Penyulingan Minyak & Gas*)
  - `A112` — Oil & Gas Storage & Distribution (*Penyimpanan & Distribusi Minyak & Gas*)
- **A12** — Coal
  - `A121` — Coal Production (*Produksi Batu Bara*)
  - `A122` — Coal Distribution (*Distribusi Batu bara*)
- **A13** — Oil, Gas & Coal Supports
  - `A131` — Oil & Gas Drilling Service (*Jasa Pengeboran Minyak & Gas*)
  - `A132` — Oil, Gas & Coal Equipment & Services (*Jasa, Perlengkapan Minyak, Gas & Batu Bara*)

#### A2 — Alternative Energy (*Energi Alternatif*)

- **A21** — Alternative Energy Equipment
  - `A211` — Alternative Energy Equipment (*Peralatan Energi Alternatif*)
- **A22** — Alternative Fuels
  - `A221` — Alternative Fuels (*Bahan Bakar Alternatif*)

### B — Basic Materials (*Barang Baku*)

#### B1 — Basic Materials (*Barang Baku*)

- **B11** — Chemicals
  - `B111` — Basic Chemicals (*Barang Kimia Dasar*)
  - `B112` — Agricultural Chemicals (*Barang Kimia Pertanian*)
  - `B113` — Specialty Chemicals (*Barang Kimia Khusus*)
- **B12** — Construction Materials
  - `B121` — Construction Materials (*Material Konstruksi*)
- **B13** — Containers & Packaging
  - `B131` — Containers & Packaging (*Wadah & Kemasan*)
- **B14** — Metals & Minerals
  - `B141` — Aluminium (*Aluminium*)
  - `B142` — Copper (*Tembaga*)
  - `B143` — Gold (*Emas*)
  - `B144` — Iron & Steel (*Baja & Besi*)
  - `B145` — Precious Metals & Minerals (*Logam & Mineral Mulia*)
  - `B146` — Diversified Metals & Minerals (*Logam & Mineral Lainnya*)
  - `B147` — Mining Equipment & Services (*Jasa & Perlengkapan Pertambangan*)
- **B15** — Forestry & Paper
  - `B151` — Timber (*Kayu*)
  - `B152` — Paper (*Kertas*)
  - `B153` — Diversified Forest (*Produk Hutan Lainnya*)

### C — Industrials (*Perindustrian*)

#### C1 — Industrial Goods (*Barang Perindustrian*)

- **C11** — Aerospace & Defense
  - `C111` — Aerospace & Defense (*Kedirgantaraan & Pertahanan*)
- **C12** — Building Products & Fixtures
  - `C121` — Building Products & Fixtures (*Produk & Perlengkapan Bangunan*)
- **C13** — Electrical
  - `C131` — Electrical Components & Equipment (*Komponen & Peralatan Kelistrikan*)
  - `C132` — Heavy Electrical Equipment (*Alat Kelistrikan Berat*)
- **C14** — Machinery
  - `C141` — Construction Machinery & Heavy Vehicles (*Mesin Konstruksi & Kendaraan Berat*)
  - `C142` — Agricultural & Farm Machinery (*Mesin Pertanian*)
  - `C143` — Industrial Machinery & Components (*Mesin & Komponen Perindustrian*)

#### C2 — Industrial Services (*Jasa Perindustrian*)

- **C21** — Diversified Industrial Trading
  - `C211` — Diversified Industrial Trading (*Perdagangan Aneka Barang Perindustrian*)
- **C22** — Commercial Services
  - `C221` — Commercial Printing (*Percetakan Komersial*)
  - `C222` — Environmental & Facilities Services (*Jasa Pengelolaan Lingkungan & Sarana*)
  - `C223` — Office Supplies (*Peralatan Kantor*)
  - `C224` — Business Support Services (*Jasa Pendukung Bisnis*)
- **C23** — Professional Services
  - `C231` — Human Resource & Employment Services (*Jasa Personalia*)
  - `C232` — Research & Consulting Services (*Jasa Penelitian & Konsultasi*)

#### C3 — Multi-sector Holdings (*Perusahaan Holding Multi Sektor*)

- **C31** — Multi-sector Holdings
  - `C311` — Multi-sector Holdings (*Perusahaan Holding Multi Sektor*)

### D — Consumer Non-Cyclicals (*Barang Konsumen Primer*)

#### D1 — Food & Staples Retailing (*Perdagangan Ritel Barang Primer*)

- **D11** — Food & Staples Retailing
  - `D111` — Drug Retail & Distributors (*Ritel & Distributor Obat-obatan*)
  - `D112` — Food Retail & Distributors (*Ritel & Distributor Makanan*)
  - `D113` — Supermarkets & Convenience Store (*Supermarket*)

#### D2 — Food & Beverage (*Makanan & Minuman*)

- **D21** — Beverages
  - `D211` — Liquors (*Minuman Keras*)
  - `D212` — Soft Drinks (*Minuman Ringan*)
- **D22** — Processed Foods
  - `D221` — Dairy Products (*Produk Susu Olahan*)
  - `D222` — Processed Foods (*Makanan Olahan*)
- **D23** — Agricultural Products
  - `D231` — Fish, Meat, & Poultry (*Ikan, Daging & Produk Unggas*)
  - `D232` — Plantations & Crops (*Perkebunan & Tanaman Pangan*)

#### D3 — Tobacco (*Rokok*)

- **D31** — Tobacco
  - `D311` — Tobacco (*Rokok*)

#### D4 — Nondurable Household Products (*Produk Rumah Tangga Tidak Tahan Lama*)

- **D41** — Household Products
  - `D411` — Household Products (*Produk Keperluan Rumah Tangga*)
- **D42** — Personal Care Products
  - `D421` — Personal Care Products (*Produk Perawatan Tubuh*)

### E — Consumer Cyclicals (*Barang Konsumen Non-Primer*)

#### E1 — Automobiles & Components (*Otomotif & Komponen Otomotif*)

- **E11** — Auto Components
  - `E111` — Auto Parts & Equipment (*Suku Cadang Otomotif*)
  - `E112` — Tires (*Ban*)
- **E12** — Automobiles
  - `E121` — Car Manufacturers (*Produsen Mobil*)
  - `E122` — Motorcycle Manufacturers (*Produsen Motor*)

#### E2 — Household Goods (*Barang Rumah Tangga*)

- **E21** — Household Goods
  - `E211` — Home Furnishings (*Produsen Furnitur Rumah*)
  - `E212` — Household Appliances (*Peralatan Rumah Tangga*)
  - `E213` — Housewares & Specialties (*Perlengkapan Rumah Tangga*)

#### E3 — Leisure Goods (*Barang Rekreasi*)

- **E31** — Consumer Electronics
  - `E311` — Consumer Electronics (*Barang Elektronik Konsumen*)
- **E32** — Sport Equipment & Hobbies Goods
  - `E321` — Sport Equipment & Hobbies Goods (*Peralatan Olah Raga & Barang Hobi*)

#### E4 — Apparel & Luxury Goods (*Pakaian & Barang Mewah /*)

- **E41** — Apparel & Luxury Goods
  - `E411` — Clothing, Accessories & Bags (*Pakaian, Aksesoris & Tas*)
  - `E412` — Footwear (*Alas Kaki*)
  - `E413` — Textiles (*Tekstil*)

#### E5 — Consumer Services (*Jasa Konsumen*)

- **E51** — Tourism & Recreation
  - `E511` — Gaming Venue (*Fasilitas Permainan*)
  - `E512` — Hotels, Resorts & Cruise Lines (*Hotel, Resor & Kapal Pesiar*)
  - `E513` — Travel Agencies (*Agen Perjalanan*)
  - `E514` — Recreational & Sports Facilities (*Fasilitas Rekreasi & Olah Raga*)
  - `E515` — Restaurants (*Rumah Makan*)
- **E52** — Education & Support Services
  - `E521` — Education Services (*Jasa Pendidikan*)
  - `E522` — Consumer Support Services (*Jasa Penunjang Konsumen*)

#### E6 — Media & Entertainment (*Media & Hiburan*)

- **E61** — Media
  - `E611` — Advertising (*Periklanan*)
  - `E612` — Broadcasting (*Penyiaran*)
  - `E613` — Cable & Satellite (*Penyiaran Berbayar*)
  - `E614` — Consumer Publishing (*Penerbitan*)
- **E62** — Entertainment & Movie Production
  - `E621` — Entertainment & Movie Production (*Hiburan & Film*)

#### E7 — Retailing (*Perdagangan Ritel*)

- **E71** — Consumer Distributors
  - `E711` — Consumer Distributors (*Distributor Barang Konsumen*)
- **E72** — Internet & Homeshop Retail
  - `E721` — Internet & Homeshop Retail (*Ritel Internet & Homeshop*)
- **E73** — Department Stores
  - `E731` — Department Stores (*Department Store*)
- **E74** — Specialty Retail
  - `E741` — Apparel & Textile Retail (*Ritel Pakaian & Tekstil*)
  - `E742` — Electronics Retail (*Ritel Elektronik*)
  - `E743` — Home Improvement Retail (*Ritel Barang Rumah Tangga*)
  - `E744` — Specialty Stores (*Toko Khusus*)
  - `E745` — Automotive Retail (*Ritel Otomotif*)

### F — Healthcare (*Kesehatan*)

#### F1 — Healthcare Equipment & Providers (*Jasa & Peralatan Kesehatan*)

- **F11** — Healthcare Equipment & Supplies
  - `F111` — Healthcare Equipment (*Peralatan Kesehatan*)
  - `F112` — Healthcare Supplies & Distributions (*Penyedia & Distribusi Perlengkapan Kesehatan*)
- **F12** — Healthcare Providers
  - `F121` — Healthcare Providers (*Penyedia Jasa Kesehatan*)

#### F2 — Pharmaceuticals & Health Care Research (*Farmasi & Riset Kesehatan*)

- **F21** — Pharmaceuticals
  - `F211` — Pharmaceuticals (*Farmasi*)
- **F22** — Healthcare Research
  - `F221` — Healthcare Research (*Riset Kesehatan*)

### G — Financials (*Keuangan*)

#### G1 — Banks (*Bank*)

- **G11** — Banks
  - `G111` — Banks (*Bank*)

#### G2 — Financing Service (*Jasa Pembiayaan*)

- **G21** — Consumer Financing
  - `G211` — Consumer Financing (*Pembiayaan Konsumen*)
- **G22** — Business Financing
  - `G221` — Venture Capital (*Modal Ventura*)
  - `G222` — Specialize Business Financing (*Pembiayaan Usaha Khusus*)

#### G3 — Investment Service (*Jasa Investasi*)

- **G31** — Investment Services
  - `G311` — Investment Management (*Manajemen Investasi*)
  - `G312` — Investment Banking & Brokerage Services (*Bank Investasi & Perantara Perdagangan*)
  - `G313` — Market Operators (*Penyelenggara Pasar*)
  - `G314` — Investment Service Support (*Pendukung Jasa Investasi*)

#### G4 — Insurance (*Asuransi*)

- **G41** — Insurance
  - `G411` — Insurance Brokers (*Pialang Asuransi*)
  - `G412` — General Insurance (*Asuransi Umum*)
  - `G413` — Life Insurance (*Asuransi Jiwa*)
  - `G414` — Reinsurance (*Reasuransi*)

#### G5 — Holding & Investment Companies (*Perusahaan Holding & Investasi*)

- **G51** — Holding & Investment Companies
  - `G511` — Financial Holdings (*Perusahaan Holding Keuangan*)
  - `G512` — Investment Companies (*Perusahaan Investasi*)

### H — Properties & Real Estate (*Properti & Real Estat*)

#### H1 — Properties & Real Estate (*Properti & Real Estat*)

- **H11** — Real Estate Management & Development
  - `H111` — Real Estate Development & Management (*Pengembang & Operator Real Estat*)
  - `H112` — Real Estate Services (*Jasa Real Estat*)

### I — Technology (*Teknologi*)

#### I1 — Software & IT Services (*Perangkat Lunak & Jasa TI*)

- **I11** — Online Applications & Services
  - `I111` — Online Applications & Services (*Aplikasi & Jasa Internet Online*)
- **I12** — IT Services & Consulting
  - `I121` — IT Services & Consulting (*Jasa & Konsultan TI*)
- **I13** — Software
  - `I131` — Software (*Perangkat Lunak*)

#### I2 — Technology Hardware & Equipment (*Perangkat Keras & Peralatan Teknologi*)

- **I21** — Networking Equipment
  - `I211` — Networking Equipment (*Peralatan Jaringan*)
- **I22** — Computer Hardware
  - `I221` — Computer Hardware (*Perangkat Komputer*)
- **I23** — Electronic Equipment, Instruments & Components
  - `I231` — Electronic Equipment & Instruments (*Perangkat & Instrumen Elektronik*)
  - `I232` — Electronic Components & Semiconductors (*Komponen Elektronik & Semi Konduktor*)

### J — Infrastructures (*Infrastruktur*)

#### J1 — Transportation Infrastructure (*Infrastruktur Transportasi*)

- **J11** — Transport Infrastructure Operator
  - `J111` — Airport Operators (*Operator Bandar Udara*)
  - `J112` — Highways & Railtracks (*Operator Jalan Tol & Rel*)
  - `J113` — Marine Ports & Services (*Operator Pelabuhan*)

#### J2 — Heavy Constructions & Civil Engineering (*Konstruksi Bangunan*)

- **J21** — Heavy Constructions & Civil Engineering
  - `J211` — Heavy Constructions & Civil Engineering (*Konstruksi Bangunan*)

#### J3 — Telecommunication (*Telekomunikasi*)

- **J31** — Telecommunication Service
  - `J311` — Wired Telecommunication Service (*Jasa Telekomunikasi Kabel*)
  - `J312` — Integrated Telecommunication Service (*Jasa Telekomunikasi Terintegrasi*)
- **J32** — Wireless Telecommunication Services
  - `J321` — Wireless Telecommunication Services (*Jasa Telekomunikasi Nirkabel*)

#### J4 — Utilities (*Utilitas*)

- **J41** — Electric Utilities
  - `J411` — Electric Utilities (*Utilitas Listrik*)
- **J42** — Gas Utilities
  - `J421` — Gas Utilities (*Utilitas Gas*)
- **J43** — Water Utilities
  - `J431` — Water Utilities (*Utilitas Air*)

### K — Transportation & Logistic (*Transportasi & Logistik*)

#### K1 — Transportation (*Transportasi*)

- **K11** — Airlines
  - `K111` — Airlines (*Maskapai Penerbangan*)
- **K12** — Passenger Marine Transportation
  - `K121` — Passenger Marine Transportation (*Pengangkutan Laut Penumpang*)
- **K13** — Passenger Land Transportation
  - `K131` — Rail (*Kereta Api*)
  - `K132` — Road Transportation (*Transportasi Jalanan*)

#### K2 — Logistics & Deliveries (*Logistik & Pengantaran*)

- **K21** — Logistics & Deliveries
  - `K211` — Logistics & Deliveries (*Logistik & Pengantaran*)

### Z — Listed Investment Product (*Produk Investasi Tercatat*)

#### Z1 — Investment Trusts (*Kontrak Investasi Kolektif*)

- **Z11** — Investment Trusts
  - `Z111` — Mutual Fund / ETFs (*Reksadana / ETF*)
  - `Z112` — Real Estate Investment Trusts (*Dana Investasi Real Estate*)
  - `Z113` — Infrastructure Investment Trusts (*Dana Investasi Infrastruktur*)

#### Z2 — Bonds (*Obligasi*)

- **Z21** — Bonds
  - `Z211` — Government Bonds (*Obligasi Pemerintah*)
  - `Z212` — Corporate Bonds (*Obligasi Korporasi*)

## Flat table

| Code | Sector | Sub-Sector | Industry | Sub-Industry | Sub-Industry (ID) |
|---|---|---|---|---|---|
| A111 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Production & Refinery | Produksi & Penyulingan Minyak & Gas |
| A112 | Energy | Oil, Gas & Coal | Oil & Gas | Oil & Gas Storage & Distribution | Penyimpanan & Distribusi Minyak & Gas |
| A121 | Energy | Oil, Gas & Coal | Coal | Coal Production | Produksi Batu Bara |
| A122 | Energy | Oil, Gas & Coal | Coal | Coal Distribution | Distribusi Batu bara |
| A131 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil & Gas Drilling Service | Jasa Pengeboran Minyak & Gas |
| A132 | Energy | Oil, Gas & Coal | Oil, Gas & Coal Supports | Oil, Gas & Coal Equipment & Services | Jasa, Perlengkapan Minyak, Gas & Batu Bara |
| A211 | Energy | Alternative Energy | Alternative Energy Equipment | Alternative Energy Equipment | Peralatan Energi Alternatif |
| A221 | Energy | Alternative Energy | Alternative Fuels | Alternative Fuels | Bahan Bakar Alternatif |
| B111 | Basic Materials | Basic Materials | Chemicals | Basic Chemicals | Barang Kimia Dasar |
| B112 | Basic Materials | Basic Materials | Chemicals | Agricultural Chemicals | Barang Kimia Pertanian |
| B113 | Basic Materials | Basic Materials | Chemicals | Specialty Chemicals | Barang Kimia Khusus |
| B121 | Basic Materials | Basic Materials | Construction Materials | Construction Materials | Material Konstruksi |
| B131 | Basic Materials | Basic Materials | Containers & Packaging | Containers & Packaging | Wadah & Kemasan |
| B141 | Basic Materials | Basic Materials | Metals & Minerals | Aluminium | Aluminium |
| B142 | Basic Materials | Basic Materials | Metals & Minerals | Copper | Tembaga |
| B143 | Basic Materials | Basic Materials | Metals & Minerals | Gold | Emas |
| B144 | Basic Materials | Basic Materials | Metals & Minerals | Iron & Steel | Baja & Besi |
| B145 | Basic Materials | Basic Materials | Metals & Minerals | Precious Metals & Minerals | Logam & Mineral Mulia |
| B146 | Basic Materials | Basic Materials | Metals & Minerals | Diversified Metals & Minerals | Logam & Mineral Lainnya |
| B147 | Basic Materials | Basic Materials | Metals & Minerals | Mining Equipment & Services | Jasa & Perlengkapan Pertambangan |
| B151 | Basic Materials | Basic Materials | Forestry & Paper | Timber | Kayu |
| B152 | Basic Materials | Basic Materials | Forestry & Paper | Paper | Kertas |
| B153 | Basic Materials | Basic Materials | Forestry & Paper | Diversified Forest | Produk Hutan Lainnya |
| C111 | Industrials | Industrial Goods | Aerospace & Defense | Aerospace & Defense | Kedirgantaraan & Pertahanan |
| C121 | Industrials | Industrial Goods | Building Products & Fixtures | Building Products & Fixtures | Produk & Perlengkapan Bangunan |
| C131 | Industrials | Industrial Goods | Electrical | Electrical Components & Equipment | Komponen & Peralatan Kelistrikan |
| C132 | Industrials | Industrial Goods | Electrical | Heavy Electrical Equipment | Alat Kelistrikan Berat |
| C141 | Industrials | Industrial Goods | Machinery | Construction Machinery & Heavy Vehicles | Mesin Konstruksi & Kendaraan Berat |
| C142 | Industrials | Industrial Goods | Machinery | Agricultural & Farm Machinery | Mesin Pertanian |
| C143 | Industrials | Industrial Goods | Machinery | Industrial Machinery & Components | Mesin & Komponen Perindustrian |
| C211 | Industrials | Industrial Services | Diversified Industrial Trading | Diversified Industrial Trading | Perdagangan Aneka Barang Perindustrian |
| C221 | Industrials | Industrial Services | Commercial Services | Commercial Printing | Percetakan Komersial |
| C222 | Industrials | Industrial Services | Commercial Services | Environmental & Facilities Services | Jasa Pengelolaan Lingkungan & Sarana |
| C223 | Industrials | Industrial Services | Commercial Services | Office Supplies | Peralatan Kantor |
| C224 | Industrials | Industrial Services | Commercial Services | Business Support Services | Jasa Pendukung Bisnis |
| C231 | Industrials | Industrial Services | Professional Services | Human Resource & Employment Services | Jasa Personalia |
| C232 | Industrials | Industrial Services | Professional Services | Research & Consulting Services | Jasa Penelitian & Konsultasi |
| C311 | Industrials | Multi-sector Holdings | Multi-sector Holdings | Multi-sector Holdings | Perusahaan Holding Multi Sektor |
| D111 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Drug Retail & Distributors | Ritel & Distributor Obat-obatan |
| D112 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Food Retail & Distributors | Ritel & Distributor Makanan |
| D113 | Consumer Non-Cyclicals | Food & Staples Retailing | Food & Staples Retailing | Supermarkets & Convenience Store | Supermarket |
| D211 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Liquors | Minuman Keras |
| D212 | Consumer Non-Cyclicals | Food & Beverage | Beverages | Soft Drinks | Minuman Ringan |
| D221 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Dairy Products | Produk Susu Olahan |
| D222 | Consumer Non-Cyclicals | Food & Beverage | Processed Foods | Processed Foods | Makanan Olahan |
| D231 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Fish, Meat, & Poultry | Ikan, Daging & Produk Unggas |
| D232 | Consumer Non-Cyclicals | Food & Beverage | Agricultural Products | Plantations & Crops | Perkebunan & Tanaman Pangan |
| D311 | Consumer Non-Cyclicals | Tobacco | Tobacco | Tobacco | Rokok |
| D411 | Consumer Non-Cyclicals | Nondurable Household Products | Household Products | Household Products | Produk Keperluan Rumah Tangga |
| D421 | Consumer Non-Cyclicals | Nondurable Household Products | Personal Care Products | Personal Care Products | Produk Perawatan Tubuh |
| E111 | Consumer Cyclicals | Automobiles & Components | Auto Components | Auto Parts & Equipment | Suku Cadang Otomotif |
| E112 | Consumer Cyclicals | Automobiles & Components | Auto Components | Tires | Ban |
| E121 | Consumer Cyclicals | Automobiles & Components | Automobiles | Car Manufacturers | Produsen Mobil |
| E122 | Consumer Cyclicals | Automobiles & Components | Automobiles | Motorcycle Manufacturers | Produsen Motor |
| E211 | Consumer Cyclicals | Household Goods | Household Goods | Home Furnishings | Produsen Furnitur Rumah |
| E212 | Consumer Cyclicals | Household Goods | Household Goods | Household Appliances | Peralatan Rumah Tangga |
| E213 | Consumer Cyclicals | Household Goods | Household Goods | Housewares & Specialties | Perlengkapan Rumah Tangga |
| E311 | Consumer Cyclicals | Leisure Goods | Consumer Electronics | Consumer Electronics | Barang Elektronik Konsumen |
| E321 | Consumer Cyclicals | Leisure Goods | Sport Equipment & Hobbies Goods | Sport Equipment & Hobbies Goods | Peralatan Olah Raga & Barang Hobi |
| E411 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Clothing, Accessories & Bags | Pakaian, Aksesoris & Tas |
| E412 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Footwear | Alas Kaki |
| E413 | Consumer Cyclicals | Apparel & Luxury Goods | Apparel & Luxury Goods | Textiles | Tekstil |
| E511 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Gaming Venue | Fasilitas Permainan |
| E512 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Hotels, Resorts & Cruise Lines | Hotel, Resor & Kapal Pesiar |
| E513 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Travel Agencies | Agen Perjalanan |
| E514 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Recreational & Sports Facilities | Fasilitas Rekreasi & Olah Raga |
| E515 | Consumer Cyclicals | Consumer Services | Tourism & Recreation | Restaurants | Rumah Makan |
| E521 | Consumer Cyclicals | Consumer Services | Education & Support Services | Education Services | Jasa Pendidikan |
| E522 | Consumer Cyclicals | Consumer Services | Education & Support Services | Consumer Support Services | Jasa Penunjang Konsumen |
| E611 | Consumer Cyclicals | Media & Entertainment | Media | Advertising | Periklanan |
| E612 | Consumer Cyclicals | Media & Entertainment | Media | Broadcasting | Penyiaran |
| E613 | Consumer Cyclicals | Media & Entertainment | Media | Cable & Satellite | Penyiaran Berbayar |
| E614 | Consumer Cyclicals | Media & Entertainment | Media | Consumer Publishing | Penerbitan |
| E621 | Consumer Cyclicals | Media & Entertainment | Entertainment & Movie Production | Entertainment & Movie Production | Hiburan & Film |
| E711 | Consumer Cyclicals | Retailing | Consumer Distributors | Consumer Distributors | Distributor Barang Konsumen |
| E721 | Consumer Cyclicals | Retailing | Internet & Homeshop Retail | Internet & Homeshop Retail | Ritel Internet & Homeshop |
| E731 | Consumer Cyclicals | Retailing | Department Stores | Department Stores | Department Store |
| E741 | Consumer Cyclicals | Retailing | Specialty Retail | Apparel & Textile Retail | Ritel Pakaian & Tekstil |
| E742 | Consumer Cyclicals | Retailing | Specialty Retail | Electronics Retail | Ritel Elektronik |
| E743 | Consumer Cyclicals | Retailing | Specialty Retail | Home Improvement Retail | Ritel Barang Rumah Tangga |
| E744 | Consumer Cyclicals | Retailing | Specialty Retail | Specialty Stores | Toko Khusus |
| E745 | Consumer Cyclicals | Retailing | Specialty Retail | Automotive Retail | Ritel Otomotif |
| F111 | Healthcare | Healthcare Equipment & Providers | Healthcare Equipment & Supplies | Healthcare Equipment | Peralatan Kesehatan |
| F112 | Healthcare | Healthcare Equipment & Providers | Healthcare Equipment & Supplies | Healthcare Supplies & Distributions | Penyedia & Distribusi Perlengkapan Kesehatan |
| F121 | Healthcare | Healthcare Equipment & Providers | Healthcare Providers | Healthcare Providers | Penyedia Jasa Kesehatan |
| F211 | Healthcare | Pharmaceuticals & Health Care Research | Pharmaceuticals | Pharmaceuticals | Farmasi |
| F221 | Healthcare | Pharmaceuticals & Health Care Research | Healthcare Research | Healthcare Research | Riset Kesehatan |
| G111 | Financials | Banks | Banks | Banks | Bank |
| G211 | Financials | Financing Service | Consumer Financing | Consumer Financing | Pembiayaan Konsumen |
| G221 | Financials | Financing Service | Business Financing | Venture Capital | Modal Ventura |
| G222 | Financials | Financing Service | Business Financing | Specialize Business Financing | Pembiayaan Usaha Khusus |
| G311 | Financials | Investment Service | Investment Services | Investment Management | Manajemen Investasi |
| G312 | Financials | Investment Service | Investment Services | Investment Banking & Brokerage Services | Bank Investasi & Perantara Perdagangan |
| G313 | Financials | Investment Service | Investment Services | Market Operators | Penyelenggara Pasar |
| G314 | Financials | Investment Service | Investment Services | Investment Service Support | Pendukung Jasa Investasi |
| G411 | Financials | Insurance | Insurance | Insurance Brokers | Pialang Asuransi |
| G412 | Financials | Insurance | Insurance | General Insurance | Asuransi Umum |
| G413 | Financials | Insurance | Insurance | Life Insurance | Asuransi Jiwa |
| G414 | Financials | Insurance | Insurance | Reinsurance | Reasuransi |
| G511 | Financials | Holding & Investment Companies | Holding & Investment Companies | Financial Holdings | Perusahaan Holding Keuangan |
| G512 | Financials | Holding & Investment Companies | Holding & Investment Companies | Investment Companies | Perusahaan Investasi |
| H111 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Development & Management | Pengembang & Operator Real Estat |
| H112 | Properties & Real Estate | Properties & Real Estate | Real Estate Management & Development | Real Estate Services | Jasa Real Estat |
| I111 | Technology | Software & IT Services | Online Applications & Services | Online Applications & Services | Aplikasi & Jasa Internet Online |
| I121 | Technology | Software & IT Services | IT Services & Consulting | IT Services & Consulting | Jasa & Konsultan TI |
| I131 | Technology | Software & IT Services | Software | Software | Perangkat Lunak |
| I211 | Technology | Technology Hardware & Equipment | Networking Equipment | Networking Equipment | Peralatan Jaringan |
| I221 | Technology | Technology Hardware & Equipment | Computer Hardware | Computer Hardware | Perangkat Komputer |
| I231 | Technology | Technology Hardware & Equipment | Electronic Equipment, Instruments & Components | Electronic Equipment & Instruments | Perangkat & Instrumen Elektronik |
| I232 | Technology | Technology Hardware & Equipment | Electronic Equipment, Instruments & Components | Electronic Components & Semiconductors | Komponen Elektronik & Semi Konduktor |
| J111 | Infrastructures | Transportation Infrastructure | Transport Infrastructure Operator | Airport Operators | Operator Bandar Udara |
| J112 | Infrastructures | Transportation Infrastructure | Transport Infrastructure Operator | Highways & Railtracks | Operator Jalan Tol & Rel |
| J113 | Infrastructures | Transportation Infrastructure | Transport Infrastructure Operator | Marine Ports & Services | Operator Pelabuhan |
| J211 | Infrastructures | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Heavy Constructions & Civil Engineering | Konstruksi Bangunan |
| J311 | Infrastructures | Telecommunication | Telecommunication Service | Wired Telecommunication Service | Jasa Telekomunikasi Kabel |
| J312 | Infrastructures | Telecommunication | Telecommunication Service | Integrated Telecommunication Service | Jasa Telekomunikasi Terintegrasi |
| J321 | Infrastructures | Telecommunication | Wireless Telecommunication Services | Wireless Telecommunication Services | Jasa Telekomunikasi Nirkabel |
| J411 | Infrastructures | Utilities | Electric Utilities | Electric Utilities | Utilitas Listrik |
| J421 | Infrastructures | Utilities | Gas Utilities | Gas Utilities | Utilitas Gas |
| J431 | Infrastructures | Utilities | Water Utilities | Water Utilities | Utilitas Air |
| K111 | Transportation & Logistic | Transportation | Airlines | Airlines | Maskapai Penerbangan |
| K121 | Transportation & Logistic | Transportation | Passenger Marine Transportation | Passenger Marine Transportation | Pengangkutan Laut Penumpang |
| K131 | Transportation & Logistic | Transportation | Passenger Land Transportation | Rail | Kereta Api |
| K132 | Transportation & Logistic | Transportation | Passenger Land Transportation | Road Transportation | Transportasi Jalanan |
| K211 | Transportation & Logistic | Logistics & Deliveries | Logistics & Deliveries | Logistics & Deliveries | Logistik & Pengantaran |
| Z111 | Listed Investment Product | Investment Trusts | Investment Trusts | Mutual Fund / ETFs | Reksadana / ETF |
| Z112 | Listed Investment Product | Investment Trusts | Investment Trusts | Real Estate Investment Trusts | Dana Investasi Real Estate |
| Z113 | Listed Investment Product | Investment Trusts | Investment Trusts | Infrastructure Investment Trusts | Dana Investasi Infrastruktur |
| Z211 | Listed Investment Product | Bonds | Bonds | Government Bonds | Obligasi Pemerintah |
| Z212 | Listed Investment Product | Bonds | Bonds | Corporate Bonds | Obligasi Korporasi |

## Notes

- Spellings follow the 2026 circular (e.g. `Aluminium`, `Copper`; the 2020 circular had `Aluminum`, `Cooper`). Other names are as published (e.g. `Specialize Business Financing`, `Transportation & Logistic`).
- The 2026 circular's PDF text layer is garbled at page breaks; the affected rows were reconstructed from the clean 2020 circular, whose names for those rows are identical, and cross-checked against the mirror (130/130 sub-industry names match).
- `Z` (Listed Investment Product) covers funds/ETFs/REITs/bonds and has no sector index; it is the 12th "sector" alongside A–K.
