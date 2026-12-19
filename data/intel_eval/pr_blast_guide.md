# PR-blast precision judging guide (SYS-327, ADR-043 / ADR-035)

Each item shows an Indonesian multi-outlet news event that was classified as `pr_blast` (coordinated PR blast / distributed press release). You are given the burst metadata (portal count, distinct media-group count, burst span in minutes, and minimum pairwise body MinHash Jaccard similarity) plus the articles in the burst (source, parent media group, publish timestamp, headline, and lead excerpt).

The question: is this event genuinely a **coordinated PR blast / distributed press release** (`correct`), or is it **NOT** a PR blast (`wrong`)?

## Definitions

**`correct` (true PR blast):**
- At least `3` portals spanning at least `2` distinct media groups published **near-identical or verbatim press-release / PR-distributed copy** within a tight burst (`<= 15 minutes`), AND
- The text originates from a corporate, institutional, agency, or promotional press release (*siaran pers*, *keterangan resmi*, product/program launch, CSR/charity initiative, award/recognition, partnership/MoU, promotional campaign, or identical boilerplate statement distributed to multiple newsrooms simultaneously), AND
- It is **NOT** an `ANTARANEWS` wire cascade.

**`wrong` (NOT a PR blast):**
- **ANTARA wire syndication (`wire`):** `ANTARANEWS` is the originating source, or portals are republishing/citing ANTARA wire copy (`(ANTARA)`, `ANTARANEWS`, `LKBN Antara`).
- **Single-conglomerate echo:** All burst portals belong to only **1** parent media group (e.g., `INEWS` + `SINDONEWS` + `IDXCHANNEL` are all `MNC`; `DETIK` + `CNBC` + `CNN` are all `CT Corp`).
- **Organic independent journalism (`organic`):** Independent newsrooms covering the same breaking news (central bank rate decision, earthquake, court hearing, inflation release, sports match) with genuinely distinct reporting, different angles, or independently written leads rather than shared press-release copy.
- **Scoop + delayed follow-ups (`scoop`):** One newsroom breaks a story and other media groups follow up `>= 30 minutes` later with rewritten or independent coverage.

Rules: strict. Judge using the sources, media groups, timestamps, headlines, and leads together. Answer `unsure` only when the leads are too truncated or missing to determine whether the portals published shared press-release copy.
