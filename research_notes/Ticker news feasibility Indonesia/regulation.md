# Indonesian legal and regulatory constraints on a freemium IDX stock-news product (solo developer, as of late Nov 2026)

Scope reminder: (1) a free daily "why it moved" post (top IDX movers, the headlines behind each move or "no news found") on Telegram, web, Threads and X; (2) a Telegram watchlist bot that alerts within ~1 h of a portal article about a ticker; (3) a paid tier at Rp 49-99k/month. Content is facts only: move, headline, outlet, time, link, a 1-2 line own-words summary. No advice, no full text, a disclaimer on every post.

Labels used below: **[LAW]** = the text of a statute or regulation (or a close secondary paraphrase of it); **[ENFORCED]** = an action OJK, Komdigi or a court actually took; **[COMMENTARY]** = practitioner, journalist or blog opinion.

Source-quality caveat: most of the regulation texts were read through secondary sites (pasal.id, law-firm and vendor blogs, news). They were not checked against JDIH or BPK PDFs this session. Article numbers should be confirmed against the official text before anyone relies on them.

---

## Q1. OJK: what needs a Penasihat Investasi licence, and is a factual news-per-ticker service regulated?

### Takeaway
The licence is triggered by giving *advice/recommendations on buying or selling securities for a fee*. OJK's 2025-2026 finfluencer rules draw the line explicitly: "advertising / general market information" needs no licence, while "analysis or recommendations of specific securities" requires a Penasihat Investasi licence. A paid, facts-only feed (price move + headline + link + neutral summary, no recommendation) sits on the "information" side of that line. No rule found licenses pure news or information services. The risk is drift: a paid tier that ranks, scores or editorialises tickers could be argued to be "analysis".

