"""SYS-243 (#525, ADR-036 R0): the entity-timeline research's dev draw.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r0_draws.py [--out PATH] [--seed N] [--exclude-draw FILE]

With seed 20261124, draws PER_TIER PERSON/ORGANIZATION entities from each mention tier (>= 1,000, 242-999, 20-241),
never one listed in reports/timeline_eval/test_entities_excluded.txt (one entity_id per line, `#` comments; the gate
run writes it). Then it picks the 72 h windows (WIB days: the day before, the peak day, the day after) around the
peak mention day, over the last WINDOW_DAYS days, of the BURSTS drawn top-tier entities with the highest peak. It
writes reports/timeline_eval/dev_entities.json for R1-R3 (SYS-240) and OPS-57's `moment` anchors. Read-only on the
database; `draw` is pure. An existing file holding another draw is never overwritten (OPS-60): the run exits 2 with
both sha256, and `--out` writes the draw elsewhere under the same rule. `--seed N` draws with another seed and
`--exclude-draw FILE` keeps every entity of an earlier draw out of this one (SYS-257: dev B, disjoint from dev A).
"""
import argparse
import hashlib
import json
import os
import random
import sys
from datetime import date, datetime, time, timedelta, timezone
from typing import Dict, List, NamedTuple, Sequence, Set, Tuple

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

SEED = 20261124
TIERS = (("top", 1000), ("mid", 242), ("tail", 20))     # a tier holds mentions >= its floor, below the one above
PER_TIER, BURSTS, WINDOW_DAYS = 10, 3, 60
WIB = timezone(timedelta(hours=7))
OUT_DIR = os.path.join(REPO, "reports", "timeline_eval")
EXCLUDED = os.path.join(OUT_DIR, "test_entities_excluded.txt")
OUT = os.path.join(OUT_DIR, "dev_entities.json")


class Entity(NamedTuple):
    entity_id: int
    name: str
    tier: str
    mentions: int


class Window(NamedTuple):
    entity_id: int
    peak_day: date
    start: datetime             # WIB midnight of the day before the peak
    end: datetime               # start + 72 h


class Draw(NamedTuple):
    entities: List[Entity]
    burst_windows: List[Window]


def tier_of(mentions: int):
    return next((name for name, floor in TIERS if mentions >= floor), None)


def read_excluded(path: str) -> Set[int]:
    """The entity_ids of the exclusion list (the first word of each line), or none when the file does not exist."""
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as f:
        return {int(line.split()[0]) for line in f if line.strip() and not line.lstrip().startswith("#")}


def draw(entities: Sequence[Tuple[int, str, int]], daily: Dict[int, Dict[date, int]], seed: int,
         excluded: Set[int], exclude_ids: Set[int] = frozenset()) -> Draw:
    """`entities`: (entity_id, name, mentions); `daily`: entity_id -> mentions per day, for the top tier;
    `exclude_ids`: the entities of an earlier draw, never drawn again beside the exclusion list's."""
    excluded = set(excluded) | set(exclude_ids)
    rng = random.Random(seed)
    drawn = []
    for name, _ in TIERS:
        pool = sorted(e for e in entities if tier_of(e[2]) == name and e[0] not in excluded)
        if len(pool) < PER_TIER:
            raise ValueError(f"tier {name}: {len(pool)} entities after the exclusion list, needs {PER_TIER}")
        drawn += [Entity(i, n, name, m) for i, n, m in sorted(rng.sample(pool, PER_TIER))]
    peaks = []
    for e in drawn:
        if e.tier != "top":
            continue
        days = daily.get(e.entity_id)
        if not days:
            raise ValueError(f"no daily mentions for top-tier entity {e.entity_id} ({e.name})")
        peak = max(days, key=lambda d: (days[d], -d.toordinal()))      # ties: the earliest day
        peaks.append((-days[peak], e.entity_id, peak))
    windows = []
    for _, entity_id, peak in sorted(peaks)[:BURSTS]:
        start = datetime.combine(peak - timedelta(days=1), time(), WIB)
        windows.append(Window(entity_id, peak, start, start + timedelta(hours=72)))
    return Draw(drawn, windows)


