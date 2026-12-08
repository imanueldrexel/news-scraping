"""SYS-209 (#474): a returning story that reports a new event (no new number) is shown."""
import subprocess
import sys

from tests.unit.test_sys89_acceptance import (D1, D2, DAY1, DENSUS, _day2, _edition, _previous, _sekilas, _tops)

TERSANGKA = ("Densus 88 tetapkan tiga terduga teroris Surakarta sebagai tersangka",
             "Detasemen Khusus 88 menetapkan tiga terduga teroris jaringan Jamaah Islamiyah di Surakarta sebagai tersangka.",
             "Densus 88 menetapkan tiga terduga teroris Surakarta sebagai tersangka.")


def test_ac1_a_new_event_without_a_new_number_is_shown():
    edition = _edition(_day2(densus=TERSANGKA), D2, previous=_previous())
    assert TERSANGKA[0] in _tops(edition.markdown) or any("tersangka" in s for s in _sekilas(edition.markdown))


def test_ac2_sys89_acceptance_still_passes():
    out = subprocess.run([sys.executable, "-m", "pytest", "tests/unit/test_sys89_acceptance.py", "-q", "-p",
                          "no:cacheprovider"], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout[-800:]
