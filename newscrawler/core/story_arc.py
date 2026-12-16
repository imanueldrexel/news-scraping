"""A top story told as an arc: today's change, how it got here, what is scheduled next (SYS-148 #338, ADR-016).

The edition's 3-4 top stories (SYS-149) are written as pure prose (owner decision,
2026-10-13: no labels) from two inputs: today's articles of the story, and the
timeline `thread_finder` found in NEWS_L1 (SYS-147). The timeline is retrieved
wide on purpose, so the model decides which items belong to the story (`alur`)
and code checks what it wrote. The answer is JSON:

    judul      <= 10 words asked (12 accepted), what changed today
    hari_ini   <= 60 words, today first
    latar      <= 60 words asked (70 accepted: the frame sentence made the 10-11 re-run's run 77-84),
               the back-story from the `alur` items, told as a story (SYS-154):
               a frame sentence first, at most two turning points, relative time;
               with no `alur`: why it matters (only impacts the articles state), or ""
    agenda     <= 20 words, only a scheduled or announced next step an article states, or ""
    sekilas    <= 15 words, the one-line form
    terkait / tidak_terkait   today's articles (0..n-1) about the one event / about another
    alur       the timeline items used (n..n+m-1)

`parse` refuses an answer ("json", "length", "style", "number", "date", "subject", "alur"):
- style: the latar reads as a chronicle (`arc_style`, SYS-156): more than
  MAX_LATAR_DATES calendar dates, more than MAX_LATAR_ANCHORS time anchors (dates and
  relative times not after "sejak", SYS-164), more than MAX_DATE_OPENINGS sentences opening
  on a time anchor, or two sentences opening on the same word; or, with `alur`, its first
  sentence is not tied to today (SYS-159). The 2026-10-08..12 replay: 69% of latar
  sentences were "Pada d/m, ...";
- number: every number in the prose is in today's `terkait` articles or the
  chosen `alur` items (by value, `source_check`); an ordinal or series claim
  ("gelombang kedua", "tiga hari beruntun") counts no more than the chosen
  items allow, unless a source states it, and a record ("terendah sejak ...")
  only when a source states it (SYS-158); "bertambah/naik/turun menjadi N" (or "hingga N", "ke
  angka N", SYS-170) only when a source states N as a total or a change (SYS-161);
- date: every date written (24/9, 24 September) is today's, a chosen item's own
  date, or one an article states -- never an unchosen item's; every relative
  time ("awal Oktober", "pekan lalu") spans one of those or is stated in today's articles
  (SYS-157/162: a timeline item's "kemarin" was written from another day); every future time
  ("besok", "minggu depan", "akhir tahun ini") is one today's articles state, compared by key
  ("minggu depan" = "pekan depan"), never a stated date retold as a relative time (SYS-169);
  with no `alur`, `latar` holds no date but today's;
- subject: a `terkait` article names the story's subject (SYS-80);
- alur: a chosen item shares at least ALUR_MIN_EVENT_WORDS *event* words --
  content words that are not names, which say what happened rather than who
  (`story_words`, as the echo guard SYS-86) -- with today's story (judul,
  hari_ini and the `terkait` articles' text). The probe's karhutla timeline also
  held "Prabowo Lantik Wantimpres": it shares only names (Prabowo, Istana); the
  "209 Ha Lahan Masih Terbakar" report shares "lahan".
On the retry (`lenient`) off-subject articles and items are moved out instead of
refused, and the number and date checks then hold the prose to what is left.
An agenda with no date, number or scheduling word is dropped, not refused; so is one that
repeats the latar or hari_ini (SYS-163: its date -- or since SYS-165 its future time,
"minggu depan" -- and at least AGENDA_REPEAT_SHARE of its content words are there).

SYS-203 (#457, ADR-033): after two refusals, `repair` tries each refused answer whose refusal is
not about facts (REPAIRABLE: length, style, an index problem), without a model call. It only
removes -- whole trailing sentences, bad indexes -- and the result must pass every check of
`parse` again. The fact checks are never loosened (owner, 2026-11-10: no false fact is the aim).
"""
import json
import logging
import re
from dataclasses import dataclass, field, replace
from datetime import date
from typing import List, Optional, Sequence

from newscrawler.core import arc_style
from newscrawler.core import causal_check
from newscrawler.core import newsletter_copy as copy
from newscrawler.core import story_words
from newscrawler.core.llm_json import Rejected, ask_json, json_object
from newscrawler.core.source_check import (dates_in, future_periods, future_phrases, future_times, off_subject,
                                           ordinal_claims, relative_name, relative_times, relative_times_at, resolve,
                                           stated_claims, stated_periods, suspicious_entity_slashes, unbacked_changes,
                                           unbacked_end_times, unhedged_future_dates, unstated_future_times,
                                           unsupported_number, without_dates)
from newscrawler.core.story_summary import article_text, guard_text, words
from newscrawler.core.summarizer import SummarizerError
from newscrawler.core.thread_finder import TimelineItem

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

LIMITS = {"judul": 12, "hari_ini": 60, "latar": 70, "agenda": 20, "sekilas": 15}     # accepted
ASKED = {**LIMITS, "judul": 10, "latar": 60}                                            # what PROMPT asks
# SYS-311 (#666): Smart Brevity v2 arc limits.
LIMITS_V2 = {"judul": 12, "what": 60, "why_it_matters": 55, "timeline": 60, "watch_next": 20, "sekilas": 15}
ASKED_V2 = {**LIMITS_V2, "judul": 10, "what": 50, "why_it_matters": 45, "timeline": 50}
PRESENT_FIELDS_V2 = ("judul", "what", "why_it_matters", "sekilas")
REASONS = ("json", "length", "style", "number", "date", "entity", "sebab", "subject", "alur", "repeat")
ALUR_MIN_EVENT_WORDS = 1
MAX_LATAR_DATES = 2     # SYS-156: calendar dates in a latar (13 of 19 replayed latar held >= 3)
# SYS-156: sentences of a latar that open on a date ("Pada 24/9, ...") or, since SYS-164, a relative time
# ("Pekan lalu, ..."). A date inside a sentence is held only by the counts: the 10-12 re-run refused
# "..., ditutup menguat 1,04% pada Jumat (9/10)".
MAX_DATE_OPENINGS = 1
# SYS-164: dates and relative times (not "sejak ...") in a latar: a frame and two turning points fit. The v5
# Karhutla latar told all four chosen items in order with four (Pekan lalu, 5/10, 8/10, Kemarin).
MAX_LATAR_ANCHORS = 3
LATAR_REPEAT_SHARE = 0.6    # SYS-151: a latar sentence this close to the previous edition's latar retells it
AGENDA_REPEAT_SHARE = 0.5   # SYS-163: El-Sisi 10-10 repeated 7 of its 9 content words from the latar
STYLE_ASK = ("tulis latar sebagai cerita: satu kalimat bingkai dan paling banyak dua titik balik, dikaitkan "
             "dengan peristiwa hari ini, dengan waktu relatif (\"awal Oktober\", \"pekan lalu\")")
# What makes an agenda a scheduled step rather than a guess (with a date or a number it is one already).
_SCHEDULED = re.compile(r"\b(?:dijadwalkan|jadwal|rapat|sidang|tenggat|batas waktu|berlaku|mulai|rdg|pelantikan|"
                        r"peluncuran|pengumuman|rilis|akan)\b", re.IGNORECASE)

