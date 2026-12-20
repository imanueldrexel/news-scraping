"""Unit tests for SYS-326 (#687) GroupRadarStore SQL optimizations & thread-safe TTL cache."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date
import threading
from types import SimpleNamespace

from newscrawler.web import entity_pages
from newscrawler.web import group_radar


class _FakeClock:
    def __init__(self, start: float = 100.0):
        self.now = float(start)
        self._lock = threading.Lock()

    def __call__(self) -> float:
        with self._lock:
            return self.now

    def advance(self, seconds: float) -> None:
        with self._lock:
            self.now += float(seconds)


class _FakeResult:
    def __init__(self, scalar_val=None, rows=None):
        self._scalar = scalar_val
        self._rows = list(rows or [])

    def scalar(self):
        return self._scalar

    def fetchall(self):
        return list(self._rows)


class _CountingClient:
    """Thread-safe stub SQLAlchemyClient counting DB sessions and recording SQL."""

    def __init__(self, populated: bool = True):
        self.populated = populated
        self._lock = threading.Lock()
        self.session_count = 0
        self.statements = []
        self._as_of = date(2026, 12, 18)

    @contextmanager
    def get_session(self):
        with self._lock:
            self.session_count += 1
        client = self

        class _Session:
            def execute(self, stmt, params=None):
                sql = str(stmt)
                with client._lock:
                    client.statements.append(sql)
                low = " ".join(sql.strip().lower().split())
                if low.startswith("set local"):
                    return _FakeResult()
                if low.startswith("select max(as_of)"):
                    return _FakeResult(scalar_val=client._as_of if client.populated else None)
                if "from top_gaps" in low:
                    return _FakeResult(rows=[
                        SimpleNamespace(
                            entity_a=1, name_a="Entity A", ticker_a="AAAA",
                            entity_b=2, name_b="Entity B", ticker_b="BBBB",
                            gap_kind=(params or {}).get("kind", "ksei_blind_spot"),
                            weight=0.5, evidence_count=2, as_of=client._as_of,
                        )
                    ])
                if "from top_drift" in low:
                    return _FakeResult(rows=[
                        SimpleNamespace(
                            entity_a=1, name_a="Entity A", ticker_a="AAAA",
                            entity_b=3, name_b="Entity C", ticker_b=None,
                            pair_class="idx_regulator", articles_14d=4, outlets_14d=2,
                            sample_sitemap_ids=[101], as_of=client._as_of,
                        )
                    ])
                if "from entity_effective_ownership eeo" in low and "eeo.holder_entity_id = :hid" in low:
                    hid = (params or {}).get("hid", 100)
                    return _FakeResult(rows=[
                        SimpleNamespace(
                            holder_entity_id=hid, holder_name=f"Holder {hid}", holder_ticker=None,
                            target_entity_id=hid + 1, target_name=f"Target {hid + 1}", target_ticker="TAAA",
                            target_sector="G", direct_pct=50.0, effective_pct=50.0,
                            hop_count=1, top_paths=[], is_cycle_member=False, as_of=client._as_of,
                        )
                    ])
                if "with filtered as" in low:
                    return _FakeResult(rows=[
                        SimpleNamespace(
                            holder_entity_id=100, holder_name="Holder 100", holder_ticker=None,
                            target_entity_id=101, target_name="Target 101", target_ticker="TAAA",
                            direct_pct=50.0, effective_pct=50.0, hop_count=1, is_cycle_member=False,
                        )
                    ])
                return _FakeResult(rows=[])

        yield _Session()


class TestGroupRadarCache:
    def test_cold_miss_then_warm_hit_and_ttl_expiry(self):
        clock = _FakeClock(1000.0)
        client = _CountingClient(populated=True)
        store = group_radar.GroupRadarStore(client, ttl_s=300.0, failure_ttl_s=60.0, clock=clock)

        # Cold miss -> 1 DB session
        first = store.list_groups()
        assert client.session_count == 1
        assert first["as_of"] == date(2026, 12, 18)

        # Warm hits within TTL -> 0 additional DB sessions
        clock.advance(150.0)
        second = store.list_groups()
        assert client.session_count == 1
        assert second == first

        # Different arguments -> distinct cache key -> cold miss
        store.list_groups(limit=10, min_members=2)
        assert client.session_count == 2

        # Advance past TTL -> cache expired -> reloads from DB
        clock.advance(151.0)
        third = store.list_groups()
        assert client.session_count == 3
        assert third == first

    def test_empty_result_uses_shorter_failure_ttl(self):
        clock = _FakeClock(500.0)
        client = _CountingClient(populated=False)
        store = group_radar.GroupRadarStore(client, ttl_s=300.0, failure_ttl_s=60.0, clock=clock)

        empty = store.list_groups()
        assert empty["as_of"] is None
        assert client.session_count == 1

        # Still cached at +30s
        clock.advance(30.0)
        store.list_groups()
        assert client.session_count == 1

        # Expired at +61s (even though normal ttl_s is 300s) -> picks up newly populated data
        client.populated = True
        clock.advance(31.0)
        populated = store.list_groups()
        assert client.session_count == 2
        assert populated["as_of"] == date(2026, 12, 18)

    def test_group_detail_and_entity_radar_cache_independently_with_lru_cap(self):
        clock = _FakeClock(10.0)
        client = _CountingClient(populated=True)
        store = group_radar.GroupRadarStore(client, ttl_s=300.0, max_entries=2, clock=clock)

        d1 = store.group_detail(100)
        d2 = store.group_detail(200)
        assert client.session_count == 2
        assert d1["holder_entity_id"] == 100
        assert d2["holder_entity_id"] == 200

        # Touch 100 so 200 becomes LRU
        assert store.group_detail(100)["holder_entity_id"] == 100
        assert client.session_count == 2

        # Adding a 3rd entry evicts LRU (200), keeping 100
        store.entity_radar(10)
        assert client.session_count == 3

        # 100 is still cached
        store.group_detail(100)
        assert client.session_count == 3

        # 200 was evicted -> reloads from DB
        store.group_detail(200)
        assert client.session_count == 4

    def test_clear_cache_and_zero_ttl_bypass(self):
        clock = _FakeClock(10.0)
        client = _CountingClient(populated=True)
        store = group_radar.GroupRadarStore(client, ttl_s=300.0, clock=clock)

        store.entity_radar(42)
        store.entity_radar(42)
        assert client.session_count == 1

        store.clear_cache()
        store.entity_radar(42)
        assert client.session_count == 2

        uncached = group_radar.GroupRadarStore(client, ttl_s=0.0, clock=clock)
        uncached.entity_radar(42)
        uncached.entity_radar(42)
        assert client.session_count == 4

    def test_thread_safety_under_concurrent_access(self):
        clock = _FakeClock(1.0)
        client = _CountingClient(populated=True)
        store = group_radar.GroupRadarStore(client, ttl_s=300.0, max_entries=64, clock=clock)

        # Prime cache then hammer concurrently with mixed warm hits and cold keys
        store.list_groups()
        assert client.session_count == 1

        def _worker(i: int):
            if i % 3 == 0:
                res = store.list_groups()
                assert res["as_of"] == date(2026, 12, 18)
            elif i % 3 == 1:
                res = store.group_detail(100 + (i % 5))
                assert res is not None
            else:
                res = store.entity_radar(10 + (i % 5))
                assert res["as_of"] == date(2026, 12, 18)

        with ThreadPoolExecutor(max_workers=12) as pool:
            list(pool.map(_worker, range(96)))

        # With 1 list_groups + 5 group_details + 5 entity_radars, far fewer than 96 DB sessions
        assert client.session_count < 30

    def test_sql_uses_top_n_cte_before_entity_joins_and_sets_jit_off(self):
        client = _CountingClient(populated=True)
        store = group_radar.GroupRadarStore(client, ttl_s=0.0)
        store.list_groups()

        low_stmts = [" ".join(s.strip().lower().split()) for s in client.statements]
        assert low_stmts[0] == "set local jit = off"
        assert any("with top_gaps as" in s and "limit :lim" in s for s in low_stmts)
        assert any("with top_drift as" in s and "limit :lim" in s for s in low_stmts)
        assert any("with filtered as" in s and "limit :lim" in s for s in low_stmts)


class TestEntityStoreKseiGroupCache:
    def test_ksei_group_for_caches_with_ttl_and_expires(self):
        clock = _FakeClock(50.0)
        calls = {"n": 0}

        class _StubEntityStore(entity_pages.EntityStore):
            def ksei_edges(self):
                calls["n"] += 1
                # Two listed companies (10, 20) controlled by holder 100 (>= 50% stake)
                return [
                    (100, 10, 55.0, "controller", "PT Induk Nusantara"),
                    (100, 20, 60.0, "controller", "PT Induk Nusantara"),
                ]

        store = _StubEntityStore(None, ksei_ttl_s=300.0, clock=clock)
        g1 = store.ksei_group_for(10)
        assert 10 in g1 and 20 in g1
        assert calls["n"] == 1

        # Warm hit for another member -> 0 additional ksei_edges calls
        clock.advance(100.0)
        g2 = store.ksei_group_for(20)
        assert g2 == g1
        assert calls["n"] == 1

        # Unknown entity -> empty frozenset, still cached
        assert store.ksei_group_for(999) == frozenset()
        assert calls["n"] == 1

        # Advance past TTL -> reloads
        clock.advance(201.0)
        g3 = store.ksei_group_for(10)
        assert g3 == g1
        assert calls["n"] == 2

