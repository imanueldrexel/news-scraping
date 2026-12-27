# ADR-054: Zero-build server-rendered Coastal Sky 2.0 SVG endpoints deliver interactive ownership pyramids, arc DAGs, framing spectra, and portal heatmaps at ~0 MB ML RAM

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** SYS-341 #707 · **Related:** ADR-035, ADR-037, ADR-040, ADR-042, ADR-043, ADR-047, ADR-053, closed `#672..#678`

## Context

Phases 1 through 3 produce rich relational intelligence in Postgres—Leontief $W_{\text{eff}}$ indirect ownership pyramids (ADR-042), 180-day Story Arc DAGs (ADR-053), media-group cascade timelines (ADR-043), cross-outlet framing residuals (ADR-047), and 38-portal editorial alignment matrices—yet rendering them as raw HTML tables hides the exact structural patterns analysts pay to see. At the same time, introducing a Node/npm bundler or D3/Cytoscape force-directed "spaghetti hairball" canvas would break our zero-build FastAPI + Jinja + HTMX stack, fail keyboard/mobile accessibility, and clutter the calm Coastal Sky 2.0 design system established in `#672..#678`. Think of it like printing a crisp architectural blueprint on clean graph paper with clickable room callouts instead of dumping a tangled box of yarn on the conference table: every layer has an exact coordinate, works in light or dark mode without a build step, and folds cleanly into a pocket list on a phone screen.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` / `51df3f5` (read-only audit; logged in `EXPERIMENTS.md` `2026-12-19`):
- **Proven zero-build Coastal Sky 2.0 stack (closed `#672..#678`):** The web UI runs strictly on FastAPI + Jinja2 + HTMX + vanilla CSS tokens (`2.43 GB` live web commit, `13.12 GB` free RAM) with `#context-inspector` side/drawer inspection and automated WCAG-AA light/dark contrast verification via `TEXT_PAIRS` in `tests/unit/test_rag_contrast.py`.
- **Precomputed read-only Postgres tables:** Every underlying dataset (`entity_effective_ownership`, `story_arcs`/`story_arc_edges`, `event_framing_scores`, `outlet_intelligence_stats`, `outlet_alignment_edges`) is computed nightly in Postgres inside `22:20–01:00` WIB, allowing `< 200 ms` cold GET queries with `SET LOCAL jit = off` (ADR-040) and **`~0 MB` additional ML RAM**.
- **Strict product & accessibility invariants:** Commercial compliance (ADR-037) forbids prices and full paywalled body text inside inspector drawers; mobile readability requires `0` horizontal overflow at `375px` viewport width verified via real browser rendering (`.claude/skills/verify-web`, not unit tests); keyboard users require deterministic `tabindex`, ARIA labels, and focus restoration when opening/closing `#context-inspector`.

## Decision

