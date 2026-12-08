"""SYS-261 (#551) AC2: label faithfulness & date_sanity ship bar on the 200 sampled SYS-260 dev B moments.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r12_label_bar.py

Loads the 200 sampled moments (seed 20261202) from `reports/timeline_eval/r11_ship_bar_dev_b.json`, generates labels
with the production `moment_label.MomentLabeller` (`glm-5.3-flash` + by-value pre-check, medoid headline fallback),
computes `event_date` (`moment_label.compute_event_date`) and `check_date_sanity`, and grades all 200 labels with the
frozen `moment_label` panel (`data/timeline_eval/moment_label_guide.md`, strict AND).

Owner-amended (2026-12-03): exit 0 only when all 200 moments are labelled and graded without error/budget stops,
faithfulness one-sided Wilson 95% LB >= 0.95 on `r11=pure` moments AND >= 0.93 across all 200 moments,
date_sanity is 100% (200/200), and cumulative spend is <= $0.50 (`eval:` usage only).
Writes `reports/timeline_eval/r12_label_bar.json`.
"""
import hashlib
import json
import os
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r3_atom_cut as r3  # noqa: E402
import timeline_r5_gates as r5g  # noqa: E402
import timeline_r10_frames_v2 as r10  # noqa: E402
import timeline_r11_ship_bar as r11  # noqa: E402
import timeline_r16_glm_pair_judge as r16  # noqa: E402
import timeline_r20_case_unit as r20  # noqa: E402

SAMPLE = 200
LABEL_BAR_PURE = 0.95
LABEL_BAR_ALL = 0.93
LABEL_BAR = LABEL_BAR_PURE
MAX_USD = 0.50
WORKERS = 8
WIB = timezone(timedelta(hours=7))

R11_DEV_B_REPORT = os.path.join(te.OUT_DIR, "r11_ship_bar_dev_b.json")
SPEND_FILE = os.path.join(te.OUT_DIR, "r12_label_bar_spend.jsonl")
LABEL_CACHE_FILE = os.path.join(te.OUT_DIR, "r12_label_bar_cache.jsonl")
PANEL_CACHE_FILE = os.path.join(te.OUT_DIR, "r12_label_panel_cache.jsonl")
REPORT_NAME = "r12_label_bar.json"


