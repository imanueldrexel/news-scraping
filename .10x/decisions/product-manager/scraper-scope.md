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

## Open (owner)
- **Headroom:** does volume (6,500-9,100 saved a day now) plus four more sources fit the ~$100 SumoPod balance? Needs one measurement (listed URLs per day per source) before the first widening is released.
- Whether to release IDNTIMES and SUARA first (PM recommendation) or park the lot behind the entity lanes.

## Risks
- Volume: more sources raise extraction and vector-store load (SYS-39, SYS-41).
- INEWS regional duplicates return without id-dedup.
- A leaf decided by name instead of a 3-title sample (the SRC-30/31 trap).

## Priority
P2, not scheduled: dev is on SYS-271/SYS-267; SRC-69/70 and the three Cloudflare tickets come first.
