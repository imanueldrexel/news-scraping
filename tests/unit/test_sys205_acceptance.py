"""SYS-205 (#463): colloquial openers keep the thread on the follow-up fallback path (SYS-144, ADR-032)."""
import pytest

from newscrawler.web import followup as f

GOLD = ["Berapa harga emas Antam hari ini?"]
ADDED = ["sudah", "udah", "dah", "bener", "beneran", "serius", "emangnya"]


@pytest.mark.parametrize("word", ADDED)
def test_ac1_an_added_opener_keeps_the_thread_on_the_fallback(word):
    question = f"{word.capitalize()} harganya turun?"
    assert f.resolve(question, GOLD, None).how == f.FALLBACK_THREAD


def test_ac1_a_common_noun_subject_still_goes_alone():
    assert f.resolve("Gula harganya naik?", GOLD, None).how == f.FALLBACK_OWN


# "sudah" is in STOPWORDS and "emangnya" ends in -nya, so `_opening_subject` already refuses both; only the other
# five depend on the set, and a mutant removing them one by one is killed.
@pytest.mark.parametrize("word", ["udah", "dah", "bener", "beneran", "serius"])
def test_ac2_a_mutant_without_the_word_is_killed(word, monkeypatch):
    assert word in f._SHARED_OPENERS
    monkeypatch.setattr(f, "_SHARED_OPENERS", f._SHARED_OPENERS - {word})
    # AC1's assertion fails on the mutant: the question is read as its own subject
    assert f.resolve(f"{word.capitalize()} harganya turun?", GOLD, None).how == f.FALLBACK_OWN


def test_ac2_a_mutant_without_any_added_word_is_killed(monkeypatch):
    assert set(ADDED) <= f._SHARED_OPENERS
    monkeypatch.setattr(f, "_SHARED_OPENERS", f._SHARED_OPENERS - set(ADDED))
    assert [f.resolve(f"{w.capitalize()} harganya turun?", GOLD, None).how for w in ADDED].count(f.FALLBACK_OWN) == 5
