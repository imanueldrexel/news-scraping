"""SYS-251 (#536): the timeline label pre-check must not refuse an ordinary label-initial or Title Case word whose
root the members carry in an affixed form, and must still refuse an unbacked name or number. Pure, no DB."""
import importlib.util
import os
import sys

EXPERIMENTS = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "experiments")

# (label from SYS-249's r5_search_labels_cache.jsonl, its refused word, the affixed form the members use)
SYS249_LABELS = [
    ("Proyeksi laba bersih emiten tambang logam tumbuh 5,9% menjadi US$896 juta kuartal III-2026",
     "Proyeksi", "diproyeksikan"),
    ("Perdebatan arah BI rate November 2026: tetap 5,75% atau naik 6%", "Perdebatan", "diperdebatkan"),
    ("Munculnya tuntutan pemakzulan Wakil Presiden Gibran Rakabuming Raka", "Munculnya", "muncul"),
    ("Ketegangan Netanyahu dan militer Israel soal risiko serang Iran jelang Pemilu 27 Oktober 2026",
     "Ketegangan", "tegang"),
    ("Pengumuman seleksi CPNS 2026 dengan formasi sekitar 150 ribu", "Pengumuman", "diumumkan"),
    ("DPR dan Pemerintah Tetapkan Biaya Haji 2027 Turun, Jemaah Tanggung 52 Persen", "Tetapkan", "menetapkan"),
    ("Adi Sarana Armada Terima Fasilitas Kredit Rp250 Miliar dari Bank of China", "Terima", "menerima"),
    ("Bareskrim Bongkar 2 Kilang Minyak Ilegal di Muratara, Sita 50.400 Liter", "Sita", "menyita"),
]


def _gates():
    sys.path.insert(0, os.path.abspath(EXPERIMENTS))
    spec = importlib.util.spec_from_file_location("timeline_r5_gates", os.path.join(EXPERIMENTS, "timeline_r5_gates.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ac1_affixed_member_forms_back_label_initial_and_title_case_words():
    gates = _gates()
    refused = {}
    for label, word, affixed in SYS249_LABELS:
        member = label.replace(word, affixed)
        assert word not in member and affixed in member
        reason = gates.label_precheck(label, [member, "Berita lain tanpa kata itu."])
        if reason is not None:
            refused[word] = reason
    assert refused == {}


def test_ac2_unbacked_person_org_place_still_refused():
    gates = _gates()
    member = "Presiden meresmikan jalan tol baru dan Kejaksaan Agung menahan tersangka korupsi di Jawa Timur."
    assert gates.label_precheck("Peresmian tol baru oleh Jokowi", [member]) == "unsupported_name:jokowi"
    assert gates.label_precheck("Kejagung menahan tersangka korupsi", [member]) == "unsupported_name:kejagung"
    assert gates.label_precheck("Surabaya meresmikan jalan tol baru", [member]) == "unsupported_name:surabaya"
    # Title Case: every word is capitalised, a name must still be named by the members
    assert gates.label_precheck("Jokowi Resmikan Jalan Tol Baru", [member]) == "unsupported_name:jokowi"
    assert gates.label_precheck("Presiden Resmikan Jalan Tol Surabaya", [member]) == "unsupported_name:surabaya"


def test_ac3_unbacked_number_still_refused():
    gates = _gates()
    member = "DPR dan pemerintah menetapkan biaya haji 2027 turun, jemaah menanggung 52 persen."
    assert gates.label_precheck("DPR dan Pemerintah Tetapkan Biaya Haji 2027 Turun, Jemaah Tanggung 60 Persen",
                                [member]) == "unsupported_number:60"
    assert gates.label_precheck("Pengumuman seleksi CPNS 2026 dengan formasi 150 ribu",
                                ["Seleksi CPNS 2026 diumumkan dengan formasi 120 ribu."]).startswith(
        "unsupported_number:")
