# Seed data for entity_aliases table.
# Each entry: canonical_name, entity_type, subtype, ticker (or None), aliases list.
ENTITY_SEED_DATA = [
    # ── Top IDX Emiten ──────────────────────────────────────────────────────
    {
        "canonical_name": "Bank Central Asia",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "BBCA",
        "aliases": ["BCA", "Bank BCA", "PT BCA", "PT BCA Tbk",
                    "PT Bank Central Asia Tbk", "BBCA"],
    },
    {
        "canonical_name": "Bank Rakyat Indonesia",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "BBRI",
        "aliases": ["BRI", "Bank BRI", "PT BRI", "PT BRI Tbk",
                    "PT Bank Rakyat Indonesia Tbk", "BBRI"],
    },
    {
        "canonical_name": "Bank Mandiri",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "BMRI",
        "aliases": ["Mandiri", "PT Bank Mandiri", "PT Bank Mandiri Tbk", "BMRI"],
    },
    {
        "canonical_name": "Bank Negara Indonesia",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "BBNI",
        "aliases": ["BNI", "Bank BNI", "PT BNI", "PT BNI Tbk",
                    "PT Bank Negara Indonesia Tbk", "BBNI"],
    },
    {
        "canonical_name": "Telkom Indonesia",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "TLKM",
        "aliases": ["Telkom", "PT Telkom", "PT Telekomunikasi Indonesia Tbk",
                    "PT Telkom Indonesia Tbk", "TLKM"],
    },
    {
        "canonical_name": "Astra International",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "ASII",
        "aliases": ["Astra", "PT Astra", "PT Astra International Tbk", "ASII"],
    },
    {
        "canonical_name": "Pertamina",
        "entity_type": "ORGANIZATION", "subtype": "soe", "ticker": None,
        "aliases": ["PT Pertamina", "PT Pertamina Persero", "Pertamina Persero"],
    },
    {
        "canonical_name": "Adaro Energy",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "ADRO",
        "aliases": ["Adaro", "PT Adaro Energy Tbk",
                    "PT Adaro Energy Indonesia Tbk", "ADRO"],
    },
    {
        "canonical_name": "Unilever Indonesia",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "UNVR",
        "aliases": ["Unilever", "PT Unilever Indonesia Tbk", "UNVR"],
    },
    {
        "canonical_name": "Indofood CBP Sukses Makmur",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "ICBP",
        "aliases": ["Indofood CBP", "ICBP", "PT Indofood CBP Sukses Makmur Tbk"],
    },
    {
        "canonical_name": "Indofood Sukses Makmur",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "INDF",
        "aliases": ["Indofood", "INDF", "PT Indofood Sukses Makmur Tbk"],
    },
    {
        "canonical_name": "Gudang Garam",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "GGRM",
        "aliases": ["GGRM", "PT Gudang Garam Tbk"],
    },
    {
        "canonical_name": "Bukalapak",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "BUKA",
        "aliases": ["BUKA", "PT Bukalapak.com Tbk"],
    },
    {
        "canonical_name": "GoTo Gojek Tokopedia",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "GOTO",
        "aliases": ["GoTo", "GOTO", "Gojek", "Tokopedia",
                    "PT GoTo Gojek Tokopedia Tbk"],
    },
    {
        "canonical_name": "Medco Energi Internasional",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "MEDC",
        "aliases": ["Medco", "MEDC", "PT Medco Energi Internasional Tbk"],
    },
    {
        "canonical_name": "Kalbe Farma",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "KLBF",
        "aliases": ["Kalbe", "KLBF", "PT Kalbe Farma Tbk"],
    },
    {
        "canonical_name": "Mitra Adiperkasa",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "MAPI",
        "aliases": ["MAP", "MAPI", "PT Mitra Adiperkasa Tbk"],
    },
    {
        "canonical_name": "Summarecon Agung",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "SMRA",
        "aliases": ["Summarecon", "SMRA", "PT Summarecon Agung Tbk"],
    },
    {
        "canonical_name": "Semen Indonesia",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "SMGR",
        "aliases": ["Semen Indonesia", "SMGR", "PT Semen Indonesia Tbk",
                    "Semen Gresik"],
    },
    {
        "canonical_name": "Aneka Tambang",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "ANTM",
        "aliases": ["Antam", "ANTM", "PT Aneka Tambang Tbk"],
    },
    {
        "canonical_name": "Vale Indonesia",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "INCO",
        "aliases": ["Vale", "INCO", "PT Vale Indonesia Tbk"],
    },
    {
        "canonical_name": "Bukit Asam",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "PTBA",
        "aliases": ["Bukit Asam", "PTBA", "PT Bukit Asam Tbk"],
    },
    {
        "canonical_name": "Bank Tabungan Negara",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "BBTN",
        "aliases": ["BTN", "Bank BTN", "PT Bank Tabungan Negara Tbk", "BBTN"],
    },
    {
        "canonical_name": "Wijaya Karya",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "WIKA",
        "aliases": ["WIKA", "PT Wijaya Karya Tbk", "Wijaya Karya"],
    },
    {
        "canonical_name": "Waskita Karya",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "WSKT",
        "aliases": ["Waskita", "WSKT", "PT Waskita Karya Tbk"],
    },
    {
        "canonical_name": "Jasa Marga",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "JSMR",
        "aliases": ["Jasa Marga", "JSMR", "PT Jasa Marga Tbk"],
    },
    {
        "canonical_name": "Barito Pacific",
        "entity_type": "ORGANIZATION", "subtype": "emiten", "ticker": "BRPT",
        "aliases": ["Barito", "BRPT", "PT Barito Pacific Tbk"],
    },
    # ── Key Institutions ────────────────────────────────────────────────────
    {
        "canonical_name": "Bank Indonesia",
        "entity_type": "ORGANIZATION", "subtype": "central_bank", "ticker": None,
        "aliases": ["BI", "Bank Sentral Indonesia", "Bank Sentral", "Bank Indonesia"],
    },
    {
        "canonical_name": "Otoritas Jasa Keuangan",
        "entity_type": "ORGANIZATION", "subtype": "regulator", "ticker": None,
        "aliases": ["OJK", "Otoritas Jasa Keuangan"],
    },
    {
        "canonical_name": "Bursa Efek Indonesia",
        "entity_type": "ORGANIZATION", "subtype": "exchange", "ticker": None,
        "aliases": ["BEI", "IDX", "Bursa Efek Indonesia", "Bursa Efek"],
    },
    {
        "canonical_name": "Kementerian Keuangan",
        "entity_type": "ORGANIZATION", "subtype": "ministry", "ticker": None,
        "aliases": ["Kemenkeu", "Kementerian Keuangan RI", "Menkeu",
                    "Kementerian Keuangan"],
    },
    {
        "canonical_name": "Kementerian BUMN",
        "entity_type": "ORGANIZATION", "subtype": "ministry", "ticker": None,
        "aliases": ["Kemen BUMN", "Kementerian BUMN", "Menteri BUMN"],
    },
    {
        "canonical_name": "Badan Pusat Statistik",
        "entity_type": "ORGANIZATION", "subtype": "government", "ticker": None,
        "aliases": ["BPS", "Badan Pusat Statistik"],
    },
    {
        "canonical_name": "Lembaga Penjamin Simpanan",
        "entity_type": "ORGANIZATION", "subtype": "regulator", "ticker": None,
        "aliases": ["LPS", "Lembaga Penjamin Simpanan"],
    },
    {
        "canonical_name": "Perusahaan Listrik Negara",
        "entity_type": "ORGANIZATION", "subtype": "soe", "ticker": None,
        "aliases": ["PLN", "PT PLN", "PT PLN Persero",
                    "Perusahaan Listrik Negara"],
    },
    {
        "canonical_name": "International Monetary Fund",
        "entity_type": "ORGANIZATION", "subtype": "international", "ticker": None,
        "aliases": ["IMF", "Dana Moneter Internasional"],
    },
    {
        "canonical_name": "World Bank",
        "entity_type": "ORGANIZATION", "subtype": "international", "ticker": None,
        "aliases": ["Bank Dunia", "World Bank"],
    },
    # ── Bilingual Locations (SYS-248) ───────────────────────────────────────
    {
        "canonical_name": "Amerika Serikat",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["United States", "United States of America", "US", "USA", "AS", "Amerika Serikat"],
    },
    {
        "canonical_name": "Singapura",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Singapore", "Singapura"],
    },
    {
        "canonical_name": "Jepang",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Japan", "Jepang"],
    },
    {
        "canonical_name": "Rusia",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Russia", "Rusia"],
    },
    {
        "canonical_name": "Ukraina",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Ukraine", "Ukraina"],
    },
    {
        "canonical_name": "Asia Tenggara",
        "entity_type": "LOCATION", "subtype": "region", "ticker": None,
        "aliases": ["Southeast Asia", "Asia Tenggara"],
    },
    {
        "canonical_name": "Prancis",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["France", "Prancis"],
    },
    {
        "canonical_name": "Jerman",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Germany", "Jerman"],
    },
    {
        "canonical_name": "Inggris",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["United Kingdom", "UK", "Britain", "Great Britain", "Inggris"],
    },
    {
        "canonical_name": "Korea Selatan",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["South Korea", "Korea Selatan"],
    },
    {
        "canonical_name": "Korea Utara",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["North Korea", "Korea Utara"],
    },
    {
        "canonical_name": "Norwegia",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Norway", "Norwegia"],
    },
    {
        "canonical_name": "Swedia",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Sweden", "Swedia"],
    },
    {
        "canonical_name": "Turki",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Turkey", "Turkiye", "Turki"],
    },
    {
        "canonical_name": "Meksiko",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Mexico", "Meksiko"],
    },
    {
        "canonical_name": "Belanda",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Netherlands", "The Netherlands", "Holland", "Belanda"],
    },
    {
        "canonical_name": "Italia",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Italy", "Italia"],
    },
    {
        "canonical_name": "Spanyol",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Spain", "Spanyol"],
    },
    {
        "canonical_name": "Swiss",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Switzerland", "Swiss"],
    },
    {
        "canonical_name": "Belgia",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Belgium", "Belgia"],
    },
    {
        "canonical_name": "Polandia",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Poland", "Polandia"],
    },
    {
        "canonical_name": "Yunani",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Greece", "Yunani"],
    },
    {
        "canonical_name": "Mesir",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Egypt", "Mesir"],
    },
    {
        "canonical_name": "Arab Saudi",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Saudi Arabia", "Arab Saudi"],
    },
    {
        "canonical_name": "Uni Emirat Arab",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["United Arab Emirates", "UAE", "Uni Emirat Arab"],
    },
    {
        "canonical_name": "Timur Tengah",
        "entity_type": "LOCATION", "subtype": "region", "ticker": None,
        "aliases": ["Middle East", "Timur Tengah"],
    },
    {
        "canonical_name": "Eropa",
        "entity_type": "LOCATION", "subtype": "region", "ticker": None,
        "aliases": ["Europe", "Eropa"],
    },
    {
        "canonical_name": "Samudra Pasifik",
        "entity_type": "LOCATION", "subtype": "region", "ticker": None,
        "aliases": ["Pacific Ocean", "Samudra Pasifik"],
    },
    {
        "canonical_name": "Kamboja",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Cambodia", "Kamboja"],
    },
    {
        "canonical_name": "Filipina",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Philippines", "Filipina"],
    },
    {
        "canonical_name": "Selandia Baru",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["New Zealand", "Selandia Baru"],
    },
    {
        "canonical_name": "Afrika Selatan",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["South Africa", "Afrika Selatan"],
    },
    {
        "canonical_name": "Brasil",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Brazil", "Brasil"],
    },
    {
        "canonical_name": "Kanada",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Canada", "Kanada"],
    },
    {
        "canonical_name": "Palestina",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Palestine", "Palestina"],
    },
    {
        "canonical_name": "Jalur Gaza",
        "entity_type": "LOCATION", "subtype": "region", "ticker": None,
        "aliases": ["Gaza Strip", "Jalur Gaza"],
    },
    {
        "canonical_name": "Tepi Barat",
        "entity_type": "LOCATION", "subtype": "region", "ticker": None,
        "aliases": ["West Bank", "Tepi Barat"],
    },
    {
        "canonical_name": "Irak",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Iraq", "Irak"],
    },
    {
        "canonical_name": "Suriah",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Syria", "Suriah"],
    },
    {
        "canonical_name": "Yordania",
        "entity_type": "LOCATION", "subtype": "country", "ticker": None,
        "aliases": ["Jordan", "Yordania"],
    },
    {
        "canonical_name": "Teheran",
        "entity_type": "LOCATION", "subtype": "city", "ticker": None,
        "aliases": ["Tehran", "Teheran"],
    },
    {
        "canonical_name": "Moskow",
        "entity_type": "LOCATION", "subtype": "city", "ticker": None,
        "aliases": ["Moscow", "Moskow"],
    },
    {
        "canonical_name": "Kairo",
        "entity_type": "LOCATION", "subtype": "city", "ticker": None,
        "aliases": ["Cairo", "Kairo"],
    },
    {
        "canonical_name": "Jenewa",
        "entity_type": "LOCATION", "subtype": "city", "ticker": None,
        "aliases": ["Geneva", "Jenewa"],
    },
]
