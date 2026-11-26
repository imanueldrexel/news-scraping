"""SYS-246 (#531): acceptance tests for full-day glm-5.3-flash vs DeepSeek knowledge extraction replay."""
import importlib.util
import json
import os
import re
from types import SimpleNamespace

import pytest

from newscrawler.core.extraction_provider import Completion

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT_PATH = os.path.join(ROOT, "scripts", "experiments", "eval_glm_extraction_day.py")


def _load():
    assert os.path.exists(SCRIPT_PATH), f"SYS-246: missing script {SCRIPT_PATH}"
    spec = importlib.util.spec_from_file_location("sys246_eval_glm", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _FakeSession:
    def __init__(self, responses):
        self.executed = []
        self._responses = list(responses)

    def execute(self, stmt, params=None):
        sql = str(stmt)
        self.executed.append(sql)
        if "SET TRANSACTION READ ONLY" in sql.upper():
            return _FakeResult([])
        return _FakeResult(self._responses.pop(0) if self._responses else [])

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class _FakeDBClient:
    def __init__(self, sessions):
        self.sessions = list(sessions)
        self._idx = 0

    def get_session(self):
        sess = self.sessions[self._idx]
        self._idx += 1
        return sess


# ── AC1: Read-only DB safety, no prod table writes ───────────────────────────

def test_ac1_read_only_sql_and_no_prod_table_writes():
    mod = _load()
    src = open(SCRIPT_PATH, encoding="utf-8").read()
    forbidden = re.compile(
        r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|CREATE\s+TABLE|ALTER\s+TABLE|DROP\s+TABLE|TRUNCATE)\s+"
        r"(articles|entities|entity_mentions|entity_aliases|sitemaps|chunks|newsletter_digests|entity_relations)\b",
        re.IGNORECASE,
    )
    assert not forbidden.search(src), "SYS-246 AC1: script must never write to production tables"

    article_row = SimpleNamespace(
        articles_id=101,
        sitemap_id=201,
        topic="corporate",
        sources="KONTAN",
        headline="BCA cetak laba",
        extracted_text="PT Bank Central Asia Tbk (BCA) melaporkan laba bersih di Jakarta.",
    )
    mention_row = SimpleNamespace(
        article_id=101,
        entity_id=10,
        entity_type="ORGANIZATION",
        name="Bank Central Asia",
        normalized_name="bank central asia",
        ticker="BBCA",
        subtype="emiten",
        event_type="earnings_report",
    )
    alias_rows = [SimpleNamespace(normalized_alias="bca", entity_id=10)]
    anchor_rows = [SimpleNamespace(normalized_alias="bank central asia", ticker="BBCA")]
    ticker_rows = [SimpleNamespace(ticker="BBCA", entity_id=10)]
    entity_rows = [SimpleNamespace(entity_id=10, entity_type="ORGANIZATION", name="Bank Central Asia",
                                   normalized_name="bank central asia", ticker="BBCA")]

    sess = _FakeSession([
        [article_row],
        [mention_row],
        alias_rows,
        anchor_rows,
        ticker_rows,
        entity_rows,
    ])
    db = _FakeDBClient([sess])

    articles, resolver = mod.load_day_data(db, "2026-11-23")
    assert sess.executed, "SYS-246 AC1: expected SQL queries to run"
    assert "SET TRANSACTION READ ONLY" in sess.executed[0].upper(), (
        "SYS-246 AC1: every DB read session must start with SET TRANSACTION READ ONLY"
    )
    assert len(articles) == 1
    assert articles[0]["article_id"] == 101
    assert resolver.anchors["bank central asia"] == "BBCA"


# ── AC1: GLM provider reasoning_effort="low", eval: usage, <= $1.00 cap ──────

def test_ac1_glm_provider_reasoning_effort_low_eval_usage_and_spend_cap(tmp_path):
    mod = _load()
    assert mod.MAX_USD <= 1.00, f"SYS-246 AC1: MAX_USD {mod.MAX_USD} must be <= $1.00"
    assert mod.SMOKE_MAX_USD <= 0.05, f"SYS-246 AC2: SMOKE_MAX_USD {mod.SMOKE_MAX_USD} must be <= $0.05"

    fake_sdk = object()
    prov = mod.build_glm_provider(api_key="test-key", base_url="https://sumopod.example/v1", client=fake_sdk)
    assert prov.name == "glm-5.3-flash"
    assert prov._reasoning_effort == "low", "SYS-246 AC1: GLM must pass reasoning_effort='low' (OPS-56)"

    class _CountingProvider:
        name = "glm-5.3-flash"
        priced = True

        def __init__(self):
            self.calls = 0

        def complete(self, prompt: str) -> Completion:
            self.calls += 1
            payload = json.dumps({
                "persons": [],
                "organizations": [{"name": "BCA", "type": "bank", "ticker": "BBCA"}],
                "locations": [{"name": "Jakarta", "type": "city"}],
                "event_type": "earnings_report",
                "key_metrics": [],
            })
            # 100k output tokens at $0.25/M = $0.025 per call -> cap $0.04 stops after 2 calls
            return Completion(payload, input_tokens=1000, output_tokens=100_000, cut_at=None)

    articles = [
        {"article_id": i, "topic": "corporate", "source": "KONTAN",
         "headline": f"H{i}", "extracted_text": f"BCA di Jakarta {i}", "db_mentions": []}
        for i in range(1, 6)
    ]
    usage_logs = []
    cache_path = str(tmp_path / "cache.jsonl")
    fake_prov = _CountingProvider()

    run1 = mod.run_eval(
        articles,
        fake_prov,
        cache_path=cache_path,
        max_usd=0.04,
        log_usage=lambda api, tin, tout, usd: usage_logs.append((api, tin, tout, usd)),
        workers=1,
    )
    assert fake_prov.calls == 2, f"SYS-246 AC1: spend cap should stop at 2 calls, got {fake_prov.calls}"
    assert run1["stopped"] == "budget_cap"
    assert all(api == "eval:glm-5.3-flash" for api, *_ in usage_logs), (
        f"SYS-246 AC1: usage must be logged only as eval:glm-5.3-flash, got {usage_logs}"
    )

    # Rerunning on the first 2 cached articles must make 0 new calls and incur $0 new spend
    run2 = mod.run_eval(
        articles[:2],
        fake_prov,
        cache_path=cache_path,
        max_usd=0.04,
        log_usage=lambda api, tin, tout, usd: usage_logs.append((api, tin, tout, usd)),
        workers=1,
    )
    assert fake_prov.calls == 2, "SYS-246 AC2/AC3: cached articles must not trigger new API calls"
    assert run2["new_spend_usd"] == 0.0


