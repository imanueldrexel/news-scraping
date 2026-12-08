"""SYS-274 (#581): a mid-sentence proper name absent from every member is refused, even one letter off a member root."""
from newscrawler.core import moment_label


def test_ac1_absent_mid_sentence_name_one_leading_letter_off_is_refused():
    cases = [
        ("Peresmian tol baru oleh Sandi", "Andi menghadiri peresmian jalan tol baru.", "sandi"),
        ("Tarif jalan tol dibahas Catur", "Pemerintah mengatur tarif jalan tol baru.", "catur"),
        ("Bantuan sosial disalurkan Rahmad", "Ahmad menyalurkan bantuan sosial kepada warga.", "rahmad"),
    ]
    got = [moment_label.precheck(label, [member]) for label, member, _ in cases]
    assert got == ["unsupported_name:%s" % name for _, _, name in cases]


def test_ac2_sentence_opening_inflection_and_sys261_labels_still_pass():
    assert moment_label.precheck("Peresmian jalan tol baru", ["Presiden meresmikan jalan tol baru."]) is None
    member = (
        "Presiden meresmikan jalan tol baru di Jawa Timur dan proyeksi biaya pembangunan "
        "diproyeksikan mencapai 50.000 miliar rupiah dengan panjang 52 kilometer."
    )
    assert moment_label.precheck("Proyeksi biaya jalan tol Jawa Timur 50,000 miliar", [member]) is None
    assert moment_label.precheck("Presiden resmikan jalan tol 52 kilometer di Jawa Timur",
                                 [member, "Jalan tol baru sepanjang 52 kilometer resmi beroperasi."]) is None
