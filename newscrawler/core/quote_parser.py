"""SYS-335 (#699, ADR-049): Deterministic Indonesian quote-attribution parser ($0/day LLM cost).

Handles:
- Direct quotes ("...", “...”) and indirect reported speech across Indonesian reporting verbs
  (ujar, kata, tegas, ungkap, bantah, jelas, aku, sebut, tutur, tambah, terang).
- Explicit named speaker attribution matched against clean PERSON entity candidates.
- Strict abstention (`speaker_entity_id = None`) on unresolved pronouns (ia, dia, beliau, pihaknya,
  mereka, dirinya, ujarnya, katanya, tegasnya, etc.).
- Former-officer guard (`is_former_speaker = True`) from local title context or affiliation metadata.
- Normalized 5-gram deduplication within an `event_id` so echoed wire/press quotes collapse to 1 canonical quote.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
import hashlib
import re
from typing import Dict, List, Optional, Sequence, Set, Tuple

from newscrawler.core.clean_graph import is_clean_node, load_credited_source_names
from newscrawler.core.person_affiliations import is_former_role

# Canonical verb stem normalization
_VERB_TO_STEM: Dict[str, str] = {
    "ujar": "ujar",
    "ujarnya": "ujar",
    "kata": "kata",
    "katanya": "kata",
    "mengatakan": "kata",
    "dikatakan": "kata",
    "tegas": "tegas",
    "tegasnya": "tegas",
    "menegaskan": "tegas",
    "ditegaskan": "tegas",
    "ungkap": "ungkap",
    "ungkapnya": "ungkap",
    "mengungkap": "ungkap",
    "mengungkapkan": "ungkap",
    "diungkapkan": "ungkap",
    "bantah": "bantah",
    "bantahnya": "bantah",
    "membantah": "bantah",
    "dibantah": "bantah",
    "jelas": "jelas",
    "jelasnya": "jelas",
    "menjelaskan": "jelas",
    "dijelaskan": "jelas",
    "aku": "aku",
    "akunya": "aku",
    "mengaku": "aku",
    "mengakui": "aku",
    "sebut": "sebut",
    "sebutnya": "sebut",
    "menyebut": "sebut",
    "menyebutkan": "sebut",
    "tutur": "tutur",
    "tuturnya": "tutur",
    "menuturkan": "tutur",
    "tambah": "tambah",
    "tambahnya": "tambah",
    "menambahkan": "tambah",
    "terang": "terang",
    "terangnya": "terang",
    "menerangkan": "terang",
    "ucap": "ucap",
    "ucapnya": "ucap",
    "imbuh": "tambah",
    "imbuhnya": "tambah",
    "lanjut": "lanjut",
    "lanjutnya": "lanjut",
    "pungkas": "pungkas",
    "pungkasnya": "pungkas",
}

_PRONOUN_SUFFIX_VERBS: Set[str] = {
    v for v in _VERB_TO_STEM if v.endswith("nya")
}

UNRESOLVED_PRONOUNS: Set[str] = {
    "ia", "dia", "beliau", "pihaknya", "mereka", "dirinya", "saya", "kami", "kita",
}

# Direct quote spans: "..." or “...”
_DIRECT_QUOTE_RE = re.compile(
    r'["“]([^"”\n]{15,600})["”]',
)

# Post-quote attribution: immediately after closing quote, optional comma/space, then reporting verb + tail
_POST_QUOTE_VERB_RE = re.compile(
    r"^\s*,?\s*\b("
    r"ujarnya|ujar|katanya|kata|tegasnya|tegas|ungkapnya|ungkap|"
    r"bantahnya|bantah|jelasnya|jelas|akunya|aku|sebutnya|sebut|"
    r"tuturnya|tutur|tambahnya|tambah|terangnya|terang|ucapnya|ucap|"
    r"imbuhnya|imbuh|lanjutnya|lanjut|pungkasnya|pungkas"
    r")\b(?P<tail>[^.\n]{0,180})",
    re.IGNORECASE,
)

# Pre-quote attribution: before opening quote, `<subject> <verb>[:,]?`
_PRE_QUOTE_VERB_RE = re.compile(
    r"(?P<subj>[^.\n!?]{2,120}?)\b("
    r"mengatakan|menegaskan|mengungkapkan|mengungkap|membantah|menjelaskan|"
    r"mengaku|mengakui|menyebutkan|menyebut|menuturkan|menambahkan|menerangkan|"
    r"ujar|kata|tegas|ungkap|bantah"
    r")\b\s*[:,]?\s*$",
    re.IGNORECASE,
)

# Indirect speech pattern A: `<subject> <active_verb> [bahwa] <reported_clause>`
_INDIRECT_ACTIVE_RE = re.compile(
    r"(?P<subj>[^.\n!?]{2,110}?)\s+\b(?P<verb>"
    r"mengatakan|menegaskan|mengungkapkan|mengungkap|membantah|menjelaskan|"
    r"mengaku|mengakui|menyebutkan|menyebut|menuturkan|menambahkan|menerangkan"
    r")\b\s*(?:bahwa\s+)?(?P<clause>[^.\n!?]{20,400})",
    re.IGNORECASE,
)

# Indirect speech pattern B: `[Sementara itu,] kata/ujar/tegas <Speaker>, <reported_clause>`
_INDIRECT_POST_VERB_RE = re.compile(
    r"(?:^|,\s*)\b(?P<verb>kata|ujar|tegas|ungkap|bantah)\b\s+(?P<subj>[^,.\n!?]{2,90}?),\s*(?P<clause>[^.\n!?]{20,400})",
    re.IGNORECASE,
)

# Fast-path pre-filter for indirect patterns (exact union of both indirect verb lists)
_INDIRECT_VERB_HINT_RE = re.compile(
    r"\b(?:kata|ujar|tegas|ungkap|bantah|"
    r"mengatakan|menegaskan|mengungkapkan|mengungkap|membantah|menjelaskan|"
    r"mengaku|mengakui|menyebutkan|menyebut|menuturkan|menambahkan|menerangkan)\b",
    re.IGNORECASE,
)

_BOILERPLATE_LINE_RE = re.compile(
    r"^\s*(?:baca\s+juga|lihat\s+juga|simak\s+juga|saksikan|tonton|ikuti|advertisement|scroll\s+to)\b",
    re.IGNORECASE,
)

_WORD_RE = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class EntityCandidate:
    entity_id: int
    name: str
    entity_type: str = "PERSON"
    role_text: Optional[str] = None
    org_entity_id: Optional[int] = None
    is_former: bool = False


@dataclass(frozen=True)
class ArticleQuoteInput:
    sitemap_id: int
    event_id: Optional[int]
    text: str
    published_at: Optional[datetime]
    entities: Sequence[EntityCandidate]


@dataclass(frozen=True)
class ExtractedQuote:
    sitemap_id: int
    event_id: Optional[int]
    speaker_entity_id: Optional[int]
    speaker_org_id: Optional[int]
    is_former_speaker: bool
    quote_text: str
    quote_5gram_hash: str
    is_canonical_quote: bool
    quote_verb: str
    published_at: Optional[datetime]
    speaker_name: Optional[str] = None
    context_excerpt: str = ""
    abstention_reason: Optional[str] = None


def normalize_quote_tokens(text: str) -> List[str]:
    """Lowercase alphanumeric tokens for 5-gram shingling and hashing."""
    return _WORD_RE.findall((text or "").lower())


def compute_5gram_shingles(text: str) -> Set[Tuple[str, ...]]:
    """Return normalized 5-gram token tuples (or the full token tuple if < 5 words)."""
    tokens = normalize_quote_tokens(text)
    if not tokens:
        return set()
    if len(tokens) < 5:
        return {tuple(tokens)}
    return {tuple(tokens[i : i + 5]) for i in range(len(tokens) - 4)}


def compute_quote_5gram_hash(text: str) -> str:
    """Deterministic SHA-256 hex digest (24 chars) of a quote's normalized 5-gram signature."""
    tokens = normalize_quote_tokens(text)
    if not tokens:
        return hashlib.sha256(b"").hexdigest()[:24]
    if len(tokens) >= 5:
        # Use first 5-gram + full normalized core so distinct quotes in same article stay unique
        core = " ".join(tokens[:24])
    else:
        core = " ".join(tokens)
    return hashlib.sha256(core.encode("utf-8")).hexdigest()[:24]


