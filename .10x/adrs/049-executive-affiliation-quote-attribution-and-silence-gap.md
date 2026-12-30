# ADR-049: Persisted role_text and deterministic Indonesian quote parsing power executive affiliations and corporate SILENCE_GAP crisis alerts

**Status:** proposed (2026-12-19) · **Deciders:** owner, architect, PM · **Tracker:** #708 · **Tickets:** SYS-335 #699, SYS-336 #700 · **Related:** ADR-035, ADR-036, ADR-041 (`SYS-319` #679, `SYS-320` #680, `SYS-322` #682), ADR-043, ADR-045

## Context

During a regulatory investigation, stock suspension, or corporate controversy, the single most urgent question inside a Corporate Secretary's war room is not "how many articles mentioned us?"—it is **"who is speaking about us right now, and has our own side been quoted yet?"** Until `SYS-319` (#679), our pipeline paid LLM tokens to extract `persons[].role` on every article and immediately discarded the field, leaving us blind to which quoted person speaks for OJK/KPK versus the issuer itself. Think of it like listening to a live panel debate with the speaker labels peeled off the microphones: once you put the nameplates back on (`role_text`) and count who has spoken into the mic, you notice right away when three regulators have taken the floor across multiple newsrooms while your company's chair is still empty after four hours.

