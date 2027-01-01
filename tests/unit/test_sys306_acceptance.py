"""SYS-306 (#640) acceptance tests: search answer short linked paragraphs instead of bullets."""
from datetime import date

from newscrawler.core import web_copy as copy
from newscrawler.web import answer as a
from scripts.experiments import replay_rag_answers as replay

TODAY = date(2026, 12, 18)


def _hit(
    source="KONTAN",
    day=date(2026, 12, 17),
    title="Laba BNI Tumbuh di Kuartal III",
    text="Laba bersih BNI mencapai Rp16,3 triliun dengan NIM 4,2% menurut manajemen.",
    lead="",
):
    return {
        "source": source,
        "posted_date": day,
        "title": title,
        "text_content": text,
        "l1_text": lead,
    }


class TestAC1PromptParagraphRules:
    def test_prompt_uses_linked_paragraphs_and_150_word_limit_without_bullets(self):
        prompt = a.build_prompt("q", [_hit()], [], TODAY)
        assert "tanpa poin" in prompt
        assert "Total maks. 150 kata" in prompt
        assert "3 poin pendukung" not in prompt
        assert "poin diawali" not in prompt
        assert "Teks biasa: tanpa Markdown, tanpa tebal, tanpa poin." in prompt
        assert "Jawab dalam paragraf pendek, tanpa poin. Total maks. 150 kata." in prompt
        assert (
            "Paragraf 1: jawab langsung, lalu hubungkan fakta-faktanya: "
            "apa yang berubah, apa yang tetap, dan apa penyebabnya menurut sumber."
        ) in prompt
        assert (
            "Paragraf 2 hanya jika artikel menyebut dampak atau hal yang perlu dipantau. "
            "Jika tidak, cukup satu paragraf."
        ) in prompt
        assert (
            "Istilah teknis (mis. NIM, CoF) boleh dijelaskan singkat dalam kurung, tanpa angka."
        ) in prompt
        assert (
            "Jika artikel membahas lebih dari satu peristiwa, sebut tiap peristiwa dalam satu kalimat."
        ) in prompt


class TestAC2PromptGuardrailsPreserved:
    def test_prompt_retains_not_enough_exact_numbers_causal_and_no_number_term_rules(self):
        prompt = a.build_prompt("q", [_hit()], [], TODAY)
        assert f'tulis persis: "{copy.NOT_ENOUGH}"' in prompt
        assert "Salin angka persis" in prompt
        assert "Sebab-akibat hanya jika artikel menyatakannya" in prompt
        assert "tanpa angka" in prompt


class TestAC3ParseTwoParagraphsAndCitations:
    def test_parse_two_paragraphs_returns_two_p_blocks_and_cited_1_2(self):
        reply = (
            "BNI mencatat kenaikan laba karena biaya dana mulai turun menurut manajemen [1].\n\n"
            "Ke depan, pasar memantau kualitas kredit di segmen korporasi [2]."
        )
        blocks = a.parse(a.clean(reply), 2)
        assert [b.kind for b in blocks] == ["p", "p"]
        assert a.cited(blocks) == [1, 2]


class TestReplayHelperSYS306:
    def test_bni_question_is_in_replay_questions(self):
        queries = [q["query"] for q in replay.QUESTIONS]
        assert "Ada apa dengan bank BNI?" in queries

    def test_replay_check_allows_150_words_and_fails_151_words(self):
        sources = [{"n": 1}]
        words_150 = " ".join(["kata"] * 150) + " [1]"
        words_151 = " ".join(["kata"] * 151) + " [1]"
        res_150 = replay.check({"answer": words_150, "sources": sources})
        res_151 = replay.check({"answer": words_151, "sources": sources})
        assert res_150["words"] == 150
        assert res_150["problems"] == []
        assert res_151["words"] == 151
        assert any("151 words" in p for p in res_151["problems"])

    def test_replay_check_fails_any_bullet_line(self):
        sources = [{"n": 1}]
        bulletted = "BNI mencatat kinerja stabil [1].\n- Laba naik [1]"
        res = replay.check({"answer": bulletted, "sources": sources})
        assert any("bullet" in p.lower() for p in res["problems"])
