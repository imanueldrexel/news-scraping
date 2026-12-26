# Indonesian Quote Attribution (`quote_attribution`) judging guide (SYS-335, ADR-049 / ADR-035)

Each item shows a quote extracted by a deterministic Indonesian quote parser from an Indonesian news article, together with:
- The extracted `quote_text` and reporting verb (`quote_verb`)
- The parser's attributed `speaker_name` (or `NONE / ABSTAINED` if `speaker_entity_id` is null)
- The `is_former_speaker` flag (`true` if the speaker is marked as a former officer via `mantan`/`eks`/`bekas`)
- The surrounding article paragraph/excerpt (`context_excerpt`) and headline

The question: is this quote attribution **`correct`** or **`wrong`**?

## Definitions

**`correct` (accurate speaker attribution or proper pronoun abstention):**
- **Explicit named speaker attributed:** The `context_excerpt` clearly shows the attributed `speaker_name` actually spoke or stated `quote_text` (directly in quotation marks or indirectly via Indonesian reporting verbs such as `ujar`, `kata`, `tegas`, `ungkap`, `bantah`, `jelas`, `aku`, `sebut`, `tutur`, `tambah`, `terang`), AND `is_former_speaker` accurately reflects whether the excerpt describes them as a former official (`mantan`, `eks`, `bekas`, `purnawirawan`).
- **Proper abstention on unresolved pronoun:** When the excerpt attributes the quote only to an unresolved pronoun (`ia`, `dia`, `beliau`, `pihaknya`, `mereka`, `ujarnya`, `katanya`, `tegasnya`, etc.) with no explicit person name in the attribution clause, AND the parser abstained (`speaker_name = NONE / ABSTAINED`), judge `correct`.

**`wrong` (misattribution, pronoun guess, former-officer error, or non-quote):**
- **Wrong speaker:** The quote was actually spoken by a different person than `speaker_name` (e.g., another person mentioned in the paragraph, or a regulator/company confused with the actual speaker).
- **Unresolved pronoun falsely attributed:** The attribution clause uses only a bare pronoun (`ia`, `dia`, `beliau`, `pihaknya`, `ujarnya`, `katanya`) without naming the speaker in that clause, yet the parser guessed a named `speaker_name` instead of abstaining.
- **Former officer marked active (`is_former_speaker=false`):** The excerpt explicitly identifies the speaker as `mantan`, `eks`, `bekas`, or `purnawirawan` (e.g., `mantan Dirut Pertamina`), yet `is_former_speaker` is `false`.
- **Non-quote / fabricated attribution:** `quote_text` is not actually a statement attributed to `speaker_name` (e.g., reporter narration, photo caption, or unrelated clause misparsed as a quote).

Rules: strict. Judge solely from the provided `headline`, `context_excerpt`, `quote_text`, `speaker_name`, and `is_former_speaker`. Answer `unsure` only if `context_excerpt` is too truncated to verify who spoke.
