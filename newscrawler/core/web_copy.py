"""Every string a reader of the search page ("Tanya Berita") sees, in one place (SYS-101 #270).

The templates hold no literal reader text; they render these names (a unit test
parses the templates to enforce it). Dates, outlet names and section names come
from `newsletter_copy`, so the page and the newsletter never disagree (SYS-95).

Glossary, reader-facing: artikel = one document, portal = an outlet, topik = a
section, sumber = the list behind an answer. Never chunk, query, RAG, kategori or
konteks. Register: neutral journalistic Indonesian; the reader is "Anda" when
addressed at all. Telemetry (timings, scores, the model) belongs in the log.
"""
from datetime import date, datetime
from typing import Optional

from newscrawler.core import newsletter_copy as nc

# ── Shared labels, mirrored from newsletter_copy so both languages expose the same names (SYS-344)
DAYS = nc.DAYS
DAYS_SHORT = ("Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min")
MONTHS = nc.MONTHS
MONTHS_SHORT = nc.MONTHS_SHORT
SECTION_NAMES = nc.SECTION_NAMES
SECTION_SHORT = nc.SECTION_SHORT

# ── Page, hero, search ──────────────────────────────────────────────────────
BRAND = "NewsAggregator"
NAV_LABEL = "Navigasi utama"
MOBILE_NAV_LABEL = "Navigasi bawah"
THEME_TOGGLE = "Ganti tema terang atau gelap"
THEME_LIGHT = "Terang"
THEME_DARK = "Gelap"
PAGE_TITLE = "Tanya Berita · NewsAggregator"
TITLE = "Tanya Berita"
HERO_HEADING = "Tanyakan apa saja tentang berita Indonesia hari ini."
HERO_LINE = ("Jawaban disusun dari {n} artikel di {portals} portal berita, lengkap dengan sumbernya. "
             "Diperbarui {kapan}.")
HERO_LINE_NO_STATS = "Jawaban disusun dari artikel portal berita Indonesia, lengkap dengan sumbernya."
QUESTION_LABEL = "Pertanyaan"
PLACEHOLDER = "Contoh: Kenapa rupiah melemah pekan ini?"
ASK = "Tanya"
EXAMPLES_LABEL = "Contoh pertanyaan"
EXAMPLES = (
    "Apa isi RUU Ketenagakerjaan yang baru disahkan?",
    "Bagaimana kinerja IHSG pekan ini?",
    "Apa kata OJK soal kredit perbankan?",
)
TRENDING_EMPTY = "Belum ada data tokoh atau lembaga untuk ditampilkan."
QUESTION_TOO_LONG = "Pertanyaan terlalu panjang; maksimal {n} karakter."
QUESTION_EMPTY = "Tulis pertanyaan Anda dulu."
GRAPH_PATH_ARIA = "Jalur keterkaitan entitas"
GRAPH_PATH_HEADING = "Jalur keterkaitan (KSEI & ko-sebutan):"

# ── Filters (SYS-100) ───────────────────────────────────────────────────────
FILTER_TOGGLE = "Filter"
TOPIC_LABEL = "Topik"
TOPIC_ALL = "Semua topik"
PORTAL_LABEL = "Portal"
PORTAL_ALL = "Semua portal"
DATE_LABEL = "Tanggal"
DATE_ALL = "Semua"
DATE_7 = "7 hari"
DATE_30 = "30 hari"
DATE_CUSTOM = "Pilih tanggal"
DATE_FROM = "Dari"
DATE_TO = "Sampai"
ACTIVE_FILTERS_LABEL = "Filter aktif"
REMOVE_FILTER = "Hapus filter {label}"
RANGE_LAST = "{n} hari terakhir"
CLEAR_FILTERS = "Hapus filter"

# ── Thread, loading, answer, sources ────────────────────────────────────────
LOADING_SEARCH = "Mencari artikel yang relevan…"
LOADING_ANSWER = "Menyusun jawaban dari {n} artikel…"
DISCLOSURE = "Disusun AI dari artikel sumber dan bisa keliru. Cek sumbernya untuk detail."
SOURCES_HEADER = "Berdasarkan {n} artikel"
READ_AT = nc.READ_AT.removesuffix(" →")            # the newsletter's line; the web draws an icon
CITE_LABEL = "Sumber {n}"
CARD_ENTITIES_LABEL = "Entitas terkait"
COPY_ANSWER = "Salin jawaban"
COPIED_ANSWER = "Tersalin"
FOLLOWUP_LABEL = "Tanya lanjutan tentang topik ini…"
NEW_QUESTION = "Pertanyaan baru"

# The answer prompt's fixed sentence for thin evidence (SYS-99); the model writes it verbatim.
DISCLOSURE_ENGLISH_ANSWER = ("Disusun AI dalam bahasa Inggris dari artikel berbahasa Indonesia dan bisa keliru. "
                             "Cek sumbernya untuk detail.")
NOT_ENOUGH = "Artikel yang ada belum cukup untuk menjawab ini dengan pasti."