def _clean_person_candidates(entities: Sequence[EntityCandidate]) -> List[EntityCandidate]:
    credited = load_credited_source_names()
    out: List[EntityCandidate] = []
    seen: Set[int] = set()
    for ent in entities:
        if ent.entity_id in seen:
            continue
        if ent.entity_type != "PERSON":
            continue
        if not is_clean_node(ent, credited_names=credited):
            continue
        if not ent.name or not ent.name.strip():
            continue
        seen.add(ent.entity_id)
        out.append(ent)
    # Prefer longer (more specific) names first when matching
    out.sort(key=lambda e: (-len(e.name.strip()), e.entity_id))
    return out


def _starts_with_pronoun(text: str) -> bool:
    tokens = _WORD_RE.findall((text or "").lower())
    if not tokens:
        return False
    return tokens[0] in UNRESOLVED_PRONOUNS


def _ends_with_pronoun(text: str) -> bool:
    tokens = _WORD_RE.findall((text or "").lower())
    if not tokens:
        return False
    # Check last 1-2 tokens (e.g., "Sementara itu ia", "Pihaknya", "Beliau")
    if tokens[-1] in UNRESOLVED_PRONOUNS:
        return True
    if len(tokens) >= 2 and tokens[-1] in {"pun", "juga", "turut", "kembali", "tetap", "masih", "sudah", "telah"}:
        return tokens[-2] in UNRESOLVED_PRONOUNS
    return False