# The example is from 2026-10-02, outside the replay set (2026-10-08..10-12) and never the day written. Its
# facts are that day's (KONTAN: 3,28% sepekan, +0,46% to 6.036,89 after six days down) and its two items' (KONTAN
# 27/9: 3,09% sepekan; 1/10: 5.973 intraday). SYS-155: its latar is a story -- a frame, two turning points, no
# calendar date -- because the model copies the example's shape more reliably than the rules.
PROMPT = (
    "Kamu redaktur briefing berita harian berbahasa Indonesia. Tugasmu menceritakan SATU berita utama\n"
    "hari ini sebagai alur: apa yang terjadi hari ini, bagaimana sampai ke sini, dan agenda berikutnya\n"
    "bila ada. Pembacamu cerdas tetapi sibuk dan membaca di ponsel.\n"
    "\n"
    "Di bawah ada dua bagian:\n"
    "- HARI INI: {n} artikel {tanggal} yang dikelompokkan mesin sebagai satu berita. Pengelompokan ini\n"
    "  bisa salah.\n"
    "- LINI MASA: {m} cuplikan berita bertanggal dari 30 hari sebelumnya, dicari mesin karena MIRIP.\n"
    "  Mirip belum tentu satu alur.\n"
    "\n"
    "LANGKAH\n"
    "1. Tentukan SATU peristiwa hari ini yang dibahas paling banyak artikel HARI INI. Nomor artikel yang\n"
    "   membahas peristiwa lain masukkan ke \"tidak_terkait\".\n"
    "2. Dari LINI MASA, pilih HANYA cuplikan yang merupakan tahap sebelumnya dari peristiwa yang sama:\n"
    "   yang memicu, mendahului, atau menjadi langkah sebelumnya. Berita lain yang hanya bertopik mirip\n"
    "   (harga lain, tokoh yang sama di urusan lain, wilayah yang sama) BUKAN alur. Untuk berita harian\n"
    "   yang berulang (penutupan IHSG, harga emas), pilih hanya titik balik, bukan setiap hari.\n"
    "   Jika tidak ada yang cocok, \"alur\" kosong.\n"
    "3. Tulis hanya dari teks di bawah. Jangan menambah fakta, angka, nama, jabatan, tanggal, sebab,\n"
    "   atau dampak yang tidak tertulis.\n"
    "\n"
    "ATURAN TULISAN\n"
    "- Tulis sebagai cerita pendek yang mengalir: paragraf dengan kalimat yang bersambung, tanpa\n"
    "  daftar, tanpa label, tanpa poin. Bahasa Indonesia baku, kalimat aktif, tanpa clickbait, tanpa\n"
    "  tanda seru, tanpa pertanyaan retoris.\n"
    "- Mulai dari yang BARU hari ini. Latar datang sesudahnya.\n"
    "- Kata sebab-akibat (\"karena\", \"dikarenakan\", \"lantaran\", \"sebab\", \"gara-gara\", \"akibat\",\n"
    "  \"akibatnya\", \"diakibatkan\", \"mengakibatkan\", \"berakibat\", \"karenanya\", \"dipicu\", \"memicu\",\n"
    "  \"pemicu\", \"pemicunya\", \"disebabkan\", \"menyebabkan\", \"penyebab\", \"penyebabnya\", \"sehingga\",\n"
    "  \"imbas\", \"imbasnya\", \"berimbas\", \"didorong\", \"dipengaruhi\", \"ditopang\", \"berkat\", \"seiring\",\n"
    "  \"dilatarbelakangi\", \"bermula dari\", \"memengaruhi\", \"mempengaruhi\", \"menimbulkan\", \"membuat\",\n"
    "  \"mendorong\", \"menekan\", \"dipacu\", \"terpacu\", \"terdorong\", \"buntut\", \"terimbas\", \"terpengaruh\",\n"
    "  \"tertekan\", \"ditekan\", \"terseret\", \"terbebani\", \"terangkat\", \"terkerek\"; \"membuat\", \"mendorong\",\n"
    "  \"menekan\" bukan kata sebab-akibat sesudah \"untuk\", \"guna\", \"agar\")\n"
    "  HANYA boleh dipakai jika SATU kalimat di teks memuat kata\n"
    "  sebab-akibat itu bersama sebab DAN akibatnya, dengan arah yang sama: yang menjadi sebab di kalimat\n"
    "  sumber tetap menjadi sebab. Salin kalimat itu persis ke \"sebab\" (boleh dua\n"
    "  kalimat berurutan, mis. \"... Hal ini menyebabkan ...\"), dan sebutkan siapa yang mengatakannya:\n"
    "  \"yang menurut analis Phintraco Sekuritas dipicu ...\". Dua fakta yang tertulis di kalimat berbeda\n"
    "  BUKAN sebab-akibat: tulis keduanya terpisah tanpa kata sebab-akibat. Kata urutan waktu\n"
    "  (\"sebelumnya\", \"sejak\", \"sepekan kemudian\") boleh dipakai tanpa sumber.\n"
    "- Setiap fakta dari LINI MASA harus berasal dari cuplikannya.\n"
    "- Klaim urutan (\"gelombang kedua\", \"untuk ketiga kalinya\", \"tiga hari beruntun\") hanya jika\n"
    "  cuplikan alur yang kamu pilih cukup untuk menghitungnya, atau klaim itu tertulis di teks.\n"
    "  \"Pertama kali sejak\", \"terendah sejak\", \"tertinggi sejak\" hanya jika tertulis di teks.\n"
    "- Proyeksi, klaim, dan pendapat selalu diberi sumber. Jangan menyajikan proyeksi sebagai fakta.\n"
    "- Salin angka persis seperti di teks. Jangan membulatkan, menjumlahkan, atau menghitung selisih\n"
    "  sendiri: tulis angka yang tertulis saja.\n"
    "- Rp tanpa spasi (Rp2.574.000), tanggal hari ini di hari_ini sebagai \"Senin (12/10)\", kode saham\n"
    "  sekali dalam kurung: Telkom (TLKM).\n"
    "- Jangan menulis fakta yang sama dua kali.\n"
    "\n"
    "Balas HANYA dengan JSON valid, tanpa teks lain:\n"
    "{{\"sebab\": [{{\"artikel\": 1, \"kutipan\": \"...\"}}], \"judul\": \"...\", \"hari_ini\": \"...\", \"latar\": \"...\",\n"
    "  \"agenda\": \"...\", \"sekilas\": \"...\", \"terkait\": [0, 1], \"tidak_terkait\": [2], \"alur\": [3, 5, 8]}}\n"
    "\n"
    "- sebab: isi PERTAMA. Untuk setiap kalimat dengan kata sebab-akibat: nomor artikel atau cuplikan, dan\n"
    "  kalimat sumbernya yang disalin persis, kata demi kata. [] jika tidak ada kata sebab-akibat.\n"
    "- judul: maks 10 kata. Apa yang berubah hari ini. Bukan salinan judul portal.\n"
    "- hari_ini: 2-3 kalimat, maks 60 kata: apa yang terjadi hari ini, siapa, angka terpenting, dan\n"
    "  bila ada satu kaitan terpenting dengan alur.\n"
    "- latar: 2-3 kalimat, maks 60 kata.\n"
    "  - Jika \"alur\" berisi cuplikan, latar adalah cerita, bukan catatan harian:\n"
    "    1. Kalimat pertama adalah bingkai: apa arti peristiwa sebelumnya bagi berita hari ini (lanjutan,\n"
    "       gelombang berikutnya, makin parah, atau berbalik arah), dengan menyebut peristiwa atau\n"
    "       pelaku hari ini. Jangan membuka latar dengan tanggal. Jika alur berjalan lebih dari\n"
    "       beberapa hari, katakan sejak kapan, mis. \"sejak akhir September\".\n"
    "    2. Pilih paling banyak dua titik balik, yaitu yang mengubah keadaan. Lewati tahap proses\n"
    "       (\"dibahas\", \"disebut\", \"dikabarkan\", \"ditanggapi\") kecuali itulah titik baliknya.\n"
    "    3. Kaitkan setiap fakta lampau dengan hari ini (\"kini\", \"kali ini\", \"setelah\", \"menyusul\",\n"
    "       \"berbeda dengan\"), bukan sekadar urutan waktu (\"lalu\", \"kemudian\"). Tulis angka hari ini\n"
    "       sebagai lanjutan angka lampau (\"bertambah/naik/turun menjadi N\", \"... hingga N\", \"... ke\n"
    "       angka N\") HANYA jika artikel menyebut N\n"
    "       sebagai total berjalan atau perubahan (\"hingga September\", \"sepanjang tahun\", \"naik dari\");\n"
    "       \"total ada N\" saja hanya jumlah peristiwa itu sendiri.\n"
    "       Jika tidak, keduanya peristiwa terpisah: ceritakan angka hari ini sebagai peristiwa hari ini.\n"
    "    4. Tulis waktu cuplikan dengan waktu relatif yang tertera dalam kurung di LINI MASA, mis.\n"
    "       \"akhir September\", \"pekan lalu\", \"kemarin\", bukan \"Kamis (8/10)\" atau \"Pada 24/9\".\n"
    "       Tanggal kalender hanya jika tanggal itu sendiri penting (tenggat, sidang, pemungutan\n"
    "       suara), paling banyak dua di latar. Seluruh latar paling banyak tiga penanda waktu\n"
    "       (tanggal atau waktu relatif; \"sejak ...\" tidak dihitung).\n"
    "    5. Jangan membuka dua kalimat dengan kata yang sama.\n"
    "    6. Akhiri dengan apa yang masih terbuka (siapa yang memutuskan berikutnya, apa yang masih\n"
    "       diperdebatkan) HANYA jika artikel menyebutnya. Jika tidak, berhenti.\n"
    "  - Jika \"alur\" kosong: tulis mengapa peristiwa ini penting, HANYA dampak yang disebut artikel atau\n"
    "    narasumbernya; \"\" jika tidak ada.\n"
    "- agenda: maks 20 kata. HANYA langkah berikutnya yang terjadwal atau sudah diumumkan dan tertulis\n"
    "  di teks (tanggal rapat, tenggat, berlakunya aturan), dengan sumbernya. \"\" jika tidak ada.\n"
    "  Jangan menebak. Tulis waktunya seperti tertulis di artikel HARI INI (\"Kamis (15/10)\", \"pekan\n"
    "  depan\"); jangan mengubah tanggal menjadi \"besok\" atau \"pekan ini\".\n"
    "- sekilas: 1 kalimat, maks 15 kata.\n"
    "- alur: nomor cuplikan LINI MASA yang kamu pakai. Semua fakta di \"latar\" harus berasal dari\n"
    "  cuplikan ini.\n"
    "Batas kata di atas mutlak: jawaban yang melebihinya ditolak.\n"
    "\n"
    "CONTOH JAWABAN (dari hari lain; hanya bentuknya yang dicontoh, jangan pakai faktanya)\n"
    "{{\"sebab\": [], \"judul\": \"IHSG turun 3,28% sepekan, koreksi dua pekan beruntun\",\n"
    "  \"hari_ini\": \"IHSG terkoreksi 3,28% dalam sepekan meski ditutup menguat 0,46% ke 6.036,89 pada\n"
    "  Jumat (2/10). Analis meminta investor mewaspadai tekanan dari kenaikan yield US Treasury.\",\n"
    "  \"latar\": \"Ini pekan kedua beruntun IHSG ditutup merah. Pekan sebelumnya indeks sudah turun\n"
    "  3,09%, dan penguatan Jumat ini memutus pelemahan enam hari beruntun yang kemarin sempat membawa\n"
    "  IHSG ke 5.973.\",\n"
    "  \"agenda\": \"\", \"sekilas\": \"IHSG turun 3,28% sepekan, koreksi pekan kedua beruntun.\",\n"
    "  \"terkait\": [0, 1], \"tidak_terkait\": [2], \"alur\": [4, 6]}}\n"
    "\n"
    "HARI INI\n"
    "{articles}\n"
    "\n"
    "LINI MASA\n"
    "{timeline}"
)

