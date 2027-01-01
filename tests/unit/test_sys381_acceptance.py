"""SYS-381 (#781): the Story Fingerprint touch hint says what a tap opens there.

AC1  An event page, in both languages: the touch hint says an outlet name opens details and names no keyboard key.
AC2  The story-flow page keeps its touch hint, word for word.
Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
import re

import pytest

from tests.unit.test_sys368_acceptance import EV_LONG, _get, _text, _tree, _walk, world  # noqa: F401
from tests.unit.test_sys377_acceptance import _pages

OUTLET_NAME = {"id": r"nama (media|portal)", "en": r"outlet('s)? name"}
BEFORE = {"id": "Ketuk salah satu item untuk membuka detailnya.", "en": "Tap an item to open its details."}


def _touch_hints(html):
    return [_text(n) for n in _walk(_tree(html)) if "hint-touch" in n["attrs"].get("class", "").split()]


@pytest.mark.parametrize("lang", ["id", "en"])
@pytest.mark.parametrize("hx", [False, True])
def test_ac1_the_event_page_touch_hint_names_the_outlet_name(world, lang, hx):
    hints = _touch_hints(_get(world, f"/peristiwa/{EV_LONG}/spektrum", lang, hx=hx))
    assert len(hints) == 1, hints
    assert re.search(OUTLET_NAME[lang], hints[0], re.I) and "detail" in hints[0].lower(), hints
    assert not re.search(r"\b(enter|esc|escape|tab|keyboard)\b", hints[0], re.I)


@pytest.mark.parametrize("lang", ["id", "en"])
def test_ac2_the_story_flow_touch_hint_is_unchanged(world, monkeypatch, lang):
    assert _touch_hints(_pages(world, monkeypatch, lang)["alur"]) == [BEFORE[lang]]
