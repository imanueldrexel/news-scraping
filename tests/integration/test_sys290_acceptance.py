"""SYS-290 (#602): integration acceptance test on newsaggregator_test for Option A."""
from datetime import date, datetime, timedelta, timezone
import uuid

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

from newscrawler.core import timeline_build  # noqa: E402

SOURCE = "SYS290"
DAY = date(2026, 11, 24)
WIB = timezone(timedelta(hours=7))
ENTITY_NAMES = ("Sys290 Bayan Main", "Sys290 Petrosea Leak", "Sys290 CoProtagonist")


def _clean(c):
    with c.get_session() as s:
        for table in ("entity_events", "event_members", "events", "event_pair_verdicts"):
            s.execute(text(f"DELETE FROM {table}"))
        s.execute(text("DELETE FROM entity_mentions WHERE source LIKE :s"), {"s": SOURCE + "%"})
        s.execute(text("DELETE FROM entities WHERE name = ANY(:names)"), {"names": list(ENTITY_NAMES)})
        s.execute(
            text(
                "DELETE FROM articles WHERE sitemap_id IN "
                "(SELECT sitemap_id FROM sitemaps WHERE sources LIKE :s)"
            ),
            {"s": SOURCE + "%"},
        )
        s.execute(text("DELETE FROM sitemaps WHERE sources LIKE :s"), {"s": SOURCE + "%"})
        s.commit()


@pytest.fixture
def client():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    c = SQLAlchemyClient()
    try:
        with c.get_session() as s:
            s.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    _clean(c)
    yield c
    _clean(c)


def _insert_entity(s, name: str, etype: str = "ORGANIZATION") -> int:
    return int(
        s.execute(
            text(
                "INSERT INTO entities (name, normalized_name, entity_type) "
                "VALUES (:n, :nn, :t) RETURNING entity_id"
            ),
            {"n": name, "nn": name.lower(), "t": etype},
        ).scalar()
    )


def _insert_article(s, outlet: str, headline: str, body: str, at: datetime, entity_ids) -> int:
    sid = int(
        s.execute(
            text(
                "INSERT INTO sitemaps (headline, link, sources, category, posted_at, published_at, crawl_status) "
                "VALUES (:h, :l, :s, 'news', :p, :t, 'saved') RETURNING sitemap_id"
            ),
            {
                "h": headline,
                "l": f"https://sys290.test/{uuid.uuid4().hex}",
                "s": SOURCE + outlet,
                "p": int(at.strftime("%Y%m%d")),
                "t": at,
            },
        ).scalar()
    )
    aid = int(
        s.execute(
            text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:i, :b) RETURNING articles_id"),
            {"i": sid, "b": body},
        ).scalar()
    )
    for eid in entity_ids:
        s.execute(
            text(
                "INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                "VALUES (:e, :s, :a, :p, :src)"
            ),
            {"e": eid, "s": sid, "a": aid, "p": at.date(), "src": SOURCE + outlet},
        )
    return sid


