"""SYS-308 (#663): newsletter audience relevance & syndicated PR/noise filter.

Offline acceptance tests for AC1-AC4:
- AC1: corporate CSI/award PR fluff excluded from candidates() and _sekilas(), kept in archive digest.
- AC2: non-core local/low-portal clusters excluded from Sekilas and Berita Utama.
- AC3: core business/macro/policy/tech/geopolitics clusters (>= 2 portals) stay eligible and SYS-135 Terkait works.
- AC4: 2026-12-11 fixture cluster set drops noisy items and retains substantive Sekilas stories.
"""
import json
from datetime import date

import newscrawler.core.newsletter_copy as copy
import newscrawler.core.newsletter_edition as ne
from newscrawler.core.newsletter_generator import NewsletterGenerator, Story
from newscrawler.core.story_summary import StorySummary

D = date(2026, 12, 11)


def _story(judul, inti, sekilas, portals, *, ids=(), outlets=None, source_text=None):
    summary = StorySummary(judul, inti, [f"Poin: {judul}."], "", sekilas, [0], [])
    outlets = list(outlets) if outlets is not None else [f"S{k}" for k in range(portals)]
    articles = [{"sitemap_id": i, "source": outlets[0]} for i in ids]
    return Story(
        summary=summary,
        outlets=outlets,
        headline=judul,
        links=[{"source": outlets[0], "link": f"http://x/{abs(hash(judul)) % 100000}", "headline": judul}],
        source_text=source_text or f"{judul} {inti} {sekilas}",
        articles=articles,
        related=articles,
    )


class _StubEditor:
    name = "stub-editor"

    def __init__(self, target_keywords):
        self.target_keywords = list(target_keywords)

    def summarize(self, prompt):
        rows = []
        in_table = False
        for line in prompt.splitlines():
            if line.strip() == "KANDIDAT":
                in_table = True
                continue
            if in_table and " | " in line:
                parts = [p.strip() for p in line.split(" | ")]
                rows.append((int(parts[0]), parts[3]))
        utama = []
        for kw in self.target_keywords:
            match = next((cid for cid, judul in rows if kw.lower() in judul.lower()), None)
            if match is not None and match not in utama:
                utama.append(match)
        sixty = [{"id": cid, "kalimat": "Ringkasan singkat berita utama hari ini."} for cid in utama[:4]]
        return json.dumps({"duplikat": [], "utama": utama, "ringkas_60_detik": sixty})


def _sekilas_block(markdown):
    if f"## {copy.AT_A_GLANCE}" not in markdown:
        return ""
    return markdown.split(f"## {copy.AT_A_GLANCE}", 1)[1].split("\n---", 1)[0]


def test_ac1_pr_fluff_excluded_from_candidates_and_sekilas_but_kept_in_archive():
    psl_csi = _story(
        "PSL raih CSI 4,42 kategori Sangat Puas pada Survei Kepuasan Pelanggan 2026",
        "Pelindo Sinergi Lokaseva meraih skor Customer Satisfaction Index 4,42 kategori Sangat Puas pada Survei Kepuasan Pelanggan 2026.",
        "PSL raih CSI 4,42 kategori Sangat Puas pada Survei Kepuasan Pelanggan 2026.",
        4,
        outlets=["ANTARANEWS", "IDNTIMES", "JPNN", "KONTAN"],
    )
    award_pr = _story(
        "Bank Nusantara raih penghargaan Most Trusted Brand Award 2026",
        "Bank Nusantara meraih penghargaan Most Trusted Brand Award 2026 berkat komitmen layanan prima.",
        "Bank Nusantara raih penghargaan Most Trusted Brand Award 2026.",
        3,
    )
    real_corp = _story(
        "Pelindo Sinergi Lokaseva garap kawasan berikat 25 hektare di Tanjung Emas",
        "Pelindo Sinergi Lokaseva mengembangkan kawasan berikat 25 hektare dengan investasi Rp500 miliar.",
        "PSL garap kawasan berikat 25 hektare di Tanjung Emas senilai Rp500 miliar.",
        2,
    )
    ihsg = _story(
        "IHSG ditutup anjlok 2,22 persen ke level 5.194,49",
        "IHSG ditutup turun 2,22 persen ke level 5.194,49 dengan transaksi Rp8,77 triliun.",
        "IHSG ditutup turun 2,22 persen ke level 5.194,49.",
        10,
    )
    sections = [
        {"topic": "markets", "clusters": [ihsg]},
        {"topic": "corporate", "clusters": [psl_csi, award_pr, real_corp]},
    ]

    cands = ne.candidates(sections)
    cand_titles = [c.story.judul for c in cands]
    assert psl_csi.summary.judul not in cand_titles
    assert award_pr.summary.judul not in cand_titles
    assert real_corp.summary.judul in cand_titles

    direct_cands = [
        ne.Candidate(1, "markets", ihsg, guaranteed=True),
        ne.Candidate(2, "corporate", psl_csi),
        ne.Candidate(3, "corporate", real_corp),
    ]
    sekilas_lines, _ = ne._sekilas(direct_cands, ne.Choice([1], [(1, "IHSG turun.")]))
    sekilas_text = "\n".join(s.line for s in sekilas_lines)
    assert "CSI 4,42" not in sekilas_text
    assert "Tanjung Emas" in sekilas_text

    archive_sections = [dict(s, more=0) for s in sections]
    gen = NewsletterGenerator.__new__(NewsletterGenerator)
    archive_md = gen._render_markdown(D, archive_sections, [{"source": "KONTAN"}])
    assert "PSL raih CSI 4,42" in archive_md


