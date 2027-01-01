"""Newsletter audience relevance and syndicated PR/noise filter (SYS-308)."""
import re

from newscrawler.core.constants import (
    NEWSLETTER_SECONDARY_MIN_PORTALS,
    NEWSLETTER_SECONDARY_UNANCHORED_MIN_PORTALS,
    NEWSLETTER_SEKILAS_MIN_PORTALS,
)

EDITION_TOPICS_CORE = frozenset({
    "markets",
    "macro_policy",
    "corporate",
    "commodities_energy",
    "consumer",
    "politics_government",
    "international",
    "tech_science",
})

EDITION_TOPICS_SECONDARY = frozenset({
    "law_crime",
    "disaster_accident",
    "health_education",
    "other_news",
})

SECONDARY_MIN_PORTALS = NEWSLETTER_SECONDARY_MIN_PORTALS
SECONDARY_UNANCHORED_MIN_PORTALS = NEWSLETTER_SECONDARY_UNANCHORED_MIN_PORTALS
SEKILAS_MIN_PORTALS = NEWSLETTER_SEKILAS_MIN_PORTALS

_PR_FLUFF_RE = re.compile(
    r"(?:"
    r"\b(?:csi|customer\s+satisfaction\s+index|survei\s+kepuasan\s+pelanggan|"
    r"indeks\s+kepuasan\s+pelanggan|net\s+promoter\s+score|nps)\b"
    r"|\bkategori\s+sangat\s+puas\b"
    r"|\b(?:raih|meraih|borong|memborong|sabet|menyabet|terima|menerima|"
    r"dinobatkan|anugerahi)\b.{0,50}\b(?:penghargaan|award|awards|trofi|"
    r"predikat|gelar|sertifikat|apresiasi)\b"
    r"|\b(?:most\s+trusted|best\s+bank|best\s+company|top\s+brand|top\s+corporate|"
    r"corporate\s+image|brand\s+award|csr\s+award|esg\s+award|bumn\s+award|"
    r"infobank\s+award)\b"
    r"|\b(?:gelar|menggelar|adakan|mengadakan|salurkan|menyalurkan)\b.{0,40}"
    r"\b(?:csr|tanggung\s+jawab\s+sosial|bakti\s+sosial|santunan|"
    r"buka\s+bersama|donor\s+darah|penanaman\s+pohon)\b"
    r")",
    re.IGNORECASE,
)

_MATERIAL_BUSINESS_RE = re.compile(
    r"(?:"
    r"\b(?:pendapatan|laba\s+bersih|rugi\s+bersih|omzet|dividen|akuisisi|merger|"
    r"ipo|capex|belanja\s+modal|investasi\s+rp|nilai\s+transaksi|obligasi|"
    r"right\s+issue|sanksi|denda|pencabutan\s+izin|ojk|bei|kpbu|phk|pailit|gugatan)\b"
    r"|\brp\s*\d[\d.,]*\s*(?:miliar|triliun)\b"
    r"|\bus\$\s*\d[\d.,]*\s*(?:juta|miliar)\b"
    r")",
    re.IGNORECASE,
)

_NATIONAL_ANCHOR_RE = re.compile(
    r"\b(?:"
    r"presiden|wapres|prabowo|mpr|dpr|dpd|kpk|kejagung|kejaksaan\s+agung|"
    r"polri|kapolri|mabes\s+polri|bareskrim|densus\s*88|bnn|"
    r"mahkamah\s+agung|mahkamah\s+konstitusi|kementerian|menteri|"
    r"menkeu|menag|menkes|mendikdasmen|mendikti|kemenkes|kemenag|"
    r"kemendikbud|kemensos|kemnaker|bmkg|bnpb|basarnas|lpdp|bpjs|"
    r"ojk|bank\s+indonesia|nasional|se-indonesia"
    r")\b",
    re.IGNORECASE,
)


def _story_text(story) -> str:
    if story is None:
        return ""
    if isinstance(story, str):
        return story
    if hasattr(story, "cluster"):
        story = story.cluster
    parts = []
    headline = getattr(story, "headline", None)
    if headline:
        parts.append(headline)
    summary = getattr(story, "summary", story)
    for attr in ("judul", "inti", "sekilas"):
        val = getattr(summary, attr, None)
        if val:
            parts.append(val)
    return " ".join(parts)


def is_pr_fluff(story) -> bool:
    text = _story_text(story)
    if not text:
        return False
    if _MATERIAL_BUSINESS_RE.search(text):
        return False
    return bool(_PR_FLUFF_RE.search(text))


def has_national_anchor(story) -> bool:
    text = _story_text(story)
    return bool(text and _NATIONAL_ANCHOR_RE.search(text))


def edition_eligible(candidate, *, for_sekilas: bool = False) -> bool:
    cluster = getattr(candidate, "cluster", candidate)
    if is_pr_fluff(cluster):
        return False
    topic = getattr(candidate, "topic", "")
    portals = getattr(candidate, "portals", 0)
    if topic in EDITION_TOPICS_CORE:
        if for_sekilas and not getattr(candidate, "guaranteed", False) and portals < SEKILAS_MIN_PORTALS:
            return False
        return True
    if topic in EDITION_TOPICS_SECONDARY:
        if portals < SECONDARY_MIN_PORTALS:
            return False
        if portals < SECONDARY_UNANCHORED_MIN_PORTALS and not has_national_anchor(cluster):
            return False
        return True
    return True
