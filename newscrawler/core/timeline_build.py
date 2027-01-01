"""SYS-259 (#549, ADR-036 build lane 1/5): the entity timeline's nightly part that needs no model call --
event vectors, syndication collapse and atoms -- written to `events` / `event_members`.

One night over the active window (the `day` and the WINDOW_DAYS - 1 days before it, by posted_at):
  1. the articles central to at least one entity they mention (`core/entity_central`, the /entitas rule) and not an
     `evorg2` template (market wrap / commodity price / data release) -- the rows a timeline can hold;
  2. a vector per article (`core/event_vectors`, one day file per article date; only missing ones are embedded);
  3. copy groups (`core/syndication`, MinHash) and, over the groups' canonical articles, atoms (`core/event_atoms`,
     complete linkage at ATOM_CUT with the hard vetoes). The corpus has no target entity, so the vetoes read with
     target 0 and every mentioned entity counts as a co-entity.
Without a judge (`build(..., judge=None)`) every atom is its own moment: one `events` row, its articles and their
copies in `event_members`. With one (SYS-260, scripts/build_timeline.py), the atoms are cut at SYS-252's arm's
MOMENT_ATOM_CUT and `event_moments.form_moments_topk` joins them into moments, its components judged in parallel;
the articles of a frozen event are left out, so a frozen moment is never judged again, and after the write every
event with no new member for FREEZE_DAYS is frozen. A unit (an atom, or a moment) takes the id of the event its
articles are already in that it overlaps most (`event_moments.carry_ids`, Hungarian on member Jaccard), so a second
run of a day changes nothing and a late copy joins its canonical's event instead of making one. A merged or emptied
event is retired with its successor; ids are never reused. Idempotent: a second night asks only uncached pairs.
"""
import json
import logging
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

import numpy as np
from sqlalchemy import text

from newscrawler.core import (
    entity_central,
    event_atoms,
    event_card,
    event_moments,
    event_vectors,
    moment_label,
    moment_salience,
    story_arc_dag,
    syndication,
)

logger = logging.getLogger(__name__)

TASK = "timeline"
WINDOW_DAYS = 3                 # ADR-036: atoms form within 72 h
ATOM_CUT = 0.07                 # ADR-036 R3: the loosest cut below every dev hard negative (SYS-240)
MOMENT_ATOM_CUT = 0.00          # SYS-260: SYS-252's arm `central_anchor_c000`, the arm the judge was measured on
JUDGE_WORKERS = 8               # components judged at once (each component's merges stay in order)
SYNDICATION_RULE = "minhash"    # ADR-036 R1
CORPUS_TARGET = 0               # no entity id is 0: at corpus level every co-entity counts (event_card.veto)
WIB = timezone(timedelta(hours=7))
EVENT_VEC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                             "EVENT_VEC")
HISTORY_TOP_ENTITIES = 460
HISTORY_STATE_FILE = "history_state.json"
MIN_ENTITY_CENTRAL_SHARE = 0.10  # SYS-290 (Option A, SYS-289): drop low-share cross-entity bridges


class Counts(NamedTuple):
    articles: int       # central, non-template articles of the window
    groups: int         # copy groups among them
    atoms: int
    moments: int = 0    # SYS-260, with a judge: the moments the atoms formed
    judge_calls: int = 0
    spend_usd: float = 0.0
    stopped: Optional[str] = None   # why the judge stopped early (the cap, a provider error); the rest stays split
    labelled: int = 0               # SYS-261: events whose label row was updated
    label_calls: int = 0
    label_spend_usd: float = 0.0
    entity_events: int = 0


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


def _load_window(session, day: date, entity_ids: Optional[Set[int]] = None) -> List[_Row]:
    if entity_ids is not None and not entity_ids:
        return []
    lo, hi = _posted(day - timedelta(days=WINDOW_DAYS - 1)), _posted(day)
    params: Dict[str, object] = {"lo": lo, "hi": hi}
    entity_filter = ""
    if entity_ids is not None:
        entity_filter = " AND m.entity_id = ANY(:eids)"
        params["eids"] = sorted(entity_ids)
    rows = session.execute(text(
        "SELECT s.sitemap_id, s.sources, COALESCE(s.published_at, to_timestamp(CAST(s.posted_at AS text) "
        "|| ' +07', 'YYYYMMDD TZH')) AS published_at, s.headline, a.extracted_text, "
        "MAX(m.event_type) AS event_type FROM sitemaps s JOIN articles a ON a.sitemap_id = s.sitemap_id "
        f"JOIN entity_mentions m ON m.sitemap_id = s.sitemap_id WHERE s.posted_at BETWEEN :lo AND :hi{entity_filter} "
        "GROUP BY s.sitemap_id, s.sources, s.published_at, s.posted_at, s.headline, a.extracted_text "
        "ORDER BY s.sitemap_id"), params).fetchall()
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
        central = entity_central.central_entity_ids(r.headline, r.extracted_text, {e: names.get(e, []) for e in entities})
        if central and (entity_ids is None or (central & entity_ids)):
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