def test_ac2_non_core_local_and_low_portal_clusters_excluded_from_edition():
    sections = [
        {"topic": "markets", "clusters": [
            _story("IHSG ditutup anjlok 2,22 persen", "IHSG turun 2,22 persen ke 5.194.", "IHSG turun 2,22 persen.", 10),
            _story("Rupiah ditutup melemah ke Rp18.408", "Rupiah melemah ke Rp18.408 per dolar AS.", "Rupiah melemah ke Rp18.408.", 10),
        ]},
        {"topic": "macro_policy", "clusters": [
            _story("BSU 2026 Rp600.000 mulai cair", "BSU 2026 Rp600.000 cair ke pekerja.", "BSU 2026 Rp600.000 cair ke pekerja.", 5),
        ]},
        {"topic": "corporate", "clusters": [
            _story("Pabrik baterai CATIB Karawang resmi beroperasi", "Pabrik baterai CATIB beroperasi penuh.", "Pabrik baterai CATIB Karawang beroperasi.", 5),
        ]},
        {"topic": "politics_government", "clusters": [
            _story("MPR tetapkan Andi Amran Sulaiman sebagai Wapres", "MPR menetapkan Andi Amran Sulaiman sebagai Wapres.", "MPR tetapkan Amran Sulaiman sebagai Wapres.", 18),
        ]},
        {"topic": "international", "clusters": [
            _story("Gadi Eisenkot gantikan Netanyahu sebagai PM Israel", "Parlemen Israel menyetujui Gadi Eisenkot sebagai PM.", "Gadi Eisenkot gantikan Netanyahu sebagai PM Israel.", 12),
        ]},
        {"topic": "health_education", "clusters": [
            _story(
                "Tunggakan SPP buat siswa SMK Pelita 1 Depok tak bisa ujian",
                "Belasan siswa SMK Pelita 1 Depok sempat dilarang mengikuti ujian karena tunggakan SPP.",
                "Tunggakan SPP sempat membuat belasan siswa SMK Pelita 1 Depok tak bisa ujian.",
                1,
            ),
        ]},
        {"topic": "other_news", "clusters": [
            _story(
                "Jenazah PMI Krisnanto dipulangkan dari Polandia ke Brebes",
                "Jenazah pekerja migran Indonesia Krisnanto dipulangkan dari Polandia ke Brebes.",
                "Jenazah PMI Krisnanto dipulangkan dari Polandia ke Brebes pada Kamis (10/12/2026).",
                2,
            ),
        ]},
        {"topic": "law_crime", "clusters": [
            _story(
                "Empat ABH kasus kematian Silva dilimpahkan ke Kejari Malang",
                "Penyidik melimpahkan empat anak berhadapan dengan hukum kasus kematian Silva ke Kejari Malang.",
                "Empat ABH kasus kematian Silva dilimpahkan ke Kejari Malang.",
                6,
            ),
        ]},
    ]

    edition = ne.build(None, sections, D, 300, 18)
    assert edition is not None
    assert "SMK Pelita 1 Depok" not in edition.markdown
    assert "Jenazah PMI" not in edition.markdown
    assert "ABH" not in edition.markdown
    assert "Kejari Malang" not in edition.markdown


