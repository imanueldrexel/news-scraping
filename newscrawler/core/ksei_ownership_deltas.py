"""SYS-338 (#702, ADR-051): Pure deterministic monthly KSEI longitudinal ownership diff engine.

Classifies consecutive KSEI `as_of` snapshots into 7 delta classes:
  - new_entry
  - exit
  - accumulation (>= 1.0% stake increase)
  - reduction (<= -1.0% stake decrease)
  - custodian_shift (custodian/nominee transfer on the same issuer)
  - group_rewire (controller change / parent-holding chain re-wire)
  - seized_stake (state/law-enforcement transfer: Kejagung/KPK/PPA/etc.)

Enforces the 0.01% conservation guard: when an entity alias re-resolves between
snapshots on the same issuer with |sum(delta_pct)| <= 0.01% and high name/alias
similarity, the pair is linked as an AliasContinuityEvent and emits 0 false
new_entry/exit deltas.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher
import re
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from newscrawler.core.entity_resolution import normalise_org
from newscrawler.core.ksei_ownership import ACCOUNT_SUFFIX, CUSTODIAN_PATTERNS

VALID_DELTA_KINDS = frozenset({
    "new_entry",
    "exit",
    "accumulation",
    "reduction",
    "custodian_shift",
    "group_rewire",
    "seized_stake",
})

ORDERED_DELTA_KINDS: Tuple[str, ...] = (
    "new_entry",
    "exit",
    "accumulation",
    "reduction",
    "custodian_shift",
    "group_rewire",
    "seized_stake",
)

DEFAULT_MIN_DELTA_PCT = 1.0
DEFAULT_CONSERVATION_TOLERANCE_PCT = 0.01
DEFAULT_ALIAS_SIMILARITY_THRESHOLD = 0.72
DEFAULT_TRANSFER_TOLERANCE_PCT = 0.01

# State / law-enforcement entities holding seized stakes (ADR-051, SYS-217).
# Checked BEFORE custodian_shift because ingest_ksei_ownership classifies
# Jaksa Agung Muda Bidang Tindak Pidana Khusus as holder_kind='custodian'.
SEIZED_STAKE_PATTERNS: Tuple[re.Pattern, ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bJAKSA AGUNG\b",
        r"\bKEJAKSAAN\b",
        r"\bKEJAGUNG\b",
        r"\bKOMISI PEMBERANTASAN KORUPSI\b",
        r"\bKPK\b",
        r"\bPUSAT PEMULIHAN ASET\b",
        r"\bBADAN PEMULIHAN ASET\b",
        r"\bPPA\b.*\bKEJAKSAAN\b",
        r"\bBARESKRIM\b",
        r"\bPENYITAAN\b",
        r"\bSITAAN\b",
    )
)


@dataclass(frozen=True)
class SnapshotHolding:
    as_of: date
    holder_entity_id: int
    target_entity_id: int
    stake_pct: float
    holder_kind: str = "holder"
    holder_name: str = ""
    holder_normalized_name: str = ""
    target_name: str = ""


@dataclass(frozen=True)
class OwnershipDelta:
    prev_as_of: date
    curr_as_of: date
    holder_entity_id: int
    target_entity_id: int
    prev_pct: float
    curr_pct: float
    delta_pct: float
    delta_kind: str
    news_30d_count: int = 0
    is_unreported: bool = True


@dataclass(frozen=True)
class AliasContinuityEvent:
    target_entity_id: int
    prev_holder_entity_id: int
    curr_holder_entity_id: int
    prev_pct: float
    curr_pct: float
    net_delta_pct: float
    similarity: float


@dataclass(frozen=True)
class DiffResult:
    prev_as_of: date
    curr_as_of: date
    deltas: Tuple[OwnershipDelta, ...]
    alias_continuities: Tuple[AliasContinuityEvent, ...]
    conservation_violations: int

    def counts_by_kind(self) -> Dict[str, int]:
        c = Counter(d.delta_kind for d in self.deltas)
        return {k: int(c.get(k, 0)) for k in ORDERED_DELTA_KINDS}


def is_seized_stake_holder(name: str) -> bool:
    if not name:
        return False
    return any(p.search(name) for p in SEIZED_STAKE_PATTERNS)


def is_custodian_holder(holding: SnapshotHolding) -> bool:
    """True for custodian/nominee holders, excluding law-enforcement seized-stake accounts."""
    if is_seized_stake_holder(holding.holder_name):
        return False
    if (holding.holder_kind or "").lower() == "custodian":
        return True
    upper = (holding.holder_name or "").upper()
    return any(p.search(upper) for p in CUSTODIAN_PATTERNS)


_TRAILING_ACCOUNT = re.compile(r"\s*-\s*\d{5,}\s*$")
_TRAILING_ROLE = re.compile(r"\s+-\s+(?:CUSTODY|REGISTRAR)\s*$", re.IGNORECASE)
_WRAPPER_MARKER = re.compile(
    r"(?<![A-Z0-9])(?:A/C|S/A|C/O|ATO)(?![A-Z0-9])|(?<![A-Z0-9])RE[-:]", re.IGNORECASE
)
_GENERIC_OWNER = re.compile(r"^(?:CLIENTS?|CUSTOMERS?|NOMINEES?)$", re.IGNORECASE)
TOKEN_MATCH_RATIO = 0.8


def beneficial_owner_text(raw: str) -> str:
    """SYS-349: strip account/role suffixes and keep the text after the last A/C, S/A, C/O, ATO, RE-/RE: marker.

    A remainder that is only CLIENT(S)/CUSTOMER(S)/NOMINEE(S) names no owner, so the whole name is kept.
    """
    text = _TRAILING_ROLE.sub("", raw or "")
    text = _TRAILING_ACCOUNT.sub("", text)
    text = ACCOUNT_SUFFIX.sub("", text).strip()
    parts = _WRAPPER_MARKER.split(text)
    if len(parts) > 1:
        owner = parts[-1].strip(" ,.-")
        if owner and not _GENERIC_OWNER.match(normalise_org(owner) or owner.strip()):
            return owner
    return text


def canonical_holder_name(holding: SnapshotHolding) -> str:
    raw = holding.holder_name or holding.holder_normalized_name or ""
    bare = beneficial_owner_text(raw)
    norm = normalise_org(bare)
    if norm:
        return norm
    return " ".join(bare.lower().split())


def is_generic_holder(holding: SnapshotHolding) -> bool:
    """True when the whole name is only CLIENT(S)/CUSTOMER(S)/NOMINEE(S): a placeholder, not an institution."""
    return bool(_GENERIC_OWNER.match(canonical_holder_name(holding)))


def _tokens_covered(short: Sequence[str], other: Sequence[str]) -> bool:
    return all(
        any(SequenceMatcher(None, t, u).ratio() >= TOKEN_MATCH_RATIO for u in other) for t in short
    )


def _token_guard(ta: Sequence[str], tb: Sequence[str]) -> bool:
    """Every token of the shorter name needs a close counterpart in the other (ties: both directions)."""
    if len(ta) < len(tb):
        return _tokens_covered(ta, tb)
    if len(tb) < len(ta):
        return _tokens_covered(tb, ta)
    return _tokens_covered(ta, tb) and _tokens_covered(tb, ta)


def holder_name_similarity(a: SnapshotHolding, b: SnapshotHolding) -> float:
    """Deterministic name/alias similarity in [0.0, 1.0] for alias re-resolution guard.

    Compares beneficial owners (SYS-349); used by both the matcher and the conservation checker.
    """
    na = canonical_holder_name(a)
    nb = canonical_holder_name(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ca = na.replace(" ", "")
    cb = nb.replace(" ", "")
    if ca and ca == cb:
        return 0.98
    if not _token_guard(na.split(), nb.split()):
        return 0.0
    seq = SequenceMatcher(None, na, nb).ratio()
    ta = set(na.split())
    tb = set(nb.split())
    jaccard = len(ta & tb) / len(ta | tb) if (ta or tb) else 0.0
    return max(seq, jaccard)


def _match_alias_continuities(
    target_id: int,
    disappeared: List[SnapshotHolding],
    appeared: List[SnapshotHolding],
    conservation_tolerance_pct: float,
    similarity_threshold: float,
    known_alias_groups: Optional[Mapping[int, int]] = None,
) -> Tuple[List[AliasContinuityEvent], Set[int], Set[int], List[SnapshotHolding]]:
    """Pair disappeared & appeared holders on the same issuer that represent an alias re-resolution.

    A pair whose custody status flips (controller <-> custodian) is consumed too; the appeared holder of
    such a pair is returned in the last list so the caller emits one custodian_shift for it (SYS-349).
    """
    candidates: List[Tuple[float, float, SnapshotHolding, SnapshotHolding]] = []
    for old_h in disappeared:
        if is_seized_stake_holder(old_h.holder_name):
            continue
        for new_h in appeared:
            if is_seized_stake_holder(new_h.holder_name):
                continue
            net_delta = round(new_h.stake_pct - old_h.stake_pct, 6)
            if abs(net_delta) > conservation_tolerance_pct + 1e-9:
                continue
            sim = holder_name_similarity(old_h, new_h)
            if known_alias_groups is not None:
                ga = known_alias_groups.get(old_h.holder_entity_id)
                gb = known_alias_groups.get(new_h.holder_entity_id)
                if ga is not None and ga == gb:
                    sim = max(sim, 1.0)
            if sim >= similarity_threshold:
                candidates.append((sim, -abs(net_delta), old_h, new_h))

    # Greedy best match: highest similarity, then smallest |net_delta|
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    used_old: Set[int] = set()
    used_new: Set[int] = set()
    events: List[AliasContinuityEvent] = []
    shifts: List[SnapshotHolding] = []
    for sim, _neg_delta, old_h, new_h in candidates:
        if old_h.holder_entity_id in used_old or new_h.holder_entity_id in used_new:
            continue
        used_old.add(old_h.holder_entity_id)
        used_new.add(new_h.holder_entity_id)
        if is_custodian_holder(old_h) != is_custodian_holder(new_h):
            shifts.append(new_h)
            continue
        events.append(
            AliasContinuityEvent(
                target_entity_id=target_id,
                prev_holder_entity_id=old_h.holder_entity_id,
                curr_holder_entity_id=new_h.holder_entity_id,
                prev_pct=round(old_h.stake_pct, 4),
                curr_pct=round(new_h.stake_pct, 4),
                net_delta_pct=round(new_h.stake_pct - old_h.stake_pct, 4),
                similarity=round(sim, 4),
            )
        )
    return events, used_old, used_new, shifts


def _find_matching_outgoing(
    incoming_pct: float,
    outgoing_pool: List[SnapshotHolding],
    used_outgoing: Set[int],
    tolerance_pct: float,
    predicate=None,
) -> Optional[SnapshotHolding]:
    best: Optional[Tuple[float, SnapshotHolding]] = None
    for cand in outgoing_pool:
        if cand.holder_entity_id in used_outgoing:
            continue
        if predicate is not None and not predicate(cand):
            continue
        diff = abs(cand.stake_pct - incoming_pct)
        if diff <= tolerance_pct + 1e-9:
            if best is None or diff < best[0]:
                best = (diff, cand)
    return best[1] if best is not None else None


def check_conservation_violations(
    deltas: Sequence[OwnershipDelta],
    holder_names: Mapping[int, str],
    conservation_tolerance_pct: float = DEFAULT_CONSERVATION_TOLERANCE_PCT,
    similarity_threshold: float = DEFAULT_ALIAS_SIMILARITY_THRESHOLD,
) -> int:
    """Verify 0 unguarded alias-renamed new_entry/exit pairs remain on any issuer."""
    exits_by_target: Dict[int, List[OwnershipDelta]] = defaultdict(list)
    entries_by_target: Dict[int, List[OwnershipDelta]] = defaultdict(list)
    for d in deltas:
        if d.delta_kind == "exit":
            exits_by_target[d.target_entity_id].append(d)
        elif d.delta_kind == "new_entry":
            entries_by_target[d.target_entity_id].append(d)

    violations = 0
    for target_id, exits in exits_by_target.items():
        entries = entries_by_target.get(target_id, [])
        if not entries:
            continue
        for ex in exits:
            ex_stub = SnapshotHolding(
                as_of=ex.prev_as_of,
                holder_entity_id=ex.holder_entity_id,
                target_entity_id=target_id,
                stake_pct=ex.prev_pct,
                holder_name=holder_names.get(ex.holder_entity_id, ""),
            )
            for en in entries:
                net_delta = abs(ex.delta_pct + en.delta_pct)
                if net_delta > conservation_tolerance_pct + 1e-9:
                    continue
                en_stub = SnapshotHolding(
                    as_of=en.curr_as_of,
                    holder_entity_id=en.holder_entity_id,
                    target_entity_id=target_id,
                    stake_pct=en.curr_pct,
                    holder_name=holder_names.get(en.holder_entity_id, ""),
                )
                if holder_name_similarity(ex_stub, en_stub) >= similarity_threshold:
                    violations += 1
    return violations


def diff_snapshots(
    prev_as_of: date,
    curr_as_of: date,
    prev_holdings: Iterable[SnapshotHolding],
    curr_holdings: Iterable[SnapshotHolding],
    news_30d_counts: Optional[Mapping[Tuple[int, int], int]] = None,
    *,
    min_delta_pct: float = DEFAULT_MIN_DELTA_PCT,
    conservation_tolerance_pct: float = DEFAULT_CONSERVATION_TOLERANCE_PCT,
    alias_similarity_threshold: float = DEFAULT_ALIAS_SIMILARITY_THRESHOLD,
    transfer_tolerance_pct: float = DEFAULT_TRANSFER_TOLERANCE_PCT,
    known_alias_groups: Optional[Mapping[int, int]] = None,
) -> DiffResult:
    """Compute longitudinal ownership deltas between two consecutive KSEI snapshots."""
    if curr_as_of <= prev_as_of:
        raise ValueError(f"curr_as_of ({curr_as_of}) must be strictly after prev_as_of ({prev_as_of})")

    news_map = news_30d_counts or {}

    prev_by_target: Dict[int, Dict[int, SnapshotHolding]] = defaultdict(dict)
    curr_by_target: Dict[int, Dict[int, SnapshotHolding]] = defaultdict(dict)
    holder_names: Dict[int, str] = {}

    for h in prev_holdings:
        prev_by_target[h.target_entity_id][h.holder_entity_id] = h
        if h.holder_name:
            holder_names[h.holder_entity_id] = h.holder_name
    for h in curr_holdings:
        curr_by_target[h.target_entity_id][h.holder_entity_id] = h
        if h.holder_name:
            holder_names[h.holder_entity_id] = h.holder_name

    all_targets = sorted(set(prev_by_target) | set(curr_by_target))
    deltas: List[OwnershipDelta] = []
    all_continuities: List[AliasContinuityEvent] = []

    def _emit(holder_id: int, target_id: int, prev_pct: float, curr_pct: float, kind: str) -> None:
        if kind not in VALID_DELTA_KINDS:
            raise ValueError(f"Invalid delta_kind: {kind!r}")
        cnt = int(news_map.get((holder_id, target_id), 0))
        deltas.append(
            OwnershipDelta(
                prev_as_of=prev_as_of,
                curr_as_of=curr_as_of,
                holder_entity_id=holder_id,
                target_entity_id=target_id,
                prev_pct=round(prev_pct, 4),
                curr_pct=round(curr_pct, 4),
                delta_pct=round(curr_pct - prev_pct, 4),
                delta_kind=kind,
                news_30d_count=cnt,
                is_unreported=(cnt == 0),
            )
        )

    for target_id in all_targets:
        prev_map = prev_by_target.get(target_id, {})
        curr_map = curr_by_target.get(target_id, {})

        disappeared = [prev_map[hid] for hid in sorted(prev_map) if hid not in curr_map]
        appeared = [curr_map[hid] for hid in sorted(curr_map) if hid not in prev_map]
        continuing_ids = sorted(set(prev_map) & set(curr_map))

        # Step 1: 0.01% conservation guard for alias-renamed holders
        cont_events, used_old, used_new, flip_shifts = _match_alias_continuities(
            target_id=target_id,
            disappeared=disappeared,
            appeared=appeared,
            conservation_tolerance_pct=conservation_tolerance_pct,
            similarity_threshold=alias_similarity_threshold,
            known_alias_groups=known_alias_groups,
        )
        all_continuities.extend(cont_events)
        for new_h in flip_shifts:
            _emit(new_h.holder_entity_id, target_id, 0.0, new_h.stake_pct, "custodian_shift")

        # Step 2: Seized-stake transfers (highest priority; overrides custodian/new_entry)
        for new_h in appeared:
            if new_h.holder_entity_id in used_new:
                continue
            if is_seized_stake_holder(new_h.holder_name):
                used_new.add(new_h.holder_entity_id)
                matched_old = _find_matching_outgoing(
                    new_h.stake_pct, disappeared, used_old, transfer_tolerance_pct
                )
                if matched_old is not None:
                    used_old.add(matched_old.holder_entity_id)
                _emit(new_h.holder_entity_id, target_id, 0.0, new_h.stake_pct, "seized_stake")

        for old_h in disappeared:
            if old_h.holder_entity_id in used_old:
                continue
            if is_seized_stake_holder(old_h.holder_name):
                used_old.add(old_h.holder_entity_id)
                _emit(old_h.holder_entity_id, target_id, old_h.stake_pct, 0.0, "seized_stake")

        # Step 3: Custodian transfers (custodian -> custodian on same issuer within tolerance)
        for new_h in appeared:
            if new_h.holder_entity_id in used_new:
                continue
            if not is_custodian_holder(new_h) or is_generic_holder(new_h):
                continue
            matched_old = _find_matching_outgoing(
                new_h.stake_pct,
                disappeared,
                used_old,
                transfer_tolerance_pct,
                predicate=lambda h: is_custodian_holder(h) and not is_generic_holder(h),
            )
            if matched_old is not None:
                used_new.add(new_h.holder_entity_id)
                used_old.add(matched_old.holder_entity_id)
                _emit(new_h.holder_entity_id, target_id, 0.0, new_h.stake_pct, "custodian_shift")

        # Step 4: Controller / holding-group rewire (controller -> controller on same issuer)
        for new_h in appeared:
            if new_h.holder_entity_id in used_new:
                continue
            if (new_h.holder_kind or "").lower() != "controller":
                continue
            matched_old = _find_matching_outgoing(
                new_h.stake_pct,
                disappeared,
                used_old,
                transfer_tolerance_pct,
                predicate=lambda h: (h.holder_kind or "").lower() in ("controller", "affiliate"),
            )
            if matched_old is not None:
                used_new.add(new_h.holder_entity_id)
                used_old.add(matched_old.holder_entity_id)
                _emit(new_h.holder_entity_id, target_id, 0.0, new_h.stake_pct, "group_rewire")

        # Step 5: Remaining pure new entries and exits
        for new_h in appeared:
            if new_h.holder_entity_id in used_new:
                continue
            if new_h.stake_pct > 0.0:
                _emit(new_h.holder_entity_id, target_id, 0.0, new_h.stake_pct, "new_entry")

        for old_h in disappeared:
            if old_h.holder_entity_id in used_old:
                continue
            if old_h.stake_pct > 0.0:
                _emit(old_h.holder_entity_id, target_id, old_h.stake_pct, 0.0, "exit")

        # Step 6: Continuing holders (same holder_entity_id on same target_entity_id)
        for hid in continuing_ids:
            old_h = prev_map[hid]
            new_h = curr_map[hid]
            delta = round(new_h.stake_pct - old_h.stake_pct, 4)
            old_kind = (old_h.holder_kind or "holder").lower()
            new_kind = (new_h.holder_kind or "holder").lower()

            if is_seized_stake_holder(new_h.holder_name) and abs(delta) >= min_delta_pct - 1e-9:
                _emit(hid, target_id, old_h.stake_pct, new_h.stake_pct, "seized_stake")
            elif (old_kind == "controller") != (new_kind == "controller"):
                _emit(hid, target_id, old_h.stake_pct, new_h.stake_pct, "group_rewire")
            elif is_custodian_holder(old_h) != is_custodian_holder(new_h):
                _emit(hid, target_id, old_h.stake_pct, new_h.stake_pct, "custodian_shift")
            elif delta >= min_delta_pct - 1e-9:
                _emit(hid, target_id, old_h.stake_pct, new_h.stake_pct, "accumulation")
            elif delta <= -(min_delta_pct - 1e-9):
                _emit(hid, target_id, old_h.stake_pct, new_h.stake_pct, "reduction")

    deltas.sort(key=lambda d: (d.prev_as_of, d.curr_as_of, d.target_entity_id, d.holder_entity_id))
    violations = check_conservation_violations(
        deltas=deltas,
        holder_names=holder_names,
        conservation_tolerance_pct=conservation_tolerance_pct,
        similarity_threshold=alias_similarity_threshold,
    )

    return DiffResult(
        prev_as_of=prev_as_of,
        curr_as_of=curr_as_of,
        deltas=tuple(deltas),
        alias_continuities=tuple(all_continuities),
        conservation_violations=violations,
    )