def _match_speaker_in_window(
    window: str,
    candidates: Sequence[EntityCandidate],
    *,
    prefer_side: str,  # "start" (post-verb: ujar <Speaker>) or "end" (pre-verb: <Speaker> menegaskan)
) -> Optional[EntityCandidate]:
    """Match an explicit named PERSON entity in the tight attribution window."""
    if not window or not candidates:
        return None
    low = window.lower()
    matches: List[Tuple[int, int, int, EntityCandidate]] = []
    for cand in candidates:
        cname = " ".join(cand.name.strip().split())
        if not cname:
            continue
        # Full name match (word-bounded)
        cname_low = cname.lower()
        if cname_low in low:
            m = re.search(rf"\b{re.escape(cname_low)}\b", low)
            if m:
                pos = m.start() if prefer_side == "start" else (len(low) - m.end())
                matches.append((pos, -len(cname), cand.entity_id, cand))
                continue
        # Surname/last-token fallback ONLY for multi-word names >= 5 chars when unique in article
        parts = cname.split()
        if len(parts) >= 2 and len(parts[-1]) >= 5:
            last = parts[-1].lower()
            if last in low:
                same_last = sum(1 for c in candidates if c.name.strip().split()[-1].lower() == last)
                if same_last == 1:
                    m2 = re.search(rf"\b{re.escape(last)}\b", low)
                    if m2:
                        pos = m2.start() if prefer_side == "start" else (len(low) - m2.end())
                        matches.append((pos, -len(last), cand.entity_id, cand))

    if not matches:
        return None
    matches.sort(key=lambda x: (x[0], x[1], x[2]))
    best_pos, _, _, best_cand = matches[0]
    # Enforce tight distance to verb (within 75 chars)
    if best_pos > 75:
        return None
    # Guard against ambiguous multi-speaker coordination right next to verb (e.g. "A dan B mengatakan")
    if len(matches) >= 2 and abs(matches[0][0] - matches[1][0]) <= 12:
        return None
    return best_cand


def _split_sentences(paragraph: str) -> List[str]:
    # Split on sentence-ending punctuation outside quotes conservatively
    parts = re.split(r'(?<=[.!?])\s+(?=[A-Z"“])', paragraph.strip())
    return [p.strip() for p in parts if p.strip()]


