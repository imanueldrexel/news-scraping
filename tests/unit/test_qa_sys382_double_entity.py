"""[QA] SYS-382 AC4: a fast-feed title stored double-encoded (DETIK) is shown decoded."""
import pytest

from tests.unit.test_sys382_acceptance import FULL, _link, _look, _rows, _text, make, world  # noqa: F401


@pytest.mark.parametrize("stored", [
    "Zulfa Gerbang &amp; Pelabuhan Sorong",          # control: single-encoded, passes at 922908c
    "Zulfa Gerbang &amp;amp; Pelabuhan Sorong",      # DETIK's form, fails at 922908c
])
def test_qa_ac4_fast_feed_title_is_decoded(world, stored):  # noqa: F811
    world.db.fast("DETIK", _link("DETIK"), stored)
    shown = _text(_rows(_look(world, FULL).text)[0])
    assert "Zulfa Gerbang & Pelabuhan Sorong" in shown, shown