# SYS-311 (#666): Morning Brew + Smart Brevity v2 prompt returning structured
# what / why_it_matters / timeline / watch_next while keeping all fact, causal,
# and SYS-309 modality/entity-slash guards active.
PROMPT_V2 = (
    "Kamu redaktur briefing berita harian berbahasa Indonesia dengan gaya Smart Brevity dan Morning Brew:\n"
    "ringkas, jernih, percakapan cerdas, langsung ke inti, tanpa jargon kaku, tanpa clickbait, tanpa tanda seru.\n"
    "Pembacamu profesional sibuk yang membaca di ponsel dalam 5 menit.\n"
    "\n"
    "Di bawah ada dua bagian:\n"
    "- HARI INI: {n} artikel {tanggal} yang dikelompokkan mesin sebagai satu berita. Pengelompokan ini bisa salah.\n"
    "- LINI MASA: {m} cuplikan berita bertanggal dari 30 hari sebelumnya. Mirip belum tentu satu alur.\n"
    "\n"
    "LANGKAH\n"
    "1. Tentukan SATU peristiwa hari ini yang dibahas paling banyak artikel HARI INI. Artikel lain masukkan ke\n"
    "   \"tidak_terkait\".\n"
    "2. Dari LINI MASA, pilih HANYA cuplikan tahap sebelumnya dari peristiwa yang sama (jika tidak ada, \"alur\": []).\n"
    "3. Tulis HANYA dari teks di bawah. Jangan menambah fakta, angka, nama, tanggal, sebab, atau dampak yang tidak\n"
    "   tertulis.\n"
    "\n"
    "ATURAN FAKTA & GAYA\n"
    "- Kalimat aktif, lugas, percakapan cerdas berbahasa Indonesia.\n"
    "- Kata sebab-akibat (\"karena\", \"akibat\", \"dipicu\", \"memicu\", \"disebabkan\", \"menyebabkan\", \"sehingga\",\n"
    "  \"imbas\", \"didorong\", \"dipengaruhi\", \"ditopang\", \"seiring\", \"menekan\", \"tertekan\", \"terkerek\")\n"
    "  HANYA boleh dipakai jika SATU kalimat sumber memuat sebab DAN akibatnya; salin kalimat itu persis ke \"sebab\".\n"
    "- Proyeksi atau tanggal masa depan wajib memakai kata rencana/jadwal (\"akan\", \"bakal\", \"dijadwalkan\", \"siapkan\").\n"
    "- Jangan menggabungkan dua nama tokoh dengan garis miring (\"A/B\") kecuali mayoritas artikel menulisnya.\n"
    "- Salin angka persis seperti di teks. Rp tanpa spasi (Rp2.574.000), kode saham sekali dalam kurung: Telkom (TLKM).\n"
    "\n"
    "Balas HANYA dengan JSON valid, tanpa teks lain:\n"
    "{{\"sebab\": [{{\"artikel\": 1, \"kutipan\": \"...\"}}], \"judul\": \"...\", \"what\": \"...\",\n"
    "  \"why_it_matters\": \"...\", \"timeline\": \"...\", \"watch_next\": \"...\", \"sekilas\": \"...\",\n"
    "  \"terkait\": [0, 1], \"tidak_terkait\": [2], \"alur\": [3, 5]}}\n"
    "\n"
    "- judul: maks 10 kata. Tajam, langsung ke perubahan hari ini.\n"
    "- what: 1-2 kalimat, maks 50 kata. Apa yang terjadi hari ini, siapa pelakunya, dan angka terpenting.\n"
    "- why_it_matters: 1-2 kalimat, maks 45 kata. Mengapa penting bagi pembaca, pasar, atau publik — HANYA dampak\n"
    "  yang disebut artikel atau narasumbernya.\n"
    "- timeline: 0-2 kalimat, maks 50 kata. Konteks singkat dari cuplikan \"alur\" (\"\" jika \"alur\" kosong).\n"
    "- watch_next: maks 20 kata. HANYA langkah terjadwal/diumumkan yang tertulis di artikel (\"\" jika tidak ada).\n"
    "- sekilas: 1 kalimat, maks 15 kata.\n"
    "- terkait / tidak_terkait / alur: indeks artikel dan cuplikan yang dipakai.\n"
    "\n"
    "HARI INI\n"
    "{articles}\n"
    "\n"
    "LINI MASA\n"
    "{timeline}"
)


