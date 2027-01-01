"""SYS-371 (#770): the /entitas default tab honours the Tokoh chip.

AC1  `/entitas?jenis=PERSON`: no organisation is listed while the Tokoh chip is pressed.
AC2  `/entitas` with no `jenis`: the listed-issuer directory is shown.
Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
import re

import pytest

from tests.unit.test_sys367_acceptance import _get, world  # noqa: F401

PRESSED = r'value="PERSON"[^>]*aria-pressed="true"'
ISSUER = 'href="/entitas/103"'          # an ORGANIZATION (a listed issuer)


@pytest.mark.parametrize("lang", ["id", "en"])
@pytest.mark.parametrize("hx", [False, True])
def test_ac1_no_organisation_is_listed_while_tokoh_is_pressed(world, lang, hx):
    html = _get(world, "/entitas?jenis=PERSON", lang, hx=hx)
    assert not (re.search(PRESSED, html) and ISSUER in html)


@pytest.mark.parametrize("lang", ["id", "en"])
@pytest.mark.parametrize("hx", [False, True])
def test_ac2_the_directory_is_shown_without_a_kind(world, lang, hx):
    html = _get(world, "/entitas", lang, hx=hx)
    assert 'id="tab-panel-emiten"' in html and ISSUER in html