class _CachedLabelProvider:
    """Disk-cached provider wrapper so replays cost $0 and every cache miss logs `eval:` usage."""

    def __init__(self, inner, cache_path: str, usage_ds, guard: r20.BudgetGuard):
        self.inner = inner
        self.name = inner.name
        self.priced = False         # accounting is handled strictly here on cache misses
        self.cache_path = cache_path
        self.usage_ds = usage_ds
        self.guard = guard
        self.lock = threading.Lock()
        self.usage_lock = threading.Lock()
        self.cache: Dict[str, dict] = {}
        if os.path.exists(cache_path):
            rows, torn = te.read_jsonl(cache_path)
            te.warn_torn(cache_path, torn)
            for row in rows:
                self.cache[row["prompt_sha1"]] = row

    def complete(self, prompt: str):
        from newscrawler.core import judge_panel as jp
        from newscrawler.core.extraction_provider import Completion, ProviderQuotaExhausted

        pkey = hashlib.sha1(prompt.encode("utf-8")).hexdigest()
        with self.lock:
            hit = self.cache.get(pkey)
        if hit is not None:
            return Completion(hit["text"], hit["in"], hit["out"], hit.get("cut_at"))

        est_in = int(len(prompt) / 3.0) + 100
        ceiling = jp._cost(self.name, est_in, getattr(self.inner, "_max_tokens", 3000)) if self.inner.priced else 0.0
        if not self.guard.try_reserve(ceiling):
            raise ProviderQuotaExhausted("budget", f"budget cap ${self.guard.max_usd:.2f} reached")

        usd: Optional[float] = None
        try:
            reply = self.inner.complete(prompt)
            usd = jp._cost(self.name, reply.input_tokens, reply.output_tokens) if self.inner.priced else 0.0
            model_key = f"eval:{self.name}"
            if not model_key.startswith("eval:"):
                raise ValueError(f"SYS-261 AC2: refusing non-eval usage key {model_key!r}")
            with self.usage_lock:
                self.usage_ds.increment_api_call_count(model_key, reply.input_tokens, reply.output_tokens, usd)
            row = {
                "prompt_sha1": pkey,
                "model": self.name,
                "text": reply.text,
                "in": reply.input_tokens,
                "out": reply.output_tokens,
                "cut_at": reply.cut_at,
                "usd": usd,
            }
            with self.lock:
                self.cache[pkey] = row
                with open(self.cache_path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            return reply
        finally:
            self.guard.release(ceiling, "label", f"eval:{self.name}", usd)


def _load_moment_rows(db, sids: Sequence[int], dev_eids: Sequence[int]):
    from sqlalchemy import text
    from newscrawler.core import entity_central

    rows_by_id: Dict[int, te.Row] = {}
    entity_of: Dict[int, List[int]] = {}
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for r in session.execute(text(
            "SELECT s.sitemap_id, s.sources, COALESCE(s.published_at, to_timestamp(CAST(s.posted_at AS text) "
            "|| ' +07', 'YYYYMMDD TZH')) AS published_at, s.headline, a.extracted_text "
            "FROM sitemaps s JOIN articles a ON a.sitemap_id = s.sitemap_id "
            "WHERE s.sitemap_id = ANY(:ids)"), {"ids": list(sids)}):
            rows_by_id[int(r.sitemap_id)] = te.Row(
                int(r.sitemap_id), r.sources, r.published_at, r.headline or "", r.extracted_text or "",
                entity_central.lead_of(r.extracted_text), {},
            )
        for sid, eid in session.execute(text(
            "SELECT DISTINCT sitemap_id, entity_id FROM entity_mentions "
            "WHERE sitemap_id = ANY(:sids) AND entity_id = ANY(:eids)"),
                {"sids": list(sids), "eids": list(dev_eids)}):
            entity_of.setdefault(int(sid), []).append(int(eid))
    return rows_by_id, entity_of


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from newscrawler.core import event_card, judge_panel as jp, moment_label
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )

    if not os.path.exists(R11_DEV_B_REPORT):
        raise SystemExit(f"SYS-261 AC2: missing {R11_DEV_B_REPORT}")
    r11_rep = json.load(open(R11_DEV_B_REPORT, encoding="utf-8"))
    if r11_rep.get("draw") != "dev_b" or r11_rep.get("seed") != 20261202 or len(r11_rep.get("moments_graded", [])) != SAMPLE:
        raise SystemExit("SYS-261 AC2: r11_ship_bar_dev_b.json does not hold the 200 seed-20261202 dev B moments")
    moments = r11_rep["moments_graded"]

    if not os.path.exists(r10.DEV_B_ENTITIES):
        raise SystemExit(f"SYS-261 AC2: missing {r10.DEV_B_ENTITIES}")
    entities = json.load(open(r10.DEV_B_ENTITIES, encoding="utf-8"))["entities"]
    names = {e["entity_id"]: e["name"] for e in entities}

    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    if not api_key:
        raise SystemExit("SYS-261 AC2 needs OPENAI_API_KEY (SumoPod)")
    base_url = os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL
    ds_model = os.environ.get("OPENAI_MODEL") or OPENAI_MODEL
    glm_model = moment_label.GLM_LABEL_MODEL

    encoder = json.load(open(r5g.R3_REPORT, encoding="utf-8"))["encoder"]
    vecs: Dict[int, Sequence[float]] = {}
    for cache in (r3.load_vec_cache(encoder), r10._load_vec_file(r10.DEV_B_VEC_CACHE)):
        vecs.update(cache)

    db = te.client()
    all_sids = sorted({s for m in moments for s in m["sids"]})
    rows_by_id, entity_of = _load_moment_rows(db, all_sids, list(names))
    missing = [s for s in all_sids if s not in rows_by_id]
    if missing:
        raise SystemExit(f"SYS-261 AC2: {len(missing)} article(s) missing from DB: {missing[:5]}")

    os.makedirs(te.OUT_DIR, exist_ok=True)
    with te.exclusive_run("timeline_r12_label_bar", te.OUT_DIR):
        usage_ds = SQLAlchemyKnowledgeDataSource(db)
        ledger = r16.Ledger(SPEND_FILE)
        start_spend = ledger.total()
        guard = r20.BudgetGuard(ledger, MAX_USD)

        raw_label_provider = r20.Patient(
            OpenAICompatProvider(glm_model, api_key, base_url, timeout_s=60, reasoning_effort="low")
        )
        cached_label_provider = _CachedLabelProvider(raw_label_provider, LABEL_CACHE_FILE, usage_ds, guard)
        labeller = moment_label.MomentLabeller(cached_label_provider, lambda *a: None, cap=1e9, usage_prefix="eval:")

        prepared = []
        for m in moments:
            sids = sorted(set(m["sids"]))
            arts = sorted((rows_by_id[s] for s in sids), key=lambda r: (r.published_at, r.sitemap_id))
            ent_name = r11._moment_entity(sids, entity_of, names) if any(s in entity_of for s in sids) else "Entitas"
            if all(s in vecs for s in sids):
                atoms = [
                    event_card.Atom(str(r.sitemap_id),
                                    [event_card.Article(r.sitemap_id, r.published_at, r.title, r.lead, {})],
                                    vecs[r.sitemap_id])
                    for r in arts
                ]
                medoid_sid = event_card.medoid(atoms).articles[0].sitemap_id
                medoid_row = rows_by_id[medoid_sid]
            else:
                medoid_row = arts[0]
            ordered = [medoid_row] + [r for r in arts if r.sitemap_id != medoid_row.sitemap_id]
            label_articles = [
                moment_label.LabelArticle(r.sitemap_id, r.published_at, r.source, r.title, r.lead) for r in ordered
            ]
            dates_iso = [r.published_at.astimezone(WIB).date().isoformat() for r in arts]
            prepared.append({
                "key": m["key"],
                "r11_verdict": m["verdict"],
                "sids": sids,
                "entity": ent_name,
                "medoid_headline": medoid_row.title,
                "ordered": ordered,
                "label_articles": label_articles,
                "first_date": min(dates_iso),
                "last_date": max(dates_iso),
                "event_date": moment_label.compute_event_date(dates_iso),
            })

        def _label_one(entry):
            res = labeller.label_moment(entry["label_articles"], entry["medoid_headline"], entity_name=entry["entity"])
            return entry["key"], res

        print(f"labelling {len(prepared)} dev B moments with production moment_label ({glm_model})...", flush=True)
        label_results: Dict[str, moment_label.LabelResult] = {}
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for k, res in pool.map(_label_one, prepared):
                label_results[k] = res

        refused_reasons = Counter(
            res.reason for res in label_results.values() if res.refused and res.reason
        )
        transient_stops = [
            f"{k}:{res.reason}" for k, res in label_results.items()
            if res.reason in ("budget_spent", "quota_exhausted") or (res.reason or "").startswith("error:")
        ]
        date_valid, date_total = moment_label.check_date_sanity(prepared)
        print(f"  labelled {len(label_results)}/{len(prepared)}, pre-check refused {sum(r.refused for r in label_results.values())} "
              f"{dict(refused_reasons)}, date_sanity {date_valid}/{date_total}, label spend ${ledger.total('label'):.4f}",
              flush=True)

        panel_cache: dict = {}
        if os.path.exists(PANEL_CACHE_FILE):
            c_rows, torn = te.read_jsonl(PANEL_CACHE_FILE)
            te.warn_torn(PANEL_CACHE_FILE, torn)
            for row in c_rows:
                panel_cache[(row["judge"], row["key"])] = row["reply"]
        panel_lock = threading.Lock()

        def remember(jname: str, key: str, reply: str) -> None:
            with panel_lock:
                with open(PANEL_CACHE_FILE, "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps({"judge": jname, "key": key, "reply": reply}, ensure_ascii=False) + "\n")

        guide_text = open(os.path.join(te.ROOT, jp.MOMENT_LABEL.guide), encoding="utf-8").read()
        panel_judges = [
            r20.Patient(OpenAICompatProvider(ds_model, api_key, base_url, timeout_s=120, max_tokens=1000,
                                             reasoning_effort="none")),
            r20.Patient(OpenAICompatProvider(te.panel_script().GLM_JUDGE, api_key, base_url, timeout_s=120,
                                             max_tokens=1000, reasoning_effort="low")),
        ]
        panel = r20.GuardedPanel(jp.MOMENT_LABEL, panel_judges, usage_ds, guard, "panel", guide_text,
                                 panel_cache, remember)

        items = {}
        item_keys = {}
        for entry in prepared:
            res = label_results[entry["key"]]
            lhash = hashlib.sha1(res.label.encode("utf-8")).hexdigest()[:12]
            pkey = f"r12_lbl|{entry['key']}|{lhash}"
            item_keys[entry["key"]] = pkey
            items[pkey] = {
                "entity": entry["entity"],
                "label": res.label,
                "members": [te.panel_article(r) for r in entry["ordered"]],
            }

        print(f"grading {len(items)} labels with frozen {jp.MOMENT_LABEL.name} panel...", flush=True)
        verdicts, unjudged, panel_stopped = r20._judge_all_parallel(panel, items, workers=WORKERS)

        rows_out = []
        for entry in prepared:
            k = entry["key"]
            pkey = item_keys[k]
            v = verdicts.get(pkey)
            if v is None:
                continue
            res = label_results[k]
            per_j = {
                j.name: (jp.parse_answer(jp.MOMENT_LABEL, panel.cache.get((j.name, pkey))) or "unparseable")
                for j in panel.judges
            }
            rows_out.append({
                "key": k,
                "r11_verdict": entry["r11_verdict"],
                "entity": entry["entity"],
                "n": len(entry["sids"]),
                "label": res.label,
                "refused": res.refused,
                "refusal_reason": res.reason,
                "first_date": entry["first_date"],
                "last_date": entry["last_date"],
                "event_date": entry["event_date"],
                "verdict": v.label,
                "reason": v.reason,
                "judges": per_j,
            })

        n = len(rows_out)
        supported = sum(r["verdict"] == "supported" for r in rows_out)
        lb = r5g.wilson_lower(supported, n) if n else 0.0
        pure_rows = [r for r in rows_out if r["r11_verdict"] == "pure"]
        pure_n = len(pure_rows)
        pure_supported = sum(r["verdict"] == "supported" for r in pure_rows)
        pure_lb = r5g.wilson_lower(pure_supported, pure_n) if pure_n else 0.0
        judge_rates = {
            j.name: (sum(r["judges"].get(j.name) == "supported" for r in rows_out) / n if n else 0.0)
            for j in panel.judges
        }
        total_spend = ledger.total()
        session_spend = total_spend - start_spend
        label_usd = ledger.total("label")
        panel_usd = ledger.total("panel")

        incomplete: List[str] = list(transient_stops)
        if n < SAMPLE:
            incomplete.append(f"only {n} of {SAMPLE} labels graded")
        if panel_stopped:
            incomplete.append(f"panel stopped: {panel_stopped}")
        incomplete += [f"unjudged: {u}" for u in unjudged]
        passed = (
            not incomplete
            and n == SAMPLE
            and pure_n > 0
            and pure_lb >= LABEL_BAR_PURE
            and lb >= LABEL_BAR_ALL
            and date_valid == date_total == SAMPLE
            and total_spend <= MAX_USD
        )

        report = {
            "draw": "dev_b",
            "seed": 20261202,
            "label_model": glm_model,
            "sample": SAMPLE,
            "graded": n,
            "supported": supported,
            "wilson_lb": round(lb, 4),
            "pure_graded": pure_n,
            "pure_supported": pure_supported,
            "pure_wilson_lb": round(pure_lb, 4),
            "bar": LABEL_BAR,
            "bar_pure": LABEL_BAR_PURE,
            "bar_all": LABEL_BAR_ALL,
            "judge_supported_rates": judge_rates,
            "precheck_refused": sum(r["refused"] for r in rows_out),
            "precheck_reasons": dict(refused_reasons),
            "date_sanity": {"valid": date_valid, "total": date_total},
            "label_usd": round(label_usd, 6),
            "panel_usd": round(panel_usd, 6),
            "spend_usd": round(total_spend, 6),
            "session_spend_usd": round(session_spend, 6),
            "max_usd": MAX_USD,
            "incomplete": incomplete,
            "passed": passed,
            "labels_graded": rows_out,
        }
        path = te.write_report(REPORT_NAME, report)
        print(f"faithfulness (all) {supported}/{n} ({supported / max(1, n):.3f}), "
              f"one-sided Wilson 95% LB {lb:.4f} (bar {LABEL_BAR_ALL:.2f})", flush=True)
        print(f"faithfulness (r11=pure) {pure_supported}/{pure_n} ({pure_supported / max(1, pure_n):.3f}), "
              f"one-sided Wilson 95% LB {pure_lb:.4f} (bar {LABEL_BAR_PURE:.2f})", flush=True)
        for name, rate in judge_rates.items():
            print(f"  {name}: supported rate {rate:.3f}", flush=True)
        print(f"date_sanity {date_valid}/{date_total}; pre-check refused {report['precheck_refused']} {dict(refused_reasons)}",
              flush=True)
        print(f"spend ${total_spend:.4f} of <= ${MAX_USD:.2f} (label ${label_usd:.4f}, panel ${panel_usd:.4f}, "
              f"session ${session_spend:.4f}); usage eval: only; wrote {path}", flush=True)
        for line in incomplete:
            print(f"INCOMPLETE {line}", flush=True)
        print("PASS" if passed else "FAIL", flush=True)
        return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
