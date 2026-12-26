"""SYS-350 (#724, ADR-056): a deterministic alias map so one person or company is one node on /jaringan.

Pure rules over (entity_id, name, type, mention_count, ticker); no database, no file read, no ML. The map is
`alias entity_id -> canonical entity_id`, never a merge in Postgres. The canonical entity of a group is its most
mentioned member (ties: the lowest id), and every canonical id maps to itself. Same type only, rules in this order:

  1. a reviewed seed list keyed by (type, normalised name);
  2. an `entity_aliases` row whose alias names another live entity of the owner's type;
  3. organisations equal under `normalise_org` (>= 2 words), or `Long Name (ACR)` where ACR is its initials;
  4. persons equal after honorifics or after a parenthesised nickname (>= 3 words, no digits, no rank or office
     first word);
  5. (SYS-353, ADR-056 amendment) persons equal after the Malay and clerical titles of TITLE_WORDS / TITLE_PHRASES,
     then persons whose attested (full name, nickname) pair agrees: same nickname and the same full-name words in
     any order after folding `sy`/`sj` to `s` and double letters to one.

Refused: two tickers, two types, both sides holding KSEI rows of one issuer, KSEI_PERSON_HOMONYMS, two-word person
names and one-word organisations outside the seed list. Candidate unions are tried in a fixed order over sorted
ids, so shuffled input gives the same map.
"""
import re
from pathlib import Path
from typing import Dict, FrozenSet, Iterable, List, Mapping, NamedTuple, Optional, Sequence, Set, Tuple

import numpy as np

from newscrawler.core import general_network as gn
from newscrawler.core.clean_graph import KSEI_PERSON_HOMONYMS
from newscrawler.core.entity_resolution import normalise_org

PERSON, ORGANIZATION = "PERSON", "ORGANIZATION"

# (type, names that are one entity). A one-name group folds the entities that normalise to that name.
SEED_GROUPS: Tuple[Tuple[str, FrozenSet[str]], ...] = (
    (PERSON, frozenset({"garibaldi thohir", "garibaldi boy thohir", "boy thohir"})),
    (PERSON, frozenset({"andi syamsuddin arsyad", "haji isam"})),
    (PERSON, frozenset({"r budi hartono", "robert budi hartono"})),
    (ORGANIZATION, frozenset({"danantara", "danantara indonesia"})),
    (ORGANIZATION, frozenset({"pegadaian"})),
    (ORGANIZATION, frozenset({"djarum"})),
    (PERSON, frozenset({"sugianto kusuma", "aguan", "sugianto kusuma aguan"})),
)

HONORIFICS = frozenset(
    "pak bapak bpk bu ibu hj haji hajah h dr drs dra ir prof profesor kh ustaz ustadz mr mrs ms sir madam".split())
# SYS-353: stripped repeatedly and only at the start; bare `tan`, `sri` and `habib` are names and stay.
TITLE_WORDS = frozenset("dato datuk datin tun tgh gus kiai kyai nyai sheikh syekh syeikh pdt drg drh".split())
TITLE_PHRASES = frozenset({("tan", "sri"), ("dato", "sri"), ("dato", "seri"), ("datuk", "sri"), ("datuk", "seri"),
                           ("k", "h")})
RANK_OR_OFFICE = frozenset(
    "jenderal jend letjen mayjen brigjen kolonel kol letkol mayor kapten kapt lettu irjen komjen kombes akbp kompol "
    "kapolri panglima presiden wapres wakil menteri menko gubernur gub wagub bupati wabup walikota wali ketua sekjen "
    "dirut direktur komisaris rektor hakim jaksa kajati kajari sultan raja ratu pangeran president minister governor "
    "mayor general senator ceo cfo chairman king queen prince".split())
# A nickname made only of these is a title, kinship term or status, not a name (SYS-353).
GENERIC_NICK_WORDS = frozenset(
    "abah umi abi bapak pak bu mas mbak cak kak kakak abang bang om tante kakek nenek eyang oma opa purn purnawirawan "
    "alm almarhum almarhumah tersangka terdakwa terpidana saksi korban sri tan habib".split())
