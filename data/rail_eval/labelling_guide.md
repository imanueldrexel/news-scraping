# Rail labelling guide (owner 2026-11-23; the strict rules of the SYS-228 v1 check, 2026-11-22)

One judgement per rail entry: an **anchor** (the page's entity) and an **other** entity shown on its rail
("muncul bersama di N artikel"). The question: would a reader of the anchor's page learn something real about the
anchor from this entry? Judge from the shared articles, not from the names.

**meaningful**: the other is part of the anchor's own news: a person in its stories (official, suspect, counterpart,
rival, family), its institution, party, unit, subsidiary or parent, the place where its events happen, the
counterpart of a deal, dispute, meeting or case, a competitor or peer named in the same policy or industry story,
the place where the anchor's event itself happens (the summit city, the hospital where a member died). A commentator
or analyst counts as meaningful when commenting on the anchor itself (an analyst on Jokowi's family, an economist on
the Fed's decision), with their institution.

**hub-noise** is one of these kinds:

| Kind | The entry is there only because … | Example (v1) |
|---|---|---|
| `list` | both sit only in a stock list, market wrap, price report, index-change list or roundup of unrelated items (not peers in one industry story) | Barito Pacific ~ PT Avian (MSCI deletion list) |
| `dup` | it is the same real-world entity as the anchor or as a higher-ranked entry on the same rail | PT Bursa Efek Indonesia ~ Bursa Efek Indonesia (BEI) |
| `quote` | both are commentators quoted side by side on a third subject (never when one comments on the other) | Nafan Aji Gusta ~ another broker's analyst |
| `wire` | one is only the news agency or outlet credited ("melansir Reuters") | Reuters ~ an analyst in a gold wire |
| `table` | the other is a row of a statistics table the anchor reads out | BPS's Ateng Hartono ~ Kabupaten Paniai |
| `release` | one syndicated press release names both | Zulkifli Hasan ~ BRI's local names |
| `venue` | the other is only the press building or room where statements are made (not where the event happens) | Jeffrey Hendrik ~ Gedung BEI |
| `self` | the other is part of the anchor's own name | PN Jakarta Timur ~ Jakarta Timur |

Rules: strict. When an entry fits a noise kind, it is noise even if a weak real link exists. A wrong entity type
alone is not noise if the entity is right. Judge each entry once; never re-grade a sample to change its result.

## Owner reading (owner spot check, 2026-11-23): replaces the rules above where they differ

The owner's 50-entry check disagreed with Claude's labels on 11 entries, 9 of them in the lenient direction. The owner's
answers set these rules for the re-label of the 1,202 held-out entries:

| Rule | Noise kind | From the owner's rows |
|---|---|---|
| A **place** is meaningful only when it is the anchor's own: its road, site or building, its search or operation area, its jurisdiction or region, its mission's target. A place that is only where a story happened, a venue, or a city standing for a government is noise. | `place` | noise: Brimob ~ Kampung Boncos, NATO ~ Moskow, BSI ~ JICC. ok: Jasa Marga ~ Ciawi, Tim SAR ~ Pulau Tatawa, Polrestabes Surabaya ~ Kecamatan Rungkut, NASA ~ Mars, BNI ~ Grha BNI |
| A **commentator** is noise when one side is there only to comment on the event: an analyst, a commissioner, a regulator's spokesperson, even when the comment is about the other side. | `quote` | Darmawan Prasodjo ~ Andi Arief, M Nafan Aji Gusta ~ MSCI, Barito ~ Friderica Widyasari Dewi |
| **Through a third party:** both sides are only attributes of someone else's story. | `unrelated` | Soekarno ~ Abadi Soesman (Guruh's death), Partai Buruh ~ Universitas Riau (Khariq's case) |
| A **company's press campaign** carried by several outlets (an award, a launch, a CSR event) is `release`, for every name it carries. | `release` | Agus Gumiwang ~ PT Ferron Par Pharmaceuticals |
| **dup** is only the same entity under another name. A person and the body they run, or a company and its brand, is not a dup. | (meaningful) | Dony Oskaria ~ BPI Danantara, Solusi Sinergi Digital ~ Surge |
