"""Well-known abbreviations, spelled out before a question is embedded (SYS-207).

MiniLM does not read "BI" as Bank Indonesia: the on-topic paragraphs of "keputusan BI" scored 0.43-0.53, under the
relevance floor, and the long form got 3 of 3. Only the text sent to the embedding is expanded; the keyword query
and the question the reader sees stay as typed."""
import re

LONG_FORMS = {
    "BI": "Bank Indonesia",
    "OJK": "Otoritas Jasa Keuangan",
    "KPK": "Komisi Pemberantasan Korupsi",
    "IHSG": "Indeks Harga Saham Gabungan",
}
# Upper case and a whole word: "bisnis", "BIAYA" and "XKPK" are not the abbreviation. Kept beside its long form, not
# replaced by it: replacing pulled in off-topic cards for "Apa yang dilakukan BI?" (EXPERIMENTS.md 2026-11-15).
_ABBREVIATION = re.compile(r"(?<![\w-])(" + "|".join(LONG_FORMS) + r")(?![\w-])")


def expand(text: str) -> str:
    """`text` with each listed abbreviation followed by its long form: "BI" -> "BI Bank Indonesia"."""
    return _ABBREVIATION.sub(lambda m: f"{m.group(1)} {LONG_FORMS[m.group(1)]}", text)