def _judgeable(rows: Sequence[_Row], frozen_members: Set[int]) -> List[_Row]:
    """The rows a judged night may re-form: an article of a frozen event stays where it is, never judged again."""
    return [r for r in rows if r.sitemap_id not in frozen_members]


def _judged_moments(atoms: Sequence[event_card.Atom], judge: Callable,
                    max_articles: Optional[int] = None) -> event_moments.Run:
    """`event_moments.form_moments_topk` over each component of the window's edge graph, JUDGE_WORKERS at a time.
    `max_articles` is SYS-266's research cap on a moment's articles (None in production)."""
    comps = event_moments.components(atoms)
    multi = [c for c in comps if len(c) > 1]
    with ThreadPoolExecutor(max_workers=JUDGE_WORKERS) as pool:
        runs = list(pool.map(lambda c: event_moments.form_moments_topk(c, judge, CORPUS_TARGET,
                                                                       max_articles=max_articles), multi))
    moments = [tuple(c) for c in comps if len(c) == 1] + [m for r in runs for m in r.moments]
    return event_moments.Run(event_moments._moments(moments), [j for r in runs for j in r.judgments], set(),
                             sum(r.proposals_left for r in runs), next((r.stopped for r in runs if r.stopped), None))


def _persist(session, units: Sequence[Sequence[event_card.Atom]],
             members_of: Dict[int, List[int]]) -> List[Tuple[int, Sequence[event_card.Atom]]]:
    """Write each unit (an atom, or a judged moment of atoms) as one event: its canonical articles and their copies.
    `members_of` maps a canonical sitemap_id to every article of its copy group."""
    if not units:
        return []
    unit_members = [[m for atom in unit for a in atom.articles for m in members_of[a.sitemap_id]] for unit in units]
    previous: Dict[int, Set[int]] = {}
    for event_id, sid in session.execute(text(
            "SELECT event_id, sitemap_id FROM event_members WHERE event_id IN "
            "(SELECT event_id FROM event_members WHERE sitemap_id = ANY(:ids))"),
            {"ids": [m for members in unit_members for m in members]}):
        previous.setdefault(event_id, set()).add(sid)
    kept = event_moments.carry_ids({e: frozenset(s) for e, s in previous.items()},
                                   [frozenset(m) for m in unit_members])
    claimed, touched, successor = set(), set(previous), {}
    claimed_units: List[Tuple[int, Sequence[event_card.Atom]]] = []
    for unit, members, keep in zip(units, unit_members, kept):
        if keep is None:
            keep = session.execute(text("INSERT INTO events (status) VALUES ('active') RETURNING event_id")).scalar()
        claimed.add(keep)
        touched.add(keep)
        claimed_units.append((keep, unit))
        for atom in unit:
            for a in atom.articles:
                for sid in members_of[a.sitemap_id]:
                    session.execute(text(
                        "INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key) "
                        "VALUES (:e, :s, :c, :k) ON CONFLICT (sitemap_id) DO UPDATE SET event_id = EXCLUDED.event_id, "
                        "canonical_sitemap_id = EXCLUDED.canonical_sitemap_id, atom_key = EXCLUDED.atom_key "
                        "WHERE (event_members.event_id, event_members.canonical_sitemap_id, event_members.atom_key) "
                        "IS DISTINCT FROM (EXCLUDED.event_id, EXCLUDED.canonical_sitemap_id, EXCLUDED.atom_key)"),
                        {"e": keep, "s": sid, "c": a.sitemap_id, "k": atom.atom_id})
        for other, old in previous.items():
            if other != keep and old & set(members):
                best = successor.get(other)
                if best is None or len(old & set(members)) > best[1]:
                    successor[other] = (keep, len(old & set(members)))
    successor = {other: keep for other, (keep, _) in successor.items()}
    # an event no unit kept and whose members all moved is retired, pointing at where most of them went
    for other in sorted(touched - claimed):
        session.execute(text("UPDATE events SET status = 'retired', successor_id = :k, updated_at = NOW() "
                             "WHERE event_id = :o AND status <> 'retired' AND NOT EXISTS "
                             "(SELECT 1 FROM event_members WHERE event_id = :o)"), {"o": other, "k": successor[other]})
    _refresh(session, sorted(touched))
    return claimed_units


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


