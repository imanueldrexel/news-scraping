"""SYS-259 (#549, ADR-036 build lane 1/5): the entity timeline's nightly part that needs no model call --
event vectors, syndication collapse and atoms -- written to `events` / `event_members`.

One night over the active window (the `day` and the WINDOW_DAYS - 1 days before it, by posted_at):
  1. the articles central to at least one entity they mention (`core/entity_central`, the /entitas rule) and not an
     `evorg2` template (market wrap / commodity price / data release) -- the rows a timeline can hold;
  2. a vector per article (`core/event_vectors`, one day file per article date; only missing ones are embedded);
  3. copy groups (`core/syndication`, MinHash) and, over the groups' canonical articles, atoms (`core/event_atoms`,
     complete linkage at ATOM_CUT with the hard vetoes). The corpus has no target entity, so the vetoes read with
     target 0 and every mentioned entity counts as a co-entity.
Until the pair judge exists (SYS-260) every atom is its own moment: one `events` row, its articles and their copies
in `event_members`. An atom takes the id of an event its articles are already in (the lowest not taken by another
atom), so a second run of a day changes nothing and a late copy joins its canonical's event instead of making one.
A merged or emptied event is retired with its successor; ids are never reused. Idempotent. No model and no
usage row: the encoder is local.
"""
import logging
import os
import time
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence

import numpy as np
from sqlalchemy import text

from newscrawler.core import entity_central, event_atoms, event_card, event_vectors, syndication

logger = logging.getLogger(__name__)

TASK = "timeline"
WINDOW_DAYS = 3                 # ADR-036: atoms form within 72 h
ATOM_CUT = 0.07                 # ADR-036 R3: the loosest cut below every dev hard negative (SYS-240)
SYNDICATION_RULE = "minhash"    # ADR-036 R1
CORPUS_TARGET = 0               # no entity id is 0: at corpus level every co-entity counts (event_card.veto)
WIB = timezone(timedelta(hours=7))
EVENT_VEC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                             "EVENT_VEC")


class Counts(NamedTuple):
    articles: int       # central, non-template articles of the window
    groups: int         # copy groups among them
    atoms: int


class _Row(NamedTuple):
    sitemap_id: int
    source: str
    published_at: datetime
    headline: str
    body: str
    lead: str
    entities: Dict[int, str]


def _posted(day: date) -> int:
    return int(day.strftime("%Y%m%d"))


def _load_window(session, day: date) -> List[_Row]:
    lo, hi = _posted(day - timedelta(days=WINDOW_DAYS - 1)), _posted(day)
    rows = session.execute(text(
        "SELECT s.sitemap_id, s.sources, COALESCE(s.published_at, to_timestamp(CAST(s.posted_at AS text) "
        "|| ' +07', 'YYYYMMDD TZH')) AS published_at, s.headline, a.extracted_text, "
        "MAX(m.event_type) AS event_type FROM sitemaps s JOIN articles a ON a.sitemap_id = s.sitemap_id "
        "JOIN entity_mentions m ON m.sitemap_id = s.sitemap_id WHERE s.posted_at BETWEEN :lo AND :hi "
        "GROUP BY s.sitemap_id, s.sources, s.published_at, s.posted_at, s.headline, a.extracted_text "
        "ORDER BY s.sitemap_id"), {"lo": lo, "hi": hi}).fetchall()
    rows = event_atoms.filter_evorg2(rows, {r.sitemap_id: r.event_type for r in rows})
    ids = [r.sitemap_id for r in rows]
    mentioned: Dict[int, Dict[int, str]] = {}
    for sid, eid, name in session.execute(text(
            "SELECT DISTINCT m.sitemap_id, m.entity_id, e.name FROM entity_mentions m "
            "JOIN entities e USING (entity_id) WHERE m.sitemap_id = ANY(:ids)"), {"ids": ids}):
        mentioned.setdefault(sid, {})[eid] = name
    names = entity_central.names_of(session, sorted({e for m in mentioned.values() for e in m}))
    out = []
    for r in rows:
        entities = mentioned.get(r.sitemap_id, {})
        if entity_central.central_entity_ids(r.headline, r.extracted_text, {e: names.get(e, []) for e in entities}):
            out.append(_Row(r.sitemap_id, r.sources, r.published_at, r.headline or "", r.extracted_text or "",
                            entity_central.lead_of(r.extracted_text), entities))
    return out