# ── States (SYS-94, SYS-99, SYS-101) ────────────────────────────────────────
NO_HITS = "Belum ada artikel yang membahas ini. Coba kata lain atau perluas rentang tanggal."
NARROW = "Tidak ada artikel{topik}{portal}{rentang}."
UNAVAILABLE = "Ringkasan AI sedang tidak tersedia. Berikut artikel yang paling relevan dengan pertanyaan Anda."
# PM's text said "tersedia di bawah"; on desktop the sources sit beside the answer, so it names the list.
FAILED = "Jawaban gagal disusun. Artikel yang relevan tetap bisa dibaca di daftar sumber."
FAILED_NO_SOURCES = "Jawaban gagal disusun. Coba lagi sebentar lagi."
RETRY = "Coba lagi"
UNVERIFIED = "Sebagian angka belum terverifikasi; cek sumbernya."
EXPIRED = "Pertanyaan ini sudah kedaluwarsa. Ajukan lagi untuk melihat jawabannya."


# ── Entity pages (SYS-133, ADR-034) ─────────────────────────────────────────
ENTITY_PAGE_TITLE = "{name} · Entitas · NewsAggregator"
ENTITY_SEARCH_TITLE = "Entitas · NewsAggregator"
ENTITY_TITLE = "Entitas"
ENTITY_HEADING = "Ikuti tokoh dan lembaga beserta linimasa peristiwanya di semua portal berita."
ENTITY_SUBTITLE = ("Cari tokoh atau lembaga untuk melihat rekam jejak peristiwa, frekuensi pemberitaan, "
                   "dan siapa yang sering muncul bersamanya.")
ENTITY_FILTER_LABEL = "Saring jenis entitas"    # SYS-279: the Semua/Tokoh/Lembaga chips
ENTITY_FILTER_ALL = "Semua"
ENTITY_COUNT = "{n} entitas"
ENTITY_SEARCH_LABEL = "Nama tokoh atau lembaga"
ENTITY_SEARCH_PLACEHOLDER = "Contoh: KPK, Sri Mulyani, OJK"
ENTITY_SEARCH = "Cari"
ENTITY_RESULTS = "Hasil untuk “{q}”"
ENTITY_NO_RESULTS = "Tidak ada tokoh atau lembaga yang cocok dengan “{q}”."
ENTITY_KINDS = {"PERSON": "Tokoh", "ORGANIZATION": "Lembaga"}
ENTITY_MENTIONS = "disebut di {n} artikel"
ENTITY_WEEKS = "Artikel per pekan, 26 pekan terakhir"
ENTITY_WEEK = "Pekan {tanggal}: {n} artikel"
ENTITY_WEEKS_PEAK = "Puncak: {n} artikel (pekan {tanggal})"   # SYS-282: the readout at rest
ENTITY_WEEKS_NONE = "Belum ada artikel dalam 26 pekan terakhir."
ENTITY_HEADLINES = "Berita terbaru"
ENTITY_NO_HEADLINES = "Belum ada berita yang menyebutnya di judul atau dua paragraf pertama."
ENTITY_RAIL_PAIRS = "Sering muncul bersama"
ENTITY_COMENTION = "muncul bersama di {n} artikel"
ENTITY_SHARED = "Lihat artikelnya"
ENTITY_RAIL_STORIES = "Dalam cerita yang sama"
ENTITY_NO_RAIL = "Belum cukup artikel untuk ditampilkan."
ENTITY_HOLDERS = "Pemegang saham di atas 1% (KSEI)"
ENTITY_AS_OF = "per {tanggal}"
ENTITY_NO_HOLDERS = "Belum ada data kepemilikan."
ENTITY_GROUP = "Satu grup usaha"
ENTITY_NO_GROUP = "Tidak tercatat dalam grup usaha."
ENTITY_SECTOR = "Sektor"
ENTITY_SECTOR_NONE = "Belum tercatat"
ENTITY_NOT_FOUND = "Halaman ini tidak ditemukan."
ENTITY_BACK = "Cari tokoh atau lembaga lain"
ENTITY_BREADCRUMB = "Semua entitas"         # SYS-280: the dossier masthead
ENTITY_JUMP_LABEL = "Bagian halaman entitas"
ENTITY_JUMP_WEEKS = "Aktivitas 26 pekan"
ENTITY_RAIL_LABEL = "Aktivitas dan jejaring entitas"
ENTITY_KSEI = "Profil emiten (KSEI)"
ENTITY_ASK_ABOUT = "Tanyakan tentang {name}"
ENTITY_ASK_QUESTION = "Apa perkembangan terbaru tentang {name}?"
# ── Entity timeline (SYS-262, ADR-036) ──────────────────────────────────────
ENTITY_TIMELINE = "Linimasa"
ENTITY_TIMELINE_SUB = "Rekam jejak peristiwa lintas portal"
ENTITY_TIMELINE_COUNTS = "{articles} artikel · {portals} portal"
ENTITY_TIMELINE_ANGLES = "Lihat {n} sudut pandang"
ENTITY_TIMELINE_MORE = "Muat lebih banyak"
# IDX-IC sector letters as listed_companies stores them (newscrawler/core/reference/idx_listed_sectors.csv).
SECTOR_NAMES = {
    "A": "Energi", "B": "Barang Baku", "C": "Perindustrian", "D": "Barang Konsumen Primer",
    "E": "Barang Konsumen Non-Primer", "F": "Kesehatan", "G": "Keuangan", "H": "Properti & Real Estat",
    "I": "Teknologi", "J": "Infrastruktur", "K": "Transportasi & Logistik",
}

