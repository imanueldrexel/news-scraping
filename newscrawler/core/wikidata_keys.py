"""SYS-224 (ADR-034 §2): Wikidata QIDs as merge keys for the top persons and organisations. Pure: the candidates
come from a cache file, so a run reproduces offline; `fetch` (HTTP) is called only for a name the file lacks.

A QID is accepted only when exactly one candidate of the entity's kind (P31 human for a PERSON, an organisation
class for an ORGANIZATION) has a label or alias equal to the normalised name, and the name has two or more words.
Everything else goes to the tie queue with its reason, or is `no_candidate`."""
import json
import os
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence

from newscrawler.core.entity_normalizer import EntityNormalizer

QUEUED = ("ambiguous", "single_word", "kind")
REASONS = ("exact",) + QUEUED + ("no_candidate",)
KIND_FLAG = {"PERSON": "human", "ORGANIZATION": "org"}

_normalize = EntityNormalizer().normalize


class Match(NamedTuple):
    qid: Optional[str]
    reason: str


def _names(candidate: dict) -> set:
    return {_normalize(n) for n in list(candidate["labels"]) + list(candidate["aliases"])}


def match(entity_type: str, name: str, candidates: Sequence[dict]) -> Match:
    """The QID for `name` (normalised) of `entity_type`, or None and why. A single-word name is never accepted:
    "Prabowo" is also Listyo Sigit Prabowo's (ADR-034 §6)."""
    if entity_type not in KIND_FLAG:
        raise ValueError(f"no Wikidata kind for entity_type {entity_type!r}")
    hits = [c for c in candidates if name in _names(c)]
    if not hits:
        return Match(None, "no_candidate")
    if len(name.split()) < 2:
        return Match(None, "single_word")
    right = [c for c in hits if c[KIND_FLAG[entity_type]]]
    if len(right) == 1:
        return Match(right[0]["qid"], "exact")
    return Match(None, "ambiguous" if right else "kind")


class WikidataCache:
    """{normalised name: [candidate]} in a JSON file; a candidate is {qid, labels, aliases, human, org}."""

    def __init__(self, path: str, fetch: Callable[[str], List[dict]]):
        self.path = path
        self.fetch = fetch
        self.records: Dict[str, List[dict]] = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.records = json.load(f)

    def __contains__(self, name: str) -> bool:
        return name in self.records

    def lookup(self, name: str) -> List[dict]:
        if name not in self.records:
            self.records[name] = self.fetch(name)
        return self.records[name]

    def save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(self.records, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        os.replace(tmp, self.path)
