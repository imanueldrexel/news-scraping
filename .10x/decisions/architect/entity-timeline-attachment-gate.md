# Entity Timeline Attachment Gate Selection (SYS-289, 2026-12-07)

**Status:** Accepted (owner 2026-12-07): Option A — `min_share_10` (`central_count / n_articles >= 0.10`) + entity-scoped canonical outlet salience scoring (`SYS-290` / `#602`)
**Inputs:**
- Issue: `#600` (`SYS-289`)
- Experiment: `EXPERIMENTS.md` (`2026-12-07 — SYS-289 (#600)`)
- Script & artifacts: `scripts/experiments/entity_attachment_eval.py`, `data/timeline_eval/sys289_dev_draw_20261206.json` (`max_event_id=27430`, sha256 `72135b4bdfef96b44fcb882d90bf9ccc4b7c63a206708a15a48a9b2ef72fc8fc`), `data/timeline_eval/entity_attachment_guide.md` (sha256 `4b31ab932624b5cbb831d26fd4f1da1ac814f23a6c24b8ae0154aeea7ece298f`)
- Code inspected (read-only in SYS-289): `newscrawler/core/timeline_build.py:293-397`, `newscrawler/core/moment_salience.py`, `newscrawler/core/entity_central.py`

## 1. Empirical Baseline Findings