# ── AC1/AC3: Entity resolution through production normalizer/aliases/anchors ─

def test_ac1_entity_resolution_and_go_nogo_gates():
    mod = _load()
    resolver = mod.Resolver(
        alias_map={"bca": 10, "prabowo subianto": 20, "jakarta": 30},
        anchors={"bank central asia": "BBCA", "bca": "BBCA"},
        ticker_entities={"BBCA": 10},
        org_names={"bank central asia": 10},
        entities_by_type_norm={
            ("ORGANIZATION", "bank central asia"): 10,
            ("PERSON", "prabowo subianto"): 20,
            ("LOCATION", "jakarta"): 30,
        },
        entity_tickers={10: "BBCA"},
    )
    articles = [{
        "article_id": 101,
        "topic": "corporate",
        "source": "KONTAN",
        "headline": "BCA dan Prabowo di Jakarta",
        "extracted_text": "PT Bank Central Asia Tbk (BCA) bersama Prabowo Subianto di Jakarta.",
        "db_mentions": [
            {"entity_id": 10, "entity_type": "ORGANIZATION", "name": "Bank Central Asia",
             "normalized_name": "bank central asia", "ticker": "BBCA", "event_type": "earnings_report"},
            {"entity_id": 20, "entity_type": "PERSON", "name": "Prabowo Subianto",
             "normalized_name": "prabowo subianto", "ticker": None, "event_type": "earnings_report"},
            {"entity_id": 30, "entity_type": "LOCATION", "name": "Jakarta",
             "normalized_name": "jakarta", "ticker": None, "event_type": "earnings_report"},
        ],
    }]
    records = {
        101: {
            "article_id": 101,
            "error_kind": None,
            "cut_at": None,
            "no_text": False,
            "input_tokens": 900,
            "output_tokens": 350,
            "cost_usd": mod.glm_cost_usd(900, 350),
            "latency_s": 1.2,
            "parsed": {
                "persons": [
                    {"name": "Prabowo Subianto", "role": "Presiden"},
                    {"name": "Prabowo", "role": "Presiden"},    # single-word merges into Prabowo Subianto
                    {"name": "S", "role": "saksi"},             # initials-only skipped (SYS-235)
                ],
                "organizations": [
                    {"name": "PT Bank Central Asia Tbk (BCA)", "type": "bank", "ticker": None},
                ],
                "locations": [{"name": "Jakarta", "type": "city"}],
                "event_type": "earnings_report",
                "key_metrics": [],
            },
        }
    }

    report = mod.score_run(articles, records, resolver)
    assert report["overall"]["pooled"]["f1"] == pytest.approx(1.0)
    assert report["finance"]["pooled"]["f1"] == pytest.approx(1.0)
    assert report["tickers"]["f1"] == pytest.approx(1.0)
    assert report["event_type"]["closed_list_rate"] == pytest.approx(1.0)
    assert report["outlet_leakage"]["rate"] == pytest.approx(0.0)
    assert report["gates"]["all_passed"] is True

    # Verify gates fail loudly when bars are missed (e.g. outlet leakage & cut reply)
    bad_records = {
        101: {
            **records[101],
            "cut_at": 3000,
            "cost_usd": 0.25,
            "parsed": {
                "persons": [],
                "organizations": [{"name": "Kompas.com", "type": "media", "ticker": None}],
                "locations": [],
                "event_type": "invented_event_type",
                "key_metrics": [],
            },
        }
    }
    bad = mod.score_run(articles, bad_records, resolver)
    assert bad["gates"]["all_passed"] is False
    for bar_key in ("cut_rate", "pooled_f1", "finance_pooled_f1", "ticker_f1",
                    "closed_event_type_rate", "outlet_leakage_rate", "cost_per_1k_usd"):
        assert bad["gates"][bar_key]["status"] == "FAIL", f"Expected {bar_key} to FAIL"
