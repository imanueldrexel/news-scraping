"""SYS-89 (#250): an edition built after another does not repeat it -- a top story of the previous
edition is not a top story again without a new fact, and its Sekilas lines are not shown again."""
import re
from datetime import date

import newscrawler.core.newsletter_edition as ne
from newscrawler.core.newsletter_generator import Story
from newscrawler.core.story_summary import StorySummary

D1, D2 = date(2026, 10, 3), date(2026, 10, 4)

# (judul, inti, sekilas) -- one distinct event each, so no two stories echo each other
BSU = ("Pemerintah salurkan BSU Rp900.000 ke 13,3 juta pekerja",
       "Kementerian Ketenagakerjaan menyalurkan bantuan subsidi upah Rp900.000 kepada 13,3 juta pekerja bergaji di bawah Rp3,5 juta.",
       "Kemnaker menyalurkan BSU Rp900.000 kepada 13,3 juta pekerja.")
BSU_AGAIN = ("Pemerintah salurkan BSU Rp900.000 kepada 13,3 juta pekerja",
             "Kementerian Ketenagakerjaan menyalurkan bantuan subsidi upah Rp900.000 kepada 13,3 juta pekerja bergaji di bawah Rp3,5 juta.",
             "Kemnaker menyalurkan BSU Rp900.000 kepada 13,3 juta pekerja.")
DENSUS = ("Densus 88 tangkap tiga terduga teroris di Jawa Tengah",
          "Detasemen Khusus 88 menangkap tiga terduga teroris jaringan Jamaah Islamiyah di Surakarta.",
          "Densus 88 menangkap tiga terduga teroris jaringan Jamaah Islamiyah di Surakarta.")
DENSUS_NEW = ("Densus 88 tangkap 11 terduga teroris di Jawa Tengah",
              "Detasemen Khusus 88 menangkap 11 terduga teroris jaringan Jamaah Islamiyah di Surakarta.",
              "Densus 88 menangkap 11 terduga teroris jaringan Jamaah Islamiyah di Surakarta.")
POOL = {
    "ihsg": ("IHSG ditutup menguat ke level 7.400", "Indeks Harga Saham Gabungan ditutup naik 0,8 persen ke 7.400 didorong saham perbankan.", "IHSG ditutup naik 0,8 persen ke 7.400."),
    "rupiah": ("Rupiah melemah tipis terhadap dolar AS", "Nilai tukar rupiah melemah ke Rp16.250 per dolar Amerika Serikat setelah rilis data inflasi.", "Rupiah melemah ke Rp16.250 per dolar AS."),
    "emas": ("Harga emas Antam turun Rp5.000 per gram", "Logam mulia Antam dijual Rp1.900.000 per gram, turun mengikuti harga emas dunia.", "Emas Antam dijual Rp1.900.000 per gram."),
    "mandiri": ("Bank Mandiri bukukan laba bersih Rp12 triliun", "PT Bank Mandiri mencatat laba bersih Rp12 triliun pada kuartal ketiga ditopang kredit korporasi.", "Bank Mandiri mencatat laba bersih Rp12 triliun."),
    "telkom": ("Telkom Indonesia rampungkan akuisisi pusat data", "Telkom Indonesia menyelesaikan akuisisi pusat data di Batam senilai Rp3 triliun.", "Telkom menyelesaikan akuisisi pusat data Batam."),
    "wantimpres": ("Prabowo lantik anggota Wantimpres di Istana", "Presiden Prabowo Subianto melantik sembilan anggota Dewan Pertimbangan Presiden di Istana Negara.", "Prabowo melantik sembilan anggota Wantimpres."),
    "komdigi": ("Komdigi tutup sisa kuota frekuensi seluler", "Kementerian Komunikasi dan Digital menutup seleksi sisa kuota frekuensi pita seluler.", "Komdigi menutup seleksi sisa kuota frekuensi seluler."),
    "dpr": ("DPR sahkan Rancangan Undang-Undang Perampasan Aset", "Rapat paripurna DPR mengesahkan Rancangan Undang-Undang Perampasan Aset menjadi undang-undang.", "DPR mengesahkan RUU Perampasan Aset."),
    "kapolda": ("Kapolda Metro Jaya Dadang Hartanto sebut kasus narkoba turun", "Kapolda Metro Jaya Dadang Hartanto menyebut kasus narkoba di Jakarta turun dibanding tahun lalu.", "Kapolda Dadang Hartanto: kasus narkoba Jakarta turun."),
    "kpk": ("KPK periksa mantan gubernur kasus suap", "Komisi Pemberantasan Korupsi memeriksa mantan gubernur Riau dalam kasus dugaan suap proyek jalan.", "KPK memeriksa mantan gubernur Riau."),
    "korut": ("Korea Utara uji coba rudal balistik", "Korea Utara meluncurkan rudal balistik ke arah Laut Jepang menurut militer Korea Selatan.", "Korea Utara meluncurkan rudal balistik ke Laut Jepang."),
    "flydubai": ("Kopilot Flydubai serang kapten di kokpit", "Seorang kopilot maskapai Flydubai menyerang kaptennya saat penerbangan menuju Dubai.", "Kopilot Flydubai menyerang kapten saat terbang."),
    "baru1": ("OJK cabut izin usaha pinjaman daring ilegal", "Otoritas Jasa Keuangan mencabut izin sepuluh perusahaan pinjaman daring karena melanggar aturan bunga.", "OJK mencabut izin sepuluh pinjaman daring."),
    "baru2": ("Gempa magnitudo 5,6 guncang Sulawesi Tengah", "Gempa bumi magnitudo 5,6 mengguncang Donggala tanpa potensi tsunami menurut BMKG.", "Gempa 5,6 guncang Donggala tanpa tsunami."),
    "baru3": ("Menteri Keuangan Purbaya siapkan insentif pajak mobil listrik", "Menteri Keuangan Purbaya menyiapkan insentif pajak pertambahan nilai untuk mobil listrik tahun depan.", "Purbaya siapkan insentif PPN mobil listrik."),
}


