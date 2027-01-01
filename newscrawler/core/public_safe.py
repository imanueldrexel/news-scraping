"""SYS-348 (#721): public-safe export mode (NusaRadar Phase 1, ADR-037 D1).

Everything a stranger can read -- the web pages, the email, the teasers, the PDF and the
exported edition files -- is scrubbed of benchmark / FX / gold / oil figures. A benchmark-wrap
story or quick hit is reduced to a clean link card: a headline stub (no figure), its outlet and
its link (owner decision, Orca Item 117).

Flags (environment):
- NUSARADAR_PUBLIC_SAFE: ON unless it is "0".
- NUSARADAR_PRIVATE_PRICES=1 together with NUSARADAR_BIND_HOST on loopback: the owner's own
  private view; only then may a page say it is private (`noindex`).

This module is dependency-free on purpose: it must never import the market-strip or the
quote-source modules (the boundary scan in the tests holds it to that).
"""
from __future__ import annotations

import copy
import os
import re
from dataclasses import replace
from pathlib import Path
from typing import Any, List, Tuple

PUBLIC_SAFE_ENV = "NUSARADAR_PUBLIC_SAFE"
PRIVATE_PRICES_ENV = "NUSARADAR_PRIVATE_PRICES"
BIND_HOST_ENV = "NUSARADAR_BIND_HOST"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class PublicSafeError(RuntimeError):
    """A private-only operation was asked of a public-safe process."""


def is_public_safe() -> bool:
    """True unless NUSARADAR_PUBLIC_SAFE is exactly "0"."""
    return os.environ.get(PUBLIC_SAFE_ENV, "").strip() != "0"


def private_prices_allowed() -> bool:
    """True only for NUSARADAR_PRIVATE_PRICES=1 on a loopback bind host."""
    if os.environ.get(PRIVATE_PRICES_ENV, "").strip() != "1":
        return False
    return os.environ.get(BIND_HOST_ENV, "").strip().lower() in LOOPBACK_HOSTS


def refuse_markdown_path(path: Any) -> None:
    """Markdown editions and their PDFs carry the full market strip: refused in public-safe mode."""
    if is_public_safe():
        raise PublicSafeError(
            f"public-safe mode refuses to render a markdown edition ({Path(str(path)).name}); "
            "use the scrubbed edition.json (set NUSARADAR_PUBLIC_SAFE=0 for the private view)")


# ── The benchmark-wrap detector ──────────────────────────────────────────────────────────────

_BENCH = r"(?:IHSG|LQ45|USD/IDR|rupiah|kurs|dolar\s+AS|emas|antam|brent|wti|minyak)"
_FIG = r"(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+,\d+|\d+\s?(?:%|persen|poin)|Rp\s?\d|US\$\s?\d)"
_WRAP_RES = (
    re.compile(_BENCH + r"[^\n<>]{0,80}?" + _FIG, re.IGNORECASE),
    re.compile(_FIG + r"[^\n<>]{0,40}?\b" + _BENCH + r"\b", re.IGNORECASE),
)
# SYS-369: the same wraps in English. Word-bounded terms, and figures in English notation; palm and
# cooking oil are food news, not the oil benchmark.
_BENCH_EN = (r"\b(?:JCI|Jakarta\s+Composite|IHSG|LQ45|rupiah|USD/IDR|exchange\s+rate|gold|Antam|"
             r"(?<!palm )(?<!cooking )oil|crude|Brent|WTI)\b")
_FIG_EN = (r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d{1,2}(?!\d)|\d+\s?(?:%|percent|per\s+cent|pct|points?\b)"
           r"|(?:Rp|IDR|US\$|USD|\$)\s?\d)")
