"""SYS-387 (#789): the retry hint of the English edition calls only a thousands point a comma.

AC1  A time "16.00" and a version "4.0" are not respelled as "16,00" and "4,0" in the second prompt.
AC2  The second prompt still gives "Rp9,835 trillion".
No real model, database or network is touched.
"""
import json
from datetime import date

import pytest

from newscrawler.core import english_edition

SOURCE = "Industri 4.0: Rp9.835 triliun pukul 16.00 WIB"


class _Model:
    name = "fake-model"

    def __init__(self, *texts):
        self.texts = list(texts)
        self.prompts = []

    def summarize(self, prompt):
        self.prompts.append(prompt)
        return json.dumps({"t": [self.texts[min(len(self.prompts), len(self.texts)) - 1]]})


@pytest.fixture
def second_prompt(monkeypatch):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")
    model = _Model("Industry 4.0: Rp9.835 trillion at 16.00 WIB", "Industry 4.0: Rp9,835 trillion at 16.00 WIB")
    english_edition.translate({"sixty_seconds": [SOURCE]}, model, date(2026, 12, 28))
    assert len(model.prompts) == 2
    return model.prompts[1]


def test_ac1_a_time_and_a_version_point_are_not_called_commas(second_prompt):
    assert "16,00" not in second_prompt
    assert "4,0" not in second_prompt


def test_ac2_the_thousands_point_is_still_respelled(second_prompt):
    assert "Rp9,835 trillion" in second_prompt