def _format_context_excerpt(local_context: str, quote_text: str, max_chars: int = 800) -> str:
    """Return up to ~800 chars centered around the quote and its attribution verb so the speaker clause is never truncated."""
    flat = " ".join((local_context or "").split())
    if len(flat) <= max_chars:
        return flat
    q_clean = " ".join((quote_text or "").split())
    idx = flat.find(q_clean[:60]) if q_clean else -1
    if idx < 0:
        return flat[:max_chars]
    q_end = min(len(flat), idx + len(q_clean))
    # Keep up to 220 chars before quote and 280 chars after quote (where post-quote verb + speaker sit)
    start = max(0, idx - 220)
    end = min(len(flat), q_end + 280)
    if end - start > max_chars:
        # Preserve the tail (post-quote attribution) and the beginning of the quote
        start = max(0, end - max_chars)
    return flat[start:end]


_EMBEDDED_REQUEST_RE = re.compile(
    r"\b(?:meminta|menyuruh|mengajak|mempersilakan|mendesak|menuntut)\b",
    re.IGNORECASE,
)


def extract_article_quotes(article: ArticleQuoteInput) -> List[ExtractedQuote]:
    """Extract direct and indirect Indonesian quotes from an article at $0/day LLM cost."""
    text = (article.text or "").strip()
    if not text:
        return []

    candidates = _clean_person_candidates(article.entities)
    paragraphs = [p.strip() for p in re.split(r"\n+", text) if p.strip()]

    extracted: List[ExtractedQuote] = []
    seen_hashes: Set[str] = set()

    def _add_quote(
        quote_text: str,
        verb_raw: str,
        speaker: Optional[EntityCandidate],
        local_context: str,
        *,
        min_words: int = 3,
        abstention_reason: Optional[str] = None,
    ) -> None:
        cleaned = " ".join(quote_text.split()).strip(" ,;:-")
        tokens = normalize_quote_tokens(cleaned)
        if len(cleaned) < 15 or len(tokens) < min_words:
            return
        qhash = compute_quote_5gram_hash(cleaned)
        if qhash in seen_hashes:
            return
        seen_hashes.add(qhash)

        stem = _VERB_TO_STEM.get(verb_raw.lower(), verb_raw.lower())
        former = False
        if speaker is not None:
            former = bool(speaker.is_former or is_former_role(speaker.role_text) or is_former_role(local_context))
        elif is_former_role(local_context):
            former = True

        extracted.append(
            ExtractedQuote(
                sitemap_id=article.sitemap_id,
                event_id=article.event_id,
                speaker_entity_id=speaker.entity_id if speaker is not None else None,
                speaker_org_id=speaker.org_entity_id if speaker is not None else None,
                is_former_speaker=former,
                quote_text=cleaned[:600],
                quote_5gram_hash=qhash,
                is_canonical_quote=True,
                quote_verb=stem,
                published_at=article.published_at,
                speaker_name=speaker.name if speaker is not None else None,
                context_excerpt=_format_context_excerpt(local_context, cleaned, max_chars=800),
                abstention_reason=None if speaker is not None else abstention_reason,
            )
        )

    for para in paragraphs:
        if _BOILERPLATE_LINE_RE.match(para):
            continue

        direct_spans: List[Tuple[int, int]] = []
        # 1. Direct quotes ("..." / “...”)
        for dm in _DIRECT_QUOTE_RE.finditer(para):
            qbody = dm.group(1).strip()
            direct_spans.append((dm.start(), dm.end()))
            after = para[dm.end() :]
            before = para[: dm.start()]

            post_m = _POST_QUOTE_VERB_RE.match(after)
            if post_m:
                verb_raw = post_m.group(1)
                tail = post_m.group("tail") or ""
                if verb_raw.lower() in _PRONOUN_SUFFIX_VERBS or _starts_with_pronoun(tail):
                    _add_quote(qbody, verb_raw, None, para, abstention_reason="pronoun")
                else:
                    speaker = _match_speaker_in_window(tail, candidates, prefer_side="start")
                    _add_quote(
                        qbody,
                        verb_raw,
                        speaker,
                        para,
                        abstention_reason=None if speaker is not None else "unlinked_named_speaker",
                    )
                continue

            pre_m = _PRE_QUOTE_VERB_RE.search(before)
            if pre_m:
                subj = pre_m.group("subj") or ""
                verb_raw = pre_m.group(2)
                if verb_raw.lower() in _PRONOUN_SUFFIX_VERBS or _ends_with_pronoun(subj):
                    _add_quote(qbody, verb_raw, None, para, abstention_reason="pronoun")
                else:
                    speaker = _match_speaker_in_window(subj, candidates, prefer_side="end")
                    _add_quote(
                        qbody,
                        verb_raw,
                        speaker,
                        para,
                        abstention_reason=None if speaker is not None else "unlinked_named_speaker",
                    )
                continue

        # 2. Indirect / reported speech in sentences without direct quotes
        if direct_spans:
            continue

        for sent in _split_sentences(para):
            if not _INDIRECT_VERB_HINT_RE.search(sent):
                continue
            # Pattern B: `[Sementara itu,] kata/ujar/tegas <Speaker>, <clause>`
            pm = _INDIRECT_POST_VERB_RE.search(sent)
            if pm:
                verb_raw = pm.group("verb")
                subj = pm.group("subj") or ""
                clause = pm.group("clause") or ""
                if _starts_with_pronoun(subj):
                    _add_quote(clause, verb_raw, None, sent, min_words=4, abstention_reason="pronoun")
                    continue
                speaker = _match_speaker_in_window(subj, candidates, prefer_side="start")
                if speaker is not None:
                    _add_quote(clause, verb_raw, speaker, sent, min_words=4)
                    continue

            # Pattern A: `<Subject> <active_verb> [bahwa] <clause>`
            am = _INDIRECT_ACTIVE_RE.search(sent)
            if am:
                subj = am.group("subj") or ""
                verb_raw = am.group("verb")
                clause = am.group("clause") or ""
                if _EMBEDDED_REQUEST_RE.search(subj):
                    continue
                if _ends_with_pronoun(subj):
                    _add_quote(clause, verb_raw, None, sent, min_words=4, abstention_reason="pronoun")
                    continue
                speaker = _match_speaker_in_window(subj, candidates, prefer_side="end")
                if speaker is not None:
                    _add_quote(clause, verb_raw, speaker, sent, min_words=4)

    return extracted