1. **Four server-rendered Coastal Sky 2.0 `<svg>` + HTMX endpoints (`SYS-341` #707).**
   - Build pure-Python deterministic SVG layout generators (using existing `networkx` layered topological coordinates where needed, emitting clean semantic `<svg>` markup via Jinja templates with **zero npm, zero JS bundler, zero D3/Cytoscape, zero WebGL**) across four routes:
     1. **`GET /entitas/{id}/peta-grup` — Layered Ownership Pyramid:** Top-down hierarchical pyramid from ultimate controllers (`W_eff >= 5%` / direct KSEI `>= 20%`) through intermediate holdings to IDX subsidiaries, badging cross-holding 4-cycles (ADR-042) and highlighting zero-mention blind-spot siblings.
     2. **`GET /entitas/{id}/alur` — Story Arc Swimlane DAG:** Chronological left-to-right Sugiyama-style layered swimlane over `story_arcs` and transitively reduced `story_arc_edges` (ADR-053), sizing nodes by canonical outlet count and flagging high-`retrospective_factor()` turning points.
     3. **`GET /peristiwa/{event_id}/spektrum` — Cascade Gantt + Framing Compass:** Paired horizontal media-group cascade timeline (minutes from first mover, color-coded by media conglomerate from ADR-043) alongside a 2D/axis Framing Compass plotting ADR-047 canonical residuals (`institutional_vs_critical`, `hype_vs_analytical`, `bullish_vs_risk`) and Two-Pole headline links.
     4. **`GET /media/peta` — 38-Portal Editorial Alignment Heatmap:** Sorted block-diagonal `<svg>` heatmap of `outlet_alignment_edges` (`k >= 4` null-normalized residuals, ADR-047) grouped by `greedy_modularity_communities` blocs, displaying `window_days`, the rolling 30-day `ARI` stability indicator (suppressing bloc labels when `rolling_30d_ari IS NULL` pre-`2027-01-09` or `stability_warning = true`), and ADR-041/043 coverage-gap footer (`TEMPO`/`TIRTO` blocked).
2. **Unified `#context-inspector` HTMX wiring, WCAG-AA tokens, and `375px` mobile fallback (`SYS-341` #707).**
   - Every interactive `<svg>` node/cell carries `role="button"`, `tabindex="0"`, descriptive `aria-label`, `hx-get` targeting `#context-inspector`, and keyboard Enter/Space + Escape focus-restoration back to the triggering SVG element.
   - All new SVG strokes, fills, badges, and axis labels reference Coastal Sky 2.0 CSS custom properties AND **must be added to `TEXT_PAIRS` in `tests/unit/test_rag_contrast.py`** so WCAG-AA contrast (`>= 4.5:1` text, `>= 3:1` graphical UI) is verified automatically in both light and dark modes.
   - **Mobile `375px` tree/list fallback:** On narrow viewports (`<= 375px`), wide horizontal diagrams (Ownership Pyramid and Story Arc DAG) switch cleanly via responsive CSS/HTML to an accessible indented tree/list representation using the exact same `#context-inspector` HTMX links—with **`0` horizontal overflow verified via `.claude/skills/verify-web`** (live rendered `375px` viewport check, not unit tests).
   - **Performance & isolation:** Every route executes `SET LOCAL jit = off`, reads strictly precomputed Postgres tables, imports `0` ML models, renders `0` stock prices or paywalled body text, and stays **`< 200 ms` cold GET p95** at **`~0 MB` ML RAM**.

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G54-1 (WCAG & zero-build)** | Contrast, tokens & stack purity | All new SVG tokens registered in `TEXT_PAIRS` in `tests/unit/test_rag_contrast.py` passing light & dark WCAG-AA; `0` npm/bundler files; `0` ML imports; `0` prices/body prose | Unit suite (`SYS-341` + `test_rag_contrast.py`) | `$0` | Revert failing token or route template without touching data tables |
| **G54-2 (Mobile & keyboard)** | `375px` overflow & focus restore | `0` horizontal overflow at `375px` across all 4 endpoints (tree fallback active, verified via `.claude/skills/verify-web`); `100%` interactive SVG nodes support keyboard open + Escape focus restore on `#context-inspector` | Unit DOM/keyboard tests + `.claude/skills/verify-web` `375px` rendered check (`SYS-341`) | `$0` | Default mobile breakpoint to tree/list view if SVG width exceeds viewport |
| **G54-3 (Latency & RAM)** | Cold GET p95 & web ML RAM | Cold GET p95 `< 200 ms` across all 4 endpoints (`SET LOCAL jit = off`); `~0 MB` additional web ML RAM | `live: scripts/check_svg_surfaces_p95.py --runs 20` (`SYS-341`) | `$0` | Feature-flag any slow endpoint off while precomputed Postgres tables stay online |

## Non-goals

- Adding npm, Node.js, Vite/webpack, React, or D3/Cytoscape force-directed hairball graphs (hard kill-list).
- Computing graph, framing, or story-arc analytics on request inside FastAPI handlers.
- Rendering stock prices, price overlays, or full paywalled article bodies inside `#context-inspector`.
- Exporting raster PNG/PowerPoint slide decks from the web UI (PDF briefings are handled by ADR-050 ReportLab).

## Consequences

- **User impact:** Analysts and CorpSec users get immediate, legible, accessible visual intelligence—ownership pyramids, 6-month story swimlanes, cascade/framing spectra, and the 38-portal editorial heatmap—that load in under 200 ms on both desktop and `375px` mobile screens.
- **Operational load:** Four read-only FastAPI/Jinja routes and pure-Python SVG layout helpers with zero frontend toolchain maintenance.
- **RAM / cost:** `$0.00/day` LLM cost; `~0 MB` web ML RAM overhead; zero external CDN or JS runtime dependencies.
- **Reversibility:** Fully additive read-only web routes; removing the route registrations leaves existing `/tanya`, `/entitas`, and `/grup` pages untouched.

## Alternatives rejected

- **Force-directed D3.js or Cytoscape.js interactive network canvas:** Rejected because force-directed graphs collapse into unreadable "hairballs" above ~30 nodes, require heavy client-side JS, fail keyboard/screen-reader accessibility, and break our zero-build stack.
- **Add a React + Tailwind + Vite frontend build step:** Rejected because maintaining a dual Python/Node build toolchain on a single-operator Windows host adds permanent deployment friction while server-rendered Coastal Sky `<svg>` + HTMX already delivers interactive `#context-inspector` exploration cleanly.
- **Render static Matplotlib/Graphviz PNGs:** Rejected because raster images blur on Retina displays, ignore light/dark CSS tokens, cannot be keyboard-navigated, and cannot wire individual nodes to `#context-inspector` via HTMX.

## Tickets

- `SYS-341` (#707): Zero-build Coastal Sky 2.0 server-rendered `<svg>` intelligence surfaces wired to `#context-inspector`.
- **Reused existing references:** Closed Coastal Sky 2.0 UI tickets `#672..#678`, `tests/unit/test_rag_contrast.py`, `SYS-324` (#685), `SYS-327` (#688), `SYS-332` (#696), `SYS-333` (#697), `SYS-340` (#706).

## Amendment 2026-12-28 (SYS-367 #765): no surface without source data

Owner approved (2026-12-28, item 157, event e3022). `outlet_alignment_edges` and `event_framing_scores` were never built (ADR-047's probes were rejected on 2026-12-20), so `/media/peta` and the framing compass and "Dua Kutub" panel on `/peristiwa/{id}/spektrum` are removed. The media inspector and the publication cascade stay. An event with no stored label is titled by its earliest member's headline and outlet. `/grup` and `/entitas/{id}/peta-grup` stay reachable by URL but are no longer in the navigation.