# ── Daily edition reader (SYS-312 #667) ─────────────────────────────────────
EDISI_TITLE = "Edisi Harian"
EDISI_ARCHIVE_TITLE = "Edisi Harian · NewsAggregator"
EDISI_PAGE_TITLE = "{title} · {dateline} · NewsAggregator"
EDISI_ARCHIVE_HEADING = "Arsip Edisi Harian"
EDISI_ARCHIVE_SUBTITLE = "Ringkasan berita pilihan lintas portal Indonesia dalam format ringkas lima menit."
EDISI_ARCHIVE_EMPTY = "Belum ada edisi harian yang tersedia."
EDISI_ARCHIVE_LATEST = "Edisi terbaru"
EDISI_ARCHIVE_OPEN = "Baca edisi"
EDISI_ARCHIVE_BACK = "Semua edisi"
EDISI_ARCHIVE_COUNTS = "{articles} artikel · {portals} portal"
EDISI_ARCHIVE_ARTICLES_ONLY = "{articles} artikel"
EDISI_ARCHIVE_LEGACY_BADGE = "Format arsip"
EDISI_MARKET_TITLE = "Papan Pasar"
EDISI_MARKET_LABEL = "Ringkasan pergerakan pasar"
EDISI_MARKET_AS_OF = "per {waktu}"
EDISI_SIXTY_TITLE = "Dalam 60 Detik"
EDISI_STORIES_TITLE = "Berita Utama"
EDISI_WHY_MATTERS = "Mengapa penting:"
EDISI_SOURCES_LABEL = "Sumber berita"
EDISI_TERKAIT_LABEL = "Terkait"
EDISI_TIMELINE_LABEL = "Jejak peristiwa"
EDISI_QUICK_HITS_TITLE = "Sekilas Lainnya"
EDISI_STAT_TITLE = "Angka Hari Ini"
EDISI_WATCH_NEXT_TITLE = "Pantauan Berikutnya"
EDISI_POLL_TITLE = "Jajak Pendapat Pembaca"
EDISI_POLL_TOTAL = "{n} suara"
EDISI_POLL_VOTED = "Terima kasih, suara Anda sudah tercatat."
EDISI_POLL_SUBMIT_LABEL = "Pilih jawaban: {label}"
EDISI_SPONSOR_DEFAULT_LABEL = "Mitra Edisi"
EDISI_FALLBACK_NOTICE = "Edisi ini ditampilkan dari arsip ringkasan teks sebelumnya."
EDISI_NOT_FOUND = "Edisi untuk tanggal tersebut tidak ditemukan."
EDISI_INVALID_DATE = "Format tanggal tidak valid. Gunakan format YYYY-MM-DD."
EDISI_FOOTER_DEFAULT = "Disusun oleh NewsAggregator dari portal berita Indonesia."

# ── Phase 2 Workbench, Inspector & Omni-Router (SYS-315 #673) ───────────────
RAIL_NAV_LABEL = "Navigasi ruang kerja"
RAIL_EDISI_TODAY = "Edisi Hari Ini"
RAIL_ENTITAS_IDX = "Entitas & IDX"
RAIL_EDISI_ARCHIVE = "Arsip Edisi"
RAIL_PINNED_HEADING = "Entitas disematkan"
RAIL_PINNED_EMPTY = "Belum ada entitas disematkan."
RAIL_FRESHNESS_BADGE = "{active}/{total} portal aktif"
RAIL_FRESHNESS_FALLBACK = "Portal berita aktif"
INSPECTOR_LABEL = "Panel inspeksi entitas"
INSPECTOR_CLOSE = "Tutup panel"
INSPECTOR_PIN = "Sematkan"
INSPECTOR_UNPIN = "Lepas sematan"
INSPECTOR_FULL_PAGE = "Buka profil lengkap"
INSPECTOR_SPARKBAR_LABEL = "Aktivitas 26 pekan"
OMNI_OPEN_LABEL = "Buka pencarian cepat"
OMNI_SHORTCUT = "Ctrl K"
OMNI_TITLE = "Pencarian cepat"
OMNI_PLACEHOLDER = "Cari entitas, kode saham IDX, atau tanya berita…"
OMNI_CLOSE = "Tutup pencarian cepat"
OMNI_ENTITIES_HEADING = "Entitas & Emiten IDX"
OMNI_ASK_HEADING = "Tanya Berita"
OMNI_ASK_ACTION = "Tanyakan tentang “{q}” di Tanya Berita"
OMNI_EMPTY_HINT = "Ketik nama tokoh, lembaga, kode saham (mis. BBCA), atau pertanyaan."
OMNI_NO_ENTITIES = "Tidak ada entitas atau kode saham yang cocok."