@dataclass(frozen=True)
class StoryArc:
    judul: str
    hari_ini: str
    latar: str
    agenda: str
    sekilas: str
    terkait: List[int]                  # today's shown articles about the event
    tidak_terkait: List[int]
    alur: List[int]                     # positions in the timeline (0..m-1), oldest first
    alur_items: List[TimelineItem] = field(default_factory=list)
    demoted: int = 0                    # today's articles moved out on the retry (SYS-80)
    demoted_alur: int = 0               # timeline items moved out on the retry
    agenda_dropped: bool = False
    repaired: str = ""                  # SYS-203: the refusal `repair` fixed, "" when the model's answer passed
    what: str = ""                      # SYS-311: Smart Brevity v2 "what happened"
    why_it_matters: str = ""            # SYS-311: Smart Brevity v2 "why it matters"
    timeline_prose: str = ""            # SYS-311: Smart Brevity v2 optional timeline prose
    watch_next: str = ""                # SYS-311: Smart Brevity v2 optional scheduled next step

    @property
    def back_story(self) -> str:
        """The second paragraph as a reader sees it: the latar, closed by the agenda."""
        return " ".join(t for t in (self.latar, self.agenda) if t)

    @property
    def prose(self) -> str:
        """The story's text as a reader sees it: today, then the back-story."""
        return "\n\n".join(t for t in (self.hari_ini, self.back_story) if t)


def timeline_text(item: TimelineItem, digest_date: date) -> str:
    """What the model reads of a timeline item: its day with the relative phrase to write for it
    (SYS-154: the 10-11/10-12 re-run still dated every past fact "Kamis (8/10)"), outlet, headline, opening."""
    d = item.day
    return (f"{copy.DAYS[d.weekday()]}, {d.day} {copy.MONTHS_SHORT[d.month - 1]} ({relative_name(d, digest_date)}) · "
            f"{copy.outlet(item.source)} — {item.headline}\n{item.opening}")


def item_source(item: TimelineItem) -> str:
    """What the guards read of a timeline item: its headline and opening -- no outlet name (SYS-87).
    Its own date is passed to the check separately (`parse`)."""
    return f"{item.headline}\n{item.opening}"


PREVIOUS = (
    "\n\nEDISI SEBELUMNYA\n"
    "Berita ini sudah tampil di edisi {tanggal}. Latar yang ditulis saat itu:\n"
    "{latar}\n"
    "Aturan: ceritakan apa yang berubah sejak {tanggal}; jangan ulang latar yang sudah ditulis."
)


def build_prompt(shown: Sequence[dict], timeline: Sequence[TimelineItem], digest_date: date,
                 previous: Optional[tuple] = None) -> str:
    """`previous` (SYS-151): (day, latar) of the edition that told this story before, or None."""
    n = len(shown)
    articles = "\n\n".join(f"[{i}] {article_text(a)}" for i, a in enumerate(shown))
    lines = "\n\n".join(f"[{n + k}] {timeline_text(t, digest_date)}" for k, t in enumerate(timeline)) or "(kosong)"
    prompt = PROMPT.format(n=n, m=len(timeline), tanggal=copy.tanggal(digest_date), articles=articles, timeline=lines)
    if previous:
        prompt += PREVIOUS.format(tanggal=copy.tanggal(previous[0]), latar=previous[1])
    return prompt


def build_prompt_v2(shown: Sequence[dict], timeline: Sequence[TimelineItem], digest_date: date,
                    previous: Optional[tuple] = None) -> str:
    """SYS-311 (#666): Smart Brevity v2 arc prompt."""
    n = len(shown)
    articles = "\n\n".join(f"[{i}] {article_text(a)}" for i, a in enumerate(shown))
    lines = "\n\n".join(f"[{n + k}] {timeline_text(t, digest_date)}" for k, t in enumerate(timeline)) or "(kosong)"
    prompt = PROMPT_V2.format(n=n, m=len(timeline), tanggal=copy.tanggal(digest_date), articles=articles, timeline=lines)
    if previous:
        prompt += PREVIOUS.format(tanggal=copy.tanggal(previous[0]), latar=previous[1])
    return prompt


def repeated_sentences(latar: str, previous_latar: str) -> List[str]:
    """SYS-151: the sentences of the latar with at least LATAR_REPEAT_SHARE of their content words in the
    previous edition's latar. Per sentence: one retold sentence beside new ones kept the whole latar under the
    line. SYS-211: the refusal quotes them, so the retry knows which to replace."""
    seen = story_words.content_words(previous_latar)
    repeated = []
    for sentence in arc_style.sentences(latar):
        words = story_words.content_words(sentence)
        if words and sum(w in seen for w in words) >= LATAR_REPEAT_SHARE * len(words):
            repeated.append(sentence)
    return repeated


def _text(data: dict, key: str, required: bool) -> str:
    value = data.get(key)
    if value is None and not required:
        value = ""
    if not isinstance(value, str) or (required and not value.strip()):
        raise Rejected("json", f'"{key}" harus teks yang tidak kosong' if required else f'"{key}" harus teks')
    return " ".join(value.split())


def _indexes(data: dict, key: str, lo: int, hi: int, what: str) -> List[int]:
    value = data.get(key)
    if value is None and key in ("tidak_terkait", "alur"):
        value = []
    if not isinstance(value, list) or any(not isinstance(i, int) or isinstance(i, bool) for i in value):
        raise Rejected("json", f'"{key}" harus daftar nomor {what}')
    if any(not lo <= i < hi for i in value):
        raise Rejected("json", f'"{key}" memuat nomor yang bukan {what} ({lo}-{hi - 1})' if hi > lo
                       else f'"{key}" harus kosong: tidak ada {what}')
    if len(set(value)) != len(value):
        raise Rejected("json", f'"{key}" memuat nomor yang sama dua kali')
    return value


def _sebab(data: dict) -> List[tuple]:
    """SYS-152 (ADR-018): the `sebab` list as [(source number, quote)]; [] when the field is missing."""
    value = data.get("sebab")
    if value is None:
        return []
    if not isinstance(value, list) or any(
            not isinstance(e, dict) or not isinstance(e.get("artikel"), int) or isinstance(e.get("artikel"), bool)
            or not isinstance(e.get("kutipan"), str) for e in value):
        raise Rejected("json", '"sebab" harus daftar {"artikel": nomor, "kutipan": "kalimat sumber"}')
    return [(e["artikel"], e["kutipan"]) for e in value]


def _events(words: dict) -> set:
    return {w for w, is_name in words.items() if not is_name}


def off_thread(judul: str, hari_ini: str, related: Sequence[str], items: dict) -> List[int]:
    """The chosen timeline items (`items`: index -> item) that share fewer than
    ALUR_MIN_EVENT_WORDS event words with today's story: the judul, hari_ini and
    `related` (the terkait articles' guard texts; their headline lines are left
    out, as a Title Case headline's capitals say nothing about names)."""
    bodies = " ".join(text.partition("\n")[2] for text in related)
    story = _events(story_words.story_content_words(judul, f"{hari_ini} {bodies}"))
    return [i for i, item in items.items()
            if len(story & _events(story_words.story_content_words(item.headline, item.opening)))
            < ALUR_MIN_EVENT_WORDS]


def chronicle(latar: str, judul: str, hari_ini: str, has_alur: bool) -> List[str]:
    """SYS-156/SYS-159: what makes `latar` read as a chronicle rather than a story, one line per rule
    broken (empty when it reads as a story). The tie to today is asked only of a latar with `alur`:
    without one, the latar says why the news matters."""
    problems = []
    dates = len(dates_in(latar))
    if dates > MAX_LATAR_DATES:
        problems.append(f"latar memuat {dates} tanggal kalender, maks {MAX_LATAR_DATES}")
    anchors = arc_style.time_anchors(latar)
    if len(anchors) > MAX_LATAR_ANCHORS:
        quoted = ", ".join(f'"{a}"' for a in anchors)
        problems.append(f"latar memuat {len(anchors)} penanda waktu ({quoted}), maks {MAX_LATAR_ANCHORS}: "
                        "ceritakan paling banyak dua titik balik")
    opened = [s for s in arc_style.sentences(latar) if arc_style.opens_on_time(s)]
    if len(opened) > MAX_DATE_OPENINGS:
        quoted = ", ".join(f'"{" ".join(s.split()[:8])} ..."' for s in opened)
        problems.append(f"{len(opened)} kalimat latar dibuka dengan tanggal atau waktu ({quoted}), "
                        f"maks {MAX_DATE_OPENINGS}")
    word = arc_style.repeated_opening(latar)
    if word:
        problems.append(f"dua kalimat latar dibuka dengan kata \"{word}\"")
    if has_alur and not arc_style.tied_to_today(latar, judul, hari_ini):
        problems.append("kalimat pertama latar tidak mengaitkan alur dengan peristiwa hari ini")
    return problems


