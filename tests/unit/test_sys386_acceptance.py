"""SYS-386 (#788): the English edition refused because Indonesian thousands points were copied.

AC1  The first prompt says how Indonesian separators are written in English.
AC2  The retry after a refused figure gives the English spelling.
AC3  A translator that repeats the mistake is refused after 2 calls and leaves no file.
AC4  The number check, unchanged, on the ticket's positive and negative pairs.
No real model, database or network is touched.
Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
import json
from datetime import date

import pytest

from newscrawler.core import english_edition
from newscrawler.core.source_check import unsupported_english_number

DAY = date(2026, 12, 28)


@pytest.fixture(autouse=True)
def _private(monkeypatch):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")


class _Model:
    name = "fake-model"

    def __init__(self, *texts):
        self.texts = list(texts)
        self.prompts = []

    def summarize(self, prompt):
        self.prompts.append(prompt)
        text = self.texts[min(len(self.prompts), len(self.texts)) - 1]
        return json.dumps({"t": [text]})


def _write(tmp_path, source, model):
    json_path = tmp_path / "2026-12-28-edition.json"
    json_path.write_text(json.dumps({"sixty_seconds": [source]}), encoding="utf-8")
    english_edition.write(str(json_path), str(tmp_path / "2026-12-28-en.json"), model, DAY)


# ── AC1 ─────────────────────────────────────────────────────────────────────

def test_ac1_first_prompt_states_how_indonesian_separators_are_written(tmp_path):
    model = _Model("Stocks rose.")
    _write(tmp_path, "Saham naik.", model)
    assert len(model.prompts) == 1
    rules = model.prompts[0].rsplit("\n", 1)[0]          # without the payload line
    assert "thousands point becomes a comma" in rules
    assert '"Rp11.608 triliun"' in rules and '"Rp11,608 trillion"' in rules
    assert "decimal comma becomes a point" in rules
    assert '"29,9%"' in rules and '"29.9%"' in rules
    assert '"1.250,50"' in rules and '"1,250.50"' in rules
    assert "year such as 2026 gets no separator" in rules
    for rule in ("miliar is billion", "triliun is trillion", "juta is million", "ribu is thousand"):
        assert rule in rules, rule


# ── AC2 ─────────────────────────────────────────────────────────────────────

def test_ac2_retry_gives_the_english_spelling_and_the_second_answer_is_published(tmp_path):
    model = _Model("Rp9.835 trillion", "Rp9,835 trillion")
    _write(tmp_path, "Rp9.835 triliun", model)
    assert len(model.prompts) == 2
    assert "9,835 trillion" not in model.prompts[0]
    assert "9,835 trillion" in model.prompts[1]
    english = json.loads((tmp_path / "2026-12-28-en.json").read_text(encoding="utf-8"))
    assert english["sixty_seconds"] == ["Rp9,835 trillion"]


# ── AC3 ─────────────────────────────────────────────────────────────────────

def test_ac3_a_repeated_mistake_is_refused_after_two_calls_and_leaves_no_file(tmp_path):
    model = _Model("11.608 trillion", "11.608 trillion")
    with pytest.raises(english_edition.EnglishEditionError):
        _write(tmp_path, "Rp11.608 triliun", model)
    assert len(model.prompts) == 2
    assert [p.name for p in tmp_path.iterdir()] == ["2026-12-28-edition.json"]


# ── AC4 ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,source", [
    ("Rp11,608 trillion", "Rp11.608 triliun"),
    ("29.9%", "29,9%"),
    ("3.5 trillion", "3,5 triliun"),
    ("3.5 billion", "3,5 miliar"),
    ("1,250.50", "1.250,50"),
    ("in 2026", "tahun 2026"),
])
def test_ac4_a_correctly_written_figure_passes(text, source):
    assert unsupported_english_number(text, source) is None


@pytest.mark.parametrize("text,source,wrong", [
    ("11.608 trillion", "Rp11.608 triliun", "11.608 trillion"),
    ("Rp11,608 billion", "Rp11.608 triliun", "11,608 billion"),
    ("35 billion", "3,5 miliar", "35 billion"),
    ("299%", "29,9%", "299"),
    ("in 2027", "tahun 2026", "2027"),
])
def test_ac4_a_wrong_figure_is_returned(text, source, wrong):
    assert unsupported_english_number(text, source) == wrong