def _frozen_members(session, sitemap_ids: Sequence[int]) -> Set[int]:
    return {r[0] for r in session.execute(text(
        "SELECT m.sitemap_id FROM event_members m JOIN events e ON e.event_id = m.event_id "
        "WHERE e.status = 'frozen' AND m.sitemap_id = ANY(:ids)"), {"ids": list(sitemap_ids)})}


def _freeze(session, day: date) -> int:
    """Freeze every active event with no new member for FREEZE_DAYS (`event_moments.frozen`)."""
    last = {r[0]: r[1] for r in session.execute(text("SELECT event_id, last_date FROM events WHERE status = 'active'"))}
    ids = sorted(event_moments.frozen(last, day))
    if ids:
        session.execute(text("UPDATE events SET status = 'frozen', updated_at = NOW() WHERE event_id = ANY(:ids)"),
                        {"ids": ids})
    return len(ids)


def _label_events(session, claimed_units: Sequence[Tuple[int, Sequence[event_card.Atom]]],
                  by_id: Dict[int, _Row], labeller) -> int:
    """Generate and pre-check labels for changed non-singleton events; unchanged members cost $0."""
    if not claimed_units:
        return 0
    event_ids = sorted({eid for eid, _ in claimed_units})
    existing = {
        r[0]: (r[1], r[2]) for r in session.execute(text(
            "SELECT event_id, label, label_member_hash FROM events WHERE event_id = ANY(:ids)"), {"ids": event_ids})
    }
    members_by_event: Dict[int, List[int]] = {}
    for eid, sid in session.execute(text(
            "SELECT event_id, sitemap_id FROM event_members WHERE event_id = ANY(:ids)"), {"ids": event_ids}):
        members_by_event.setdefault(eid, []).append(sid)

    updated = 0
    for event_id, unit in claimed_units:
        event_sids = members_by_event.get(event_id, ())
        mhash = moment_label.member_hash(event_sids)
        old_label, old_hash = existing.get(event_id, (None, None))
        if old_hash == mhash and old_label is not None:
            continue
        medoid_atom = event_card.medoid(unit)
        medoid_art = min(medoid_atom.articles, key=lambda a: (a.published_at, a.sitemap_id))
        rest = sorted((a for atom in unit for a in atom.articles if a.sitemap_id != medoid_art.sitemap_id),
                      key=lambda a: (a.published_at, a.sitemap_id))
        canon_arts = [medoid_art] + rest
        label_articles = [
            moment_label.LabelArticle(by_id[a.sitemap_id].sitemap_id, by_id[a.sitemap_id].published_at,
                                      by_id[a.sitemap_id].source, by_id[a.sitemap_id].headline,
                                      by_id[a.sitemap_id].lead)
            for a in canon_arts if a.sitemap_id in by_id
        ]
        res = labeller.label_moment(label_articles, medoid_art.headline)
        transient = res.reason is not None and not res.reason.startswith(("unsupported_", "empty_label", "reply_cut"))
        new_hash = None if transient else mhash
        new_label = old_label if (transient and old_label is not None) else res.label
        session.execute(text(
            "UPDATE events SET label = :l, label_member_hash = :h, label_model = :m, label_refused = :ref, "
            "updated_at = NOW() WHERE event_id = :id AND (label, label_member_hash, label_model, label_refused) "
            "IS DISTINCT FROM (:l, :h, :m, :ref)"),
            {"id": event_id, "l": new_label, "h": new_hash, "m": res.model, "ref": res.refused})
        updated += 1
    return updated