Across `41,346` shown `PERSON`/`ORGANIZATION` rows in prod `entity_events` (`max_event_id=27430`), a stratified draw of `n=300` scored by the frozen strict-AND two-family panel (`deepseek-v4-flash` + `glm-5.3-flash`, agreement `258/300 = 0.860`, Cohen's `kappa = 0.724`, spend `$0.0756`) measured:

| Stratum | Prod Shown Pop | Sample `n` | Valid | False | Baseline FAR (95% Wilson UB) |
|---|---:|---:|---:|---:|---|
| `singleton` (`n=1`) | 16,651 | 40 | 24 | 16 | `0.400` (`0.530`) |
| `small_2_4` (`n=2..4`) | 11,462 | 60 | 34 | 26 | `0.433` (`0.539`) |
| `multi_cc1` (`n>=5, cc=1`) | 7,113 | 100 | 32 | 68 | `0.680` (`0.751`) |
| `multi_low_share` (`n>=5, cc>=2, share<0.25`) | 2,820 | 60 | 25 | 35 | `0.583` (`0.682`) |
| `multi_high_share` (`n>=5, cc>=2, share>=0.25`) | 3,300 | 40 | 26 | 14 | `0.350` (`0.480`) |
| **All shown (pop-weighted)** | **41,346** | **300** | **141** | **159** | **`0.466` (`0.529`)** |
| **`n_articles >= 5` (pop-weighted)** | **13,233** | **200** | **83** | **117** | **`0.577` (`0.634`)** |

### Why Leaks Happen
1. **Multi-article `cc=1` and low-share leaks (`multi_cc1` 68.0% FAR, `multi_low_share` 58.3% FAR):**
   - **Roundup/schedule bridges:** Multi-issuer schedules or market wraps (e.g., `sitemap_id=481518` *"Jadwal RUPS Hari Ini: BYAN Rombak Pengurus, PTRO Bahas Rights Issue"* attached to `PT Bayan Resources Tbk` `event_id=11093`) attach a 54-article moment at full whole-event salience (`3.3146`) to `PT Petrosea Tbk` (`3965`), `PT Bumi Resources Minerals Tbk` (`2003`), and `UBS` (`1008`).
   - **Peripheral commentators and backdrop mentions:** Large events (`n_articles=31..591`) pull in universities, observers, peers, or politicians who comment in 1–8 articles (e.g., `Federal Reserve` `3/199`, `Puan Maharani` `8/591`, `Universitas Airlangga` `2/31`, `Joko Widodo` `1/86`).
2. **Why `entity_salience_rescore` alone fails on sparse entities:**
   - Rescoring `moment_salience.score` with entity-scoped `entity_outlet_counts` drops `PT Petrosea Tbk` (`3965`) on `event_id=11093` by 90% (`3.3146 -> 0.3466`, ratio `0.105`).
   - However, `moment_salience.select_shown` picks top-K per week + `>= p90` + up to 12/month per entity. Because `PT Petrosea Tbk` has only **1** event in `entity_events`, `select_shown` still sets `shown=True`. Consequently, `entity_salience_rescore` alone barely moves `n>=5` FAR (`0.577 -> 0.576`) and keeps `PTRO/11093`.
3. **Why all-shown FAR plateaus near `0.38–0.41`:**
   - `singleton` (`40.0%` FAR) and `small_2_4` (`43.3%` FAR) errors stem from `entity_central` matching tangential/passing mentions in lead paragraphs or sub-organization name collisions (e.g., `MUI Pusat` matched on a `MUI Kota Serang` article), which are outside `timeline_build.py` attachment-gate scope.

---

## 2. Pareto Trade-Off Across Candidate Gate Families

| Arm | All-Shown FAR (95% UB) | All-Shown Recall [95% CI] | `n>=5` FAR (95% UB) | `n>=5` Recall [95% CI] | Drops `PTRO/11093`? |
|---|---:|---:|---:|---:|---|
| `baseline` | `0.466 (0.529)` | `1.000 [0.956,1.000]` | `0.577 (0.634)` | `1.000 [0.954,1.000]` | No |
| `entity_salience_rescore` | `0.461 (0.526)` | `0.963 [0.898,0.987]` | `0.576 (0.637)` | `0.888 [0.800,0.940]` | No (`sal=0.35`) |
| **`min_share_10`** | **`0.412 (0.485)`** | **`0.926 [0.850,0.965]`** | **`0.404 (0.491)`** | **`0.709 [0.601,0.797]`** | **Yes** (`0.02<0.10`) |
| `roundup_bridge_filter` | `0.429 (0.501)` | `0.916 [0.838,0.959]` | `0.490 (0.569)` | `0.670 [0.561,0.764]` | Yes |
| `min_cc2_multi` | `0.421 (0.496)` | `0.897 [0.814,0.945]` | `0.458 (0.543)` | `0.593 [0.483,0.695]` | Yes |
| `min_share_15` | `0.412 (0.487)` | `0.892 [0.808,0.942]` | `0.401 (0.498)` | `0.573 [0.464,0.676]` | Yes |
| `min_cc2_and_share_10` | `0.405 (0.483)` | `0.871 [0.783,0.927]` | `0.350 (0.459)` | `0.492 [0.385,0.600]` | Yes |
| `combo_cc2_share10_roundup` | `0.403 (0.483)` | `0.848 [0.756,0.909]` | `0.312 (0.436)` | `0.400 [0.299,0.510]` | Yes |
| `entity_salience_ratio_35` | `0.383 (0.467)` | `0.808 [0.711,0.878]` | `0.382 (0.493)` | `0.446 [0.342,0.555]` | Yes (`ratio=0.10`) |
| `combo_salience_ratio35_roundup` | `0.378 (0.464)` | `0.796 [0.698,0.868]` | `0.340 (0.462)` | `0.400 [0.299,0.510]` | Yes |

Key empirical observations:
1. **`min_share_10` strictly Pareto-dominates `min_cc2_multi`:** On `n >= 5`, `min_share_10` achieves both **lower FAR** (`0.404` vs `0.458`) and **higher recall** (`0.709` vs `0.593`), and higher all-shown recall (`0.926` vs `0.897`). Reason: `min_share_10` retains genuine `1/5..1/10` single-protagonist attachments (17/32 valid `multi_cc1` items) while pruning `2/199`..`8/591` peripheral commentary (`28/35` false `multi_low_share` items) that `min_cc2_multi` keeps.
2. **Adding `roundup_bridge_filter` on `n >= 5` or `cc >= 2` tightens precision further at a recall cost:** `combo_cc2_share10_roundup` pushes `n >= 5` FAR down to `0.312` (`95% UB 0.436`), cutting false `n >= 5` attachments nearly in half (`0.577 -> 0.312`), at the cost of dropping `n >= 5` recall to `0.400` (`all-shown recall 0.848`).
3. **Entity-scoped salience belongs in ranking (`salience`), not as the sole binary gate:** Rescoring `salience` using entity-scoped `entity_outlet_counts` is physically sound (a 1-article peripheral mention no longer gets `salience = 3.31`..`15.84` on busy timelines and won't displace real events in `select_shown`), but it must be paired with an explicit attachment gate so sparse-entity pages don't still render `0.35`-salience leaks as `shown=True`.

---

## 3. Recommendation for Production Build Ticket (AC4 Options)

### Recommended Option A (Balanced Precision + High Recall): **`min_share_10` + `entity_scoped_salience`**
1. **Attachment gate in `rebuild_entity_events` (`newscrawler/core/timeline_build.py`):**
   - Keep `(entity_id, event_id)` iff `central_count / n_articles >= 0.10` (equivalently `n_articles <= 10` for `central_count = 1`, `>= 10%` of member articles for larger events).
   - Optionally add `roundup_bridge_filter` only when `central_count == 1 and n_articles >= 5` (so a `1/8` roundup leak like `Vale Indonesia` on `BEI Ubah Penghuni Saham di Indeks ISSI` is also dropped without hurting `cc >= 2` co-protagonists).
2. **Entity-scoped salience scoring in `rebuild_entity_events`:**
   - Score `moment_salience.score` with the entity's own canonical `entity_outlet_counts` (canonical groups in the event where the entity is central) rather than whole-event `outlet_counts`, so peripheral `10–25%` attachments do not inherit mega-event salience (`15+` outlets) over the entity's own focused moments.
3. **Expected impact:**
   - Drops `PT Petrosea Tbk` (`3965`) / `event_id=11093` (`1/54 = 1.9% < 10%`).
   - Reduces `n >= 5` FAR from `0.577` to `0.404` while keeping `0.926` all-shown recall (`0.709` on `n >= 5`).

### Runner-Up Option B (Precision-First on Multi-Article Events): **`combo_cc2_share10_roundup` + `entity_scoped_salience`**
- Require `non_roundup_central >= 2` and `central_share >= 0.10` for `n_articles >= 5` (and `non_roundup_central >= 1` for `n_articles in 2..4`), plus entity-scoped salience scoring.
- Lowest `n >= 5` FAR (`0.312`, 95% UB `0.436`), all-shown recall `0.848 [0.756, 0.909]`. Choose Option B if the owner prefers aggressively hiding multi-article events unless the entity is central in at least 2 non-roundup articles and `>= 10%` of the event.

### Follow-Up Opportunity (Out of Scope for SYS-289)
- `singleton` (`40.0%` FAR) and `small_2_4` (`43.3%` FAR) false attachments come from `entity_central` headline/lead substring/alias matching (passing mentions or parent/branch collisions), not event-level cross-entity bridges. If desired, address in a separate `entity_central` precision ticket.

## Owner decision (2026-12-07)
- Owner selected **Option A** (`min_share_10`: `central_count / n_articles >= 0.10`, paired with entity-scoped canonical outlet salience scoring in `rebuild_entity_events`), freezing AC4 of `SYS-289` (`#600`).
- Production build ticket filed as **`SYS-290` (`#602`)**.