# ── Phase 3 Edition Consensus, Arcs, Grouped Archive & Entity Discovery (SYS-316 #674)
EDISI_CONSENSUS_PILL = "Diliput {n} portal"
EDISI_ARC_LABEL = "Alur 30 Hari"
EDISI_ARC_COUNT = "{n} titik"
EDISI_STORY_WATCH_NEXT = "Pantau berikutnya:"
EDISI_JUMP_LABEL = "Loncat ke bagian edisi"
EDISI_JUMP_MARKET = "Papan Pasar"
EDISI_JUMP_SIXTY = "60 Detik"
EDISI_JUMP_STORIES = "Utama"
EDISI_JUMP_QUICK = "Sekilas"
EDISI_QUICK_FILTER_LABEL = "Saring topik sekilas lainnya"
EDISI_QUICK_FILTER_ALL = "Semua"
EDISI_ASK_FOLLOWUP = "Tanyakan lanjutan"
EDISI_ASK_QUESTION = "Apa perkembangan terbaru terkait {title}?"
ENTITY_TABS_LABEL = "Tab penjelajahan entitas"
ENTITY_TAB_EMITEN = "Emiten IDX"
ENTITY_TAB_MAKRO = "Penggerak Makro 7H"
ENTITY_EMITEN_HEADING = "Emiten IDX terdaftar (KSEI)"
ENTITY_MAKRO_HEADING = "Penggerak Makro 7 Hari"
ENTITY_MENTIONS_7D = "{n} artikel dalam 7 hari"
ENTITY_TAB_EMPTY = "Belum ada entitas untuk tab ini."

# ── Phase 4 Mobile Parity & Rearrangement (SYS-317 #676) ────────────────────
MOBILE_NAV_TODAY = "Hari Ini"
MOBILE_NAV_ARCHIVE = "Arsip"

# ── SYS-347 (#720): links to /jaringan and the SVG pages ────────────────────
NAVLINK_JARINGAN = "Jaringan"
NAVLINK_MORE = "Lainnya"
NAVLINK_MORE_LABEL = "Menu lainnya"
NAVLINK_ALUR = "Alur Berita"
NAVLINK_ENTITY_JARINGAN = "Jelajahi di Jaringan"
MOBILE_PINNED_LABEL = "Entitas disematkan"
OMNI_QUICK_HEADING = "Akses cepat"
EDISI_ARCHIVE_MONTH_JUMP_LABEL = "Loncat ke bulan arsip"
HOME_EDITION_LABEL = "Ringkasan edisi terbaru"
HOME_EDITION_LATEST = "Edisi terbaru"

# ── Conglomerate Group Radar (SYS-326 #687, ADR-042) ────────────────────────
GRUP_TITLE = "Radar Grup"
GRUP_INDEX_TITLE = "Radar Grup Konglomerasi · NewsAggregator"
GRUP_DETAIL_TITLE = "{name} · Radar Grup · NewsAggregator"
GRUP_HEADING = "Radar Grup Konglomerasi"
GRUP_SUBTITLE = (
    "Kepemilikan tidak langsung (W_eff), siklus kepemilikan silang, "
    "kesenjangan struktur terhadap media, dan jembatan berita baru 14 hari—bebas data harga."
)
GRUP_BACK = "Semua grup"
GRUP_NOT_FOUND = "Grup konglomerasi tidak ditemukan."
GRUP_EMPTY = "Belum ada data prakomputasi Radar Grup untuk ditampilkan."
GRUP_AS_OF = "Data per {tanggal}"
GRUP_STAT_GROUPS = "Grup konglomerasi"
GRUP_STAT_CYCLES = "Grup dengan 4-siklus"
GRUP_STAT_GAPS = "Kesenjangan struktur"
GRUP_STAT_DRIFT = "Jembatan 14 hari"
GRUP_LIST_HEADING = "Daftar grup konglomerasi (KSEI)"
GRUP_MEMBERS_COUNT = "{n} emiten"
GRUP_OPEN_DETAIL = "Buka radar grup"
GRUP_CYCLE_BADGE = "4-siklus"
GRUP_CYCLE_TITLE = "Anggota siklus kepemilikan silang (panjang ≤ 4)"
GRUP_WEFF_HEADING = "Kepemilikan efektif (W_eff)"
GRUP_WEFF_INCOMING = "Pemegang efektif tidak langsung"
GRUP_WEFF_OUTGOING = "Kepemilikan efektif pada emiten"
GRUP_WEFF_COL_ENTITY = "Entitas"
GRUP_WEFF_COL_DIRECT = "Langsung"
GRUP_WEFF_COL_EFFECTIVE = "Efektif (W_eff)"
GRUP_WEFF_COL_HOPS = "Lapisan"
GRUP_WEFF_HOP = "{n} lapis"
GRUP_WEFF_EMPTY = "Belum ada data kepemilikan efektif."
GRUP_PPR_HEADING = "Kedekatan risiko terpisah (PPR)"
GRUP_PPR_KSEI = "Jalur kepemilikan KSEI"
GRUP_PPR_COMENTION = "Jejaring berita teredam"
GRUP_PPR_EMPTY = "Belum ada tetangga kedekatan."
GRUP_GAPS_HEADING = "Kesenjangan struktur vs media"
GRUP_GAP_BLIND_SPOT = "Titik buta KSEI"
GRUP_GAP_EMERGENT = "Klaster media baru"
GRUP_GAP_EVIDENCE = "{n} artikel"
GRUP_GAP_ZERO_MEDIA = "0 berita bersama (90H)"
GRUP_GAPS_EMPTY = "Belum ada kesenjangan struktur yang tercatat."
GRUP_DRIFT_HEADING = "Jembatan berita baru (14 hari)"
GRUP_DRIFT_COUNTS = "{articles} artikel · {outlets} portal"
GRUP_DRIFT_CLASSES = {
    "idx_idx": "IDX ↔ IDX",
    "idx_regulator": "IDX ↔ Regulator",
    "person_org": "Tokoh ↔ Lembaga",
    "org_org": "Lembaga ↔ Lembaga",
}
GRUP_DRIFT_EMPTY = "Belum ada jembatan berita baru dalam 14 hari terakhir."
ENTITY_RADAR_HEADING = "Radar Grup & Kepemilikan Efektif"
ENTITY_RADAR_JUMP = "Radar Grup"
ENTITY_RADAR_OPEN_GROUP = "Buka grup {name}"