def _cluster(item, portals):
    judul, inti, sekilas = item
    story = StorySummary(judul, inti, [], "", sekilas, [0], [])
    return Story(summary=story, outlets=[f"S{k}" for k in range(portals)], headline=judul,
                 links=[{"source": "KONTAN", "link": f"http://x/{len(judul)}{portals}", "headline": judul}],
                 source_text=f"{judul} {inti} {sekilas}", articles=[])


def _day(layout):
    """layout: {topic: [(item, portals), ...]}"""
    return [{"topic": t, "clusters": [_cluster(i, p) for i, p in cs]} for t, cs in layout.items()]


def _edition(layout, day, previous=None):
    return ne.build(None, _day(layout), day, 400, 20, previous=previous)


DAY1 = {"markets": [(POOL["ihsg"], 12), (POOL["rupiah"], 3), (POOL["emas"], 2)],
        "macro_policy": [(BSU, 20), (POOL["komdigi"], 9)],
        "corporate": [(POOL["mandiri"], 11), (POOL["telkom"], 2)],
        "politics_government": [(POOL["wantimpres"], 15), (POOL["dpr"], 5)],
        "law_crime": [(DENSUS, 14), (POOL["kapolda"], 4), (POOL["kpk"], 3)],
        "international": [(POOL["korut"], 8), (POOL["flydubai"], 3)]}


def _day2(bsu=BSU_AGAIN, densus=DENSUS_NEW):
    return {"markets": [(POOL["ihsg"], 4), (POOL["rupiah"], 3), (POOL["emas"], 2)],
            "macro_policy": [(bsu, 20), (POOL["baru3"], 5)],
            "corporate": [(POOL["mandiri"], 3), (POOL["baru1"], 9), (POOL["telkom"], 2)],
            "politics_government": [(POOL["wantimpres"], 4), (POOL["dpr"], 3)],
            "law_crime": [(densus, 14), (POOL["baru2"], 13), (POOL["kapolda"], 2)],
            "international": [(POOL["korut"], 3), (POOL["flydubai"], 2)]}


def _tops(markdown):
    return re.findall(r"^### \[?([^\]\n]+?)\]?(?:\(|$)", markdown, re.M)


def _sekilas(markdown):
    part = markdown.split("\n## ")[-1] if "\n## " in markdown else ""
    return [line.split("·**", 1)[1].strip() for line in part.split("\n") if line.startswith("- **")]


def _previous():
    first = _edition(DAY1, D1)
    assert BSU[0] in _tops(first.markdown)          # precondition: it was a top story on day 1
    return first.markdown


def test_ac1_a_top_story_of_the_previous_edition_is_not_a_top_story_again_without_a_new_fact():
    edition = _edition(_day2(), D2, previous=_previous())
    assert BSU_AGAIN[0] not in _tops(edition.markdown)


def test_ac2_at_most_three_sekilas_lines_repeat_the_previous_edition():
    previous = _previous()
    shown_before = set(_sekilas(previous)) | {BSU[2], DENSUS[2]}
    edition = _edition(_day2(), D2, previous=previous)
    repeated = [line for line in _sekilas(edition.markdown) if line in shown_before]
    assert len(repeated) <= 3, repeated


def test_ac3_a_repeated_story_with_a_new_number_is_not_hidden():
    edition = _edition(_day2(), D2, previous=_previous())
    assert DENSUS_NEW[0] in _tops(edition.markdown)