def to_json(seed: int, result: Draw) -> str:
    return json.dumps({
        "seed": seed,
        "entities": [e._asdict() for e in result.entities],
        "burst_windows": [{"entity_id": w.entity_id, "peak_day": w.peak_day.isoformat(),
                           "start": w.start.isoformat(), "end": w.end.isoformat()} for w in result.burst_windows],
    }, ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="The entity-timeline research's dev draw (SYS-243).")
    parser.add_argument("--out", help=f"write the draw here instead of {OUT}; an existing other draw is refused")
    parser.add_argument("--seed", type=int, default=SEED, help=f"the draw's seed (default {SEED})")
    parser.add_argument("--exclude-draw", action="append", default=[],
                        help="a draw file whose entities are never drawn again (repeatable)")
    args = parser.parse_args()
    out, seed = args.out or OUT, args.seed
    from dotenv import load_dotenv
    load_dotenv(os.path.join(REPO, ".env"))
    from sqlalchemy import text
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    excluded = read_excluded(EXCLUDED)
    for path in args.exclude_draw:
        if not os.path.exists(path):
            raise SystemExit(f"no draw at {path} to exclude")
        with open(path, encoding="utf-8") as f:
            excluded |= {e["entity_id"] for e in json.load(f)["entities"]}
    with SQLAlchemyClient().get_session() as session:
        entities = [tuple(r) for r in session.execute(text(
            "SELECT e.entity_id, e.name, count(*) FROM entities e JOIN entity_mentions m USING (entity_id) "
            "WHERE e.entity_type IN ('PERSON', 'ORGANIZATION') GROUP BY 1, 2 HAVING count(*) >= :floor"),
            {"floor": TIERS[-1][1]}).fetchall()]
        top = [e[0] for e in entities if tier_of(e[2]) == "top" and e[0] not in excluded]
        daily = {}
        for entity_id, day, n in session.execute(text(
                "SELECT entity_id, posted_at, count(*) FROM entity_mentions WHERE entity_id = ANY(:ids) "
                "AND posted_at >= current_date - :days GROUP BY 1, 2"), {"ids": top, "days": WINDOW_DAYS}):
            daily.setdefault(entity_id, {})[day] = n
    result = draw(entities, daily, seed, excluded)
    content = to_json(seed, result).encode("utf-8")

    print(f"exclusion list: {len(excluded)} entities" + ("" if os.path.exists(EXCLUDED) else f" (no {EXCLUDED})"))
    for name, _ in TIERS:
        pool = sum(tier_of(e[2]) == name and e[0] not in excluded for e in entities)
        print(f"{name}: {sum(e.tier == name for e in result.entities)} drawn of {pool}: " + ", ".join(
            f"{e.name} ({e.mentions})" for e in result.entities if e.tier == name))
    names = {e.entity_id: e.name for e in result.entities}
    for w in result.burst_windows:
        print(f"burst: {names[w.entity_id]} peak {w.peak_day} ({daily[w.entity_id][w.peak_day]} mentions), "
              f"{w.start.isoformat()} .. {w.end.isoformat()}")
    new_sha = hashlib.sha256(content).hexdigest()
    if os.path.exists(out):
        with open(out, "rb") as f:
            old = f.read()
        if old != content:
            # the pool and the burst windows follow today's counts, so a later run draws another set (OPS-60)
            print(f"refused: {out} holds another draw (sha256 {hashlib.sha256(old).hexdigest()}); this run's draw "
                  f"is sha256 {new_sha}. Nothing written; pass --out to write it elsewhere", file=sys.stderr)
            return 2
        print(f"unchanged: {out} already holds this draw (sha256 {new_sha})")
        return 0
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "wb") as f:
        f.write(content)
    print(f"wrote {out} (sha256 {new_sha})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
