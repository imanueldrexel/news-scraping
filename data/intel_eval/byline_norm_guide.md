# Byline normalization precision judging guide (SYS-329, ADR-044 / ADR-035)

Each item shows a candidate **individual journalist profile** (`is_desk_or_wire = false`) produced by `normalize_byline()` from raw `articles.writer` JSONB entries on an Indonesian news portal. You are given:
- `source`: the news portal (outlet)
- `canonical_name`: the normalized individual journalist name promoted into `journalist_profiles`
- `raw_variants`: sample raw `articles.writer` strings from which `canonical_name` was extracted
- `articles_90d`: number of articles attributed to this `(source, canonical_name)` profile

The question: is promoting `canonical_name` on `source` as an **individual human journalist profile** (`is_desk_or_wire = false`) **correct** (`correct`), or **wrong** (`wrong`)?

## Definitions

**`correct` (valid individual journalist profile):**
- `canonical_name` is a real individual human journalist's name. Note that Indonesian journalists commonly use:
  - multi-word names (`Yudho Winarto`, `Dwi Aditya Putra`, `M. Fathra Nazrul Islam`, `Andi Hidayat`),
  - single-word mononyms (`Handoyo`, `Sucipto`, `Ragil`, `Muhaimin`, `Nasori`, `Ferdinan`, `Ekarina`, `Eviyanti`, `Solahudin`, `Yuniardi`), or
  - names with a single-letter initial (`Dinda D`, `Whisnu M`, `M Lutfan D`, `Ahmad R`, `Wuri D`, `Y. Dody Luber Anton`).
  All of these are **valid individual human names** (`correct`).
- Role wrappers (`Penulis:`, `Reporter:`, `Wartawan:`, `Kontributor:`, `Oleh:`), editor tags (`Editor: ...`, `| Editor: ...`), source wrappers (`Sumber: ...`), parenthetical city/code tags (`(jombang)`), and trailing outlet suffixes (`, JPNN.com`) have been cleanly stripped.
- The person actually appears as a reporter/author in `raw_variants` (not extracted from an `Editor:` segment).
- It is NOT a generic desk, team, wire agency, news outlet, regional portal brand, institutional body, or initials-only code.

**`wrong` (invalid / dirty individual profile):**
- **Desk / team / editorial label promoted as individual:** e.g., `Tim detikFinance`, `Tim Redaksi`, `Tim kumparan`, `Tim SINDOnews`, `TIM RISET IDX CHANNEL`, `Redaksi`, `Redaksi Padang`, `Admin`, `Desk Ekonomi`, `Tim Berita KBB`, `TIM PRFM`.
- **Wire agency, news outlet, or local portal brand promoted as individual:** e.g., `Antara`, `Reuters`, `Bloomberg`, `AFP`, `BBC`, `BBC Indonesia`, `Deutsche Welle`, `ABC Australia`, `CNN`, `CNBC`, `Al Jazeera`, `SINDOnews.com`, `ERA.ID`, `Tribun Jatim`, `Kabar Banten`, `Portal Purwokerto`, `Berbagai Sumber`, `Humas Pemkab`.
- **Initials-only or code string promoted as individual:** e.g., `(DH/MT)`, `DH/MT`, `AB`, `A.B.`, `ant/rtr`, `RN`.
- **Unstripped wrapper or editor misattribution:** e.g., `Penulis: Budi Santoso`, `Sumber: Reuters`, `Reporter: Budi | Editor: Sari`, or promoting an editor (`Tim Sari` / `Sari` from `Editor: Sari`) as the reporting journalist.
- **Unstripped outlet/city suffix or non-name garbage:** e.g., `Dedi Sofian, JPNN.com`, `Elok Aprianto (jombang)`, a URL/email/numeric string, or a leaked article sentence/body fragment.

Rules: strict. Judge using `source`, `canonical_name`, and `raw_variants` together. If `canonical_name` is a desk, wire agency, outlet, or initials-only token, explicitly mention `desk/wire/initials` in `why`. Answer `unsure` only when `raw_variants` are completely missing or unintelligible.