def deduplicate_event_quotes(quotes: Sequence[ExtractedQuote]) -> List[ExtractedQuote]:
    """Collapse duplicate 5-gram quotes within each `event_id` to 1 canonical quote.

    Quotes with `event_id IS NULL` remain canonical (`is_canonical_quote = True`).
    Deterministic ordering: earliest `(published_at, sitemap_id, quote_5gram_hash)` wins.
    """
    indexed = list(enumerate(quotes))

    def _sort_key(item: Tuple[int, ExtractedQuote]) -> Tuple[int, float, int, str, int]:
        idx, q = item
        ts = q.published_at.timestamp() if q.published_at is not None else float("inf")
        return (0 if q.event_id is not None else 1, ts, q.sitemap_id, q.quote_5gram_hash, idx)

    seen_shingles_by_event: Dict[int, Set[Tuple[str, ...]]] = {}
    out: List[Optional[ExtractedQuote]] = [None] * len(quotes)

    for orig_idx, q in sorted(indexed, key=_sort_key):
        if q.event_id is None:
            out[orig_idx] = replace(q, is_canonical_quote=True)
            continue
        shingles = compute_5gram_shingles(q.quote_text)
        seen = seen_shingles_by_event.setdefault(q.event_id, set())
        if shingles and any(s in seen for s in shingles):
            out[orig_idx] = replace(q, is_canonical_quote=False)
        else:
            seen.update(shingles)
            out[orig_idx] = replace(q, is_canonical_quote=True)

    return [q for q in out if q is not None]