Verified baseline measurements on `newsaggregator` at `HEAD 78a2ccf` / `51df3f5` (read-only audit; logged in `EXPERIMENTS.md` `2026-12-19`):
- **Zero-cost role stream (`SYS-319` #679) & history availability:** `knowledge_extractor.py:104` already prompts for `persons: [{"name", "role"}]` across all crawled articles; Phase 0 `SYS-319` persists it into nullable `entity_mentions.role_text` at `$0` additional LLM cost. Because historical `entity_mentions` contain zero `role_text` rows prior to `SYS-319`, live `SILENCE_GAP` validation must run as a forward shadow run after `>= 14 days` of `role_text` accumulation rather than on historical DB rows.
- **Entity hygiene & event-type prerequisites (`ADR-041`):** Clean-graph filtering (`SYS-320` #680, `CLEAN_ENTITY_TYPES = ('PERSON', 'ORGANIZATION')`) preserves all `175,419` `'ORGANIZATION'` rows while blocking single-token person homonyms and credited wires; `SYS-322` (#682) gates which `event_type` classes pass the ADR-035 alert-eligibility Wilson LB bar (`>= 0.85`; plus verified `[SUSPENSI/UMA]` from `SYS-278` #586, LB `0.9527`).
- **Known Indonesian quote failure modes:** Articles frequently quote *former* officials (`mantan Dirut`, `eks Komisaris`, `bekas pejabat`) who no longer speak for the company, use unresolved anaphoric pronouns (`"ujarnya"`, `"kata beliau"`, `"pihaknya menegaskan"`), and republish the exact same press-conference quote across 6 portals—all of which would inflate quote counts or fire false crisis alerts unless handled deterministically.

## Decision

1. **Executive/spokesperson affiliation table & deterministic Indonesian quote parser (`SYS-335` #699).**
   - Add migration `scripts/migrate_affiliations_quotes.sql` creating:
     - `person_org_affiliations(person_entity_id BIGINT NOT NULL, org_entity_id BIGINT NOT NULL, role_label TEXT NOT NULL, is_former BOOLEAN NOT NULL DEFAULT false, is_corsec_or_spokesperson BOOLEAN NOT NULL DEFAULT false, evidence_count INT NOT NULL, confidence DOUBLE PRECISION NOT NULL, first_seen DATE, last_seen DATE, PRIMARY KEY (person_entity_id, org_entity_id, is_former))`;
     - `article_quotes(quote_id BIGSERIAL PRIMARY KEY, sitemap_id BIGINT NOT NULL, event_id BIGINT, speaker_entity_id BIGINT, speaker_org_id BIGINT, is_former_speaker BOOLEAN NOT NULL DEFAULT false, quote_text TEXT NOT NULL, quote_5gram_hash TEXT NOT NULL, is_canonical_quote BOOLEAN NOT NULL DEFAULT true, quote_verb TEXT NOT NULL, published_at TIMESTAMPTZ, UNIQUE (sitemap_id, quote_5gram_hash))`.
   - **Affiliation builder:** Combine `entity_mentions.role_text` (`SYS-319` #679) with `SYS-320`-cleaned (`CLEAN_ENTITY_TYPES = ('PERSON', 'ORGANIZATION')`) high-NPMI person-org co-mentions at `$0/day` LLM cost (slotted nightly inside `22:20–01:00` WIB). Apply a strict `mantan|eks|bekas|purnawirawan|eks-` regex guard setting `is_former = true` so former executives never count as active company spokespeople, and flag Corporate Secretary / IR / Humas / Direktur Utama / Juru Bicara titles via `is_corsec_or_spokesperson = true`.
   - **Deterministic Indonesian quote-attribution parser:** Extract direct (`"..."`) and reported speech anchored on Indonesian reporting verbs (`ujar`, `kata`, `tegas`, `ungkap`, `jelas`, `bantah`, `aku`, `sebut`, `tutur`, `tambah`, `terang`).
     - **Abstain on unresolved pronouns:** Whenever the grammatical subject is an unresolved pronoun (`ia`, `dia`, `beliau`, `pihaknya`, `mereka`, `ujarnya`, `katanya`) without an unambiguous single same-sentence or immediately preceding-sentence named `PERSON` anchor, set `speaker_entity_id = NULL` rather than guessing.
     - **5-gram quote deduplication:** Compute normalized 5-gram hashes (`quote_5gram_hash`) within each ADR-036 `event_id` so the same soundbite echoed across 5 portals counts as `1` canonical quote (`is_canonical_quote = true`) rather than inflating voice counts.
2. **Event voice-balance tracker & `SILENCE_GAP` crisis detector (`SYS-336` #700).**
   - Add migration `scripts/migrate_event_voice_balance.sql` creating `event_voice_balance(event_id BIGINT, target_entity_id BIGINT, self_quote_count INT NOT NULL, regulator_quote_count INT NOT NULL, external_quote_count INT NOT NULL, independent_portal_count INT NOT NULL, first_external_at TIMESTAMPTZ, first_self_at TIMESTAMPTZ, silence_gap_hours DOUBLE PRECISION, silence_gap_triggered BOOLEAN NOT NULL DEFAULT false, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (event_id, target_entity_id))`.
   - Implement `scripts/detect_silence_gaps.py` evaluating watched issuers on ADR-035 `alert_eligible` material `event_type`s (`SYS-322` #682) or verified `[SUSPENSI/UMA]` events:
     - Fire `SILENCE_GAP` strictly when **`>= 3` regulator/external quotes** appear across **`>= 3` independent portals** (`ADR-043` `media_groups.json`) and **`self_quote_count == 0`** (excluding `is_former = true` speakers) for **`>= 4 hours`** since `first_external_at`.
     - **Corsec/issuer suppression rule:** Any single attributed quote from a non-former officer, Corporate Secretary, Investor Relations lead, or explicit `"manajemen <Company>"` / `"perseroan"` official written statement suppresses `SILENCE_GAP` immediately.
   - **Resource & cost budget:** **`$0.00/day` ongoing LLM cost** (`~$0.20` one-time ADR-035 panel eval), `< 200 MB` nightly batch RSS, `0 MB` web RAM overhead.

## Pre-registered gates (ADR-035)

| Gate ID | Metric | Pass Bar | Sample / Method | Cost | Rollback / Off-switch Trigger |
|---|---|---|---|---|---|
| **G49-1 (Quote parser)** | Speaker attribution precision | `n=200`: one-sided 95% Wilson LB `>= 0.90` (`<= 13/200` errors, `93.5%`); unresolved pronouns abstain (`NULL`); duplicate 5-gram quotes collapse within `event_id` | Calibrated `judge_panel.py --task quote_attribution` (`data/intel_eval/quote_attribution_guide.md`, `>= 30` constructed anchors, `>= 10` failing misattributed/pronoun quotes, `agreement >= 0.90`, `kappa >= 0.60`, `>= 3/4` failing recall; `SYS-335`), logged in `EXPERIMENTS.md` | `~$0.10` one-time | Tighten speaker-window distance or widen pronoun abstention list |
| **G49-2 (Affiliations)** | Person-org affiliation precision | `n=200`: one-sided 95% Wilson LB `>= 0.88` (`<= 16/200` errors, `92.0%`); `100%` `mantan`/`eks`/`bekas` titles marked `is_former = true` | Calibrated `judge_panel.py --task person_affiliation` (`data/intel_eval/person_affiliation_guide.md`, `>= 30` constructed anchors, `>= 10` failing wrong-org/`mantan`-active pairs, `agreement >= 0.90`, `kappa >= 0.60`, `>= 3/4` failing recall; `SYS-335`), logged in `EXPERIMENTS.md` | `~$0.10` one-time | Require `role_text` match only (drop co-mention fallback) if LB `< 0.88` |
| **G49-3 (Silence Gap)** | Corsec false-alert rate | (a) `0` false `SILENCE_GAP` alerts across `50` deterministic realistic crisis fixtures; AND (b) `0` missed-Corsec false alerts in a **forward shadow run after `>= 14 days` of live `role_text` accumulation** post-`SYS-319` | Unit/integration 50-fixture replay + forward `>= 14d` shadow audit (`SYS-336`), logged in `EXPERIMENTS.md` | `$0` | Expand issuer-statement regex/role dictionary or raise threshold `4h -> 6h` before enabling alerts |

**2026-12-30: G49-2 fallback triggered (#799).** The live `n=200` affiliation run scored 40/200 (LB 0.1576). The builder now emits a row only when one clause of `role_text` has an office title and names the organisation; the co-mention fallback described under Decision is dropped. Gate, guide, anchors and bar are unchanged.

## Non-goals

- Backfilling `entity_mentions.role_text` on 388k historical articles via paid LLM re-extraction.
- Guessing or resolving ambiguous multi-speaker Indonesian pronouns with an LLM coreference model.
- Firing `SILENCE_GAP` on `browse_only` `event_type` classes that failed `SYS-322` (#682).
- Drafting PR holding statements or crisis press releases via LLM.
- Scraping LinkedIn or IDX board rosters (`SRC-97` in ADR-051 is contingent on official IDX access and is NOT a dependency for `ADR-049`).

## Consequences

- **User impact:** CorpSec and IR teams across the 39 KSEI conglomerate groups gain an actionable, `$0/day` crisis war-room signal ("OJK and two external voices have been quoted across 5 independent portals for 4.5 hours; your company has 0 published responses") without being misled by former executives or repeated press-release quotes.
- **Operational load:** Two additive migrations and two lightweight nightly/fast-lane Python scripts; zero scraper changes beyond Phase 0 `SYS-319`.
- **RAM / cost:** `$0.00/day` ongoing LLM cost (`~$0.20` one-time eval); `< 200 MB` batch RSS; `0 MB` web process RAM increase.
- **Reversibility:** Fully derived tables; disabling `detect_silence_gaps.py` stops alerts while keeping `role_text` and quote extraction intact.

## Alternatives rejected

- **Use an LLM to extract quotes and resolve pronouns on every crawled article:** Rejected because running LLM extraction over full article bodies breaks the `$0/day` analytical budget and duplicates deterministic Indonesian quote-verb syntax that already yields high precision when pronouns abstain.
- **Count raw quote mentions without 5-gram deduplication or `is_former` guards:** Rejected because a single syndicated regulator quote echoed across 5 MNC/CT portals would falsely satisfy `>= 3` quotes, and quoting a *mantan Dirut* critic as a "company self-quote" would dangerously suppress a real crisis alert.
- **Trigger `SILENCE_GAP` on raw mention volume without requiring `>= 3` independent portals and material `event_type`:** Rejected because routine stock-recap articles mention issuers with analyst quotes and no company comment; strict materiality + 3-independent-portal gating eliminates noise.

## Tickets

- `SYS-335` (#699): Person-org affiliation builder (`role_text` + `is_former` guard) and deterministic Indonesian quote-attribution parser.
- `SYS-336` (#700): Event voice-balance tracker and `SILENCE_GAP` corporate crisis detector.
- **Reused existing references:** `SYS-319` (#679, `role_text` persistence), `SYS-320` (#680, clean-graph filter), `SYS-322` (#682, `event_type` gold eligibility), `SYS-278` (#586, verified `[SUSPENSI/UMA]`).