def rebuild_entity_events(session) -> int:
    """Rebuild `entity_events` from non-retired `events` with salience and deterministic display selection."""
    ev_rows = session.execute(text(
        "SELECT event_id, first_date, last_date, event_date, n_articles FROM events "
        "WHERE status <> 'retired' AND event_date IS NOT NULL")).fetchall()
    if not ev_rows:
        session.execute(text("DELETE FROM entity_events"))
        return 0
    ev_dates = {r[0]: (r[1], r[2], r[3]) for r in ev_rows}
    ev_n_articles = {r[0]: int(r[4] or 0) for r in ev_rows}

    member_rows = session.execute(text(
        "SELECT em.event_id, em.sitemap_id, em.canonical_sitemap_id, s.sources, s.headline, a.extracted_text "
        "FROM event_members em JOIN events e ON e.event_id = em.event_id "
        "JOIN sitemaps s ON s.sitemap_id = em.sitemap_id JOIN articles a ON a.sitemap_id = em.sitemap_id "
        "WHERE e.status <> 'retired' AND e.event_date IS NOT NULL ORDER BY em.event_id, em.sitemap_id")).fetchall()
    sids = sorted({r[1] for r in member_rows})
    mentioned: Dict[int, List[int]] = {}
    if sids:
        for sid, eid in session.execute(text(
                "SELECT DISTINCT sitemap_id, entity_id FROM entity_mentions WHERE sitemap_id = ANY(:sids)"),
                {"sids": sids}):
            mentioned.setdefault(sid, []).append(eid)
    all_eids = sorted({eid for eids in mentioned.values() for eid in eids})
    names = entity_central.names_of(session, all_eids)
    patterns = {eid: entity_central.names_pattern(names[eid]) for eid in all_eids if eid in names}

    canon_sources: Dict[int, Dict[int, str]] = {}
    event_article_counts: Dict[int, int] = {}
    central_counts: Dict[Tuple[int, int], int] = {}
    entity_canons: Dict[Tuple[int, int], Set[int]] = {}
    article_central_cache: Dict[int, Set[int]] = {}
    for ev_id, sid, canon_sid, source, headline, body in member_rows:
        event_article_counts[ev_id] = event_article_counts.get(ev_id, 0) + 1
        ev_canon = canon_sources.setdefault(ev_id, {})
        if sid == canon_sid or canon_sid not in ev_canon:
            ev_canon[canon_sid] = source
        if sid not in article_central_cache:
            lead = entity_central.lead_of(body)
            article_central_cache[sid] = {
                eid for eid in mentioned.get(sid, ())
                if patterns.get(eid) is not None and entity_central.is_central(patterns[eid], headline, lead)
            }
        for eid in article_central_cache[sid]:
            key = (eid, ev_id)
            central_counts[key] = central_counts.get(key, 0) + 1
            entity_canons.setdefault(key, set()).add(canon_sid)

    central_counts = {
        (eid, ev_id): ccount
        for (eid, ev_id), ccount in central_counts.items()
        if ccount / max(ev_n_articles.get(ev_id, 0), event_article_counts.get(ev_id, 0), 1)
        >= MIN_ENTITY_CENTRAL_SHARE
    }
    if not central_counts:
        session.execute(text("DELETE FROM entity_events"))
        return 0

    central_eids = sorted({eid for eid, _ in central_counts})
    min_day = min(d1 for d1, _, _ in ev_dates.values() if d1 is not None) - timedelta(
        days=moment_salience.BASELINE_DAYS + 1)
    max_day = max(d2 for _, d2, _ in ev_dates.values() if d2 is not None)
    lo, hi = _posted(min_day - timedelta(days=1)), _posted(max_day + timedelta(days=1))

    daily_d: Dict[date, int] = {
        r[0]: int(r[1]) for r in session.execute(text(
            "SELECT COALESCE((s.published_at AT TIME ZONE 'Asia/Jakarta')::date, "
            "to_date(CAST(s.posted_at AS text), 'YYYYMMDD')) AS day, COUNT(*) FROM sitemaps s "
            "JOIN articles a ON a.sitemap_id = s.sitemap_id WHERE s.posted_at BETWEEN :lo AND :hi GROUP BY 1"),
            {"lo": lo, "hi": hi})
    }
    daily_r: Dict[int, Dict[date, int]] = {}
    for eid, day_val, cnt in session.execute(text(
            "SELECT m.entity_id, COALESCE((s.published_at AT TIME ZONE 'Asia/Jakarta')::date, "
            "to_date(CAST(s.posted_at AS text), 'YYYYMMDD')) AS day, COUNT(*) FROM entity_mentions m "
            "JOIN sitemaps s ON s.sitemap_id = m.sitemap_id WHERE m.entity_id = ANY(:eids) "
            "AND s.posted_at BETWEEN :lo AND :hi GROUP BY 1, 2"), {"eids": central_eids, "lo": lo, "hi": hi}):
        daily_r.setdefault(eid, {})[day_val] = int(cnt)

    total_d = sum(daily_d.values())
    total_r = sum(sum(d.values()) for d in daily_r.values())
    p_global = total_r / (max(1, len(central_eids)) * max(1, total_d)) if total_d else 0.0
    refer_back_outlets = story_arc_dag.load_refer_back_outlets(session)

    scored_by_entity: Dict[int, List[Tuple[int, date, int, float]]] = {}
    for (eid, ev_id), ccount in sorted(central_counts.items()):
        d1, d2, ev_date = ev_dates[ev_id]
        span_days = [d1 + timedelta(days=k) for k in range((d2 - d1).days + 1)] if d1 and d2 else [ev_date]
        cluster_days = [(daily_r.get(eid, {}).get(d, 0), daily_d.get(d, 0)) for d in span_days]
        b_start = (d1 or ev_date) - timedelta(days=moment_salience.BASELINE_DAYS + 1)
        b_end = (d1 or ev_date) - timedelta(days=2)
        base_days = [b_start + timedelta(days=k) for k in range((b_end - b_start).days + 1)]
        base_r = sum(daily_r.get(eid, {}).get(d, 0) for d in base_days)
        base_d = sum(daily_d.get(d, 0) for d in base_days)
        ev_canon = canon_sources.get(ev_id, {})
        ent_outlet_counts = Counter(
            ev_canon[csid] for csid in entity_canons.get((eid, ev_id), ()) if csid in ev_canon
        )
        sal = moment_salience.score(
            ent_outlet_counts,
            cluster_days=cluster_days,
            baseline_r=base_r,
            baseline_d=base_d,
            p_global=p_global,
            refer_back_outlets=refer_back_outlets.get(ev_id, 0),
        )
        scored_by_entity.setdefault(eid, []).append((ev_id, ev_date, ccount, sal))

    rows_to_upsert = []
    for eid, items in sorted(scored_by_entity.items()):
        shown_ids = moment_salience.select_shown([moment_salience.Candidate(ev, d, s) for ev, d, _, s in items])
        for ev_id, _, ccount, sal in items:
            rows_to_upsert.append({"e": eid, "ev": ev_id, "cc": ccount, "s": sal, "sh": ev_id in shown_ids})

    new_pairs = {(r["e"], r["ev"]) for r in rows_to_upsert}
    existing_pairs = {(r[0], r[1]) for r in session.execute(text("SELECT entity_id, event_id FROM entity_events"))}
    for eid, ev_id in sorted(existing_pairs - new_pairs):
        session.execute(text("DELETE FROM entity_events WHERE entity_id = :e AND event_id = :ev"),
                        {"e": eid, "ev": ev_id})
    for row in rows_to_upsert:
        session.execute(text(
            "INSERT INTO entity_events (entity_id, event_id, central_count, salience, shown) "
            "VALUES (:e, :ev, :cc, :s, :sh) ON CONFLICT (entity_id, event_id) DO UPDATE SET "
            "central_count = EXCLUDED.central_count, salience = EXCLUDED.salience, shown = EXCLUDED.shown "
            "WHERE (entity_events.central_count, entity_events.salience, entity_events.shown) "
            "IS DISTINCT FROM (EXCLUDED.central_count, EXCLUDED.salience, EXCLUDED.shown)"), row)
    return len(rows_to_upsert)