def test_ac2_rebuild_entity_events_deletes_stale_low_share_and_uses_entity_scoped_select_shown(client):
    outlets_54 = (
        [f"O{i:02d}" for i in range(1, 10) for _ in range(4)]
        + [f"O{i:02d}" for i in range(10, 16) for _ in range(3)]
    )
    coprot_indices = {0, 1, 4, 5, 8, 9, 12, 16}  # 8 articles across 5 outlets (O01..O05)

    with client.get_session() as s:
        e_main = _insert_entity(s, ENTITY_NAMES[0], "ORGANIZATION")
        e_leak = _insert_entity(s, ENTITY_NAMES[1], "ORGANIZATION")
        e_coprot = _insert_entity(s, ENTITY_NAMES[2], "PERSON")

        ev_multi = int(
            s.execute(
                text(
                    "INSERT INTO events (status, first_date, last_date, event_date, n_articles, n_canonical, n_outlets) "
                    "VALUES ('active', :d, :d, :d, 54, 54, 15) RETURNING event_id"
                ),
                {"d": DAY},
            ).scalar()
        )
        ev_competing = int(
            s.execute(
                text(
                    "INSERT INTO events (status, first_date, last_date, event_date, n_articles, n_canonical, n_outlets) "
                    "VALUES ('active', :d, :d, :d, 12, 12, 8) RETURNING event_id"
                ),
                {"d": DAY},
            ).scalar()
        )

        at_multi = datetime(2026, 11, 24, 9, 0, tzinfo=WIB)
        for idx, outlet in enumerate(outlets_54):
            eids = [e_main]
            headline = f"{ENTITY_NAMES[0]} Gelar RUPSLB Bagian {idx}"
            parts = [f"{ENTITY_NAMES[0]} merombak pengurus pada RUPSLB."]
            if idx == 18:
                eids.append(e_leak)
                headline = f"Jadwal RUPS: {ENTITY_NAMES[0]} dan {ENTITY_NAMES[1]}"
                parts.append(f"{ENTITY_NAMES[1]} membahas agenda terpisah.")
            if idx in coprot_indices:
                eids.append(e_coprot)
                parts.append(f"{ENTITY_NAMES[2]} ikut ditunjuk dalam rapat.")
            sid = _insert_article(s, outlet, headline, headline + "\n" + " ".join(parts), at_multi + timedelta(minutes=idx), eids)
            s.execute(
                text(
                    "INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key) "
                    "VALUES (:ev, :sid, :sid, :ak)"
                ),
                {"ev": ev_multi, "sid": sid, "ak": f"ak_m_{idx}"},
            )

        # Competing same-day event where e_coprot is central in all 12 articles across 8 outlets
        # (higher entity-scoped salience than 8/5 on ev_multi, but lower than whole-event 54/15)
        at_comp = datetime(2026, 11, 24, 15, 0, tzinfo=WIB)
        for idx in range(12):
            outlet = f"O{(idx % 8) + 1:02d}"
            headline = f"{ENTITY_NAMES[2]} Umumkan Kebijakan Baru {idx}"
            body = f"{headline}\n{ENTITY_NAMES[2]} menyampaikan pernyataan resmi."
            sid = _insert_article(s, outlet, headline, body, at_comp + timedelta(minutes=idx), [e_coprot])
            s.execute(
                text(
                    "INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key) "
                    "VALUES (:ev, :sid, :sid, :ak)"
                ),
                {"ev": ev_competing, "sid": sid, "ak": f"ak_c_{idx}"},
            )

        # Pre-seed stale low-share leak row in entity_events
        s.execute(
            text(
                "INSERT INTO entity_events (entity_id, event_id, central_count, salience, shown) "
                "VALUES (:e, :ev, 1, 3.3146, TRUE)"
            ),
            {"e": e_leak, "ev": ev_multi},
        )
        s.commit()

    with client.get_session() as s:
        timeline_build.rebuild_entity_events(s)
        s.commit()
        ee_rows = {
            (int(r[0]), int(r[1])): (int(r[2]), float(r[3]), bool(r[4]))
            for r in s.execute(
                text("SELECT entity_id, event_id, central_count, salience, shown FROM entity_events")
            ).fetchall()
        }

    # Stale 1-of-54 leak row must be deleted
    assert (e_leak, ev_multi) not in ee_rows
    assert (e_main, ev_multi) in ee_rows
    assert (e_coprot, ev_multi) in ee_rows
    assert (e_coprot, ev_competing) in ee_rows

    cc_main, sal_main, shown_main = ee_rows[(e_main, ev_multi)]
    cc_co_m, sal_co_m, shown_co_m = ee_rows[(e_coprot, ev_multi)]
    cc_co_c, sal_co_c, shown_co_c = ee_rows[(e_coprot, ev_competing)]

    assert cc_main == 54 and shown_main is True
    assert cc_co_m == 8 and cc_co_c == 12
    # Entity-scoped salience: e_coprot's 12-article/8-outlet event outscores its 8-article/5-outlet share of ev_multi
    assert sal_co_m < sal_main
    assert sal_co_c > sal_co_m
    assert shown_co_c is True and shown_co_m is False