# SYS-341 (#707, ADR-054): Zero-build Coastal Sky 2.0 SVG intelligence surfaces
SVG_PETA_GRUP_TITLE = "Piramida Kepemilikan — {name}"
SVG_PETA_GRUP_HEADING = "Piramida Kepemilikan Efektif"
SVG_PETA_GRUP_SUB = "Struktur berlapis dari pengendali akhir (W_eff ≥ 5% / KSEI ≥ 20%) hingga anak usaha IDX."
SVG_PETA_GRUP_EMPTY = "Belum ada jaringan kepemilikan efektif untuk entitas ini."
SVG_PYRAMID_ROOT_TAG = "Entitas utama"
SVG_BADGE_CYCLE = "4-siklus"
SVG_BADGE_BLINDSPOT = "Titik buta"
SVG_ALUR_TITLE = "Alur Cerita — {name}"
SVG_ALUR_HEADING = "Alur Cerita 180 Hari (DAG)"
SVG_ALUR_SUB = "Jejak peristiwa kronologis lintas media; ukuran titik menandakan sebaran portal."
SVG_ALUR_EMPTY = "Belum ada alur cerita prakomputasi untuk entitas ini."
SVG_ALUR_TURNING_BADGE = "Titik balik"
SVG_SPEKTRUM_TITLE = "Spektrum Peristiwa"
SVG_SPEKTRUM_HEADING = "Kaskade Media"
SVG_SPEKTRUM_GANTT_HEADING = "Kaskade Grup Media (menit dari pelopor)"
SVG_COVERAGE_GAP_BADGE = "Celah cakupan"
SVG_INSPECTOR_EVENT_BADGE = "Peristiwa"
SVG_INSPECTOR_MEDIA_BADGE = "Portal"
SVG_INSPECTOR_HINT = "Klik atau tekan Enter pada simpul untuk membuka detail di inspektor; tekan Esc untuk kembali."
SVG_OUTLET_TAP_HINT = "Ketuk nama media untuk membuka detailnya."
SVG_TAP_HINT = "Ketuk salah satu item untuk membuka detailnya."
SVG_MOBILE_TREE_LABEL = "Daftar hierarki aksesibel"
SVG_COUNT_ARCS = "{n} alur"
SVG_COUNT_PORTALS = "{n} portal"
# SYS-368: Sidik Berita. Repeated text has one name, "teks yang hampir sama", and no explanation of why.
SIDIK_HEADING = "Sidik Berita"
SIDIK_HINT = "Tempel tautan berita atau judulnya untuk melihat berapa portal dan grup media yang memberitakannya."
SIDIK_SUBMIT = "Cek tautan"
SIDIK_INVALID = "Ini bukan tautan yang valid. Tempel alamat lengkap yang diawali http:// atau https://."
SIDIK_NOT_FOUND = "Tautan ini tidak ada di arsip kami."
SIDIK_NOT_GROUPED = "Artikel ini ada di arsip kami, tetapi belum dikelompokkan ke dalam peristiwa."
SIDIK_OUTLETS = "{n} portal"
SIDIK_GROUPS = "{n} grup media independen"
SIDIK_TEXTS = "{n} teks berbeda"
SIDIK_TEXTS_NOTE = "Teks yang hampir sama dihitung satu."
SIDIK_LIST_HEADING = "Daftar terbitan"
SIDIK_MORE = "+{n} artikel lain tidak ditampilkan"
# SYS-382: link or headline, and similar headlines. Word overlap, never a claim of the same story.
SIDIK_SEEN_FAST = "Tautan ini sudah terlihat di umpan cepat kami, tetapi belum dikelompokkan ke dalam peristiwa."
SIDIK_HEADLINE_NOTE = "Judul-judul ini mirip kata-katanya dan bisa jadi membahas peristiwa yang berbeda."
SIDIK_SIMILAR_OTHERS = "Judul serupa dari portal lain"
SIDIK_SIMILAR_YOURS = "Judul yang mirip dengan judul Anda"
SIDIK_SIMILAR_NONE = "Belum ada judul serupa. Coba tempel judul beritanya."
SIDIK_SIMILAR_NONE_HEADLINE = "Belum ada judul serupa dalam 3 hari terakhir."
SIDIK_ORIGIN_ARCHIVE = "arsip"
SIDIK_ORIGIN_FAST = "umpan cepat"
SIDIK_EVENT_PAGE = "Halaman peristiwa"