def build(client, day: date, *, encoder: Dict, embed: Callable, vec_dir: str,
          judge: Optional[Callable] = None, labeller=None) -> Counts:
    """One night's vectors, copy groups and atoms for `day`'s window, joined into moments by `judge` when one is
    given (`event_judge.PairJudge`); labelled by `labeller` (`moment_label.MomentLabeller`) and ranked into
    `entity_events`; the database part commits together."""
    with client.get_session() as session:
        rows = _load_window(session, day)
        if judge is not None:
            rows = _judgeable(rows, _frozen_members(session, [r.sitemap_id for r in rows]))
    vectors, embedded = _vectors(rows, encoder, embed, vec_dir)
    groups = syndication.collapse([syndication.Article(r.sitemap_id, r.source, r.published_at, r.headline, r.body)
                                   for r in rows], rule=SYNDICATION_RULE)
    by_id = {r.sitemap_id: r for r in rows}
    canon = [by_id[g.canonical.sitemap_id] for g in groups]
    atoms = event_atoms.build_atoms(
        [event_card.Article(r.sitemap_id, r.published_at, r.headline, r.lead, r.entities) for r in canon],
        [vectors[r.sitemap_id] for r in canon], ATOM_CUT if judge is None else MOMENT_ATOM_CUT, CORPUS_TARGET)
    members_of = {g.canonical.sitemap_id: [a.sitemap_id for a in g.members] for g in groups}
    if judge is None:
        units = [(a,) for a in atoms]
        moments_n, j_calls, j_spent, j_stopped = 0, 0, 0.0, None
    else:
        calls, spent = judge.calls, judge.spent
        formed = _judged_moments(atoms, judge)
        units = formed.moments
        moments_n, j_calls, j_spent, j_stopped = len(units), judge.calls - calls, round(judge.spent - spent, 6), formed.stopped
    with client.get_session() as session:
        claimed_units = _persist(session, units, members_of)
        if labeller is not None:
            labeller.spent += j_spent  # the labeller's spend was read before this run's judge spent (SYS-275)
            l_calls, l_spent = labeller.calls, labeller.spent
            labelled = _label_events(session, claimed_units, by_id, labeller)
            label_calls, label_spend = labeller.calls - l_calls, round(labeller.spent - l_spent, 6)
        else:
            labelled, label_calls, label_spend = 0, 0, 0.0
        frozen = _freeze(session, day) if judge is not None else 0
        ee_count = rebuild_entity_events(session)
        session.commit()
    counts = Counts(len(rows), len(groups), len(atoms), moments_n, j_calls, j_spent, j_stopped,
                    labelled, label_calls, label_spend, ee_count)
    logger.info(f"timeline {day}: {len(rows)} articles, {len(groups)} groups, {len(atoms)} atoms, "
                f"{counts.moments} moments, {embedded} embedded, {counts.judge_calls} judge calls "
                f"(${counts.spend_usd:.4f}), {counts.labelled} labelled ({counts.label_calls} calls, "
                f"${counts.label_spend_usd:.4f}), {ee_count} entity_events, {frozen} frozen"
                + (f"; judge stopped: {counts.stopped}" if counts.stopped else ""))
    return counts


