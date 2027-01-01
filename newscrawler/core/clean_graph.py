"""Shared clean-graph filter, 9-ticker collision guard, and KSEI person-homonym guard (SYS-320, ADR-041)."""
import csv
import functools
import json
import re
from pathlib import Path
from typing import AbstractSet, Dict, FrozenSet, Iterable, List, Mapping, NamedTuple, Optional, Set, Tuple, TypeVar

from newscrawler.core.comentions import CREDITED_SOURCES_PATH, is_initials_only
from newscrawler.core.entity_normalizer import EntityNormalizer
from newscrawler.core.entity_resolution import normalise_org
from newscrawler.core.ticker_reference import ALIASES_CSV, COMPANIES_CSV

T = TypeVar("T")

CLEAN_ENTITY_TYPES: Tuple[str, ...] = ("PERSON", "ORGANIZATION")

COLLISION_TICKERS: FrozenSet[str] = frozenset({
    "META", "NATO", "NASA", "KBRI", "PSSI", "TIFA", "TOBA", "MINA", "GOLD",
})

KSEI_PERSON_HOMONYMS: FrozenSet[str] = frozenset({
    "budi santoso",
    "rudi setiawan",
    "budi gunawan",
})

_WIKIDATA_QID_RE = re.compile(r"^Q[1-9]\d*$")
_NORMALIZER = EntityNormalizer()


class GraphNode(NamedTuple):
    entity_id: int
    name: str
    entity_type: str
    ticker: Optional[str] = None
    subtype: Optional[str] = None


class KseiPersonDecision(NamedTuple):
    allowed: bool
    reason: Optional[str] = None


def _field(node, key: str, default=None):
    if isinstance(node, Mapping):
        return node.get(key, default)
    return getattr(node, key, default)


def _normalize_name(name: str) -> str:
    return _NORMALIZER.normalize(name or "")


def _is_bare_ticker_alias(normalized_alias: str, ticker: str) -> bool:
    t = ticker.casefold()
    return normalized_alias == t or normalized_alias == f"{t} jk"


@functools.lru_cache(maxsize=4)
def load_credited_source_names(path: Path = CREDITED_SOURCES_PATH) -> FrozenSet[str]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return frozenset(
        _normalize_name(entry["name"])
        for entry in data.get("sources", [])
        if entry.get("name")
    )