def _backing_days(known: set, last: date, digest_date: date, ahead_only: bool, today_runs: bool = False) -> set:
    """SYS-174 (#373): the `known` days that may back a span ending on `last`. Today backs only a span that has
    ended: while one still runs ("akhir bulan" from the 21st) today sits inside it whether the phrase tells a past
    event or an invented schedule. A past day inside it backs the past reading (the 10-08 arcs' "awal Oktober" for a
    6/10 item) unless the phrase may be a schedule (`ahead_only`): then only a day after today does ("Rabu
    (28/10)"). `today_runs` (the agenda): a span ending today still runs -- "dijadwalkan akhir bulan" on the 31st is
    as invented as on the 30th (SYS-174 send-back)."""
    if last < digest_date or (last == digest_date and not today_runs):
        return known
    return {d for d in known if d > digest_date} if ahead_only else known - {digest_date}


# SYS-177 (#376): in the latar a running span is a schedule when a plan or future verb stands in its clause ("Aturan
# barunya akan terbit akhir Oktober"). SYS-177 send-back: the plan verbs of news copy too (berencana, diperkirakan,
# diharapkan, segera, "mulai berlaku"; a bare "mulai" is past: "asap mulai meluas awal Oktober"). Second send-back
# (#407): each plan root with its affixes, not one form of it -- "dipastikan", "dijanjikan", "ditarget", "berjanji".
# Third send-back (#419, #420): BMKG's "diprakirakan", "disiapkan", "dicanangkan", "berpotensi"; never the bare
# nouns "target" / "janji" ("Target penerimaan pajak tercapai ...") nor "memastikan", which news copy writes for a
# past act ("Pekan lalu Gubernur ... memastikan kelangkaan selesai").
# Not "every running span is a schedule unless a past word stands by it" (QA's proposal): the live 10-17 and 10-18
# latars narrate "pada pertengahan Oktober" with no such word (EXPERIMENTS.md 2026-10-20).
_FUTURE_VERB = re.compile(r"\b(?:akan|bakal|segera|hendak|siap|menyusul|mulai\s+berlaku"
                          r"|(?:di|ter|men)?jadwal(?:kan)?"                  # jadwal, dijadwalkan, terjadwal
                          r"|ditarget(?:kan)?|menargetkan"                   # not the noun "target" (#420)
                          r"|(?:di)?rencana(?:kan|nya)?|berencana|merencanakan"   # direncanakan, rencananya
                          r"|dijanji(?:kan)?|berjanji|menjanjikan"           # not the noun "janji" (#420)
                          r"|dipastikan|diharapkan|berharap|mengharapkan"    # "memastikan" is a past act (#420)
                          r"|(?:di|mem)perkirakan|(?:di|mem)prediksi|(?:di|mem)proyeksi(?:kan)?"
                          # third send-back (#419): forecast, preparation, launch, potential, estimate
                          r"|(?:di|mem)prakirakan|di(?:per)?siapkan|dicanangkan|berpotensi|diestimasi(?:kan)?"
                          r"|diagendakan|diupayakan)\b", re.IGNORECASE)
_CLAUSE_END = re.compile(r"[,;:]|[.!?](?:\s|$)")
# SYS-177: the fields that tell today's news, where a running span is judged like the agenda.
PRESENT_FIELDS = ("judul", "hari_ini", "sekilas")


def _cued(text: str, start: int, end: int) -> bool:
    """A plan or future verb in the clause of the time phrase at `start:end` (SYS-177 send-back): anywhere before it
    ("Pemerintah akan menerbitkan peraturan baru soal karhutla akhir Oktober"), or after it while no "yang" and no
    verb stands between ("akhir Oktober aturan barunya akan terbit"). The replay's past narration stays past: "pada
    awal Oktober, Presiden menggelar rapat ... yang akan memanggil para ahli" ends the time's clause at its comma, and
    "awal Oktober Presiden menyatakan aturan akan terbit" has "menyatakan" between."""
    if _FUTURE_VERB.search(_CLAUSE_END.split(text[:start])[-1]):
        return True
    tail = _CLAUSE_END.split(text[end:])[0]
    cue = _FUTURE_VERB.search(tail)
    if not cue:
        return False
    between = tail[:cue.start()]
    return not re.search(r"\byang\b", between, re.IGNORECASE) and not any(
        story_words.is_verb(w) for w in story_words.WORD.findall(between))


def unbacked_times(text: str, digest_date: date, known: set, stated: str, schedule: bool = False,
                   present: bool = False) -> List[str]:
    """SYS-157: the relative time phrases of `text` ("awal Oktober", "pekan lalu") whose days hold
    none of the `known` dates (today, the chosen items' own dates, the dates the sources state) and
    that `stated` -- today's `terkait` articles only -- does not state as written. A phrase means
    something only from the day it was written: a 23/9 item's "kemarin" is 22/9 (SYS-162). A future time
    ("akhir bulan ini") is not read here: `unstated_future_times` judges it by key, never by its span (SYS-169).
    A span still running past today is not backed by today (`_backing_days`, SYS-174). Nor by a past day where the
    phrase may be a schedule: always in the agenda (`schedule`, where a span ending today runs too unless it is a
    start, "sejak Oktober"); in today's news, the judul, hari_ini and sekilas (`present`, SYS-177); in the latar
    when a future verb stands before it (`_cued`, SYS-177)."""
    stated = " ".join(stated.lower().split())
    out = []
    for start, phrase, first, last in relative_times_at(text, digest_date):
        ahead_only = schedule or present or _cued(text, start, start + len(phrase))
        today_runs = schedule and not re.match(r"sejak\b", phrase, re.IGNORECASE)
        if (not future_phrases(phrase)
                and not any(first <= d <= last for d in _backing_days(known, last, digest_date, ahead_only,
                                                                       today_runs))
                and " ".join(phrase.lower().split()) not in stated):
            out.append(phrase)
    return out


def unstated_periods(text: str, digest_date: date, stated: str, field: str) -> List[str]:
    """SYS-190 (#391): the whole months, semesters/quarters and year parts of `text` ("Desember", "semester II 2026",
    "akhir 2026") that `stated` -- today's `terkait` articles, as for `unstated_future_times` -- does not give; a
    stated key holding the phrase's backs it ("15 Desember", "akhir Desember" back "Desember"). The agenda judges
    every one; the present fields one that is not over; the latar one that is not over and stands under a cue
    (`_cued`, SYS-177): "Pada September, ..." is past narration."""
    given = stated_periods(stated, digest_date)
    out = []
    for start, end, phrase, key, last in future_periods(text, digest_date):
        if field != "agenda" and (last < digest_date
                                  or (field not in PRESENT_FIELDS and not _cued(text, start, end))):
            continue
        if not any(key <= g for g in given):
            out.append(phrase)
    return out


def overcounted(text: str, items: int, stated: set) -> List[str]:
    """SYS-158: the ordinal and series claims of `text` that the chosen timeline does not back -- a
    count N needs N-1 earlier items, a record ("terendah sejak") cannot be counted at all -- and
    that no source states (`stated`: the sources' claim keys)."""
    return [claim for claim, n, key in ordinal_claims(text)
            if key not in stated and (n is None or n - 1 > items)]


def _agenda_kept(agenda: str) -> bool:
    """A future time (`source_check.future_phrases`) makes the agenda a scheduled step, like a date (SYS-166)."""
    return bool(agenda) and bool(dates_in(agenda) or re.search(r"\d", agenda) or _SCHEDULED.search(agenda)
                                 or future_phrases(agenda))


