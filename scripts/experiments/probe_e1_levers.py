"""Architect sizing for SYS-277 AC5 (E1 FAIL): what would candidate tier-A demotion levers do? $0.

Re-uses SYS-277's Nov dev pools and seed-20261204 draws, and the panel verdicts cached in
reports/ticker_eval/e1_dev_cache.jsonl (no new judge call: a pair without a cached verdict aborts).
Each lever only DEMOTES tier-A pairs (to L or M), so every pair it touches already has a verdict.
For each lever (and the stack of all of them) it prints:
  - in-sample tier-A failures left of the 150 and about pairs lost;
  - the pool's tier-A count after demotion;
  - estimated precision (in-sample) and population recall = N_A' * p_A' / total_about, where total
    about = N_A * p_A + N_O * p_O is fixed (demoted pairs move to the misses).
In-sample and therefore OPTIMISTIC: the levers were written after reading these 19 failures.
Only a fresh draw / held-out window can confirm one.

  venv\\Scripts\\python.exe scripts/experiments/probe_e1_levers.py
"""
import json
from pathlib import Path
import random
import re
import sys

_THIS = Path(__file__).resolve().parent
sys.path.insert(0, str(_THIS))
sys.path.insert(0, str(_THIS.parents[1]))
from dotenv import load_dotenv  # noqa: E402

load_dotenv(_THIS.parents[1] / ".env")
import ticker_e1 as e1  # noqa: E402
import ticker_tagger_e1 as tt  # noqa: E402
from newscrawler.core import judge_panel as jp  # noqa: E402

FLOW_RE = re.compile(r"\b(asing|net (?:buy|sell)|ihsg|indeks|lq45|idx80|idx30|kompas100|msci|hsc|bobot|penggerak|"
                     r"dikoleksi|diserok|dilepas|diborong|borong|top gainers?|top losers?|daftar|"
                     r"(?:\d+|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh) saham)\b", re.I)
ROUNDUP_RE = re.compile(r"\b(berita populer|terpopuler|rangkuman|populer sepekan)\b", re.I)


def head_codes(head, u):
    return {c for c in tt.CODE_RE.findall(head) if c in u.valid_tickers}


def lever_flow(head, body, u, tiers):
    """L1: a market-flow/index headline naming >= 2 tickers, or none, demotes every A to L."""
    hc = head_codes(head, u) | tt.find_aliases(head, u)
    if FLOW_RE.search(head) and (len(hc) >= 2 or not hc):
        return {t: ("L" if tr == "A" else tr) for t, tr in tiers.items()}
    return tiers


def lever_body_list(head, body, u, tiers):
    """L2: >= 8 distinct anchored tickers in the whole body demotes every A not alone in the headline."""
    ctx = bool(tt.CTX_RE.search(head + "\n" + body))
    n = len(tt.find_anchors(body, u, ctx) | tt.find_aliases(body, u))
    hc = head_codes(head, u) | tt.find_aliases(head, u)
    if n >= 8:
        return {t: ("L" if tr == "A" and not (hc == {t}) else tr) for t, tr in tiers.items()}
    return tiers


def lever_alias_ctx(head, body, u, tiers):
    """L3: alias_head needs finance context, as code_head already does."""
    if tt.CTX_RE.search(head + "\n" + body):
        return tiers
    hc = head_codes(head, u)
    return {t: ("M" if tr == "A" and t not in hc else tr) for t, tr in tiers.items()}


def lever_head_dominant(head, body, u, tiers):
    """L4: when the headline names a ticker, a lead-only anchor of another ticker is M."""
    hc = head_codes(head, u) | tt.find_aliases(head, u)
    if not hc:
        return tiers
    return {t: ("M" if tr == "A" and t not in hc else tr) for t, tr in tiers.items()}


def lever_first_lead(head, body, u, tiers):
    """L5: when the headline names no ticker, only the first ticker anchored in the lead stays A."""
    if head_codes(head, u) | tt.find_aliases(head, u):
        return tiers
    lead = tt.lead_text(body)
    ctx = bool(tt.CTX_RE.search(head + "\n" + body))
    pos = {}
    for t in tt.find_anchors(lead, u, ctx):
        i = lead.find(t)
        pos[t] = i if i >= 0 else 10 ** 6
    first = min(pos, key=pos.get) if pos else None
    return {t: ("M" if tr == "A" and t != first else tr) for t, tr in tiers.items()}


def lever_strong_anchor(head, body, u, tiers):
    """L6: a code in the headline with no finance word in the headline needs a strong anchor in the body."""
    if tt.CTX_RE.search(head):
        return tiers
    strong = set()
    for pat in tt.STRONG_ANCHORS:
        strong |= {c for c in pat.findall(body)}
    hc = head_codes(head, u)
    aliases = tt.find_aliases(head, u)
    return {t: ("M" if tr == "A" and t in hc and t not in aliases and t not in strong else tr)
            for t, tr in tiers.items()}