# Labels that used to be hardcoded in the SVG builders (SYS-344).
SVG_GROUP_INDEPENDENT = "Independen"
SVG_PORTAL_FALLBACK = "Portal"
SVG_ENTITY_FALLBACK = "Entitas"
SVG_EVENT_FALLBACK = "Peristiwa #{id}"
SVG_EVENT_ARIA = "{label} ({date}, {n} portal)"
SVG_DELTA_MIN = "+{n} mnt"
SVG_DELTA_PIONEER = "Pelopor (0 mnt)"
SVG_DELTA_UNDATED = "waktu tak tercatat"
SVG_EVENT_SUBTITLE = "{date} · {n_outlets} portal · {n_canonical} artikel kanonik"
SVG_CHANNEL_TITLE = "Kanal {beat}"
SVG_CHANNEL_META = "{n} peristiwa · eksklusivitas {excl} · otoritas {auth}"
SVG_MEDIA_SUBTITLE = "Kode portal: {code} · Grup media: {group}"

# Chrome of the language toggle itself (SYS-344).
LANG_TOGGLE_LABEL = "Bahasa antarmuka"
LANG_CODE_ID = "ID"
LANG_CODE_EN = "EN"
LANG_NAME_ID = "Bahasa Indonesia"
LANG_NAME_EN = "English"
NEWS_LANG_NOTE = "Isi berita tetap dalam bahasa Indonesia."




def freshness_badge(active_portals: Optional[int], total_portals: Optional[int]) -> str:
    if active_portals is None or total_portals is None or total_portals <= 0:
        return RAIL_FRESHNESS_FALLBACK
    return RAIL_FRESHNESS_BADGE.format(active=angka(active_portals), total=angka(total_portals))


def persen(value: float) -> str:
    """55.25 -> '55,25%', 6.1 -> '6,1%'."""
    return f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",") + "%"


def sector_name(code: Optional[str]) -> str:
    """The reader's name of an IDX-IC sector letter; ENTITY_SECTOR_NONE when none is stored. An unknown
    letter raises: the store and this table disagree."""
    if not code:
        return ENTITY_SECTOR_NONE
    return SECTOR_NAMES[code]


def angka(n: int) -> str:
    return nc.angka(n)


def tanggal_singkat(d: date) -> str:
    """'5 Okt 2026': inside a sentence or a filter chip, where the weekday is noise."""
    return f"{d.day} {nc.MONTHS_SHORT[d.month - 1]} {d.year}"


def format_as_of(raw: Optional[str]) -> str:
    """Format an ISO YYYY-MM-DD date as '16 Des 2026'; pass through non-ISO values unchanged."""
    text = (raw or "").strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        try:
            return tanggal_singkat(date.fromisoformat(text))
        except ValueError:
            return text
    return text


def waktu_wib(moment: datetime) -> str:
    """'25 Nov 2026, 01.30 WIB'. `moment` is WIB."""
    return f"{tanggal_singkat(moment.date())}, {moment.hour:02d}.{moment.minute:02d} WIB"


def bulan_tahun(d: date) -> str:
    """'Desember 2026': a Linimasa month divider (SYS-281)."""
    return f"{nc.MONTHS[d.month - 1]} {d.year}"


def rentang_tanggal(first: Optional[date], last: Optional[date], fallback: Optional[date] = None) -> str:
    """Compact Indonesian date range for a timeline moment ('1 Des 2026', '1–3 Des 2026', etc.)."""
    start = first or fallback
    end = last or fallback
    if start is None:
        return ""
    if end is None or start == end:
        return tanggal_singkat(start)
    if start.year == end.year and start.month == end.month:
        return f"{start.day}–{end.day} {nc.MONTHS_SHORT[end.month - 1]} {end.year}"
    if start.year == end.year:
        return f"{start.day} {nc.MONTHS_SHORT[start.month - 1]} – {end.day} {nc.MONTHS_SHORT[end.month - 1]} {end.year}"
    return f"{tanggal_singkat(start)} – {tanggal_singkat(end)}"


def tanggal_kartu(d: Optional[date]) -> str:
    """A source card's date, 'Senin, 5 Okt 2026'; '' when unknown."""
    return nc.tanggal_pendek(d) if d else ""


def kapan(moment: datetime, today: date) -> str:
    """'pukul 20.16 WIB' today, 'Selasa, 6 Okt 2026 pukul 20.16 WIB' before. `moment` is WIB."""
    jam = f"pukul {moment.hour:02d}.{moment.minute:02d} WIB"
    return jam if moment.date() == today else f"{nc.tanggal_pendek(moment.date())} {jam}"


def hero_line(articles: Optional[int], portals: Optional[int], updated: Optional[datetime], today: date) -> str:
    if not articles or not portals or updated is None:
        return HERO_LINE_NO_STATS
    return HERO_LINE.format(n=angka(articles), portals=angka(portals), kapan=kapan(updated, today))