def _vectors(rows: Sequence[_Row], encoder: Dict, embed: Callable, vec_dir: str):
    """sitemap_id -> vector for every row, embedding only the ones the article date's day file lacks."""
    by_day: Dict[date, List[_Row]] = {}
    for r in rows:
        by_day.setdefault(r.published_at.astimezone(WIB).date(), []).append(r)
    vectors: Dict[int, np.ndarray] = {}
    embedded = 0
    for d, day_rows in sorted(by_day.items()):
        stored: Dict[int, np.ndarray] = {}
        if d in event_vectors.list_days(vec_dir):
            ids, vecs = event_vectors.read_day(vec_dir, d, encoder)
            stored = dict(zip(ids.tolist(), vecs))
        missing = [r for r in day_rows if r.sitemap_id not in stored]
        if missing:
            new = embed([f"{r.headline}. {r.lead}" for r in missing])
            stored.update({r.sitemap_id: v for r, v in zip(missing, new)})
            embedded += len(missing)
            event_vectors.write_day(vec_dir, d, list(stored), np.asarray(list(stored.values())), encoder)
        vectors.update({r.sitemap_id: stored[r.sitemap_id] for r in day_rows})
    return vectors, embedded


def _persist(session, atoms: Sequence[event_card.Atom], members_of: Dict[int, List[int]]) -> None:
    """Write each atom as one event: its canonical articles and their copies. `members_of` maps a canonical
    sitemap_id to every article of its copy group."""
    claimed, touched, successor = set(), set(), {}
    for atom in atoms:
        members = [m for a in atom.articles for m in members_of[a.sitemap_id]]
        existing = sorted({r[0] for r in session.execute(text(
            "SELECT event_id FROM event_members WHERE sitemap_id = ANY(:ids)"), {"ids": members})})
        keep = next((e for e in existing if e not in claimed), None)
        if keep is None:
            keep = session.execute(text("INSERT INTO events (status) VALUES ('active') RETURNING event_id")).scalar()
        claimed.add(keep)
        touched.add(keep)
        for a in atom.articles:
            for sid in members_of[a.sitemap_id]:
                session.execute(text(
                    "INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key) "
                    "VALUES (:e, :s, :c, :k) ON CONFLICT (sitemap_id) DO UPDATE SET event_id = EXCLUDED.event_id, "
                    "canonical_sitemap_id = EXCLUDED.canonical_sitemap_id, atom_key = EXCLUDED.atom_key "
                    "WHERE (event_members.event_id, event_members.canonical_sitemap_id, event_members.atom_key) "
                    "IS DISTINCT FROM (EXCLUDED.event_id, EXCLUDED.canonical_sitemap_id, EXCLUDED.atom_key)"),
                    {"e": keep, "s": sid, "c": a.sitemap_id, "k": atom.atom_id})
        for other in existing:
            if other != keep:
                touched.add(other)
                successor.setdefault(other, keep)
    # an event no atom kept and whose members all moved is retired, pointing at where the first of them went
    for other in sorted(touched - claimed):
        session.execute(text("UPDATE events SET status = 'retired', successor_id = :k, updated_at = NOW() "
                             "WHERE event_id = :o AND status <> 'retired' AND NOT EXISTS "
                             "(SELECT 1 FROM event_members WHERE event_id = :o)"), {"o": other, "k": successor[other]})
    _refresh(session, sorted(touched))