def lever_roundup(head, body, u, tiers):
    """L7: a roundup headline ("BERITA POPULER") demotes every A to L."""
    if ROUNDUP_RE.search(head):
        return {t: ("L" if tr == "A" else tr) for t, tr in tiers.items()}
    return tiers


LEVERS = [("L1 flow headline", lever_flow), ("L2 body >= 8 tickers", lever_body_list),
          ("L3 alias needs ctx", lever_alias_ctx), ("L4 head-dominant", lever_head_dominant),
          ("L5 first lead subject", lever_first_lead), ("L6 head code needs strong anchor", lever_strong_anchor),
          ("L7 roundup headline", lever_roundup)]


def main():
    n_articles, _, pool_a, pool_o = e1.load_dev_pools()
    rng = random.Random(20261204)
    sample_a = rng.sample(pool_a, e1.PRECISION_N)
    sample_o = rng.sample(pool_o, e1.RECALL_OTHER_N)
    cache = e1._load_cache()
    task = jp.TASKS["ticker"]

    def label(it):
        votes = {}
        for judge in ("deepseek-v4-flash", "glm-5.3-flash"):
            raw = cache.get((judge, it.key))
            if raw is None:
                raise SystemExit(f"no cached verdict for {judge} {it.key}: run ticker_e1.py --dev first")
            votes[judge] = jp.parse_answer(task, raw)
        return jp.combine(task, votes).label

    lab_a = {it.key: label(it) for it in sample_a}
    p_o = sum(label(it) == "about" for it in sample_o) / len(sample_o)
    p_a = sum(v == "about" for v in lab_a.values()) / len(sample_a)
    total_about = len(pool_a) * p_a + len(pool_o) * p_o
    u = tt.load_universe(e1._connect_readonly().cursor())

    # article text for every tier-A pair (pool-level demotion counts need the whole pool)
    con = e1._connect_readonly()
    cur = con.cursor()
    ids = sorted({it.sitemap_id for it in pool_a})
    cur.execute("SELECT s.sitemap_id, s.headline, a.extracted_text FROM sitemaps s JOIN articles a "
                "USING (sitemap_id) WHERE s.sitemap_id = ANY(%s)", (ids,))
    text = {sid: (h or "", b or "") for sid, h, b in cur.fetchall()}
    con.close()
    base = {sid: tt._analyze(h, b, u)[0] for sid, (h, b) in text.items()}

    def run(levers):
        tiers = {}
        for sid, (h, b) in text.items():
            t = base[sid]
            for _, fn in levers:
                t = fn(h, b, u, t)
            tiers[sid] = t
        keep = [it for it in pool_a if tiers[it.sitemap_id].get(it.ticker) == "A"]
        keep_s = [it for it in sample_a if tiers[it.sitemap_id].get(it.ticker) == "A"]
        fails = sum(lab_a[it.key] == "not_about" for it in keep_s)
        lost_about = sum(lab_a[it.key] == "about" for it in sample_a
                         if tiers[it.sitemap_id].get(it.ticker) != "A")
        prec = 1 - fails / len(keep_s) if keep_s else 0.0
        recall = len(keep) * prec / total_about
        return len(keep), len(keep_s), fails, lost_about, prec, recall

    print(f"{n_articles} articles; pool A={len(pool_a)} O={len(pool_o)}; sample p_A={p_a:.4f} p_O={p_o:.4f}; "
          f"est. total about={total_about:.0f}")
    print(f"{'lever':34s} {'pool A':>7s} {'kept/150':>8s} {'fails':>5s} {'about lost':>10s} {'prec':>6s} "
          f"{'LB(n kept)':>10s} {'recall':>7s}")
    rows = [("baseline", [])] + [(n, [(n, f)]) for n, f in LEVERS] + [("ALL (L1-L7 stacked)", LEVERS)]
    out = []
    for name, lv in rows:
        na, ns, fails, lost, prec, rec = run(lv)
        lb = e1.precision_wilson_lb(fails, ns) if ns else 0.0
        print(f"{name:34s} {na:7d} {ns:8d} {fails:5d} {lost:10d} {prec:6.3f} {lb:10.4f} {rec:7.4f}")
        out.append({"lever": name, "pool_a": na, "kept": ns, "fails": fails, "about_lost": lost,
                    "precision": prec, "lb": lb, "recall": rec})
    path = _THIS.parents[1] / "reports" / "ticker_eval" / "e1_lever_sizing.json"
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