def test_ac3_core_topics_stay_eligible_and_sys135_terkait_runs_identically():
    group = frozenset({"holder", "adro", "aadi", "mdka"})
    tickers = {"adro": "ADRO", "aadi": "AADI", "mdka": "MDKA"}
    news = ne.GroupNews(
        named={101: {"adro"}},
        groups=[group],
        week={"adro": 30, "aadi": 4, "mdka": 9},
        tickers=tickers,
    )

    sections = [
        {"topic": "markets", "clusters": [
            _story("Adaro bukukan pendapatan kuartal III", "PT Adaro Energy melaporkan pendapatan stabil.", "Adaro laporkan pendapatan kuartal III.", 14, ids=(101,)),
        ]},
        {"topic": "macro_policy", "clusters": [
            _story("BI pertahankan suku bunga acuan", "Bank Indonesia menahan suku bunga acuan.", "BI tahan suku bunga acuan.", 6, ids=(102,)),
        ]},
        {"topic": "corporate", "clusters": [
            _story("Telkom ekspansi pusat data baru", "Telkom membangun pusat data baru di Batam.", "Telkom bangun pusat data di Batam.", 5, ids=(103,)),
        ]},
        {"topic": "commodities_energy", "clusters": [
            _story("Harga batu bara menguat di pasar Asia", "Harga batu bara naik terdorong permintaan China.", "Harga batu bara menguat di Asia.", 4, ids=(104,)),
        ]},
        {"topic": "consumer", "clusters": [
            _story("Penjualan ritel modern tumbuh di kuartal IV", "Asosiasi ritel mencatat pertumbuhan penjualan.", "Penjualan ritel modern tumbuh.", 3, ids=(105,)),
        ]},
        {"topic": "politics_government", "clusters": [
            _story("DPR bahas revisi UU APBN 2027", "DPR memulai pembahasan revisi postur APBN 2027.", "DPR bahas revisi UU APBN 2027.", 7, ids=(106,)),
        ]},
        {"topic": "international", "clusters": [
            _story("Bank sentral Eropa pangkas suku bunga", "ECB memangkas suku bunga acuan sebesar 25 bps.", "ECB pangkas suku bunga 25 bps.", 5, ids=(107,)),
        ]},
        {"topic": "tech_science", "clusters": [
            _story("Komdigi terbitkan aturan keamanan cloud nasional", "Komdigi menetapkan standar keamanan data cloud.", "Komdigi terbitkan aturan keamanan cloud.", 2, ids=(108,)),
        ]},
    ]

    cands = ne.candidates(sections)
    assert len(cands) == 8
    assert ne.group_members(cands[0], news) == ["MDKA", "AADI"]

    edition = ne.build(None, sections, D, 200, 15, group_news=news)
    assert edition is not None
    assert f"**{copy.GROUP_TERKAIT}** MDKA, AADI" in edition.markdown
    adaro_story = next(s for s in edition.stats()["stories"] if "Adaro" in s["judul"])
    assert adaro_story["terkait_tickers"] == ["MDKA", "AADI"]


