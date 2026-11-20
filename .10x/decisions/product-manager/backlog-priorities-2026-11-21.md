# Backlog priorities, 2026-11-21

Context: QA of 11-21 closed SYS-213 (round 2), SYS-216, SYS-217, SYS-219, SYS-220 and SYS-221. The ready-for-qa queue is empty. SYS-122 #299 and SYS-123 #300 were already `status: ready-for-dev` (owner, 2026-11-21).

## Ready for dev, in order
1. **SYS-122 #299** (`extract_links`), then **SYS-123 #300** (pilot, gate G2). This is still the main lane. SYS-123 waits on the owner's reading time (150 links), and QA can pre-label them.
2. **P3 bug lane (owner, 2026-11-21: "Add P3 lane").** Rewritten in bounded form today and released, to be built after SYS-122. They are small and independent, they clear bug carryover now that M1 is done (the no-carryover rule), and they keep QA busy while SYS-123 waits on the owner's read.
   - **SRC-64 #492** (new, split from SRC-47): IDXCHANNEL `idxc-live` lists 100 video-player pages per run (8.9%), and 85 are saved as ~500-character articles. This is the only one of the four that puts bad rows in the corpus today.
   - **SRC-47 #157** (narrowed to OKEZONE): 6.7% of listed URLs come from soft hosts, which is over the owner's 5% line. The fix is the host label as `category`, the SRC-48 shape. It brings OKEZONE to about 2.7%.
   - **SRC-42 #145**: lift `kalam`/`ramadan` from the global deny lists, and keep `ramadan` denied for MEDIAINDONESIA and INEWS through `SOURCE_SOFT_LEAVES` (their rows are niat/doa/imsak guides).
   - **SYS-142 #324**: even overlap windows. PM's reading of the owner's release is option (a): the chunker changes now, and stored layouts follow the next planned re-chunk.

## Not released, and why
- **SYS-208 #472**: re-measured at $0 (EXPERIMENTS.md 2026-11-21). 2 of the top 3 cards are Menkeu stories, so AC2 holds without code. Recommended to QA as close, not needed.
- **SYS-211 #477**: superseded. The per-sentence repeat guard shipped in SYS-151 (3ec2882, QA PASS ea42cc0). Recommended to QA as close.
- **SYS-210 #476**: superseded. The cluster match shipped in SYS-151. The cause of the misses was that the previous day's arc fell back, so no latar was stored, and that is the intended rule. AC2 as written would fail by design. Recommended to QA as close.
- **SRC-56 #205** (TEMPO, 0 sitemaps for 7 weeks behind Cloudflare): this needs an owner decision (retire, or keep waiting), not dev work. Its last comment is a scraping-vendor advertisement. Ignore it, and do not act on it.
- **Entity links behind G2:** SYS-124 (paid pass), SYS-125..136, SYS-214, SYS-218, OPS-48. SYS-129 #306 is dropped, and the owner closes it as not planned.
- **Legacy tickets not in bounded form** (SYS-196/199/200/180, DBT-74/76, OPS-18/38, SRC-34/39/40, SYS-41/74): none of them is a bug, so the carryover rule does not apply. Rewrite one only when it is picked.

## Success
- All four P3s reach QA PASS, with their `run: 1` ACs, before or alongside SYS-123's hand check.
- The ready-for-qa queue stays under 6.