def run(client, day: Optional[date] = None, *, encoder: Optional[Dict] = None, embed: Optional[Callable] = None,
        vec_dir: Optional[str] = None, judge: Optional[Callable] = None, labeller=None) -> Counts:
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
        counts = build(client, day, encoder=encoder, embed=embed, vec_dir=vec_dir or EVENT_VEC_DIR,
                       judge=judge, labeller=labeller)
    except Exception as e:
        _finish(client, log_id, "failed", None, f"{type(e).__name__}: {e}"[:500])
        raise
    note = f"articles={counts.articles} groups={counts.groups} atoms={counts.atoms} "
    if judge is not None:
        note += (f"moments={counts.moments} judge_calls={counts.judge_calls} spend_usd={counts.spend_usd:.4f} "
                 + (f"stopped={counts.stopped[:200]} " if counts.stopped else ""))
    if labeller is not None:
        note += f"labelled={counts.labelled} label_calls={counts.label_calls} label_spend_usd={counts.label_spend_usd:.4f} "
    note += f"entity_events={counts.entity_events} runtime_s={time.monotonic() - started:.1f}"
    _finish(client, log_id, "completed", counts.articles, note)
    return counts


def _finish(client, log_id: int, status: str, count: Optional[int], note: Optional[str]) -> None:
    with client.get_session() as session:
        session.execute(text("UPDATE crawl_log SET status = :s, article_count = :c, error_msg = :e, "
                             "finished_at = NOW() WHERE log_id = :i"),
                        {"s": status, "c": count, "e": note, "i": log_id})
        session.commit()


class HistoryCounts(NamedTuple):
    days: int
    articles: int
    groups: int
    atoms: int
    moments: int
    judge_calls: int
    spend_usd: float
    total_history_spend_usd: float
    labelled: int
    label_calls: int
    label_spend_usd: float
    entity_events: int
    stopped: Optional[str] = None


