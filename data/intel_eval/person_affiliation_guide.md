# Person-Organization Affiliation (`person_affiliation`) judging guide (SYS-335, ADR-049 / ADR-035)

Each item shows a derived `(person_name, org_name)` affiliation built from Indonesian news `role_text` mentions and/or clean-graph co-mentions, together with:
- `person_name` and `org_name` (plus optional ticker)
- `role_label`, `is_former` (`true`/`false`), `is_corsec_or_spokesperson` (`true`/`false`), and `evidence_count`
- Sample evidence headlines / role excerpts from the articles supporting the affiliation

The question: is this person-organization affiliation **`correct`** or **`wrong`**?

## Definitions

**`correct` (valid person-organization affiliation with accurate `is_former` status):**
- The evidence clearly establishes that `person_name` holds (or held, if `is_former=true`) an official, executive, board, regulatory, ministerial, or institutional role at `org_name` — for example: Direktur Utama, Komisaris, Corporate Secretary, Juru Bicara, Ketua Dewan Komisioner, Gubernur, Menteri, or senior official of `org_name`.
- `org_name` is a real organization (company, regulator, ministry, institution, political body), NOT a news outlet/wire service (`Kompas.com`, `Antara`, `Reuters`) unless the person actually works as an executive there.
- `is_former` accurately reflects the evidence: `is_former=true` when the evidence calls them `mantan`, `eks`, `bekas`, or `purnawirawan` of `org_name`; `is_former=false` when they are described as a current officer.
- `person_name` is a specific identifiable human individual (not a single-word ambiguous first name or initials).

**`wrong` (wrong organization, former officer marked active, homonym/noise, or unrelated co-mention):**
- **Wrong organization:** The person actually works for a different organization than `org_name` (e.g., an OJK commissioner attached to Bank Mandiri because both appeared in the same article, or an external analyst/pengamat attached to the company they commented on).
- **Former officer marked active (`is_former=false`):** The evidence describes the person as `mantan`, `eks`, `bekas`, or `purnawirawan` of `org_name`, yet `is_former` is `false`.
- **Single-word / initials / homonym noise:** `person_name` is an ambiguous single token (`Budi`, `Andi`) or initials (`A.B.`) or clearly conflates two different people.
- **Credited news outlet / wire as org:** `org_name` is a news portal/wire (`Kompas.com`, `CNBC Indonesia`, `Antara`, `Reuters`) simply because it published or was credited in the article.
- **Unrelated co-mention:** The person and organization only appear in the same article as adversaries, investigators vs. investigated (e.g., KPK investigator paired with the investigated company), or incidental co-mentions with no employment/official affiliation.

Rules: strict. Judge solely from the provided person, organization, role metadata, and evidence excerpts. Answer `unsure` only if the evidence excerpts are completely empty or unreadable.