MIN_NICK_LETTERS, MAX_NICK_WORDS = 4, 3
_ACR_STOP = frozenset("dan of the and untuk di".split())
_PAREN = re.compile(r"\([^)]*\)")
_PAREN_BODY = re.compile(r"\(([^)]*)\)")
_ALIAS = re.compile(r"\s+alias\s+", re.IGNORECASE)
_SY_SJ = re.compile(r"s[yj]")
_DOUBLE = re.compile(r"(.)\1+")
_ACRONYM_FORM = re.compile(r"^(.+?)\s*\(\s*([A-Za-z]{2,10})\s*\)\s*$")
MIN_PERSON_WORDS = 3
MIN_ORG_WORDS = 2


class Entity(NamedTuple):
    entity_id: int
    name: str
    entity_type: str
    mention_count: int = 0
    ticker: Optional[str] = None


class Canon:
    """alias id -> canonical id as two aligned arrays; an id the map does not hold is its own canonical."""

    def __init__(self, alias_ids: np.ndarray, canon_ids: np.ndarray):
        self.alias_ids = np.asarray(alias_ids, dtype=np.int64)
        self.canon_ids = np.asarray(canon_ids, dtype=np.int64)

    def __len__(self) -> int:
        return len(self.alias_ids)

    def map(self, entity_id: int) -> int:
        i = int(np.searchsorted(self.alias_ids, entity_id))
        if i < len(self.alias_ids) and int(self.alias_ids[i]) == int(entity_id):
            return int(self.canon_ids[i])
        return int(entity_id)

    def map_array(self, ids: np.ndarray) -> np.ndarray:
        ids = np.asarray(ids, dtype=np.int64)
        if not len(self.alias_ids) or not len(ids):
            return ids.copy()
        pos = np.minimum(np.searchsorted(self.alias_ids, ids), len(self.alias_ids) - 1)
        hit = self.alias_ids[pos] == ids
        return np.where(hit, self.canon_ids[pos], ids)

    def folded_ids(self) -> np.ndarray:
        """Ids that map to another entity (the aliases, not the canonicals)."""
        return self.alias_ids[self.alias_ids != self.canon_ids]

    def as_dict(self) -> Dict[int, int]:
        return {int(a): int(c) for a, c in zip(self.alias_ids, self.canon_ids)}


def write_canon(path, mapping: Mapping[int, int]) -> None:
    """canon.npz: `alias_id` (sorted int64) and `canon_id`; equal maps give equal bytes."""
    items = sorted((int(a), int(c)) for a, c in mapping.items())
    gn.write_arrays(Path(path), {"alias_id": np.array([a for a, _ in items], dtype=np.int64),
                                 "canon_id": np.array([c for _, c in items], dtype=np.int64)})


def load_canon(path) -> Canon:
    with np.load(path, allow_pickle=False) as z:
        return Canon(z["alias_id"], z["canon_id"])


# ------------------------------------------------------------------------------------------------ keys
def _words(key: str) -> List[str]:
    return key.split()


def _person_key(name: str) -> str:
    """Name without a parenthesised nickname and without leading honorifics, normalised."""
    tokens = _words(normalise_org(_PAREN.sub(" ", name)))
    while tokens and tokens[0] in HONORIFICS:
        tokens = tokens[1:]
    return " ".join(tokens)


def _strip_titles(tokens: List[str]) -> List[str]:
    """Leading honorifics and SYS-353 titles, phrases first (`tan sri`, `k h`)."""
    while tokens:
        if len(tokens) >= 2 and (tokens[0], tokens[1]) in TITLE_PHRASES:
            tokens = tokens[2:]
        elif tokens[0] in HONORIFICS or tokens[0] in TITLE_WORDS:
            tokens = tokens[1:]
        else:
            break
    return tokens


def _folded_words(words: Sequence[str]) -> Tuple[str, ...]:
    """The words in any order, with `sy`/`sj` folded to `s` and double letters to one."""
    return tuple(sorted(_DOUBLE.sub(r"\1", _SY_SJ.sub("s", w)) for w in words))