def top_entity_ids(session, limit: int = HISTORY_TOP_ENTITIES) -> List[int]:
    """Top `limit` PERSON/ORGANIZATION entity_ids by mention_count descending (SYS-263)."""
    return [int(r[0]) for r in session.execute(text(
        "SELECT entity_id FROM entities WHERE entity_type IN ('PERSON', 'ORGANIZATION') "
        "ORDER BY mention_count DESC, entity_id ASC LIMIT :lim"
    ), {"lim": limit}).fetchall()]


def article_days(session, entity_ids: Optional[Sequence[int]] = None) -> List[date]:
    """Distinct `posted_at` dates newest-first for extracted articles (optionally filtered to `entity_ids`)."""
    if entity_ids is not None and not entity_ids:
        return []
    params: Dict[str, object] = {}
    where = "WHERE a.knowledge_extracted = 1"
    if entity_ids is not None:
        where += " AND m.entity_id = ANY(:eids)"
        params["eids"] = list(entity_ids)
    rows = session.execute(text(
        "SELECT DISTINCT s.posted_at FROM sitemaps s "
        "JOIN articles a ON a.sitemap_id = s.sitemap_id "
        "JOIN entity_mentions m ON m.sitemap_id = s.sitemap_id "
        f"{where} ORDER BY s.posted_at DESC"
    ), params).fetchall()
    out: List[date] = []
    for (p,) in rows:
        s = str(int(p))
        out.append(date(int(s[:4]), int(s[4:6]), int(s[6:8])))
    return out


def _history_state_path(vec_dir: str) -> str:
    return os.path.join(vec_dir, HISTORY_STATE_FILE)


def load_history_state(vec_dir: str) -> Optional[dict]:
    path = _history_state_path(vec_dir)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_history_state(vec_dir: str, state: dict) -> None:
    os.makedirs(vec_dir, exist_ok=True)
    path = _history_state_path(vec_dir)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, path)


def build_history(client, *, budget: float, encoder: Dict, embed: Callable, vec_dir: str,
                  judge, labeller=None, top_n: int = HISTORY_TOP_ENTITIES,
                  spend_fn: Optional[Callable[[], float]] = None) -> HistoryCounts:
    """SYS-263: resumable history backfill, top-`top_n` entities first, newest-first, capped at `budget`."""
    if spend_fn is None:
        from newscrawler.core import event_judge

        def spend_fn() -> float:
            with client.get_session() as s:
                return event_judge.total_spend(s)

    state = load_history_state(vec_dir)
    if state is None:
        state = {"baseline_usd": float(spend_fn()), "done": []}
        save_history_state(vec_dir, state)
    baseline = float(state["baseline_usd"])
    done = set(state.get("done", ()))

    with client.get_session() as session:
        top_ids = top_entity_ids(session, limit=top_n)
        top_days = sorted(article_days(session, top_ids), reverse=True)
        all_days = sorted(article_days(session), reverse=True)

    phases = [("top460", set(top_ids), top_days), ("all", None, all_days)]
    days_run = articles_n = groups_n = atoms_n = moments_n = j_calls = labelled_n = l_calls = 0
    j_spent = l_spent = 0.0
    stopped: Optional[str] = None

    for phase, eids, days in phases:
        if stopped is not None:
            break
        for day in days:
            key = f"{phase}:{day.isoformat()}"
            if key in done:
                continue
            hist_spent = float(spend_fn()) - baseline
            ceiling = getattr(judge, "ceiling", 0.0) if judge is not None else 0.0
            if hist_spent + ceiling > budget:
                stopped = f"budget_spent: ${hist_spent:.4f} of ${budget:.2f}"
                break

            with client.get_session() as session:
                rows = _load_window(session, day, entity_ids=eids)
                if judge is not None:
                    rows = _judgeable(rows, _frozen_members(session, [r.sitemap_id for r in rows]))
            vectors, _ = _vectors(rows, encoder, embed, vec_dir)
            groups = syndication.collapse(
                [syndication.Article(r.sitemap_id, r.source, r.published_at, r.headline, r.body) for r in rows],
                rule=SYNDICATION_RULE,
            )
            by_id = {r.sitemap_id: r for r in rows}
            canon = [by_id[g.canonical.sitemap_id] for g in groups]
            atoms = event_atoms.build_atoms(
                [event_card.Article(r.sitemap_id, r.published_at, r.headline, r.lead, r.entities) for r in canon],
                [vectors[r.sitemap_id] for r in canon],
                ATOM_CUT if judge is None else MOMENT_ATOM_CUT,
                CORPUS_TARGET,
            )
            members_of = {g.canonical.sitemap_id: [a.sitemap_id for a in g.members] for g in groups}

            day_stopped: Optional[str] = None
            if judge is None:
                units = [(a,) for a in atoms]
            else:
                judge.cap = budget
                judge.spent = float(spend_fn()) - baseline
                calls0, spent0 = judge.calls, judge.spent
                formed = _judged_moments(atoms, judge)
                units = formed.moments
                j_calls += judge.calls - calls0
                j_spent += max(0.0, judge.spent - spent0)
                moments_n += len(units)
                day_stopped = formed.stopped

            with client.get_session() as session:
                claimed_units = _persist(session, units, members_of)
                if labeller is not None:
                    labeller.cap = budget
                    labeller.spent = float(spend_fn()) - baseline
                    lc0, ls0 = labeller.calls, labeller.spent
                    labelled_n += _label_events(session, claimed_units, by_id, labeller)
                    l_calls += labeller.calls - lc0
                    l_spent += max(0.0, labeller.spent - ls0)
                session.commit()

            days_run += 1
            articles_n += len(rows)
            groups_n += len(groups)
            atoms_n += len(atoms)

            if day_stopped is not None:
                stopped = day_stopped
                break
            done.add(key)
            state["done"] = sorted(done)
            save_history_state(vec_dir, state)

    anchor_day = max(all_days) if all_days else (max(top_days) if top_days else datetime.now(WIB).date())
    with client.get_session() as session:
        if judge is not None:
            _freeze(session, anchor_day)
        ee_count = rebuild_entity_events(session)
        session.commit()

    total_hist_spend = max(0.0, float(spend_fn()) - baseline)
    return HistoryCounts(
        days=days_run,
        articles=articles_n,
        groups=groups_n,
        atoms=atoms_n,
        moments=moments_n,
        judge_calls=j_calls,
        spend_usd=round(j_spent, 6),
        total_history_spend_usd=round(total_hist_spend, 6),
        labelled=labelled_n,
        label_calls=l_calls,
        label_spend_usd=round(l_spent, 6),
        entity_events=ee_count,
        stopped=stopped,
    )