def agenda_repeats(agenda: str, latar: str, hari_ini: str) -> bool:
    """SYS-163: the agenda tells a time the latar or hari_ini already tells -- a date, or since
    SYS-165 a future time ("minggu depan") -- with at least AGENDA_REPEAT_SHARE of its content words
    there too (2026-10-10: "Minggu (11/10) pukul 10.30 WIB, Prabowo menerima El-Sisi di Istana ..."
    closed a latar that had just said it; 2026-10-12: "Pelantikan pimpinan BPGMN diharapkan
    dilakukan minggu depan" closed a story whose hari_ini had just said it). Dropped, not refused:
    it adds nothing, so a retry would buy the reader nothing."""
    told = f"{latar} {hari_ini}"
    if not (set(dates_in(agenda)) & set(dates_in(told)) or future_times(agenda) & future_times(told)):
        return False
    words, seen = story_words.content_words(agenda), story_words.content_words(told)
    return bool(words) and sum(w in seen for w in words) >= AGENDA_REPEAT_SHARE * len(words)


def parse(answer: Optional[str], shown_texts: Sequence[str], timeline: Sequence[TimelineItem], digest_date: date,
          lenient: bool = False, previous_latar: str = "") -> StoryArc:
    """The answer as a StoryArc, or Rejected (module docstring). `shown_texts`
    are today's articles' `guard_text`s, in prompt order; `lenient` is the retry."""
    n, m = len(shown_texts), len(timeline)
    data = json_object(answer)
    judul, hari_ini, sekilas = _text(data, "judul", True), _text(data, "hari_ini", True), _text(data, "sekilas", True)
    latar, agenda = _text(data, "latar", False), _text(data, "agenda", False)
    terkait = _indexes(data, "terkait", 0, n, "artikel HARI INI")
    tidak = _indexes(data, "tidak_terkait", 0, n, "artikel HARI INI")
    alur = _indexes(data, "alur", n, n + m, "cuplikan LINI MASA")
    sebab = _sebab(data)
    if not terkait:
        raise Rejected("json", '"terkait" tidak boleh kosong')
    if set(terkait) & set(tidak) or len(terkait) + len(tidak) != n:
        raise Rejected("json", f"setiap nomor artikel 0-{n - 1} harus muncul tepat sekali di terkait atau tidak_terkait")

    fields = [("judul", judul), ("hari_ini", hari_ini), ("latar", latar), ("agenda", agenda), ("sekilas", sekilas)]
    # The retry names how much to cut, down to what the prompt asks: the 5-day re-run's "persingkat"
    # retries left the latar at 77 -> 77 and 87 -> 80 words.
    problems = [f"{key} {words(value)} kata, maks {LIMITS[key]} -- buang paling sedikit "
                f"{words(value) - ASKED[key]} kata{' (mis. satu kalimat)' if key == 'latar' else ''}: \"{value}\""
                for key, value in fields if words(value) > LIMITS[key]]
    if problems:
        # The one retry rewrites the latar, so it hears the style rules too (10-11 re-run: shortened,
        # then refused as style).
        style = chronicle(latar, judul, hari_ini, bool(alur))
        raise Rejected("length", "; ".join(problems + ([f"{'; '.join(style)} -- {STYLE_ASK}"] if style else [])))

    anchors, strays = off_subject(judul, hari_ini, {i: shown_texts[i] for i in terkait})
    chosen = {i: timeline[i - n] for i in alur}
    off = off_thread(judul, hari_ini, [shown_texts[i] for i in terkait], chosen)
    demoted = demoted_alur = 0
    if lenient:
        terkait, tidak, demoted, strays = [i for i in terkait if i not in strays], tidak + strays, len(strays), []
        alur, demoted_alur, off = [i for i in alur if i not in off], len(off), []
        chosen = {i: timeline[i - n] for i in alur}

    agenda_dropped = bool(agenda) and not _agenda_kept(agenda)
    if agenda_dropped:
        logger.info(f"Arc agenda dropped (no date, number or scheduled step): {agenda!r}")
        agenda = ""
    elif agenda and agenda_repeats(agenda, latar, hari_ini):
        logger.info(f"Arc agenda dropped (repeats the latar or hari_ini): {agenda!r}")
        agenda, agenda_dropped = "", True

    style = chronicle(latar, judul, hari_ini, bool(chosen))
    # Today's date and each chosen item's own date are right whether or not a text states them; they
    # are passed as dates, so their digits never make a bare number "stated" (24/9 does not license "24").
    known = {(digest_date.day, digest_date.month)} | {(t.day.day, t.day.month) for t in chosen.values()}
    source = "\n\n".join([shown_texts[i] for i in terkait] + [item_source(t) for t in chosen.values()])
    # A relative time may span any day a date check accepts (SYS-157).
    days = ({digest_date} | {t.day for t in chosen.values()}
            | {resolve(d, m, digest_date) for d, m in dates_in(source)}) - {None}
    claims = stated_claims(source)
    terkait_texts = [shown_texts[i] for i in terkait]
    stated_today = "\n\n".join(terkait_texts)   # where a relative phrase may be stated
    numbers, dates, entities = [], [], []
    for key, value in [("judul", judul), ("hari_ini", hari_ini), ("latar", latar), ("agenda", agenda),
                       ("sekilas", sekilas)]:
        # Numbers and dates are named apart, so the one retry hears about both.
        number = unsupported_number(without_dates(value), source)
        if number:
            numbers.append(f'angka "{number}" di {key} tidak ada di artikel atau cuplikan alur')
        bad = unsupported_number(value, source, known)
        if bad and dates_in(bad):
            dates.append(f'tanggal "{bad}" di {key} bukan tanggal hari ini, tanggal cuplikan alur yang dipilih, '
                         "atau tanggal yang tertulis di artikel")
        elif bad and not number:
            numbers.append(f'"{bad}" di {key} tidak ada di artikel atau cuplikan alur')
        numbers += [f'"{claim}" di {key} menghitung lebih dari {len(chosen)} cuplikan alur yang dipilih, atau '
                    "klaim rekor yang tidak tertulis di teks" for claim in overcounted(value, len(chosen), claims)]
        numbers += [f'"{claim}" di {key} membaca angka itu sebagai total atau perubahan, padahal artikel tidak '
                    "menyebutnya begitu: ceritakan angka hari ini sebagai peristiwa hari ini"
                    for claim in unbacked_changes(value, source)]
        dates += [f'waktu "{phrase}" di {key} tidak cocok dengan tanggal hari ini, tanggal cuplikan alur yang '
                  "dipilih, atau tanggal yang tertulis di artikel"
                  for phrase in unbacked_times(value, digest_date, days, stated_today, schedule=key == "agenda",
                                               present=key in PRESENT_FIELDS)]
        dates += [f'waktu "{phrase}" di {key} tidak tertulis di artikel hari ini: tulis waktunya seperti yang '
                  "tertulis di artikel, mis. tanggalnya" for phrase in unstated_future_times(value, stated_today)]
        dates += [f'waktu "{phrase}" di {key} tidak tertulis di artikel hari ini: tulis waktunya seperti yang '
                  "tertulis di artikel, mis. tanggalnya" for phrase in unstated_periods(value, digest_date,
                                                                                        stated_today, key)]
        # SYS-186: an end point ("hingga November 2026") must be one a source states as an end, not only a date
        # it names ("setelah evaluasi pada November 2026").
        dates += [f'"{phrase}" di {key} menyebut batas akhir yang tidak tertulis begitu di artikel atau cuplikan '
                  'alur: tulis waktunya persis seperti di sumber (mis. "setelah", "hingga")'
                  for phrase in unbacked_end_times(value, source)]
        if key in ("judul", "hari_ini", "latar", "sekilas"):
            dates += [f'tanggal "{written}" di {key} sesudah tanggal edisi ({digest_date.isoformat()}): '
                      "gunakan kata rencana/jadwal (akan/bakal/siapkan/dijadwalkan)"
                      for written in unhedged_future_dates(value, digest_date)]
            entities += [f'entitas "{slash}" di {key} hanya muncul di <=1 artikel terkait: '
                         "pisahkan atau pakai nama yang disepakati mayoritas artikel"
                         for slash in suspicious_entity_slashes(value, terkait_texts)]
    if not chosen:
        own = (digest_date.day, digest_date.month)
        stray_dates = [d for d in dates_in(latar) if d != own]
        if stray_dates:
            dates.append(f'latar menyebut tanggal {stray_dates[0][0]}/{stray_dates[0][1]} tanpa cuplikan alur: '
                         "tanpa alur, latar hanya boleh berisi mengapa peristiwa ini penting")
    # SYS-152 (ADR-018/019): every causal word rests on one link of one quoted sentence of a terkait article or a
    # chosen alur item: the claim's cause on the link's cause side, its effect on the effect side. Checked on the
    # retry too: fail closed.
    quotable = {**{i: shown_texts[i] for i in terkait}, **{i: item_source(t) for i, t in chosen.items()}}
    causes = causal_check.unbacked_causes([("judul", judul), ("hari_ini", hari_ini), ("latar", latar),
                                           ("agenda", agenda), ("sekilas", sekilas)], sebab, quotable)
    if sebab:      # SYS-152's measurement on the live editions: does the model copy its quotes verbatim?
        logger.info(f"Arc sebab quotes {causal_check.match_counts(sebab, quotable)}, refused: {bool(causes)}")
    problems = ([f"{'; '.join(style)} -- {STYLE_ASK}"] if style else []) + numbers + dates + entities + causes
    problems += [f'artikel [{i}] tidak menyebut {", ".join(anchors)}: jika membahas peristiwa lain, pindahkan ke '
                 f'"tidak_terkait" dan jangan memakai faktanya' for i in strays]
    repeated = repeated_sentences(latar, previous_latar) if previous_latar else []
    if repeated:
        quoted = "; ".join(f'"{s}"' for s in repeated)
        problems.append(f"latar mengulang latar edisi sebelumnya ({quoted}): ganti kalimat itu dan ceritakan hanya "
                        "apa yang berubah sejak edisi itu")
    problems += [f"cuplikan [{i}] bukan bagian dari alur peristiwa ini (\"{timeline[i - n].headline[:60]}\"): "
                 "keluarkan dari alur dan jangan memakai faktanya" for i in off]
    if problems:
        reason = ("repeat" if repeated else "style" if style else "number" if numbers else "date" if dates
                  else "entity" if entities else "sebab" if causes else "subject" if strays else "alur")
        raise Rejected(reason, "; ".join(problems))
    positions = sorted(i - n for i in alur)
    return StoryArc(judul, hari_ini, latar, agenda, sekilas, terkait, tidak, positions,
                    [timeline[p] for p in positions], demoted, demoted_alur, agenda_dropped)


