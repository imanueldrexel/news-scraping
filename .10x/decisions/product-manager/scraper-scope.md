# scraper-scope: which ticket owns "list every hard-news section" (PM, 2026-12-02)

## Decision
- **SRC-39 #133 is the one ticket for the scraper-scope policy.** It already holds the policy text (PRD §0/§7.2, CLAUDE.md "Site crawlers"), the fleet sign-off table (`probe_branch_scope.py`, soft=0, no URL keys) and the `check_crawlers.py` branch columns.
- **SRC-34 #124 is not worked as one ticket.** Recommend QA/owner close it as superseded, with a pointer to SRC-39 and the per-source tickets below. SRC-39's Done-when accepts a child that is "closed or explicitly declined", so declining SRC-34 with this pointer satisfies it. Only QA or the owner closes it (CLAUDE.md); PM has not touched the issue.
- Why SRC-34 goes, not SRC-39:
  - it bundles nine sources in four different states, with no ACs and no Verify command (fails OPS-50 form);
  - its sequencing rule (after SYS-37) is met, and its throughput note is out of date (scheduled crawl exists);
  - every per-source job it lists can be one bounded ticket, which is what QA can check.

## State of the nine, 2026-12-02 (read from code, not a live probe)
| Source | Lists today | Next |
|---|---|---|
| IDNTIMES | `business` | new ticket, first wave |
| SUARA | `bisnis` | new ticket, first wave |
| INEWS | `finance/bisnis` | new ticket; must dedup by article id at listing (EXPERIMENTS 2295: dead regional mirrors) |
| ANTARANEWS | 4 `ekonomi*` feeds | probe first: its index has no `<sitemap>` entries, the "59 feeds" figure is not reproducible |
| LIPUTAN6 | `bisnis` | SRC-69 #567 repairs the pattern (still `bisnis` only); widening is a separate ticket after it passes |
| MERDEKA | mixed `/sitemap-news.xml`, soft dropped per URL | SRC-70 #568 is the widening; SRC-34 item done once it passes (AC4 HELD) |
| TEMPO | `ekonomi` | blocked: Cloudflare 403, SRC-56 #205 |
| TIRTO | `bisnis`, `ekonomi` | blocked: Cloudflare challenge, SRC-71 #569 |
| VIVA | widened | done (SRC-33) |

## Success criteria (for the widening as a whole, on SRC-39)
- Sign-off table: every registered, unblocked source lists all its hard-news sections; soft=0 except named exceptions; 0 URL keys.
- Per widened source: one recorded `task=sitemap` row delta and the saved-articles-per-day change after a week.
- Extraction spend stays inside `KNOWLEDGE_DAILY_COST_LIMIT_USD` (cap 1.5); if not, the cap or the source order changes, not the policy.

## Not building
- No finance narrowing, ever (settled 2026-09-20).
- No widening of TEMPO/TIRTO until their Cloudflare tickets resolve; no challenge evasion.
- No ticket for the sources that were never narrowed.

## Filed 2026-12-02 (owner said "do the tickets"), all `enhancement` + `area: scraper`, not labelled ready-for-dev
| ID | # | Shape |
|----|---|-------|
| SRC-73 | #571 | IDNTIMES: all hard-news leaves incl. regional; unit x2, live probe, run: 1 |
| SRC-74 | #572 | SUARA: every hard-news section; `otomotif`/`bri` decided from a sample |
| SRC-75 | #573 | INEWS: widen + dedup by article id across hosts (404 is the only drop evidence) |
| SRC-76 | #574 | ANTARANEWS: probe why the index has no `<sitemap>`, then widen the feeds |

Order of work: SRC-73, SRC-74 first, then SRC-75, then SRC-76. Each AC4 records listed URLs per day, which is the volume number the budget question needs.

## Budget (owner, 2026-12-02)
- The owner plans to move all LLM calls to GLM to cut cost. That is a separate piece of work with no ticket from PM yet; it replaces the "does it fit the SumoPod balance" blocker with "re-measure cost per article on GLM". The tickets above keep extraction cost and provider out of scope.
- Until the GLM move lands, the cap (1.5) and the per-source listed-URLs-per-day numbers are the guard; widen one source at a time.

## Open (owner)
- Release order: PM recommends SRC-73 and SRC-74 first. Releasing = `status: ready-for-dev`; none is released yet.
- Whether the GLM migration should be filed as a ticket (extraction, newsletter, RAG, judges are four call sites).

## Risks
- Volume: more sources raise extraction and vector-store load (SYS-39, SYS-41).
- INEWS regional duplicates return without id-dedup.
- A leaf decided by name instead of a 3-title sample (the SRC-30/31 trap).

## Priority
P2, not scheduled: dev is on SYS-271/SYS-267; SRC-69/70 and the three Cloudflare tickets come first.

## 2026-12-03: SRC-74 and SRC-78 released (owner)
- **State:** SRC-73 #571 was built (a8624d7), and QA held it on AC4 only: AC1-AC3 verified, and AC4 waits on the 12-03 19:00 crawl (2013edf). It filed SRC-78 #579, IDNTIMES `science` soft (6 of 6 live titles, 5 of 5 gold rows).
- **Released** (`status: ready-for-dev`, ledgers `tickets/SRC-74.md`, `tickets/SRC-78.md`):
  1. **SRC-74 #572 SUARA:** next in the wave. It has the same `<section>/sitemap-news.xml` shape as SRC-73, so it is the cheapest widening.
  2. **SRC-78 #579:** after SRC-74. Land it after the 12-03 19:00 crawl, so SRC-73's AC4 counts the leaf set SRC-73 built. Run AC3 (the sample) first: a hard title closes it as won't-fix.
- **Rule:** widen one source per scheduled run, and read its AC4 listed-URLs/day before starting the next (SYS-41 sizing, extraction cost).
- **Not released:** SRC-75 INEWS (id-dedup), SRC-76 ANTARANEWS (empty index), SRC-77 LIPUTAN6.
- **Success:** each AC4 run is `completed` with listed URLs/day on the issue. For SRC-78: 0 IDNTIMES `science` rows are fetched after it lands.