def tanggal_panjang(d: date) -> str:
    """'Minggu, 4 Oktober 2026': an edition's dateline."""
    return nc.tanggal(d)


def topic_short(topic: Optional[str]) -> str:
    return nc.SECTION_SHORT.get(topic or "", "")


def topic_name(topic: Optional[str]) -> str:
    """The section name a reader knows ('Pasar'); '' for no or an unknown topic."""
    return nc.SECTION_NAMES.get(topic or "", "")


def range_chip(days: Optional[int], date_from: Optional[date], date_to: Optional[date]) -> str:
    """The active-filter chip for the date range; '' when there is none."""
    if days:
        return RANGE_LAST.format(n=days)
    if date_from and date_to:
        return f"{tanggal_singkat(date_from)} – {tanggal_singkat(date_to)}"
    if date_from:
        return f"Sejak {tanggal_singkat(date_from)}"
    if date_to:
        return f"Hingga {tanggal_singkat(date_to)}"
    return ""


def _range_phrase(days: Optional[int], date_from: Optional[date], date_to: Optional[date]) -> str:
    if days:
        return f" dalam {RANGE_LAST.format(n=days)}"
    if date_from and date_to:
        return f" antara {tanggal_singkat(date_from)} dan {tanggal_singkat(date_to)}"
    if date_from:
        return f" sejak {tanggal_singkat(date_from)}"
    if date_to:
        return f" hingga {tanggal_singkat(date_to)}"
    return ""


def narrow(topic: Optional[str], source: Optional[str], days: Optional[int],
           date_from: Optional[date], date_to: Optional[date]) -> str:
    """'Tidak ada artikel Pasar dari Kontan dalam 7 hari terakhir.' -- only the set filters."""
    name = topic_name(topic)
    return NARROW.format(topik=f" {name}" if name else "",
                         portal=f" dari {nc.outlet(source)}" if source else "",
                         rentang=_range_phrase(days, date_from, date_to))


# SYS-346 (#719, ADR-055): /jaringan, the Canvas explorer of the general entity network
JARINGAN_TITLE = "Jaringan Entitas"
JARINGAN_HEADING = "Jelajahi jaringan entitas"
JARINGAN_SUB = "Klaster tokoh, lembaga dan lokasi yang sering muncul bersama; temukan jalur tersembunyi dari A ke Z."
JARINGAN_WINDOW_LABEL = "Rentang waktu"
JARINGAN_TYPES_LABEL = "Jenis entitas"
JARINGAN_TYPE_P = "Tokoh"
JARINGAN_TYPE_O = "Lembaga"
JARINGAN_TYPE_L = "Lokasi"
JARINGAN_CLUSTER_LABEL = "Sorot klaster"
JARINGAN_CLUSTER_ALL = "Semua klaster"
JARINGAN_CLUSTER_ITEM = "Klaster {n} ({size})"
JARINGAN_START_LABEL = "Awal (A)"
JARINGAN_END_LABEL = "Tujuan (Z)"
JARINGAN_PICK_PLACEHOLDER = "Ketik nama, minimal 2 huruf"
JARINGAN_PICK_NONE = "Tidak ada entitas yang cocok."
JARINGAN_FIND = "Cari jalur"
JARINGAN_CLEAR = "Atur ulang"
JARINGAN_PATH_HIDDEN = "Jalur tersembunyi"
JARINGAN_PATH_DIRECT = "Hubungan langsung"
JARINGAN_NO_PATH = "Tidak ada jalur bersih"
JARINGAN_EXPAND = "Perluas lompatan berikutnya"
JARINGAN_DRAWER_HEADING = "Bukti"
JARINGAN_DRAWER_HOP = "Langkah {n}"
JARINGAN_DRAWER_EMPTY = "Pilih dua entitas untuk melihat jalur di antara keduanya."
JARINGAN_DRAWER_CLOSE = "Tutup panel"
JARINGAN_CANVAS_LABEL = "Peta jaringan entitas, kanvas interaktif"
JARINGAN_ZOOM_IN = "Perbesar"
JARINGAN_ZOOM_OUT = "Perkecil"
JARINGAN_ZOOM_RESET = "Pas ke layar"
JARINGAN_LOADING = "Memuat jaringan…"
JARINGAN_UNAVAILABLE = "Jaringan belum dibangun. Jalankan pembangun jaringan umum lebih dulu."
JARINGAN_STATS = "{nodes} entitas · {edges} hubungan"
JARINGAN_MEGA_NOTE = "Simpul hub besar tidak pernah menjadi perantara jalur."
JARINGAN_ERROR = "Data gagal dimuat. Coba lagi."
JARINGAN_SHARED = "{n} artikel bersama"
# SYS-351 (#725): strict hop proof. "Disebut bersama" is not a claim of a relationship.
JARINGAN_NAMED_TOGETHER = "Disebut bersama dalam {n} artikel dari {outlets} media"
JARINGAN_BOTH_NAMED = "Keduanya disebut dalam {n} artikel dari {outlets} media"
JARINGAN_OWNERSHIP_LINE = "KSEI · {kind} · {stake}% · per {date}"
JARINGAN_OWN_KIND_CONTROLLER = "pengendali"
JARINGAN_OWN_KIND_AFFILIATE = "terafiliasi dengan pengendali"
JARINGAN_OWN_KIND_HOLDER = "pemegang saham"
JARINGAN_HOLDS = "{holder} memegang {stake}% saham {issuer}"
JARINGAN_KSEI_META = "KSEI · {kind} · per {date}"
JARINGAN_SECTION_HOLDERS = "Pemegang saham"
JARINGAN_SECTION_STAKES = "Saham yang dipegang"
JARINGAN_SECTION_NEWS = "Disebut dalam berita"
JARINGAN_STRICT_NOTE = "Tiap lompatan dibuktikan data kepemilikan KSEI, atau 2 artikel dari 2 media yang menyebut kedua pihak."
# SYS-354 (#728): the ego graph and the proof card of one link. The disclaimer is not a claim of a relationship.
JARINGAN_EGO_UNKNOWN = "Entitas ini tidak ada di jaringan atau data kepemilikan."
JARINGAN_PROOF_NONE = "Belum ada bukti kepemilikan KSEI atau 2 artikel dari 2 media untuk pasangan ini."
JARINGAN_PROOF_DISCLAIMER = "disebut bersama, bukan afiliasi atau pelanggaran"

