"""SYS-217 (#486) acceptance: the Attorney General's office holds seized stakes for the state, so it is a
custodian even when the issuer flags it CONTROLLER; other government holders keep the kind the file gives."""
import pytest

from newscrawler.core.ksei_ownership import holder_kind

KEJAKSAAN = ("JAKSA AGUNG MUDA BIDANG TINDAK PIDANA KHUSUS KEJAKSAAN REPUBLIK INDONESIA "
             "KEJAKSAAN REPUBLIK INDONESIA")


def test_ac1_the_kejaksaan_holder_flagged_controller_is_a_custodian():
    assert holder_kind(KEJAKSAAN, "CONTROLLER") == "custodian"


@pytest.mark.parametrize("name,flag,kind", [
    ("GOVERNMENT OF NORWAY", None, "holder"),
    ("DANANTARA ASSET MANAGEMENT", "CONTROLLER", "controller"),
    ("PERUSAHAAN PERSEROAN (PERSERO) PT ASABRI", "AFFILIATE OF THE CONTROLLER", "affiliate"),
])
def test_ac2_other_government_holders_keep_the_kind_the_file_gives(name, flag, kind):
    assert holder_kind(name, flag) == kind