### Cited Findings
- [LAW] Definition, as quoted in OJK's POJK 21/POJK.04/2021 Pasal 1 angka 13: "Penasihat Investasi adalah pihak yang memberi nasihat kepada pihak lain mengenai penjualan atau pembelian efek dengan memperoleh imbalan jasa." The elements are (a) advice, (b) on selling or buying securities, (c) for a fee. — [pasal.id, POJK 21/2021 Pasal 1](https://pasal.id/peraturan/pojk/peraturan-ojk-no-21-pojk-04-2021-tahun-2021/pasal-1)
- [LAW] The licensing duty itself comes from UU 8/1995 (Pasar Modal): running a Penasihat Investasi business needs a specific OJK licence. — [Cekindo](https://www.cekindo.com/id/blog/penasihat-investasi-di-indonesia) (secondary)
- [LAW] POJK 3/POJK.04/2021, Pasal 49(1): an individual may act as a Penasihat Investasi only with an OJK business licence. The practitioner route is to get a WMI (Wakil Manajer Investasi) individual licence first and then apply for the individual PI licence. — [OJK, POJK 3/2021 PDF](https://www.ojk.go.id/id/regulasi/Documents/Pages/Penyelenggaraan-Kegiatan-di-Bidang-Pasar-Modal/pojk%203-4-2021.pdf); [rudiyanto.blog, "Seluk beluk izin penasihat investasi" (16 Jul 2025)](https://rudiyanto.blog/2025/07/16/seluk-beluk-izin-penasihat-investasi/) [COMMENTARY]
- [LAW] POJK 5/POJK.04/2019 sets the conduct and prohibitions for licensed investment advisers. Not read in detail this session. — [BPK, POJK 5/2019 PDF](https://peraturan.bpk.go.id/Download/119490/pojk%205-2019.pdf)
- [LAW] **POJK 13/2025** (issued 11 Jun 2025, in force 11 Dec 2025). Its formal subject is internal control and conduct of securities firms acting as underwriters and brokers. Articles 106-110 govern broker cooperation with "pegiat media sosial" in three types:
  - **Art. 107**, ads / general market information: no licence or marketing-partner registration needed, and under Art. 110 the broker must disclose that the influencer is not an employee and holds no OJK licence.
  - **Art. 108**, offering accounts: marketing-partner rules apply.
  - **Art. 109**, analysis or recommendations on securities: the influencer "wajib memiliki izin Penasihat Investasi".
  - **Art. 111**, sanctions: written warning, fine, business restriction or freeze, revocation of licence or registration. They can hit "parties who cause a violation", and can be imposed without a prior warning.

  — [CNBC Indonesia, 24 Feb 2026](https://www.cnbcindonesia.com/market/20260224050917-17-713241/ojk-punya-aturan-baru-influencer-saham-siap-siap); [Bloomberg Technoz](https://www.bloombergtechnoz.com/detail-news/77805/ojk-rilis-aturan-promosi-saham-oleh-finfluencer-ini-isinya); [rudiyanto.blog (16 Jul 2025)](https://rudiyanto.blog/2025/07/16/influencer-keuangan-wajib-punya-izin-penasihat-investasi/)
- [COMMENTARY] Rudiyanto, a licensed practitioner, reads POJK 13/2025 as binding only influencers *who cooperate with a securities firm* ("hanya influencer yang kerjasama dengan sekuritas yang baru wajib punya izin"). He also says frankly that he is not sure which reading is right ("Terus terang saya tidak tahu mana yang lebih tepat"), and that under POJK 13/2025 it is the securities firm that is sanctioned, not the influencer. — [rudiyanto.blog (16 Jul 2025)](https://rudiyanto.blog/2025/07/16/influencer-keuangan-wajib-punya-izin-penasihat-investasi/)
- [LAW] **POJK 6/2026, "Perilaku Penyampai Informasi Sektor Jasa Keuangan"** (promulgated 4 Jun 2026; applies together with POJK 13/2025, across all financial sectors incl. digital financial assets):
  - Pasal 2: information must be "jelas, akurat, jujur, dan tidak menyesatkan".
  - It bans promising fixed returns, promoting unlicensed products, and cooperating with illegal entities.
  - Capital-market *recommendations* need a PI licence.
  - Pasal 7: administrative sanctions up to a Rp 15 miliar fine.
  - Pasal 12: OJK can ask for electronic access to be cut, or block accounts directly in urgent fraud cases.

  The source does not say whether "penyampai informasi" covers independent creators with no financial-institution contract. — [LexOne](https://www.lexone.id/artikel-hukum/aturan-hukum-influencer-keuangan/) (secondary; the official text was not read)
- [ENFORCED/COMMENTARY] OJK (Friderica Widyasari Dewi, Feb 2026) said the new digital-promotion rule "regulates activity, not individuals". It also said OJK watches undisclosed commissions and excessive promotion ("pompom") of a stock. — [CNBC Indonesia, 24 Feb 2026](https://www.cnbcindonesia.com/market/20260224050917-17-713241/ojk-punya-aturan-baru-influencer-saham-siap-siap); [Republika, "OJK tak larang influencer bicara saham, tapi ada aturannya", 24 Feb 2026](https://ekonomi.republika.co.id/berita/taxs21423/ojk-tak-larang-influencer-bicara-saham-tapi-ada-aturannya)

### Inferences
- The product meets the "fee" element (paid tier), but not the "advice on buying or selling" element as long as it never says buy/sell/hold, gives no target price, and attaches no rating or score to a ticker. Under the POJK 13/2025 taxonomy it is closest to Art. 107-type "general market information", which needs no licence even inside a broker deal.
- Features that would move it toward "analysis/recommendation" (Art. 109) and so toward a licence:
  - "bullish/bearish" sentiment labels;
  - "stocks to watch" picks;
  - sorting by "opportunity";
  - an LLM summary that characterises the news as positive or negative for the price;
  - any broker affiliate deal that pays per account opened, which is Art. 108 marketing-partner territory.
- Do not take any broker sponsorship or referral fee. That would bring the operator into POJK 13/2025 Art. 106-110 directly, with disclosure and possibly licensing duties.

### Gaps
- Not verified: the exact wording of UU 8/1995 Pasal 1 (and its UU P2SK 4/2023 amendment) defining Penasihat Investasi, and the criminal penalty for unlicensed PI activity (believed to be UUPM Pasal 103). Neither was found in a citable form this session.
- No OJK guidance, FAQ or enforcement was found on news or information-only services (e.g. data terminals, news aggregators, stock-news bots).
- The full text and scope definition of POJK 6/2026 ("penyampai informasi") were not read; only a law-blog summary was.

---

## Q2. OJK 2024-2026 actions on finfluencers, "saham gorengan", stock-tip Telegram groups

### Takeaway
2026 is the first year OJK *personally fined a stock influencer*: BVN (Belvin Tannadi), Rp 5.35 bn, 20 Feb 2026, for manipulation under UUPM Pasal 90-92. OJK said it was investigating 32 more cases. The theory was trading against one's own social-media posts, not "giving information without a licence". Satgas PASTI regularly blocks illegal investment entities and flags Telegram as a main fraud channel. No case was found against a Telegram operator for running a *factual* stock-information channel.

### Cited Findings
- [ENFORCED] On 20 Feb 2026 OJK fined "pegiat media sosial Sdr. BVN" Rp 5.35 miliar. The modus: posting stock information on social media (planned purchases, price forecasts) while buying and selling the same stocks to exploit followers' reactions, plus buy and sell orders across several securities accounts. Stocks: AYLS (Sept 2021, Nov-Dec 2021), FILM (Jan-Dec 2021), BSML (Mar-Jun 2022). Violations: UUPM Pasal 90, 91 and 92 *as amended by UU P2SK Pasal 22 angka 33-35*. — [Kontan, 21 Feb 2026](https://investasi.kontan.co.id/news/ojk-jatuhkan-denda-rp-535-miliar-ke-influencer-dan-tiga-pihak-manipulasi-saham). One Kontan report gives Rp 5.25 bn, so outlets differ on the figure — [Kontan](https://investasi.kontan.co.id/news/ojk-jatuhkan-sanksi-rp-535-miliar-kepada-influencer-saham-inisial-bvn)
- [ENFORCED] Following BVN, OJK said it was examining 32 cases of "goreng saham", not all of them involving influencers. — [Bisnis, 21 Feb 2026](https://market.bisnis.com/read/20260221/7/1954483/buntut-kasus-belvin-tannadi-ojk-bidik-32-influencer-nakal-goreng-saham); [Kontan](https://investasi.kontan.co.id/news/ojk-update-soal-32-kasus-goreng-saham-tak-semuanya-influencer)
- [COMMENTARY/press] Reports say BVN also ran a paid Telegram membership where he shared stock analysis. This is from a search-result summary only; the Kontan article read does not mention Telegram. — [search-result aggregate; not confirmed in a fetched article]
- [ENFORCED, process] OJK's sequence: administrative sanctions first, then a possible investigation of criminal elements, then prosecutors. — [Kontan](https://investasi.kontan.co.id/news/ojk-kembali-buru-influencer-medsos-penggoreng-saham-32-nama-dibidik) (via search summary)
- [ENFORCED] Satgas PASTI warns specifically about investment impersonation schemes "particularly in Telegram" (Nov 2025 release). Up to 31 May 2025 it had stopped 13,228 illegal entities, 1,811 of them illegal investment. In 2025 it stopped "Universal Peak", which took public deposits promising profits from share and IPO trading. — [OJK SP Satgas PASTI, Nov 2025](https://ojk.go.id/id/berita-dan-kegiatan/info-terkini/Documents/Pages/Satgas-PASTI-Imbau-Masyarakat-Waspadai-Penipuan-Menggunakan-AI/SP-08%20Satgas%20PASTI%20November%202025.pdf); [Antara](https://www.antaranews.com/berita/5612021/satgas-pasti-setop-kegiatan-usaha-ilegal-universal-peak-dan-bafi-group)
- [ENFORCED] Jun 2026: Satgas PASTI stopped KOLs promoting illegal digital financial assets. — [Bareksa, 18 Jun 2026](https://www.bareksa.com/berita/belajar-investasi/2026-06-18/satgas-pasti-hentikan-aktivitas-kol-yang-promosikan-aset-keuangan-digital-ilegal/amp)
- [ENFORCED] Nov 2026: Satgas PASTI stopped 16 illegal entities whose methods ran from deposit schemes to impersonation. — [Bisnis, 10 Nov 2026](https://finansial.bisnis.com/read/20261110/55/2020074/satgas-pasti-hentikan-16-entitas-ilegal-dari-modus-deposit-hingga-impersonasi)
- [COMMENTARY] Aug 2025: OJK warned that misleading stock promotion by influencers could carry heavy administrative and even criminal sanctions. — [Kontan](https://investasi.kontan.co.id/news/influencer-saham-promosi-menyesatkan-bakal-terancam-sanksi-berat-ojk); [Suara, 5 Aug 2025](https://www.suara.com/bisnis/2025/08/05/134112/influencer-saham-menyesatkan-bakal-kena-sanksi-hingga-hukuman-pidana)

### Inferences
- The enforcement pattern targets (a) trading against one's own posts, (b) undisclosed paid promotion ("pompom"), and (c) deposit or profit-sharing schemes. A facts-only feed whose operator does not trade the tickers it posts, and takes no issuer or broker money, fits none of these patterns.
- Because BVN-style cases turn on the poster's own trading, the product should have a written personal-trading policy. Examples: the operator does not trade any ticker in that day's post within N days, or discloses holdings. This costs nothing and closes the most likely line of attack.
- Paid Telegram stock *groups* are on OJK's radar as a format. A paid Telegram channel about stocks will be seen through that lens, so the "no advice, no signals" positioning should be visible in the channel description and in every post.

### Gaps
- No primary OJK SP (siaran pers) on the BVN case was read; it was reported through Kontan.
- No enforcement was found against a Telegram channel operator specifically, either for unlicensed advice or for an information-only channel.
- The status of the "separate dedicated finfluencer rule" OJK promised in 2025 is unclear: whether it is POJK 6/2026 or a further rule is unresolved.

---

## Q3. Does linking a move to a news article, or saying "no news found", create misleading-information or manipulation liability?

### Takeaway
UUPM Pasal 93 bans any party ("setiap pihak") from making materially false or misleading statements that can affect a securities price. The ban is not limited to licensed persons. Pasal 90-92 (fraud, manipulation) were amended and toughened by UU P2SK. Accurately reporting "these headlines were published about X today", with a link, is a true statement. Asserting *causation* ("X rose *because of* Y"), or "no news" when news existed, could in theory be false or misleading. The practical risk is low if it is framed as co-occurrence and the operator does not trade, but it is not zero.

### Cited Findings
- [LAW] UUPM Pasal 93 forbids any party from making statements or information that are materially untrue or misleading, which can affect the price of a security. Pasal 90 covers fraud and false statements of material fact in securities trading. Pasal 91 covers creating a false or misleading picture of trading activity, market conditions or price. — [KlikLegal](https://kliklegal.com/praktik-manipulasi-pasar-dalam-lingkup-pasar-modal-menilik-peran-lembaga-pengawas-keuangan-otoritas-jasa-keuangan-ojk-di-indonesia/); [Unair Jurist-Diction](https://e-journal.unair.ac.id/JD/article/download/56447/28436/292496)
- [LAW, conflicting] Penalties: one source says up to 10 years' prison (original UUPM). Another says UU P2SK raised the penalty for Pasal 91-93 to 5-15 years and Rp 5-150 bn. Not verified against the UU 4/2023 text. — [KlikLegal](https://kliklegal.com/praktik-manipulasi-pasar-dalam-lingkup-pasar-modal-menilik-peran-lembaga-pengawas-keuangan-otoritas-jasa-keuangan-ojk-di-indonesia/) vs. older academic sources ([Neliti](https://media.neliti.com/media/publications/155209-ID-bentuk-bentuk-sanksi-dan-larangan-terhad.pdf))
- [LAW] Kontan confirms that UU P2SK Pasal 22 angka 33-35 amended UUPM Pasal 90-92. — [Kontan](https://investasi.kontan.co.id/news/ojk-jatuhkan-denda-rp-535-miliar-ke-influencer-dan-tiga-pihak-manipulasi-saham)
- [LAW] POJK 6/2026 Pasal 2 requires information-givers in the financial sector to be "jelas, akurat, jujur, dan tidak menyesatkan". — [LexOne](https://www.lexone.id/artikel-hukum/aturan-hukum-influencer-keuangan/)

### Inferences
- Safe wording: "Berita terkait yang terbit hari ini" (related news published today) and "Tidak ada berita yang kami temukan di N portal yang kami pantau" (none found in the N portals we monitor). Unsafe: "naik karena…" (rose because…) and "tidak ada berita" (there is no news, stated as an absolute).
- "No news found" should name its coverage limits: the ~30 portals and the time window. It should never suggest that no news exists, since IDX disclosures (keterbukaan informasi) and rumours may exist elsewhere. A wrong "no news" for a stock suspended or flagged UMA (unusual market activity) the same day is the most plausible misleading-information complaint.
- Own-words summaries carry the highest Pasal 93 risk: an LLM error that misstates a material fact (wrong ticker, wrong number) is a false statement about a security. The project's existing number and subject-check guards (SYS-80/87-style) are directly relevant compliance controls. So is a correction log.
- Showing IDX UMA or suspension flags next to the move is factual and would reduce the risk of implying a news cause.

### Gaps
- No Indonesian case was found where a news aggregator or data service was held liable under Pasal 93 for accurately relaying third-party news. No case was found treating a "why it moved" format either way.
- The post-P2SK penalty figures for Pasal 93 are not verified.

---

## Q4. Publisher rights, Perpres 32/2024: does it reach a small aggregator?

### Takeaway
Perpres 32/2024 (signed 20 Feb 2024, effective 6 months later, Aug 2024) binds a "Perusahaan Platform Digital". That is defined as a *PSE lingkup privat* that runs a digital platform service collecting, processing, distributing and presenting news, and that commercialises it through data collection and processing. Read literally, a registered-PSE news aggregator with a paid tier could fall inside. In practice the committee (KTP2JB, formed by Dewan Pers, 11 members from 1 Sep 2024) has focused on Google, Meta and similar platforms, and compliance even among them was reported as low in Jan 2026. No enforcement mechanism with sanctions against small players was found. In 2026 the press community pushed to upgrade it to a statute.

### Cited Findings
- [LAW] Pasal 1 definitions:
  - "Perusahaan Platform Digital adalah penyelenggara sistem elektronik lingkup privat yang menyediakan dan menjalankan Layanan Platform Digital serta memanfaatkannya untuk tujuan komersial melalui pengumpulan dan pengolahan data."
  - Layanan Platform Digital = a service covering collection, processing, distribution and presentation of news digitally, and interaction with news, that intermediates news presentation mainly for business purposes.
  - Perusahaan Pers = an Indonesian legal entity running a press business (one summary adds: verified by Dewan Pers).

  — [pasal.id, Perpres 32/2024 Pasal 1](https://pasal.id/peraturan/perpres/perpres-no-32-tahun-2024/pasal-1); [detik](https://news.detik.com/berita/d-7205315/perpres-publisher-rights-isi-link-pdf-dan-lampiran)
- [LAW] Pasal 5 obligations of platforms "sebagaimana dimaksud dalam Pasal 4":
  - (a) not facilitate or commercialise news content contrary to the Press Law after a report through the platform's reporting channel;
  - (b) best efforts to prioritise news produced by Perusahaan Pers;
  - (c) fair treatment of all press companies;
  - (d) training and programmes supporting quality journalism;
  - (e) best efforts on news-distribution algorithm design;
  - (f) cooperate with press companies.

  pasal.id marks this page "diproses, belum ditinjau". — [pasal.id, Pasal 5](https://pasal.id/peraturan/perpres/perpres-no-32-tahun-2024/pasal-5)
- [LAW] Pasal 7: cooperation is by agreement (paid licence, profit sharing, sharing aggregate user data, or other agreed forms). Pasal 8: disputes go to arbitration or ADR. — [Antara](https://www.antaranews.com/berita/3973836/perpres-publisher-rights-atur-kerja-sama-platform-digitalpers)
- [COMMENTARY/gov't] In Mar 2024 Kominfo said the Perpres applies to *all* platforms that distribute and commercialise press companies' news, including Google and Meta. Meta argued it need not pay for content publishers upload voluntarily. — [Kompas Tekno, 7 Mar 2024](https://tekno.kompas.com/read/2024/03/07/17020067/kominfo-tegaskan-semua-platform-digital-wajib-bayar-konten-berita-termasuk-meta); [Kompas.id](https://www.kompas.id/artikel/en-kominfo-perpres-no-322024-tidak-mengecualikan-platform-digital-yang-mendistribusikan-konten-berita)
- [ENFORCED/implementation] Dewan Pers appointed the 11-member committee in Aug 2024, working from 1 Sep 2024. Late 2024 it focused on two programmes. — [Antara Makassar](https://makassar.antaranews.com/berita/556291/dewan-pers-menetapkan-11-anggota-komite-perpres-publisher-rights); [Antara](https://www.antaranews.com/berita/4352155/komite-perpres-publisher-rights-fokus-dua-program-hingga-akhir-tahun); committee site [ktp2jb.or.id](https://ktp2jb.or.id/en)
- [COMMENTARY] Jan 2026, KTP2JB: platform compliance remains low. This is from a machine-translated page, so lower reliability. — [ktp2jb.or.id](https://ktp2jb.or.id/en)
- [COMMENTARY] Feb 2026, Hari Pers Nasional (Serang): Dewan Pers and media organisations asked the government to enforce compliance and to raise the Perpres to a statute (UU). They also said platforms, including AI, should cite clear and traceable media sources. — [Suara Surabaya, 2026](https://www.suarasurabaya.net/kelanakota/2026/dewan-pers-dan-organisasi-media-massa-minta-perpres-32-tahun-2024-tentang-publisher-rights-jadi-uu/)

### Inferences
- The definition hinges on being a PSE lingkup privat *and* commercialising news through data collection and processing. A paid ticker-news bot that has registered as a PSE (see Q7) arguably meets the letter.
- The obligations are mostly "best effort" plus "cooperate with press companies". No size threshold, fines or designation procedure were found in the provisions read.
- The realistic exposure is a publisher complaint routed via Dewan Pers or KTP2JB asking for a cooperation agreement, not a sanction.
- Linking out and sending traffic to the original article (a headline + link + short own summary) matches the Perpres's spirit (prioritising press-company news, citing sources). Republishing full text would not.
- Keep source attribution visible (outlet name, link) and offer an opt-out or takedown channel for publishers. That also meets Pasal 5(a)'s "reporting channel" idea.

### Gaps
- Pasal 2-4 and 6 (scope, any committee designation of which platforms are bound, any size criteria) were not read. Whether the committee publishes a list of designated platforms is unknown.
- No information was found on whether the UU upgrade progressed in 2026, or on any compliance action against any platform.

---

## Q5. Copyright (UU 28/2014): headlines, short snippets, links, own summaries

### Takeaway
UU 28/2014 Pasal 43 huruf c says taking *berita aktual* (current news, in whole or in part) from news agencies, broadcasters, newspapers or similar sources is **not** infringement, provided the source is fully cited. The Elucidation defines berita aktual as news published within 3x24 hours of first communication. A headline + outlet + time + link, published within hours, fits Pasal 43(c) closely. An own-words 1-2 line summary copies no expression. Pasal 43(d), on spreading content through ICT, needs the use to be non-commercial *or* not to harm the author *or* the author not to object; for a paid tier, rely on 43(c), not 43(d). No Indonesian case against a news aggregator was found.

### Cited Findings
- [LAW] Pasal 43 lead-in "Perbuatan yang tidak dianggap sebagai pelanggaran Hak Cipta meliputi:" (acts not considered copyright infringement include):
  - (c) "pengambilan berita aktual, baik seluruhnya maupun sebagian dari kantor berita, Lembaga Penyiaran, dan surat kabar atau sumber sejenis lainnya, dengan ketentuan sumbernya harus disebutkan secara lengkap" (taking current news, in whole or in part, from news agencies, broadcasters, newspapers or similar sources, provided the source is fully cited);
  - (d) "pembuatan dan penyebarluasan konten Hak Cipta melalui media teknologi informasi dan komunikasi yang bersifat tidak komersial dan/atau menguntungkan Pencipta… atau Pencipta tidak menyatakan keberatan" (creating and spreading copyrighted content through ICT that is non-commercial and/or benefits the author, or the author has not objected; paraphrased).

  — [pasal.id, UU 28/2014 Pasal 43](https://pasal.id/peraturan/uu/uu-no-28-tahun-2014/pasal-43); [Wikisource UU 28/2014](https://id.wikisource.org/wiki/Halaman:UU_28_2014.pdf/73)
- [LAW] Elucidation: "Berita aktual adalah berita yang diumumkan atau dikomunikasikan kepada publik dalam waktu 3x24 (tiga kali dua puluh empat) jam sejak pertama kali dikomunikasikan kepada publik." — [Wikisource UU 28/2014 (penjelasan)](https://id.wikisource.org/wiki/Halaman:UU_No._28_Tahun_2014.djvu/21). Note: that search summary attached the definition to the penjelasan of huruf b, while pasal.id puts berita aktual in huruf c. Huruf numbering should be checked against the official text.
- [COMMENTARY] A UGM thesis says Pasal 43(c) does not detail how news sources and copyrighted material in news may be used when quoting. It discusses Putusan No. 23/Pdt.Sus-HKI/Cipta/2019/PN Niaga Jkt.Pst, a news-quotation dispute whose facts were not retrieved. — [UGM ETD](https://etd.repository.ugm.ac.id/home/detail_pencarian_downloadfiles/697947)

### Inferences
- Headline + outlet + timestamp + link + own summary, published the same day, is well inside Pasal 43(c), provided attribution is "lengkap" (complete: outlet name, ideally author or date, and the link).
- Archived web pages ("why it moved" history) fall outside the 3x24 h window over time. The headline and link stay low-risk: short titles are weak copyright subject matter and linking is not reproduction. Do not archive article snippets.
- Never reproduce lead paragraphs or images (thumbnails or OG images are photos with separate copyright). This is the clearest line.
- Own-words summaries must be real paraphrase, not lightly edited sentences. The 1-2 line limit helps.
- A publisher objection on its own would defeat a 43(d) defence. Keep a takedown and opt-out route anyway, both for goodwill and because of Perpres 32/2024.

### Gaps
- Pasal 44 (use with source attribution for education, research, report writing, criticism or review without harming the author's reasonable interest) was **not** verified this session. It is believed to be an additional defence, but no citation was obtained.
- No court decision on headline or snippet aggregation in Indonesia was found. The 2019 Niaga case's facts are unknown.

---

## Q6. UU PDP 27/2022 + PP 33/2026: Telegram IDs, usernames, watchlists, payment status

### Takeaway
A solo operator selling a subscription service is a data controller ("Pengendali Data Pribadi"). The only exemption found is for processing personal data for personal or household activities, which a paid service is not. The implementing regulation **PP 33/2026** was set on 16 Jul 2026 and **takes effect 16 Jan 2027**. It brings:
- a privacy notice with seven elements;
- a documented legal basis (consent or contract);
- 3x24 h breach notification to data subjects *and* the Lembaga;
- DPIA for high-risk processing;
- a DPO only for large-scale or systematic monitoring.

The Lembaga PDP (the supervisory authority) still did not exist as of Oct 2026.

### Cited Findings
- [LAW] PP 33/2026: set 16 Jul 2026, in force 16 Jan 2027 (Pasal 225), 12 chapters and 225 articles, LN 2026 No. 88. — [Verihubs](https://verihubs.com/blog/pp-33-tahun-2026); [SIP Law Firm](https://siplawfirm.id/id/publikasi/pp-33-2026-pelindungan-data-pribadi); [Hukumonline](https://www.hukumonline.com/berita/a/pelindungan-data-pribadi-dalam-penegakan-hukum-dan-konfigurasi-beracara-di-bawah-pp-33-2026-lt6ac4acd9db1bd/); [cybersecurity.or.id, Oct 2026](https://www.cybersecurity.or.id/2026/10/pelindungan-data-pribadi-berlaku-16.html)
- [LAW] PP 33/2026 Pasal 3 excludes individuals processing data for personal or household activities. Verihubs found no SME size exemption. — [Verihubs](https://verihubs.com/blog/pp-33-tahun-2026)
- [LAW] Obligations as summarised by Verihubs:
  - **Privacy notice** (Pasal 62): seven elements (legality, purpose, data types, retention, details collected, processing period, data-subject rights). Pasal 65 bans clauses that waive the controller's responsibility.
  - **Legal basis** (Pasal 30, 32, 35, 36): required before processing. Consent must be free, informed, specific and unambiguous, and provable. Refusing consent cannot cut off a service unless the service needs that data. Legitimate interest needs a documented balancing test (Pasal 53-54).
  - **Children** (Pasal 1 angka 21, Pasal 38): under 18 and unmarried; verified parental consent needed.
  - **DPO/PPDP** (Pasal 142, 144): mandatory only for public services, large-scale systematic monitoring, or large-scale specific (sensitive) data as a core activity. May be internal or external.
  - **Breach notice** (Pasal 114): to subjects and the Lembaga within 3x24 h of becoming aware; public announcement if the impact is serious (Pasal 115).
  - **DPIA** (Pasal 120-122): before high-risk processing.

  — [Verihubs](https://verihubs.com/blog/pp-33-tahun-2026)
- [LAW] Sanctions:
  - administrative (Pasal 184): warning, temporary stop of processing, deletion, fine;
  - fines capped at 2% of annual revenue, with ten factors and Rp 0 possible (Pasal 185);
  - criminal: UU PDP Pasal 67-70, with fine amounts adjusted by UU 1/2026 from 2 Jan 2026.

  — [Verihubs](https://verihubs.com/blog/pp-33-tahun-2026)
- [ENFORCED/status] The Lembaga PDP had not been formed as of early Oct 2026; its Perpres was still pending. Several technical mechanisms (adequacy, SCCs, BCRs, DPIA methodology) depend on it. — [Verihubs / search summary](https://verihubs.com/blog/pp-33-tahun-2026); [Wikipedia, PDP Authority](https://en.wikipedia.org/wiki/Personal_Data_Protection_Authority)
- [COMMENTARY, conflicting] recordinglaw.com (a Jul 2026 review) still said no implementing PP had been issued. It is superseded by the PP 33/2026 sources above. — [recordinglaw.com](https://www.recordinglaw.com/id/world-laws/world-data-privacy-laws/indonesia-pdp-law-vs-gdpr/)

### Inferences
- The data involved (Telegram numeric user ID, username, ticker watchlist, subscription and payment status, message timestamps) is ordinary, not "spesifik" (sensitive) personal data. A watchlist is not financial-account data. At hundreds to a few thousand users with no profiling sold to third parties, a DPO is likely not mandatory. A DPIA is probably unnecessary, but a one-page DPIA-lite costs little.
- Legal basis: performance of contract for paid users and service delivery for free bot users. Consent is needed for any marketing broadcast. Store payment status only; card or e-wallet data stays with the payment gateway (Midtrans, Xendit etc.), which is then a processor or a separate controller.
- Minimum compliance kit before 16 Jan 2027:
  - a privacy notice with the seven elements, linked from `/start` and the web;
  - a stated retention period (e.g. delete watchlist and ID N days after unsubscribe or `/delete`);
  - a `/hapus` (delete) command;
  - an age statement (18+ or parental consent);
  - a breach-response runbook with the 3x24 h clock;
  - a record of processing activities.
- Telegram itself holds most identity data. The operator should not collect phone numbers or emails unless billing needs them.

### Gaps
- The PP 33/2026 official text was not read; article numbers come from one vendor blog (Verihubs), partly corroborated by SIP Law Firm and Hukumonline.
- The UU PDP's own full-effect date (believed to be 17 Oct 2024, the end of its two-year transition) was not verified this session.
- Cross-border transfer rules (bot hosting or LLM summarisation outside Indonesia) depend on Lembaga instruments that do not exist yet.

---

## Q7. PSE Lingkup Privat registration (Komdigi)

### Takeaway
PP 71/2019 and Permenkominfo 5/2020 (amended by Permenkominfo 10/2021) require *every* PSE Lingkup Privat, domestic or foreign, to register through OSS if it falls in the listed categories. The categories found include offering goods or services and paid digital content delivered over data networks, which a paid subscription fits. The only sanction found is administrative and escalating (warning letters, then access blocking). Komdigi enforcement in 2025-2026 has targeted large and foreign platforms. A paid Telegram bot plus website serving Indonesians very likely falls within the registration duty.

### Cited Findings
- [LAW] Permenkominfo 5/2020 Pasal 2 and 4 require every PSE Lingkup Privat (domestic and foreign) to register its electronic system. Registration runs through OSS. — [Komdigi press release via InfoPublik, Sep 2026](https://infopublik.id/kategori/siaran-pers/989544/siaran-pers-perketat-pengawasan-komdigi-minta-25-pse-lingkup-privat-penuhi-kewajiban-pendaftaran); [Kontan](https://nasional.kontan.co.id/news/komdigi-ancam-blokir-36-perusahaan-pse-yang-belum-daftar-dan-mutakhirkan-data)
- [LAW] The categories (attributed to PP 71/2019) include:
  - (1) providing, managing or operating offers and/or trade of goods and/or services;
  - (2) financial transaction services;
  - (3) "pengiriman materi atau muatan digital berbayar melalui jaringan data" (delivery of paid digital material or content over data networks);
  - (4)-(6), not retrieved.

  Only private-scope PSEs must register. — [Hukumonline, "Tak semua PSE wajib daftar"](https://www.hukumonline.com/berita/a/tak-semua-pse-wajib-daftar--simak-kategorinya-lt63088cd2de81c/)
- [LAW] Permenkominfo 5/2020 was amended by Permenkominfo 10/2021. Pasal 7 provides sanctions; failure to register leads to access blocking. — [Hukumonline Klinik](https://www.hukumonline.com/klinik/a/kewajiban-penyelenggara-sistem-elektronik-melakukan-pendaftaran-lt598832e6a5643/); [JDIH Komdigi abstract](https://jdih.komdigi.go.id/produk_hukum/abstrak/443)
- [ENFORCED] Komdigi enforcement:
  - May-Jun 2025: warned 36 PSEs incl. Google, Apple, BYD, Nike.
  - Jun-Jul and Nov 2025: threatened to cut access to 25 PSEs incl. Duolingo, OpenAI, Strava, Cloudflare.
  - 16 Sep 2026: notified 25 PSEs (deadline 22 Sep 2026); 7 still unregistered got warnings if not registered by 1 Oct 2026. Dirjen Alexander Sabar said there would be no immediate sanctions.

  — [Bisnis, 29 May 2025](https://teknologi.bisnis.com/read/20250529/101/1880984/komdigi-beri-peringatan-36-perusahaan-pse-privat-ada-apa); [Bisnis, 18 Nov 2025](https://teknologi.bisnis.com/read/20251118/101/1929787/komdigi-ancam-putus-akses-25-pse-yang-belum-terdaftar-ada-duolinggo-hingga-openai); [Bisnis, 28 Sep 2026](https://teknologi.bisnis.com/read/20260928/101/2007757/komdigi-beri-tenggat-1-oktober-7-pse-belum-terdaftar-terancam-kena-teguran)

### Inferences
- Paid subscription content delivered via a bot or website matches category (3), and arguably (1). Registration via OSS needs an NIB (business ID), which an individual can obtain (usaha perorangan).
- So the practical sequence is: NIB, then PSE registration in OSS, then the payment gateway. Payment gateways commonly ask for an NIB anyway (not verified here).
- The risk from not registering is a warning and then a block of the *website domain*. It is low for a tiny operator given enforcement priorities, but registering is cheap and also supports Perpres and PDP standing.
- Telegram, Threads and X are themselves the registered PSEs for their platforms. The operator's own PSE footprint is the website, the bot backend and the payment flow.

### Gaps
- The exact Pasal 2(2) text and categories (4)-(6) (believed to include communication, search engines and personal-data processing for operational activities) were not retrieved.
- No source addresses individuals (non-company) registering as PSEs or any threshold, and none says whether a free-only channel must register.
- Whether OSS PSE registration needs a specific KBLI code (e.g. 63122 web portals with commercial activity) was not verified.

---

## Q8. Tax: NPWP / PPh final UMKM 0.5% (brief)

### Takeaway
An individual (or a PT Perorangan) selling subscriptions can use the 0.5% final PPh on gross turnover. PP 20/2026 made it **indefinite** for individuals and PT Perorangan, replacing the 2025 extension to 2029. The **first Rp 500 juta of annual turnover is tax-free** for individuals, and the scheme applies up to Rp 4.8 bn turnover. At Rp 49-99k/month that is roughly 420-850 paying subscribers before any tax is due. An NPWP (now the NIK for individuals) is needed in practice for payment gateways and the NIB.

### Cited Findings
- [LAW] PP 20/2026 (amending PP 55/2022): 0.5% final PPh for individual taxpayers, single-founder PT Perorangan and cooperatives, with no end date while the criteria are met. CVs, firms and PTs are no longer eligible. — [DJP, pajak.go.id](https://www.pajak.go.id/en/node/119950); [DDTC News](https://news.ddtc.co.id/berita/nasional/1822140/pph-final-umkm-berlaku-tanpa-batas-waktu-purbaya-wanti-wanti-soal-ini); [IKPI](https://ikpi.or.id/djp-umumkan-tarif-pajak-umkm-05-berlaku-selamanya-untuk-wp-op-dan-pt-perorangan/)
- [LAW] The ceiling is Rp 4.8 bn turnover. The first Rp 500 juta of individual turnover per tax year is untaxed; only the excess is taxed at 0.5%. — [detik Finance](https://finance.detik.com/berita-ekonomi-bisnis/d-8510864/cek-aturan-baru-pph-final-umkm-0-5-cuma-berlaku-buat-wajib-pajak-ini); [DJP](https://www.pajak.go.id/en/node/119950)
- [LAW, superseded] Sept 2025: the extension of 0.5% for individuals to 2029, now superseded by PP 20/2026. — [Bisnis, 15 Sep 2025](https://ekonomi.bisnis.com/read/20250915/259/1911364/tok-prabowo-perpanjang-pph-final-umkm-05-hingga-2029)

### Inferences
- PPN (VAT) is not triggered until the PKP threshold (believed to be Rp 4.8 bn; not verified here), so subscriptions can be priced without VAT at this scale.
- Income from abroad-hosted channels (e.g. Telegram Stars or Telegram's own payment rails) is still Indonesian-resident income and falls under the same scheme.

### Gaps
- The PKP/VAT threshold, and whether PMSE (e-commerce) VAT rules affect a domestic seller using Telegram or app-store payments, were not checked.
- How the NPWP/NIK integration (Coretax, 2025) affects registration was not checked.