# SYS-356 (#730, ADR-057): the 3D page. "Disebut bersama" is not a claim of a relationship; no copy says the two are linked.
JARINGAN_CONTROLS = "Kontrol peta"
JARINGAN_ADVANCED = "Lanjutan"
JARINGAN_MOTION = "Atur gerak"
JARINGAN_GRAVITY = "Gravitasi"
JARINGAN_STRETCH = "Regangan"
JARINGAN_FREEZE = "Bekukan"
JARINGAN_MOTION_RESET = "Reset"
JARINGAN_LAYER_ALL = "Semua"
JARINGAN_LAYER_OWN = "Kepemilikan"
JARINGAN_LAYER_NEWS = "Berita"
JARINGAN_COLOR_TYPE = "Warna: jenis"
JARINGAN_COLOR_CLUSTER = "Warna: klaster"
JARINGAN_LAYER_LABEL = "Lapisan hubungan"
JARINGAN_COLOR_LABEL = "Pewarnaan simpul"
JARINGAN_GROW = "Perluas"
JARINGAN_SHARE = "Bagikan"
JARINGAN_SHARE_TEXT = "Peta jaringan entitas"
JARINGAN_NOTICE_FALLBACK = "Peta 3D tidak tersedia di perangkat ini; menampilkan peta 2D dari data yang sama."
JARINGAN_NOTICE_2D = "Tampilan 2D. Ketuk \u201c3D / 2D\u201d untuk kembali ke peta 3D."
JARINGAN_KSEI_DISCLAIMER = "Kepemilikan berasal dari data KSEI pada tanggal laporan terakhir; bukan penilaian atas pihak mana pun."
JARINGAN_STAGE_LABEL = "Peta jaringan 3D, ketuk simpul untuk fokus"
JARINGAN_SHEET_LABEL = "Panel bukti"
JARINGAN_SHEET_PEEK = "Tutup"
JARINGAN_SHEET_HALF = "Ringkas"
JARINGAN_SHEET_FULL = "Rinci"
JARINGAN_SEARCH_HINT = "Cari nama untuk memusatkan peta"
JARINGAN_HOP_PREV = "Langkah sebelumnya"
JARINGAN_HOP_NEXT = "Langkah berikutnya"
JARINGAN_PROOF_LOADING = "Memuat bukti\u2026"
JARINGAN_NODE_SUMMARY = "{shown} pihak tampil dari {total}; {links} hubungan"
JARINGAN_SHARE_COPIED = "Tautan disalin"
JARINGAN_OG_TITLE = "{a} dan {z} di Jaringan Entitas"
JARINGAN_OG_TITLE_ONE = "Jaringan di sekitar {a}"
JARINGAN_OG_DESC = "Peta 3D {a} dan {z}: kepemilikan menurut KSEI per {date} serta berita yang menyebut keduanya bersama; disebut bersama, bukan afiliasi atau pelanggaran."
JARINGAN_OG_DESC_ONE = "Peta 3D di sekitar {a}: kepemilikan menurut KSEI per {date} serta berita yang menyebut pihak-pihak bersama; disebut bersama, bukan afiliasi atau pelanggaran."
JARINGAN_OG_DESC_NONE = "Peta 3D jaringan entitas: kepemilikan menurut KSEI per {date} serta berita yang menyebut pihak-pihak bersama; disebut bersama, bukan afiliasi atau pelanggaran."


def jaringan_window_label(name: str) -> str:
    """'1m' -> '1 bln', '2y' -> '2 thn', 'all' -> 'Semua waktu'."""
    if name == "all":
        return "Semua waktu"
    if name.endswith("y") and name[:-1].isdigit():
        return f"{int(name[:-1])} thn"
    if name.endswith("m") and name[:-1].isdigit():
        return f"{int(name[:-1])} bln"
    return name