def _refresh(session, event_ids: Sequence[int]) -> None:
    """Recount the touched events from their members; `updated_at` moves only when a value does."""
    session.execute(text(
        "WITH agg AS (SELECT m.event_id, COUNT(*) AS n, COUNT(DISTINCT m.canonical_sitemap_id) AS nc, "
        "COUNT(DISTINCT s.sources) AS no, MIN(d.day) AS first_day, MAX(d.day) AS last_day FROM event_members m "
        "JOIN sitemaps s ON s.sitemap_id = m.sitemap_id CROSS JOIN LATERAL (SELECT COALESCE("
        "(s.published_at AT TIME ZONE 'Asia/Jakarta')::date, to_date(CAST(s.posted_at AS text), 'YYYYMMDD')) AS day) d "
        "WHERE m.event_id = ANY(:ids) GROUP BY m.event_id) "
        "UPDATE events e SET n_articles = agg.n, n_canonical = agg.nc, n_outlets = agg.no, "
        "first_date = agg.first_day, last_date = agg.last_day, "
        "event_date = agg.first_day + (agg.last_day - agg.first_day) / 2, updated_at = NOW() FROM agg "
        "WHERE e.event_id = agg.event_id AND (e.n_articles, e.n_canonical, e.n_outlets, e.first_date, e.last_date, "
        "e.event_date) IS DISTINCT FROM (agg.n, agg.nc, agg.no, agg.first_day, agg.last_day, "
        "agg.first_day + (agg.last_day - agg.first_day) / 2)"), {"ids": list(event_ids)})
    session.execute(text(
        "UPDATE events SET n_articles = 0, n_canonical = 0, n_outlets = 0, updated_at = NOW() "
        "WHERE event_id = ANY(:ids) AND n_articles > 0 "
        "AND NOT EXISTS (SELECT 1 FROM event_members m WHERE m.event_id = events.event_id)"),
        {"ids": list(event_ids)})


def build(client, day: date, *, encoder: Dict, embed: Callable, vec_dir: str) -> Counts:
    """One night's vectors, copy groups and atoms for `day`'s window; the database part commits together."""
    with client.get_session() as session:
        rows = _load_window(session, day)
    vectors, embedded = _vectors(rows, encoder, embed, vec_dir)
    groups = syndication.collapse([syndication.Article(r.sitemap_id, r.source, r.published_at, r.headline, r.body)
                                   for r in rows], rule=SYNDICATION_RULE)
    by_id = {r.sitemap_id: r for r in rows}
    canon = [by_id[g.canonical.sitemap_id] for g in groups]
    atoms = event_atoms.build_atoms(
        [event_card.Article(r.sitemap_id, r.published_at, r.headline, r.lead, r.entities) for r in canon],
        [vectors[r.sitemap_id] for r in canon], ATOM_CUT, CORPUS_TARGET)
    members_of = {g.canonical.sitemap_id: [a.sitemap_id for a in g.members] for g in groups}
    with client.get_session() as session:
        _persist(session, atoms, members_of)
        session.commit()
    logger.info(f"timeline {day}: {len(rows)} articles, {len(groups)} groups, {len(atoms)} atoms, "
                f"{embedded} embedded")
    return Counts(len(rows), len(groups), len(atoms))


def run(client, day: Optional[date] = None, *, encoder: Optional[Dict] = None, embed: Optional[Callable] = None,
        vec_dir: Optional[str] = None) -> Counts:
    """`build` bracketed by its crawl_log row (task 'timeline'); a failure is recorded and re-raised."""
    day = day or datetime.now(WIB).date()
    started = time.monotonic()
    with client.get_session() as session:
        log_id = session.execute(text("INSERT INTO crawl_log (website, task, status, started_at) "
                                      "VALUES ('ALL', :t, 'started', NOW()) RETURNING log_id"), {"t": TASK}).scalar()
        session.commit()
    try:
        if encoder is None or embed is None:
            encoder, embed = event_vectors.load_encoder()
        counts = build(client, day, encoder=encoder, embed=embed, vec_dir=vec_dir or EVENT_VEC_DIR)
    except Exception as e:
        _finish(client, log_id, "failed", None, f"{type(e).__name__}: {e}"[:500])
        raise
    note = (f"articles={counts.articles} groups={counts.groups} atoms={counts.atoms} "
            f"runtime_s={time.monotonic() - started:.1f}")
    _finish(client, log_id, "completed", counts.articles, note)
    return counts


def _finish(client, log_id: int, status: str, count: Optional[int], note: Optional[str]) -> None:
    with client.get_session() as session:
        session.execute(text("UPDATE crawl_log SET status = :s, article_count = :c, error_msg = :e, "
                             "finished_at = NOW() WHERE log_id = :i"),
                        {"s": status, "c": count, "e": note, "i": log_id})
        session.commit()
