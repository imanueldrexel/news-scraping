"""[#787] SYS-382 AC4: nested HTML entities in a feed title are decoded, stay escaped, and are public-safe checked."""
import html

import pytest

from newscrawler.core import newsletter_copy as nc
from newscrawler.core import public_safe
from tests.unit.test_sys382_acceptance import FULL, WORDS, _link, _look, _rows, _text, make, world  # noqa: F401


def _row(world, stored, query=FULL):
    world.db.fast("DETIK", _link("DETIK"), stored)
    response = _look(world, query)
    return response.text, _text(_rows(response.text)[0])


@pytest.mark.parametrize("stored,shown", [
    ("Zulfa Gerbang &amp;amp; Pelabuhan Sorong", "Zulfa Gerbang & Pelabuhan Sorong"),
    ("Zulfa&amp;#039;s Gerbang Pelabuhan Sorong", "Zulfa's Gerbang Pelabuhan Sorong"),
    ("Zulfa Gerbang&amp;nbsp;Pelabuhan Sorong", "Zulfa Gerbang Pelabuhan Sorong"),
    ("Zulfa Gerbang &amp;amp;quot;Pelabuhan&amp;amp;quot; Sorong", 'Zulfa Gerbang "Pelabuhan" Sorong'),
])
def test_nested_entities_render_decoded(world, stored, shown):  # noqa: F811
    markup, text = _row(world, stored)
    assert shown in text, text
    assert not [left for left in ("&amp;amp;", "&amp;#039;", "&amp;nbsp;", "&amp;quot;") if left in markup]


def test_a_double_encoded_script_stays_escaped(world):  # noqa: F811
    markup, text = _row(world, "Zulfa Gerbang Pelabuhan Sorong &amp;lt;script&amp;gt;alert(1)&amp;lt;/script&amp;gt;")
    assert "<script>alert(1)" not in markup and "&lt;script&gt;alert(1)&lt;/script&gt;" in markup
    assert "<script>alert(1)</script>" in text


def test_public_safe_reads_the_fully_decoded_title(world):  # noqa: F811
    stored = "IHSG Gerbang Sorong Pelabuhan Zulfa Ditutup di &amp;#55;&amp;#46;500"
    _markup, text = _row(world, stored, "ihsg " + WORDS)
    decoded = html.unescape(html.unescape(stored))
    assert public_safe.link_card_headline(decoded, nc.outlet("DETIK")) in text and "7.500" not in text