def _validate_v2_why(why_it_matters: str, arc: StoryArc, shown_texts: Sequence[str],
                     digest_date: date, sebab: List[tuple], n: int) -> None:
    """Validate `why_it_matters` when `timeline` is also populated (otherwise `parse` checks it directly as `latar`)."""
    terkait_texts = [shown_texts[i] for i in arc.terkait]
    chosen_map = {n + p: item for p, item in zip(arc.alur, arc.alur_items)}
    known_days = {(digest_date.day, digest_date.month)} | {(t.day.day, t.day.month) for t in arc.alur_items}
    merged_src = "\n\n".join(terkait_texts + [item_source(t) for t in arc.alur_items])
    today_src = "\n\n".join(terkait_texts)
    valid_days = ({digest_date} | {t.day for t in arc.alur_items}
                  | {resolve(d, m_val, digest_date) for d, m_val in dates_in(merged_src)}) - {None}

    num_errs, date_errs, ent_errs = [], [], []
    num = unsupported_number(without_dates(why_it_matters), merged_src)
    if num:
        num_errs.append(f'angka "{num}" di why_it_matters tidak ada di artikel atau cuplikan alur')
    bad = unsupported_number(why_it_matters, merged_src, known_days)
    if bad and dates_in(bad):
        date_errs.append(f'tanggal "{bad}" di why_it_matters bukan tanggal yang didukung sumber')
    elif bad and not num:
        num_errs.append(f'"{bad}" di why_it_matters tidak ada di artikel atau cuplikan alur')
    for claim in overcounted(why_it_matters, len(arc.alur_items), stated_claims(merged_src)):
        num_errs.append(f'"{claim}" di why_it_matters tidak didukung sumber')
    for claim in unbacked_changes(why_it_matters, merged_src):
        num_errs.append(f'"{claim}" di why_it_matters tidak disebut sebagai total atau perubahan')
    for phrase in unbacked_times(why_it_matters, digest_date, valid_days, today_src, schedule=False, present=True):
        date_errs.append(f'waktu "{phrase}" di why_it_matters tidak cocok dengan tanggal sumber')
    for phrase in unstated_future_times(why_it_matters, today_src):
        date_errs.append(f'waktu "{phrase}" di why_it_matters tidak tertulis di artikel hari ini')
    for phrase in unstated_periods(why_it_matters, digest_date, today_src, "hari_ini"):
        date_errs.append(f'waktu "{phrase}" di why_it_matters tidak tertulis di artikel hari ini')
    for phrase in unbacked_end_times(why_it_matters, merged_src):
        date_errs.append(f'"{phrase}" di why_it_matters menyebut batas akhir yang tidak didukung sumber')
    for written in unhedged_future_dates(why_it_matters, digest_date):
        date_errs.append(f'tanggal "{written}" di why_it_matters sesudah tanggal edisi tanpa kata rencana/jadwal')
    for slash in suspicious_entity_slashes(why_it_matters, terkait_texts):
        ent_errs.append(f'entitas "{slash}" di why_it_matters hanya muncul di <=1 artikel terkait')

    quote_pool = {**{i: shown_texts[i] for i in arc.terkait}, **{k: item_source(v) for k, v in chosen_map.items()}}
    cause_errs = causal_check.unbacked_causes([("why_it_matters", why_it_matters)], sebab, quote_pool)
    errs = num_errs + date_errs + ent_errs + cause_errs
    if errs:
        reason = "number" if num_errs else "date" if date_errs else "entity" if ent_errs else "sebab"
        raise Rejected(reason, "; ".join(errs))


def parse_v2(answer: Optional[str], shown_texts: Sequence[str], timeline: Sequence[TimelineItem], digest_date: date,
             lenient: bool = False, previous_latar: str = "") -> StoryArc:
    """SYS-311 (#666): parse Smart Brevity v2 JSON (`what`, `why_it_matters`, `timeline`, `watch_next`)
    by delegating core fact/date/causal/SYS-309 checks to `parse`."""
    data = json_object(answer)
    judul = _text(data, "judul", True)
    what = _text(data, "what", True)
    why_it_matters = _text(data, "why_it_matters", True)
    timeline_prose = _text(data, "timeline", False)
    watch_next = _text(data, "watch_next", False)
    sekilas = _text(data, "sekilas", True)
    sebab = _sebab(data)

    v2_fields = [
        ("judul", judul),
        ("what", what),
        ("why_it_matters", why_it_matters),
        ("timeline", timeline_prose),
        ("watch_next", watch_next),
        ("sekilas", sekilas),
    ]
    too_long = [
        f"{key} {words(val)} kata, maks {LIMITS_V2[key]} -- buang paling sedikit {words(val) - ASKED_V2[key]} kata"
        for key, val in v2_fields
        if words(val) > LIMITS_V2[key]
    ]
    if too_long:
        raise Rejected("length", "; ".join(too_long))

    delegated = {
        "sebab": data.get("sebab") or [],
        "judul": judul,
        "hari_ini": what,
        "latar": timeline_prose if timeline_prose else why_it_matters,
        "agenda": watch_next,
        "sekilas": sekilas,
        "terkait": data.get("terkait"),
        "tidak_terkait": data.get("tidak_terkait"),
        "alur": data.get("alur"),
    }
    arc = parse(
        json.dumps(delegated, ensure_ascii=False),
        shown_texts,
        timeline,
        digest_date,
        lenient=lenient,
        previous_latar=previous_latar if timeline_prose else "",
    )
    if timeline_prose:
        _validate_v2_why(why_it_matters, arc, shown_texts, digest_date, sebab, len(shown_texts))

    combined_latar = " ".join(t for t in (why_it_matters, timeline_prose) if t)
    return replace(
        arc,
        latar=combined_latar,
        what=what,
        why_it_matters=why_it_matters,
        timeline_prose=timeline_prose,
        watch_next=arc.agenda,
    )


