"""SYS-290 (#602): unit acceptance tests for Option A (`min_share_10` gate + entity-scoped salience)."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import pytest

from newscrawler.core import moment_salience, timeline_build

WIB = timezone(timedelta(hours=7))


class _FakeResult:
    def __init__(self, rows: Optional[List[tuple]] = None):
        self._rows = rows or []

    def fetchall(self) -> List[tuple]:
        return list(self._rows)

    def __iter__(self):
        return iter(self._rows)


class _FakeSession:
    """In-memory SQL session stub covering every statement in `rebuild_entity_events`."""

    def __init__(self, events_rows, member_rows, mentions, entity_names):
        # events_rows: list of (event_id, first_date, last_date, event_date, n_articles, status)
        self.events_rows = events_rows
        # member_rows: list of (event_id, sitemap_id, canonical_sitemap_id, source, headline, body, posted_day)
        self.member_rows = member_rows
        # mentions: list of (sitemap_id, entity_id)
        self.mentions = mentions
        # entity_names: dict entity_id -> list[str]
        self.entity_names = entity_names
        # entity_events: (entity_id, event_id) -> {"central_count": int, "salience": float, "shown": bool}
        self.entity_events: Dict[Tuple[int, int], dict] = {}

    def execute(self, stmt, params=None):
        sql = " ".join(str(stmt).split())
        params = params or {}

        if "FROM events WHERE status <> 'retired'" in sql:
            active = [r for r in self.events_rows if r[5] != "retired" and r[3] is not None]
            if "n_articles" in sql:
                return _FakeResult([(r[0], r[1], r[2], r[3], r[4]) for r in active])
            return _FakeResult([(r[0], r[1], r[2], r[3]) for r in active])

        if "FROM event_members em" in sql:
            active_eids = {r[0] for r in self.events_rows if r[5] != "retired" and r[3] is not None}
            rows = [
                (r[0], r[1], r[2], r[3], r[4], r[5])
                for r in sorted(self.member_rows, key=lambda x: (x[0], x[1]))
                if r[0] in active_eids
            ]
            return _FakeResult(rows)

        if "FROM entity_mentions WHERE sitemap_id = ANY" in sql:
            sids = set(params.get("sids", ()))
            rows = sorted({(sid, eid) for sid, eid in self.mentions if sid in sids})
            return _FakeResult(rows)

        if "FROM entities WHERE entity_id = ANY" in sql:
            ids = set(params.get("ids", ()))
            rows = [(eid, nm) for eid, names in sorted(self.entity_names.items()) if eid in ids for nm in names]
            return _FakeResult(rows)

        if "FROM sitemaps s JOIN articles a" in sql and "GROUP BY 1" in sql:
            lo, hi = int(params["lo"]), int(params["hi"])
            by_day: Counter = Counter()
            for _ev, _sid, _csid, _src, _h, _b, day in self.member_rows:
                posted = int(day.strftime("%Y%m%d"))
                if lo <= posted <= hi:
                    by_day[day] += 1
            return _FakeResult(sorted(by_day.items()))

        if "FROM entity_mentions m JOIN sitemaps s" in sql and "GROUP BY 1, 2" in sql:
            eids = set(params.get("eids", ()))
            lo, hi = int(params["lo"]), int(params["hi"])
            day_of_sid = {r[1]: r[6] for r in self.member_rows}
            counts: Counter = Counter()
            for sid, eid in set(self.mentions):
                if eid not in eids or sid not in day_of_sid:
                    continue
                day = day_of_sid[sid]
                posted = int(day.strftime("%Y%m%d"))
                if lo <= posted <= hi:
                    counts[(eid, day)] += 1
            return _FakeResult([(eid, d, c) for (eid, d), c in sorted(counts.items())])

        if sql == "SELECT entity_id, event_id FROM entity_events":
            return _FakeResult(sorted(self.entity_events.keys()))

        if sql.startswith("DELETE FROM entity_events WHERE entity_id = :e AND event_id = :ev"):
            self.entity_events.pop((int(params["e"]), int(params["ev"])), None)
            return _FakeResult([])

        if sql == "DELETE FROM entity_events":
            self.entity_events.clear()
            return _FakeResult([])

        if sql.startswith("INSERT INTO entity_events"):
            key = (int(params["e"]), int(params["ev"]))
            self.entity_events[key] = {
                "central_count": int(params["cc"]),
                "salience": float(params["s"]),
                "shown": bool(params["sh"]),
            }
            return _FakeResult([])

        raise AssertionError(f"Unexpected SQL in test stub: {sql}")


def test_ac1_rebuild_entity_events_min_share_10_and_entity_scoped_salience():
    d_multi = date(2026, 11, 24)
    d_single = date(2026, 11, 25)
    d_bound_keep = date(2026, 11, 26)
    d_bound_drop = date(2026, 11, 27)

    outlets_54 = (
        [f"O{i:02d}" for i in range(1, 10) for _ in range(4)]
        + [f"O{i:02d}" for i in range(10, 16) for _ in range(3)]
    )
    assert len(outlets_54) == 54

    events_rows = [
        (11093, d_multi, d_multi, d_multi, 54, "active"),
        (20001, d_single, d_single, d_single, 1, "active"),
        (20002, d_bound_keep, d_bound_keep, d_bound_keep, 10, "active"),
        (20003, d_bound_drop, d_bound_drop, d_bound_drop, 11, "active"),
    ]

    # Entities:
    # 296: Bayan (54/54 on 11093)
    # 3965: PT Petrosea Tbk (1/54 on 11093 -> dropped < 0.10)
    # 174929: Budi Waseso (8/54 across 5 outlets on 11093 -> kept >= 0.10, entity-scoped salience)
    # 5001: PT Contoh Tbk (1/1 on 20001 -> kept)
    # 5002: PT Batas Sepuluh (1/10 on 20002 -> kept, exact 0.10 boundary)
    # 5003: PT Batas Sebelas (1/11 on 20003 -> dropped, < 0.10)
    entity_names = {
        296: ["PT Bayan Resources Tbk", "Bayan"],
        3965: ["PT Petrosea Tbk", "PTRO"],
        174929: ["Budi Waseso"],
        5001: ["PT Contoh Tbk"],
        5002: ["PT Batas Sepuluh"],
        5003: ["PT Batas Sebelas"],
    }

    member_rows = []
    mentions = []
    # Co-protagonist Budi Waseso appears in first 8 canonical articles across 5 outlets (O01..O05)
    # Specifically O01 has indices 0..3, O02 has 4..7, so assign indices [0,1, 4,5, 8,9, 12, 16] -> O01:2, O02:2, O03:2, O04:1, O05:1
    coprot_indices = {0, 1, 4, 5, 8, 9, 12, 16}

    for idx, src in enumerate(outlets_54):
        sid = 481500 + idx
        parts = ["Bayan menggelar RUPSLB hari ini."]
        headline = "Bayan Rombak Direksi dalam RUPSLB"
        mentions.append((sid, 296))
        if idx == 18:
            # 1-of-54 roundup leak for PT Petrosea Tbk
            headline = "Jadwal RUPS Hari Ini: Bayan Rombak Pengurus, PTRO Bahas Rights Issue"
            parts.append("PTRO dijadwalkan menggelar RUPS hari ini.")
            mentions.append((sid, 3965))
        if idx in coprot_indices:
            parts.append("Budi Waseso ditunjuk sebagai komisaris utama.")
            mentions.append((sid, 174929))
        body = headline + "\n" + " ".join(parts)
        member_rows.append((11093, sid, sid, src, headline, body, d_multi))

    # Event 20001: genuine 1-article moment
    member_rows.append((20001, 500001, 500001, "KONTAN", "PT Contoh Tbk Bagi Dividen", "PT Contoh Tbk bagi dividen.\nRapat selesai.", d_single))
    mentions.append((500001, 5001))

    # Event 20002: exact 0.10 share boundary (1/10)
    for k in range(10):
        sid = 510000 + k
        h = f"Berita Utama Sepuluh {k}"
        b = "Berita utama hari ini.\n" + ("PT Batas Sepuluh ikut dibahas." if k == 0 else "Tidak ada entitas tambahan.")
        member_rows.append((20002, sid, sid, f"B{k%3}", h, b, d_bound_keep))
        if k == 0:
            mentions.append((sid, 5002))

    # Event 20003: just below 0.10 boundary (1/11)
    for k in range(11):
        sid = 520000 + k
        h = f"Berita Utama Sebelas {k}"
        b = "Berita utama hari ini.\n" + ("PT Batas Sebelas ikut dibahas." if k == 0 else "Tidak ada entitas tambahan.")
        member_rows.append((20003, sid, sid, f"C{k%3}", h, b, d_bound_drop))
        if k == 0:
            mentions.append((sid, 5003))

    session = _FakeSession(events_rows, member_rows, mentions, entity_names)
    # Pre-seed stale low-share leak row to verify removal as well
    session.entity_events[(3965, 11093)] = {"central_count": 1, "salience": 3.3146, "shown": True}

    count = timeline_build.rebuild_entity_events(session)

    # 3965 (1/54) and 5003 (1/11) must be excluded; 296 (54/54), 174929 (8/54), 5001 (1/1), 5002 (1/10) kept
    assert (3965, 11093) not in session.entity_events
    assert (5003, 20003) not in session.entity_events
    assert set(session.entity_events.keys()) == {(296, 11093), (174929, 11093), (5001, 20001), (5002, 20002)}
    assert count == 4

    # Check exact entity-scoped salience on co-protagonist (174929, 11093) vs whole-event salience
    kept_eids = {296, 174929, 5001, 5002}
    # On d_multi: total_d across all 4 days = 54 + 1 + 10 + 11 = 76; daily_d[d_multi] = 54
    # Mentions among kept_eids: 296->54, 174929->8, 5001->1, 5002->1 => total_r = 64
    p_global = 64 / (len(kept_eids) * 76)
    whole_event_oc = Counter(outlets_54)
    coprot_oc = Counter({"O01": 2, "O02": 2, "O03": 2, "O04": 1, "O05": 1})

    expected_coprot_sal = moment_salience.score(
        coprot_oc, cluster_days=[(8, 54)], baseline_r=0, baseline_d=0, p_global=p_global
    )
    whole_event_sal_for_coprot = moment_salience.score(
        whole_event_oc, cluster_days=[(8, 54)], baseline_r=0, baseline_d=0, p_global=p_global
    )
    actual_coprot = session.entity_events[(174929, 11093)]
    assert actual_coprot["central_count"] == 8
    assert actual_coprot["salience"] == pytest.approx(expected_coprot_sal, rel=1e-9, abs=1e-9)
    assert actual_coprot["salience"] < whole_event_sal_for_coprot

    # Main entity (54/54) and 1-article moment (1/1) match their entity-scoped outlet counts
    expected_main_sal = moment_salience.score(
        whole_event_oc, cluster_days=[(54, 54)], baseline_r=0, baseline_d=0, p_global=p_global
    )
    assert session.entity_events[(296, 11093)]["salience"] == pytest.approx(expected_main_sal, rel=1e-9, abs=1e-9)

    expected_single_sal = moment_salience.score(
        {"KONTAN": 1}, cluster_days=[(1, 1)], baseline_r=0, baseline_d=0, p_global=p_global
    )
    assert session.entity_events[(5001, 20001)]["salience"] == pytest.approx(expected_single_sal, rel=1e-9, abs=1e-9)