@functools.lru_cache(maxsize=2)
def load_verified_ticker_aliases(
    companies_path: Path = COMPANIES_CSV,
    aliases_path: Path = ALIASES_CSV,
) -> Dict[str, FrozenSet[str]]:
    by_ticker: Dict[str, Set[str]] = {}

    def _add(ticker_raw: str, name_raw: str) -> None:
        ticker = ticker_raw.strip().upper()
        norm = normalise_org(name_raw)
        if ticker and norm and not _is_bare_ticker_alias(norm, ticker):
            by_ticker.setdefault(ticker, set()).add(norm)

    with open(companies_path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(ln for ln in f if not ln.lstrip().startswith("#")):
            _add(row.get("ticker") or "", row.get("legal_name") or "")

    with open(aliases_path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(ln for ln in f if not ln.lstrip().startswith("#")):
            if (row.get("kind") or "").strip().lower() == "ticker":
                continue
            _add(row.get("ticker") or "", row.get("alias") or "")

    return {ticker: frozenset(names) for ticker, names in by_ticker.items()}


def is_credited_source(
    name: str,
    *,
    credited_names: Optional[AbstractSet[str]] = None,
) -> bool:
    names = load_credited_source_names() if credited_names is None else credited_names
    return _normalize_name(name) in names


def is_verified_listed_entity(
    name: str,
    ticker: Optional[str],
    *,
    entity_type: str = "ORGANIZATION",
    verified_aliases: Optional[Mapping[str, AbstractSet[str]]] = None,
) -> bool:
    if entity_type != "ORGANIZATION":
        return False
    clean_ticker = (ticker or "").strip().upper()
    if not clean_ticker:
        return False
    if clean_ticker not in COLLISION_TICKERS:
        return True
    aliases = load_verified_ticker_aliases() if verified_aliases is None else verified_aliases
    norm = normalise_org(name or "")
    if not norm or _is_bare_ticker_alias(norm, clean_ticker):
        return False
    return norm in aliases.get(clean_ticker, frozenset())


def is_clean_node(
    node,
    *,
    credited_names: Optional[AbstractSet[str]] = None,
) -> bool:
    entity_type = _field(node, "entity_type")
    if entity_type not in CLEAN_ENTITY_TYPES:
        return False
    name = _field(node, "name") or ""
    if is_credited_source(name, credited_names=credited_names):
        return False
    if entity_type == "PERSON" and is_initials_only(name):
        return False
    return True


def is_idx_graph_node(
    node,
    *,
    credited_names: Optional[AbstractSet[str]] = None,
    verified_aliases: Optional[Mapping[str, AbstractSet[str]]] = None,
) -> bool:
    if not is_clean_node(node, credited_names=credited_names):
        return False
    entity_type = _field(node, "entity_type")
    name = _field(node, "name") or ""
    ticker = _field(node, "ticker")
    return is_verified_listed_entity(
        name,
        ticker,
        entity_type=entity_type,
        verified_aliases=verified_aliases,
    )


def filter_nodes(
    nodes: Iterable[T],
    *,
    credited_names: Optional[AbstractSet[str]] = None,
    verified_aliases: Optional[Mapping[str, AbstractSet[str]]] = None,
    idx_only: bool = False,
) -> List[T]:
    if idx_only:
        return filter_idx_nodes(
            nodes,
            credited_names=credited_names,
            verified_aliases=verified_aliases,
        )
    names = load_credited_source_names() if credited_names is None else credited_names
    return [n for n in nodes if is_clean_node(n, credited_names=names)]


def filter_idx_nodes(
    nodes: Iterable[T],
    *,
    credited_names: Optional[AbstractSet[str]] = None,
    verified_aliases: Optional[Mapping[str, AbstractSet[str]]] = None,
) -> List[T]:
    names = load_credited_source_names() if credited_names is None else credited_names
    aliases = load_verified_ticker_aliases() if verified_aliases is None else verified_aliases
    return [
        n
        for n in nodes
        if is_idx_graph_node(n, credited_names=names, verified_aliases=aliases)
    ]


def is_ksei_person_guarded(
    name: str,
    *,
    homonyms: Optional[AbstractSet[str]] = None,
) -> bool:
    norm = _normalize_name(name)
    tokens = norm.split()
    if len(tokens) < 2:
        return True
    blocked = KSEI_PERSON_HOMONYMS if homonyms is None else homonyms
    return norm in blocked


def evaluate_ksei_person_join(
    holder_name: str,
    *,
    legal_name: Optional[str] = None,
    wikidata_qid: Optional[str] = None,
    verified_controller_match: bool = False,
    homonyms: Optional[AbstractSet[str]] = None,
) -> KseiPersonDecision:
    norm = _normalize_name(holder_name)
    tokens = norm.split()
    blocked = KSEI_PERSON_HOMONYMS if homonyms is None else homonyms

    if len(tokens) >= 2 and norm not in blocked:
        return KseiPersonDecision(True, None)

    candidate_legal = _normalize_name(legal_name if legal_name is not None else holder_name)
    has_multi_word_legal = len(candidate_legal.split()) >= 2
    has_valid_qid = bool(wikidata_qid and _WIKIDATA_QID_RE.match(wikidata_qid.strip()))
    if has_multi_word_legal and (has_valid_qid or verified_controller_match):
        return KseiPersonDecision(True, "verified")

    reason = "single_token" if len(tokens) < 2 else "homonym"
    return KseiPersonDecision(False, reason)


def can_join_ksei_person(
    holder_name: str,
    *,
    legal_name: Optional[str] = None,
    wikidata_qid: Optional[str] = None,
    verified_controller_match: bool = False,
    homonyms: Optional[AbstractSet[str]] = None,
) -> bool:
    return evaluate_ksei_person_join(
        holder_name,
        legal_name=legal_name,
        wikidata_qid=wikidata_qid,
        verified_controller_match=verified_controller_match,
        homonyms=homonyms,
    ).allowed
