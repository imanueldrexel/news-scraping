"""SYS-369 (#768): the English edition, `digests/YYYY-MM-DD-en.json`.

It is the finished Indonesian `-edition.json` (already scrubbed and ordered) with its reader-facing
strings translated by one model call. Ids, order, source links, outlet names and source headlines
are copied. Every translated string is held to its original by `unsupported_english_number`; a
failed call or check writes nothing.
"""
import copy
import hashlib
import json
import os
import re
from datetime import date
from pathlib import Path
from typing import List, Optional

from newscrawler.core import public_safe, web_copy_en
from newscrawler.core.llm_json import Rejected, ask_json, json_object
from newscrawler.core.source_check import unsupported_english_number

MAX_TOKENS = 8000       # one whole edition in, one out
TIMEOUT_S = 180
SOURCE_HASH_KEY = "source_edition_sha256"

PROMPT = (
    "Translate each Indonesian string of the JSON list below into plain English for a news edition.\n"
    "- Return ONLY a JSON object {{\"t\": [...]}} with the same number of strings, in the same order.\n"
    "- Add no fact and drop none. Never add investment advice or a forecast.\n"
    "- Copy every figure in English notation: miliar is billion, triliun is trillion, juta is million, ribu "
    "is thousand. The Indonesian thousands point becomes a comma (\"Rp11.608 triliun\" is "
    "\"Rp11,608 trillion\") and the decimal comma becomes a point (\"29,9%\" is \"29.9%\"), so \"1.250,50\" "
    "is \"1,250.50\"; a year such as 2026 gets no separator. Never convert currencies, round, or turn words "
    "into digits. Write quarters and semesters in words.\n"
    "- Keep names, tickers and links as they are.\n"
    "{payload}"
)

_LEAD_KEYS = ("judul", "inti", "mengapa_penting", "prose", "what", "why_it_matters", "watch_next")
_TOP_KEYS = ("title", "hook", "stat_of_day", "degraded_notice", "footer", "watch_next")
_FIGURE = re.compile(r"(?:(?:Rp|US\$)\s?)?\d+(?:[.,]\d+)*(?:\s?(?:miliar|milyar|triliun|juta|ribu)\b)?", re.IGNORECASE)
_OTHER_POINT = re.compile(r"\.(?!\d{3}(?!\d))")      # SYS-387: "16.00", "4.0" -- not a thousands point
_EN_SCALE = {"miliar": "billion", "milyar": "billion", "triliun": "trillion", "juta": "million", "ribu": "thousand"}


class EnglishEditionError(Exception):
    pass


def en_path(digest_path: str) -> str:
    """digests/2026-10-04.md -> digests/2026-10-04-en.json"""
    return os.path.splitext(digest_path)[0] + "-en.json"


def _english_spellings(original: str) -> str:
    """SYS-386: the original's figures that English writes differently, for the retry."""
    found = []
    for figure in _FIGURE.findall(original):
        if _OTHER_POINT.search(figure):
            continue
        english = figure.translate(str.maketrans(".,", ",."))
        english = re.sub("|".join(_EN_SCALE), lambda m: _EN_SCALE[m.group(0).lower()], english, flags=re.IGNORECASE)
        if english != figure:
            found.append(f"\"{figure}\" is \"{english}\"")
    return f" In English write {', '.join(found)}" if found else ""


def _fingerprint(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _links(payload: dict) -> tuple:
    """The stories and quick hits of an edition by id and source link."""
    leads = {int(s["id"]): [src.get("url") for src in s.get("sources") or []]
             for s in payload.get("lead_stories") or []}
    hits = [(q.get("id"), q.get("source_url")) for q in payload.get("quick_hits") or []]
    return leads, hits


def _slots(payload: dict) -> list:
    """(container, key) of every non-empty string a reader reads."""
    slots: list = []

    def add(container, key):
        value = container[key]
        if isinstance(value, str) and value.strip():
            slots.append((container, key))
        elif isinstance(value, list):
            for i in range(len(value)):
                add(value, i)

    def add_keys(container, keys):
        for key in keys:
            if key in container:
                add(container, key)

    add_keys(payload, _TOP_KEYS + ("sixty_seconds",))
    for lead in payload.get("lead_stories") or []:
        add_keys(lead, _LEAD_KEYS + ("poin",))
        for point in lead.get("timeline") or []:
            add_keys(point, ("label",))
    for hit in payload.get("quick_hits") or []:
        add_keys(hit, ("text", "headline"))
    return slots


def translate(payload: dict, model, day: date) -> dict:
    """The English payload of an Indonesian one. Raises when the model fails or a figure is not the
    original's."""
    out = copy.deepcopy(payload)
    slots = _slots(out)
    originals: List[str] = [container[key] for container, key in slots]

    def check(answer: str, attempt: int) -> list:
        texts = json_object(answer).get("t")
        if not isinstance(texts, list) or len(texts) != len(originals) or \
                not all(isinstance(t, str) and t.strip() for t in texts):
            raise Rejected("shape", f"\"t\" must be a list of {len(originals)} non-empty strings")
        for text, original in zip(texts, originals):
            wrong = unsupported_english_number(text, original)
            if wrong:
                raise Rejected("number", f"\"{wrong}\" is not in the original: {original}{_english_spellings(original)}")
        return texts

    outcome = ask_json(model, PROMPT.format(payload=json.dumps({"t": originals}, ensure_ascii=False)), check,
                       label="English edition")
    if outcome.value is None:
        raise EnglishEditionError(f"the translation was refused ({', '.join(outcome.reasons)}): "
                                  f"{outcome.refusals[-1].detail if outcome.refusals else ''}")
    for (container, key), text in zip(slots, outcome.value):
        container[key] = text.strip()

    out["dateline"] = web_copy_en.tanggal_panjang(day)
    for lead in out.get("lead_stories") or []:
        lead["section_name"] = web_copy_en.SECTION_NAMES.get(lead.get("topic"), lead.get("section_name"))
    for hit in out.get("quick_hits") or []:
        hit["section_short"] = web_copy_en.SECTION_SHORT.get(hit.get("topic"), hit.get("section_short"))
    if public_safe.is_public_safe():
        out = public_safe.scrub_edition_payload(out, lang="en")    # SYS-348: an exported file
    return out


def write(json_path: str, path: str, model, day: date) -> None:
    """Translate the edition at `json_path` into `path`, whole or not at all."""
    with open(json_path, encoding="utf-8") as f:
        payload = json.load(f)
    out = translate(payload, model, day)
    out[SOURCE_HASH_KEY] = _fingerprint(payload)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def load_matching(path: Path, payload: dict) -> Optional[dict]:
    """The English file when it tells the stories of the Indonesian `payload`, else None: no file, an
    unreadable one, or one left from an earlier build of the day."""
    try:
        english = json.loads(Path(path).read_text(encoding="utf-8"))
        if english.get(SOURCE_HASH_KEY, _fingerprint(payload)) != _fingerprint(payload):
            return None
        return english if _links(english) == _links(payload) else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