def run_history(client, *, budget: float = 10.0, encoder: Optional[Dict] = None,
                embed: Optional[Callable] = None, vec_dir: Optional[str] = None,
                judge: Optional[Callable] = None, labeller=None,
                top_n: int = HISTORY_TOP_ENTITIES,
                spend_fn: Optional[Callable[[], float]] = None) -> HistoryCounts:
    """`build_history` bracketed by its `crawl_log` row (task 'timeline', mode=history)."""
    started = time.monotonic()
    with client.get_session() as session:
        log_id = session.execute(text(
            "INSERT INTO crawl_log (website, task, status, started_at) "
            "VALUES ('ALL', :t, 'started', NOW()) RETURNING log_id"
        ), {"t": TASK}).scalar()
        session.commit()
    try:
        if encoder is None or embed is None:
            encoder, embed = event_vectors.load_encoder()
        counts = build_history(
            client,
            budget=budget,
            encoder=encoder,
            embed=embed,
            vec_dir=vec_dir or EVENT_VEC_DIR,
            judge=judge,
            labeller=labeller,
            top_n=top_n,
            spend_fn=spend_fn,
        )
    except BaseException as e:
        note = f"mode=history {type(e).__name__}: {e} runtime_s={time.monotonic() - started:.1f}"[:500]
        _finish(client, log_id, "failed", None, note)
        raise
    note = (
        f"mode=history days={counts.days} articles={counts.articles} groups={counts.groups} "
        f"atoms={counts.atoms} moments={counts.moments} judge_calls={counts.judge_calls} "
        f"spend_usd={counts.spend_usd:.4f} total_history_spend_usd={counts.total_history_spend_usd:.4f} "
        f"labelled={counts.labelled} label_calls={counts.label_calls} "
        f"entity_events={counts.entity_events} runtime_s={time.monotonic() - started:.1f}"
    )
    if counts.stopped:
        note += f" stopped={counts.stopped[:200]}"
    _finish(client, log_id, "completed", counts.articles, note)
    return counts