_WRAP_EN_RES = (
    re.compile(_BENCH_EN + r"[^\n<>]{0,80}?" + _FIG_EN, re.IGNORECASE),
    re.compile(_FIG_EN + r"[^\n<>]{0,40}?" + _BENCH_EN, re.IGNORECASE),
)
_BENCH_RE = re.compile(_BENCH, re.IGNORECASE)
_BENCH_EN_RE = re.compile(_BENCH_EN, re.IGNORECASE)
_LABELS_EN: Tuple[Tuple[re.Pattern, str], ...] = (
    (re.compile(r"JCI|Jakarta\s+Composite|IHSG|LQ45", re.IGNORECASE), "JCI"),
    (re.compile(r"rupiah|USD/IDR|exchange\s+rate", re.IGNORECASE), "Rupiah"),
    (re.compile(r"gold|antam", re.IGNORECASE), "Gold"),
    (re.compile(r"oil|crude|brent|wti", re.IGNORECASE), "Oil price"),
)
_URL_RE = re.compile(r"https?://[^\s\"'<>)\]]+")
_LABELS: Tuple[Tuple[re.Pattern, str], ...] = (
    (re.compile(r"IHSG|LQ45", re.IGNORECASE), "IHSG"),
    (re.compile(r"rupiah|USD/IDR|kurs|dolar\s+AS", re.IGNORECASE), "Rupiah"),
    (re.compile(r"emas|antam", re.IGNORECASE), "Emas Antam"),
    (re.compile(r"brent|wti|minyak", re.IGNORECASE), "Harga minyak"),
)


def is_benchmark_wrap(text: Any) -> bool:
    """True when `text` states a benchmark / FX / gold / oil term next to a figure."""
    if not isinstance(text, str) or not text:
        return False
    body = _URL_RE.sub(" ", text)
    return any(rx.search(body) for rx in _WRAP_RES + _WRAP_EN_RES)


def _label(text: str) -> str:
    m = _BENCH_RE.search(_URL_RE.sub(" ", text))
    if m:
        for rx, label in _LABELS:
            if rx.fullmatch(m.group(0)):
                return label
    return "Pasar"


def _label_en(text: str) -> str:
    m = _BENCH_EN_RE.search(_URL_RE.sub(" ", text))
    return next((label for rx, label in _LABELS_EN if m and rx.fullmatch(m.group(0))), "Market")


def _stub(text: str, outlet: str = "", lang: str = "id") -> str:
    """The headline stub of a wrap: its subject and where to read it, no figure."""
    outlet = (outlet or "").strip()
    if lang == "en":
        return f"{_label_en(text)}: market summary" + (f" at {outlet}" if outlet else "")
    return f"{_label(text)}: ringkasan pasar di {outlet}" if outlet else f"{_label(text)}: ringkasan pasar"


def link_card_headline(text: str, outlet: str = "") -> str:
    """The SYS-348 link-card stub of a benchmark-wrap `text` (its subject and its outlet, no figure)."""
    return _stub(text, outlet)


def _strings(value: Any) -> List[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in _strings(v)]
    return []


def _lead_texts(lead: dict) -> List[str]:
    out: List[str] = []
    for key in ("judul", "inti", "mengapa_penting", "prose", "what", "why_it_matters", "watch_next"):
        out += _strings(lead.get(key))
    out += _strings(lead.get("poin"))
    for point in lead.get("timeline") or []:
        out += _strings(point.get("label") if isinstance(point, dict) else point)
    for src in lead.get("sources") or []:
        out += _strings(src.get("headline") if isinstance(src, dict) else src)
    return out


def _outlet_of(lead: dict) -> str:
    for src in lead.get("sources") or []:
        if isinstance(src, dict) and src.get("outlet"):
            return str(src["outlet"])
    return ""


_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def _clean_text(text: Any) -> Any:
    """`text` without its wrap sentences; a paragraph that still reads as a wrap is dropped whole."""
    if not isinstance(text, str) or not is_benchmark_wrap(text):
        return text
    paragraphs = []
    for para in text.split("\n\n"):
        kept = [s for s in _SENTENCE_RE.split(para) if not is_benchmark_wrap(s)]
        joined = " ".join(kept).strip()
        if joined and not is_benchmark_wrap(joined):
            paragraphs.append(joined)
    return "\n\n".join(paragraphs)


def _scrub_lead(lead: Any, lang: str = "id") -> Any:
    """A wrap headline makes the lead a link card; a lead that merely mentions a figure loses those sentences."""
    if not isinstance(lead, dict) or not any(is_benchmark_wrap(t) for t in _lead_texts(lead)):
        return lead
    out = dict(lead)
    outlet = _outlet_of(lead)
    if is_benchmark_wrap(lead.get("judul")):
        subject = str(lead["judul"])
        out["judul"] = _stub(subject, outlet, lang)
        for key in ("inti", "mengapa_penting", "prose", "what", "why_it_matters", "watch_next"):
            if key in out:
                out[key] = ""
        out["poin"] = []
        out["timeline"] = []
        out["is_arc"] = False
        out["sources"] = [
            {**src, "headline": _stub(subject, str(src.get("outlet") or ""), lang)} if isinstance(src, dict) else src
            for src in lead.get("sources") or []
        ]
        return out
    for key in ("inti", "mengapa_penting", "prose", "what", "why_it_matters", "watch_next"):
        if key in out:
            out[key] = _clean_text(out[key])
    out["poin"] = [p for p in (_clean_text(p) for p in lead.get("poin") or []) if p]
    out["timeline"] = [
        t for t in lead.get("timeline") or []
        if not (isinstance(t, dict) and is_benchmark_wrap(t.get("label")))
    ]
    out["sources"] = [
        {**src, "headline": _stub(str(src["headline"]), str(src.get("outlet") or ""), lang)}
        if isinstance(src, dict) and is_benchmark_wrap(src.get("headline")) else src
        for src in lead.get("sources") or []
    ]
    if not out.get("prose"):
        out["is_arc"] = False
    return out