def _nick_ok(nick: str) -> bool:
    words = _words(nick)
    return (1 <= len(words) <= MAX_NICK_WORDS and not any(ch.isdigit() for ch in nick)
            and sum(len(w) for w in words) >= MIN_NICK_LETTERS
            and not all(w in GENERIC_NICK_WORDS or w in HONORIFICS or w in TITLE_WORDS or w in RANK_OR_OFFICE
                        for w in words))


def _tagged(name: str) -> bool:
    return "(" in name or _ALIAS.search(name) is not None


def _attestation(name: str) -> Optional[Tuple[str, str]]:
    """(full name text, nickname key) from `Full (Nick)`, `Nick (Full)` or `Full alias Nick`; None when the name does
    not carry exactly one pair. In a parenthesised name the side with fewer words (a tie: the bracket) is the nickname."""
    bodies = _PAREN_BODY.findall(name)
    if len(bodies) == 1:
        rest, inner = _PAREN.sub(" ", name), bodies[0]
        rest_key, inner_key = normalise_org(rest), normalise_org(inner)
        if not _words(rest_key) or not _words(inner_key):
            return None
        return (rest, inner_key) if len(_words(inner_key)) <= len(_words(rest_key)) else (inner, rest_key)
    if not bodies:
        parts = _ALIAS.split(name)
        if len(parts) == 2 and parts[0].strip() and parts[1].strip():
            return parts[0], normalise_org(parts[1])
    return None


def _initials(key: str) -> Set[str]:
    words = _words(key)
    return {"".join(w[0] for w in words), "".join(w[0] for w in words if w not in _ACR_STOP)}


def _org_key(name: str) -> str:
    """The shared organisation name: `Long Name (ACR)` folds to `long name` when ACR is its initials."""
    m = _ACRONYM_FORM.match(name.strip())
    if m:
        long_key = normalise_org(m.group(1))
        if len(_words(long_key)) >= MIN_ORG_WORDS and m.group(2).casefold() in _initials(long_key):
            return long_key
    return normalise_org(name)


# ------------------------------------------------------------------------------------------------ union
class _Groups:
    """Union-find with the refusal guards checked on every union."""

    def __init__(self, entities: Sequence[Entity], ksei: Mapping[int, Iterable[int]]):
        self.parent = {e.entity_id: e.entity_id for e in entities}
        self.type = {e.entity_id: e.entity_type for e in entities}
        self.tickers: Dict[int, Set[str]] = {e.entity_id: ({e.ticker.casefold()} if e.ticker else set())
                                             for e in entities}
        self.issuers: Dict[int, Set[int]] = {e.entity_id: {int(i) for i in ksei.get(e.entity_id, ())}
                                             for e in entities}

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> bool:
        if a not in self.parent or b not in self.parent or self.type[a] != self.type[b]:
            return False
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return True
        if len(self.tickers[ra] | self.tickers[rb]) > 1 or self.issuers[ra] & self.issuers[rb]:
            return False
        root, other = (ra, rb) if ra < rb else (rb, ra)
        self.parent[other] = root
        self.tickers[root] |= self.tickers[other]
        self.issuers[root] |= self.issuers[other]
        return True


def _fold(groups: _Groups, members: Sequence[int]) -> None:
    ordered = sorted(set(members))
    for other in ordered[1:]:
        groups.union(ordered[0], other)