REPAIRABLE = ("length", "style", "json")     # SYS-203: the refusals that are not about facts
# A sentence that may qualify what came before it: dropping it could leave an earlier claim stronger than the source.
_CONTRAST = re.compile(r"\b(?:namun|tetapi|tapi|meski|meskipun|walau|walaupun|padahal|sementara|kendati|kendatipun|sebaliknya|hanya saja|biarpun)\b", re.IGNORECASE)


def _qualifies(sentence: str) -> bool:
    low = {w.lower() for w in story_words.WORD.findall(sentence)}
    return bool(low & causal_check._NEGATORS or causal_check._HEDGE.search(sentence) or _CONTRAST.search(sentence))


# QA 2026-11-11 (#461): a stop after an initial or an abbreviation ends no sentence here ("Ahmad R. Rizal", "Bulog
# No. 104", "Jl. M.H. Thamrin", "s.d.", "BBCA Tbk. naik"). One that does end a sentence ("... dan lain-lain dll.")
# only makes the trim drop two sentences as one, never cut inside one.
_LEADS_ON = re.compile(r"(?:^|[\s(])(?:[A-Z]|(?:[A-Za-z]\.)+[A-Za-z]|"
                       r"(?i:no|prof|dr|drs|ir|jl|jln|kec|kab|kel|hj|sdr|bpk|ny|tn|st|pol|vs|tbk|dkk|dll|dsb|dst))\.$")


def _whole_sentences(text: str) -> List[str]:
    out: List[str] = []
    for piece in arc_style.sentences(text):
        if out and _LEADS_ON.search(out[-1]):
            out[-1] += " " + piece
        else:
            out.append(piece)
    return out


def _trim(text: str, fits) -> Optional[str]:
    """`text` less whole trailing sentences (`_whole_sentences`) until `fits` it; None when that would drop its first
    sentence or one that may qualify an earlier one (`_qualifies`)."""
    parts = _whole_sentences(text)
    while not fits(" ".join(parts)):
        if len(parts) <= 1 or _qualifies(parts[-1]):
            return None
        parts.pop()
    return " ".join(parts)


def _indexes_kept(value, lo: int, hi: int) -> Optional[List[int]]:
    """The valid, first-seen indexes of a list field; None when the field is no list."""
    if value is None:
        return []
    if not isinstance(value, list):
        return None
    kept: List[int] = []
    for i in value:
        if isinstance(i, int) and not isinstance(i, bool) and lo <= i < hi and i not in kept:
            kept.append(i)
    return kept


def _repaired(data: dict, n: int, m: int) -> Optional[dict]:
    """SYS-203 (ADR-033): `data` with only text and indexes removed, or None when it cannot be repaired.
    - indexes: drop the out-of-range and repeated ones; an article in both lists loses its `terkait` place, one in
      neither is `tidak_terkait` -- so the sources the checks read can only shrink;
    - length: whole trailing sentences of hari_ini / latar / agenda until each fits LIMITS; an agenda that cannot
      fit is dropped whole (it is optional, as SYS-163 drops it); judul and sekilas are never edited;
    - style: whole trailing latar sentences while `chronicle` objects."""
    out = dict(data)
    terkait = _indexes_kept(data.get("terkait"), 0, n)
    tidak = _indexes_kept(data.get("tidak_terkait"), 0, n)
    alur = _indexes_kept(data.get("alur"), n, n + m)
    if terkait is None or tidak is None or alur is None:
        return None
    terkait = [i for i in terkait if i not in tidak]
    out.update(terkait=terkait, tidak_terkait=tidak + [i for i in range(n) if i not in terkait and i not in tidak],
               alur=alur)
    texts = {key: data.get(key) or "" for key in LIMITS}
    if not all(isinstance(t, str) for t in texts.values()):
        return None
    texts = {key: " ".join(t.split()) for key, t in texts.items()}
    for key in ("hari_ini", "latar", "agenda"):
        trimmed = _trim(texts[key], lambda t, key=key: words(t) <= LIMITS[key])
        if trimmed is None and key == "agenda" and not any(_qualifies(s) for s in arc_style.sentences(texts[key])):
            trimmed = ""
        if trimmed is None:
            return None
        texts[key] = trimmed
    latar = _trim(texts["latar"], lambda t: not chronicle(t, texts["judul"], texts["hari_ini"], bool(alur)))
    if latar is None:
        return None
    out.update(texts, latar=latar)
    return out


def repair(answers: Sequence[str], refusals: Sequence[Rejected], shown_texts: Sequence[str],
           timeline: Sequence[TimelineItem], digest_date: date, previous_latar: str = "") -> Optional[StoryArc]:
    """SYS-203 (#457, ADR-033): the first refused answer, last first, that `_repaired` makes pass every check of
    `parse` (lenient, as the retry); None when none does. Only a REPAIRABLE refusal of an answer that is a JSON
    object is tried: a fact refusal (number, date, sebab, subject, alur) never is. No model call."""
    for answer, refusal in reversed(list(zip(answers, refusals))):
        if refusal.reason not in REPAIRABLE:
            continue
        try:
            data = _repaired(json_object(answer), len(shown_texts), len(timeline))
        except Rejected:
            continue
        if data is None:
            continue
        try:
            arc = parse(json.dumps(data, ensure_ascii=False), shown_texts, timeline, digest_date, lenient=True,
                        previous_latar=previous_latar)  # SYS-151: a repaired repeat is still a repeat
        except Rejected as r:
            logger.info(f"Arc repair of a {refusal.reason} refusal refused ({r})")
            continue
        logger.info(f"Arc repaired ({refusal.reason}): {arc.judul!r}")
        return replace(arc, repaired=refusal.reason)
    return None


def write_arc(summarizer, shown: Sequence[dict], timeline: Sequence[TimelineItem], digest_date: date,
              rejections: list, previous: Optional[tuple] = None, fmt: str = "v1") -> Optional[StoryArc]:
    """Ask once, and once more with the reason (lenient: strays and off-thread
    items moved out); after two refusals, `repair` (SYS-203), else None. Each
    reason is appended to `rejections`. Provider errors pass through
    (llm_json, on_error="raise")."""
    texts = [guard_text(a) for a in shown]

    if fmt == "v2":
        def check_v2(answer: str, attempt: int) -> StoryArc:
            return parse_v2(answer, texts, timeline, digest_date, lenient=attempt > 0,
                            previous_latar=previous[1] if previous else "")

        try:
            outcome = ask_json(summarizer, build_prompt_v2(shown, timeline, digest_date, previous), check_v2,
                               on_error="raise", label=f"Arc v2 of {shown[0]['headline'][:80]!r}")
        except SummarizerError as e:
            rejections.extend(getattr(e, "refusals", []))
            raise
        rejections.extend(outcome.reasons)
        return outcome.value

    def check(answer: str, attempt: int) -> StoryArc:
        return parse(answer, texts, timeline, digest_date, lenient=attempt > 0,
                     previous_latar=previous[1] if previous else "")

    try:
        outcome = ask_json(summarizer, build_prompt(shown, timeline, digest_date, previous), check, on_error="raise",
                           label=f"Arc of {shown[0]['headline'][:80]!r}")
    except SummarizerError as e:
        rejections.extend(getattr(e, "refusals", []))
        raise
    rejections.extend(outcome.reasons)
    if outcome.value is None:
        return repair(outcome.answers, outcome.refusals, texts, timeline, digest_date,
                      previous[1] if previous else "")
    return outcome.value
