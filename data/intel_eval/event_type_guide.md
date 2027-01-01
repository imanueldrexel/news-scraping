# Event type precision judging guide (SYS-322, ADR-041 P0-4 / ADR-035)

Each item pairs an Indonesian news article (headline and lead) with one proposed `event_type` from the closed 16-class `EVENT_TYPES` taxonomy (`newscrawler/core/knowledge_extractor.py`) and that class's definition.
The question: does this article's **primary reported event or topic** accurately match the proposed `event_type`?

**Closed 16-class taxonomy definitions:**
- **earnings_report**: Company financial results or financial statements (*laporan keuangan*, *kinerja keuangan*) reporting quarterly or annual net profit (*laba bersih*), net loss (*rugi bersih*), revenue (*pendapatan*), or EBITDA of a company/issuer.
- **corporate_action**: Material corporate actions and company business moves: M&A (*akuisisi*, *merger*, *ambil alih*), dividends (*dividen*), rights issue / HMETD, private placement / PMTHMETD, IPO, bond issuance, stock split, share buyback, RUPS/RUPSLB decisions, C-suite/board appointments, or major corporate expansion/partnerships.
- **policy_announcement**: Government, ministry, president, central bank (BI), OJK, or public authority announcing a policy, government program, subsidy, fiscal/monetary stance, budget priority, or strategic public initiative (*kebijakan pemerintah*, *program prioritas*).
- **regulation_law**: Enactment, amendment, drafting, or enforcement of a law, statute, government regulation, ministerial decree, or formal rule (*UU*, *RUU*, *PP*, *Perpres*, *Permen*, *POJK*, *aturan baru*, *regulasi*).
- **market_movement**: Financial market price action and trading recaps: stock index (*IHSG*, *LQ45*), individual share price rally/drop (*saham melesat/anjlok*), Rupiah exchange rate (*nilai tukar rupiah*), bond yields, or foreign fund flows.
- **commodity_price**: Price movements, benchmarks, or market updates for physical commodities: gold (*harga emas Antam/spot*), crude oil (*minyak mentah*), coal (*batu bara*), CPO/palm oil, nickel, tin, or staple food/agricultural commodity prices.
- **economic_data**: Official macroeconomic statistics and economic indicators: GDP (*pertumbuhan ekonomi*), inflation (*inflasi*), CPI, PMI, trade balance (*neraca perdagangan*), foreign exchange reserves (*cadangan devisa*), unemployment rate, or BPS/BI statistical releases.
- **legal_case**: Court proceedings, lawsuits, trials, indictments, verdicts, appeals, arbitration, Constitutional Court (*MK*) rulings, or formal prosecution/KPK judicial proceedings (*sidang*, *gugatan*, *vonis*, *kasasi*, *penetapan tersangka di pengadilan/KPK*).
- **crime**: Criminal acts, police arrests, investigations, theft, robbery, murder, fraud, narcotics, cybercrime, illegal mining/logging, or law-enforcement crackdowns (*polisi tangkap*, *pembunuhan*, *pencurian*, *narkoba*, *penipuan*, *begal*).
- **accident**: Unintentional transport, industrial, or workplace mishaps: traffic collisions (*kecelakaan lalu lintas*, *tabrakan*), plane/train/ship accidents, accidental building/factory fires, or drownings.
- **disaster**: Natural disasters and severe weather events: earthquakes (*gempa bumi*), floods (*banjir*), landslides (*longsor*), volcanic eruptions (*erupsi*), tsunamis, forest/land fires (*karhutla*), or extreme droughts.
- **politics_election**: Elections (*Pemilu*, *Pilpres*, *Pilkada*, *KPU*, *Bawaslu*), political party dynamics, coalition talks, parliamentary politics (*DPR*), campaign events, cabinet reshuffles, or political rivalries.
- **international_relations**: Diplomacy, foreign policy, bilateral/multilateral summits (*ASEAN*, *G20*, *PBB*), foreign wars and geopolitical conflicts, international trade/tariff disputes, or state visits by foreign leaders.
- **social_welfare**: Public welfare, healthcare (*BPJS*, *layanan kesehatan*), education (*pendidikan*, *beasiswa*), social assistance (*bansos*, *BLT*), poverty alleviation, public housing, labor welfare, or community support programs.
- **technology**: Technology products, AI (*kecerdasan buatan*), smartphones/gadgets, software, digital platforms, telecom/5G, cybersecurity, space/science, or EV/tech innovation.
- **other**: Articles whose main subject does NOT fit any of the 15 specific categories above — such as sports match results, celebrity/entertainment news, lifestyle/travel, culinary, horoscopes, or general human-interest pieces.

**correct**: the article's primary event or subject genuinely fits the proposed `event_type` definition (including borderline cases where the proposed class is clearly one of the primary applicable classes in the taxonomy).

**wrong**: the proposed `event_type` does NOT fit the article's primary event:
- the article clearly belongs to a different specific class (e.g., an earthquake labeled `earnings_report`, a football match labeled `legal_case`, a gold-price update labeled `accident`, or a criminal arrest labeled `technology`);
- labeled `other` when the article unmistakably reports one of the 15 specific categories above;
- labeled with a specific category when the article is pure sports, entertainment, lifestyle, or off-topic content that belongs in `other`.

Rules: strict. Judge against both the headline and lead using the taxonomy definitions above. Answer `unsure` only when the headline and lead are too truncated or vague to tell what the article is about.