def test_ac4_2026_12_11_fixture_drops_noise_and_retains_substantive_sekilas():
    sections = [
        {"topic": "markets", "clusters": [
            _story("IHSG ditutup anjlok 2,22 persen ke level 5.194,49", "IHSG turun 2,22 persen ke level 5.194,49.", "IHSG ditutup anjlok 2,22 persen ke 5.194,49.", 10),
            _story("Rupiah ditutup melemah ke Rp18.408 per dolar AS", "Rupiah ditutup melemah ke Rp18.408 per dolar AS.", "Rupiah melemah ke Rp18.408 per dolar AS.", 10),
            _story("Emas Antam turun Rp45.000 ke Rp2.485.000 per gram", "Harga emas Antam turun Rp45.000 ke Rp2.485.000 per gram.", "Emas Antam turun Rp45.000 ke Rp2.485.000 per gram pada Jumat (11/12/2026).", 12),
        ]},
        {"topic": "macro_policy", "clusters": [
            _story("Prabowo sebut Danantara buat laporan keuangan 1,5 tahun", "Presiden Prabowo menyebut Danantara menyusun laporan keuangan dalam 1,5 tahun.", "Prabowo sebut Danantara buat laporan keuangan 1,5 tahun, lebih cepat dari SWF lain.", 8),
            _story("BSU 2026 Rp600.000 mulai cair ke rekening pekerja", "Kemnaker menyalurkan BSU 2026 Rp600.000 ke rekening pekerja.", "BSU 2026 Rp600.000 mulai cair ke rekening pekerja pada Kamis (10/12/2026).", 5),
        ]},
        {"topic": "corporate", "clusters": [
            _story("Pabrik baterai CATIB Karawang resmi beroperasi", "Pabrik baterai kendaraan listrik CATIB di Karawang resmi beroperasi setelah 17 bulan pembangunan.", "Pabrik baterai CATIB Karawang resmi beroperasi setelah 17 bulan pembangunan.", 6),
            _story("PSL raih CSI 4,42 kategori Sangat Puas pada Survei Kepuasan Pelanggan 2026", "Pelindo Sinergi Lokaseva meraih CSI 4,42 kategori Sangat Puas pada Survei Kepuasan Pelanggan 2026.", "PSL raih CSI 4,42 kategori Sangat Puas pada Survei Kepuasan Pelanggan 2026.", 4),
        ]},
        {"topic": "commodities_energy", "clusters": [
            _story("Minyak anjlok lebih dari 5% ke level terendah sejak Agustus 2026", "Harga minyak mentah dunia anjlok lebih dari 5% ke level terendah sejak Agustus 2026.", "Minyak anjlok lebih dari 5% ke level terendah sejak Agustus 2026.", 5),
            _story("Harga BBM subsidi berpotensi disesuaikan pada 2027", "Pemerintah mengkaji penyesuaian harga BBM subsidi pada 2027 demi menjaga APBN.", "Harga BBM subsidi berpotensi disesuaikan pada 2027 demi menjaga APBN.", 4),
            _story("PLN soroti ketimpangan lokasi sumber EBT dan pusat konsumsi listrik", "PLN menyebut ketimpangan lokasi sumber EBT dan pusat konsumsi listrik menjadi kendala transisi energi.", "PLN menyebut ketimpangan lokasi sumber EBT dan pusat konsumsi listrik jadi kendala.", 3),
        ]},
        {"topic": "consumer", "clusters": [
            _story("Pelita Air layani rute Jakarta-Batam sekali sehari", "Pelita Air mulai melayani rute Jakarta-Batam sekali sehari mulai 14 Desember 2026.", "Pelita Air layani rute Jakarta-Batam sekali sehari mulai 14 Desember 2026.", 4),
        ]},
        {"topic": "politics_government", "clusters": [
            _story("MPR tetapkan Andi Amran Sulaiman sebagai Wapres 2024-2029", "MPR menetapkan Andi Amran Sulaiman sebagai Wakil Presiden lewat musyawarah mufakat.", "MPR tetapkan Andi Amran Sulaiman sebagai Wapres 2024-2029.", 23),
        ]},
        {"topic": "law_crime", "clusters": [
            _story("Empat ABH kasus kematian Silva dilimpahkan ke Kejari Malang", "Polisi melimpahkan empat ABH kasus kematian Silva ke Kejari Malang.", "Empat ABH kasus kematian Silva dilimpahkan ke Kejari Malang.", 6),
        ]},
        {"topic": "international", "clusters": [
            _story("Gadi Eisenkot resmi gantikan Netanyahu sebagai PM Israel", "Parlemen Israel menyetujui Gadi Eisenkot menggantikan Netanyahu sebagai perdana menteri.", "Gadi Eisenkot resmi gantikan Netanyahu sebagai PM Israel.", 15),
        ]},
        {"topic": "tech_science", "clusters": [
            _story("Data 1,7 juta penumpang Bandara Changi dicuri", "Peretas mencuri data 1,7 juta penumpang Bandara Changi termasuk informasi paspor.", "Data 1,7 juta penumpang Bandara Changi dicuri, termasuk informasi paspor.", 3),
        ]},
        {"topic": "health_education", "clusters": [
            _story("Tunggakan SPP buat belasan siswa SMK Pelita 1 Depok tak bisa ujian", "Belasan siswa SMK Pelita 1 Depok sempat gagal mengikuti ujian karena tunggakan SPP.", "Tunggakan SPP sempat membuat belasan siswa SMK Pelita 1 Depok tak bisa ujian.", 1),
        ]},
        {"topic": "other_news", "clusters": [
            _story("Jenazah PMI Krisnanto dipulangkan dari Polandia ke Brebes", "Jenazah PMI Krisnanto dipulangkan dari Polandia ke Brebes pada Kamis.", "Jenazah PMI Krisnanto dipulangkan dari Polandia ke Brebes pada Kamis (10/12/2026).", 2),
        ]},
    ]

    editor = _StubEditor(["Amran Sulaiman", "IHSG", "Rupiah", "Eisenkot", "Danantara", "Pelita Air"])
    edition = ne.build(editor, sections, D, 3650, 24)
    assert edition is not None
    assert edition.editor_fallback is False

    sekilas = _sekilas_block(edition.markdown)
    for forbidden in ("PSL", "CSI 4,42", "ABH", "Kejari Malang", "SMK Pelita 1 Depok", "Jenazah PMI"):
        assert forbidden not in sekilas, f"expected {forbidden!r} to be absent from Sekilas"
        assert forbidden not in edition.markdown, f"expected {forbidden!r} to be absent from edition"

    for retained in ("BSU 2026", "CATIB Karawang", "Minyak", "BBM subsidi", "PLN", "EBT", "Changi"):
        assert retained in sekilas, f"expected {retained!r} to be retained in Sekilas"
