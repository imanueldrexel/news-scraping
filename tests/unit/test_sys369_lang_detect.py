"""SYS-369 (#771): telling an Indonesian question that names something in English from an English one."""
import pytest

from newscrawler.web import glossary


@pytest.mark.parametrize("question", [
    "Dampak kebijakan The Fed",
    "dampak kebijakan the fed",
    "Keputusan suku bunga The Fed terbaru",
    "Harga saham Bank of America naik",
    "harga saham bank of america",
    "Nasib Bank of China",
    "Profil CEO The Boring Company",
    "Profil The Bank of America",
    "Nasib Will Smith",
    "Bank of China",
    "The Boring Company",
    "Saham The Walt Disney Company anjlok",
])
def test_an_indonesian_question_naming_an_english_name_is_not_translated(question):
    assert glossary.translate(question) is None
    assert glossary.with_indonesian(question) == question


@pytest.mark.parametrize("question,word", [
    ("What is the government's plan for fuel subsidies?", "subsidi"),
    ("Why is the rupiah weakening?", "rupiah"),
    ("What happened to nickel exports?", "nikel"),
    ("How will the new tariffs affect exports to the US?", "tarif"),
    ("What is the impact of The Fed on the rupiah?", "rupiah"),
    ("fuel subsidy plan for 2027", "subsidi"),
    ("Impact of the new tariffs", "tarif"),
    ("The impact of the new tariffs", "tarif"),
])
def test_an_english_question_is_translated(question, word):
    assert word in glossary.translate(question).split()