def build_canon(entities: Sequence[Entity], aliases: Iterable[Tuple[str, int]] = (),
                ksei_issuers: Optional[Mapping[int, Iterable[int]]] = None,
                homonyms: FrozenSet[str] = KSEI_PERSON_HOMONYMS) -> Dict[int, int]:
    """alias entity_id -> canonical entity_id, for every member of a group of two or more (canonicals included).

    `aliases`: (alias_name, owner entity_id) rows of entity_aliases. `ksei_issuers`: holder entity_id -> the issuer
    entity ids it holds KSEI rows of. Nothing is read or written outside the arguments."""
    ents = sorted(entities, key=lambda e: e.entity_id)
    by_id = {e.entity_id: e for e in ents}
    groups = _Groups(ents, ksei_issuers or {})
    keys = {e.entity_id: normalise_org(e.name) for e in ents}
    by_type_key: Dict[Tuple[str, str], List[int]] = {}
    for e in ents:
        by_type_key.setdefault((e.entity_type, keys[e.entity_id]), []).append(e.entity_id)

    # 1. the reviewed seed list
    for typ, names in SEED_GROUPS:
        _fold(groups, [i for n in sorted(names) for i in by_type_key.get((typ, n), ())])

    # 2. an entity_aliases row that names another live entity of the owner's type
    for alias_name, owner in sorted((n, int(o)) for n, o in aliases):
        if owner not in by_id:
            continue
        key = normalise_org(alias_name)
        if by_id[owner].entity_type == PERSON and _person_key(alias_name) in homonyms:
            continue
        _fold(groups, [owner] + [i for i in by_type_key.get((by_id[owner].entity_type, key), ()) if i != owner])

    # 3. organisations: equal under normalise_org, or Long Name (ACR)
    orgs: Dict[str, List[int]] = {}
    for e in ents:
        if e.entity_type == ORGANIZATION:
            key = _org_key(e.name)
            if len(_words(key)) >= MIN_ORG_WORDS:
                orgs.setdefault(key, []).append(e.entity_id)
    for key in sorted(orgs):
        _fold(groups, orgs[key])

    # 4. persons: equal after honorifics or a parenthesised nickname
    people: Dict[str, List[int]] = {}
    for e in ents:
        if e.entity_type != PERSON:
            continue
        key = _person_key(e.name)
        words = _words(key)
        if (len(words) < MIN_PERSON_WORDS or any(ch.isdigit() for ch in key) or words[0] in RANK_OR_OFFICE
                or key in homonyms or keys[e.entity_id] in homonyms):
            continue
        people.setdefault(key, []).append(e.entity_id)
    for key in sorted(people):
        _fold(groups, people[key])

    # 5. SYS-353: persons equal after Malay and clerical titles, then the nickname bridge
    def person_words(text: str, raw_key: str) -> Optional[List[str]]:
        words = _strip_titles(_words(normalise_org(_PAREN.sub(" ", text))))
        key = " ".join(words)
        if (len(words) < MIN_PERSON_WORDS or any(ch.isdigit() for ch in key) or words[0] in RANK_OR_OFFICE
                or key in homonyms or raw_key in homonyms):
            return None
        return words

    titled: Dict[str, List[int]] = {}
    attested: Dict[Tuple[Tuple[str, ...], str], List[int]] = {}
    untagged: Dict[Tuple[str, ...], List[int]] = {}
    for e in ents:
        if e.entity_type != PERSON:
            continue
        words = person_words(e.name, keys[e.entity_id])
        if words is not None:
            titled.setdefault(" ".join(words), []).append(e.entity_id)
            if not _tagged(e.name):
                untagged.setdefault(_folded_words(words), []).append(e.entity_id)
        pair = _attestation(e.name) if _tagged(e.name) else None
        if pair is None or not _nick_ok(pair[1]):
            continue
        full = person_words(pair[0], keys[e.entity_id])
        if full is not None:
            attested.setdefault((_folded_words(full), pair[1]), []).append(e.entity_id)
    for key in sorted(titled):
        _fold(groups, titled[key])
    pairs = {k: v for k, v in attested.items() if len(set(v)) >= 2}
    nicks_of: Dict[Tuple[str, ...], List[str]] = {}
    for fw, nick in pairs:
        nicks_of.setdefault(fw, []).append(nick)
    for (fw, nick) in sorted(pairs):
        extra = untagged.get(fw, ()) if len(nicks_of[fw]) == 1 else ()
        _fold(groups, list(pairs[(fw, nick)]) + list(extra))

    members: Dict[int, List[int]] = {}
    for e in ents:
        members.setdefault(groups.find(e.entity_id), []).append(e.entity_id)
    out: Dict[int, int] = {}
    for ids in members.values():
        if len(ids) < 2:
            continue
        canon = min(ids, key=lambda i: (-int(by_id[i].mention_count), i))
        for i in ids:
            out[i] = canon
    return out