def _scrub_quick_hit(item: Any, lang: str = "id") -> Any:
    if not isinstance(item, dict):
        return item
    keys = [k for k in ("text", "headline") if isinstance(item.get(k), str)]
    wrapped = [item[k] for k in keys if is_benchmark_wrap(item[k])]
    if not wrapped:
        return item
    out = dict(item)
    outlet = str(item.get("source_name") or item.get("outlet") or "")
    for k in keys:
        out[k] = _stub(wrapped[0], outlet, lang)
    return out


def _drop_keys(value: Any, names: frozenset) -> Any:
    if isinstance(value, dict):
        return {k: _drop_keys(v, names) for k, v in value.items() if k not in names}
    if isinstance(value, list):
        return [_drop_keys(v, names) for v in value]
    return value


_BODY_KEYS = ("inti", "what", "prose", "poin", "mengapa_penting", "why_it_matters")


def _has_body(lead: Any) -> bool:
    get = lead.get if isinstance(lead, dict) else lambda key: getattr(lead, key, None)
    return any(get(key) for key in _BODY_KEYS)


def bodied_leads_first(leads: list) -> list:
    """OPS-98 (#766): leads with a body before link-card stubs; each group keeps its order.
    Takes payload dicts or `LeadStory` objects. Separate from the scrub, which keeps positions."""
    return sorted(leads, key=lambda lead: not _has_body(lead))


def reorder_edition_doc(doc):
    """A new `EditionDoc` with `bodied_leads_first` leads."""
    return replace(doc, lead_stories=bodied_leads_first(doc.lead_stories))


def scrub_edition_payload(payload: dict, lang: str = "id") -> dict:
    """A copy of an edition.json payload with no strip, no lake flag and no benchmark figure.

    The strip and every `verified_by_lake` flag are dropped. A lead or quick hit that is a
    benchmark wrap becomes a link card (stub headline, outlet, link). The hook, the stat of the
    day, the 60-second lines and `watch_next` lose any line that is a wrap. Idempotent.
    `lang` is the payload's language (SYS-369): the stubs are written in it."""
    if not isinstance(payload, dict):
        return payload
    out = _drop_keys(copy.deepcopy(payload), frozenset({"market_strip", "verified_by_lake"}))
    if "lead_stories" in out:
        out["lead_stories"] = [_scrub_lead(s, lang) for s in out.get("lead_stories") or []]
    if "quick_hits" in out:
        out["quick_hits"] = [_scrub_quick_hit(q, lang) for q in out.get("quick_hits") or []]
    if "sixty_seconds" in out:
        out["sixty_seconds"] = [s for s in out.get("sixty_seconds") or [] if not is_benchmark_wrap(s)]
    for key in ("hook", "stat_of_day"):
        if key in out and any(is_benchmark_wrap(s) for s in _strings(out[key])):
            out[key] = ""
    if isinstance(out.get("watch_next"), list):
        out["watch_next"] = [w for w in out["watch_next"] if not any(is_benchmark_wrap(s) for s in _strings(w))]
    elif any(is_benchmark_wrap(s) for s in _strings(out.get("watch_next"))):
        out["watch_next"] = ""
    return out


def scrub_edition_doc(doc):
    """`scrub_edition_payload` for an `EditionDoc` (returns a new doc)."""
    from newscrawler.core.newsletter_schema import EditionDoc
    return EditionDoc.from_dict(scrub_edition_payload(doc.to_dict()))


def scrub_if_public(doc):
    """The doc scrubbed when the process is public-safe, else the doc itself."""
    return scrub_edition_doc(doc) if is_public_safe() else doc

