# Newsletter story arcs (PM, 2026-10-13)

Status: **owner aligned 2026-10-13** (recommended scope, pure-prose layout); architecture ADR-016 accepted; tracker #336, SYS-147..152 = #337..#342. Successor to [newsletter-5min-edition](newsletter-5min-edition.md) (tracker #244). That scope stands except where this file replaces it.

## Problem
The owner says the edition is "too pointy, not storytelling", and that news is not aggregated across time ("instead of one day, see the n-past weeks, so we see the whole picture").

It is pointy by design. The 2026-10-05 scope asked for it:
- `story_summary.PROMPT` says "setiap kata harus membawa fakta" and "gaya kantor berita", with hard caps of judul 10, inti 25, poin 2×20 and mengapa_penting 20 words;
- the edition is 6 such stories plus about 29 one-line Sekilas items (`digests/2026-10-12-ringkas.md`).

It has no memory. Each story is written from at most 6 articles × 800 characters, all from the same day. The model cannot write "the third fall this week" or "two weeks after the first ratas", because it never sees that coverage. The knowledge base (88.6k entities, 482k mentions) and the NEWS_L1 vectors (months of coverage) are not read by the newsletter at all.

**Problem statement:** the reader gets the day's events as isolated facts, so the edition tells them *what* happened but not *how it got here or what comes next*. That is the understanding a briefing should add over scanning headlines.

## Target user
The owner, reading on the phone in Telegram at 12:00. Later a wider audience of readers who follow the economy and business (the 2026-10-05 owner decision), so the edition must stand alone.

## Owner decisions (2026-10-13, AskUserQuestion)
1. **Shape:** story arcs inside the daily edition. Rejected: a separate weekly synthesis, theme/entity tracks, prose-only with no history.
2. **Budget:** fewer, deeper stories. The edition stays at about 5 minutes / ≤ 1,200 words: 3-4 arc stories plus a short Sekilas.
3. **Lookback:** adaptive, up to 30 days. The arc goes as far back as the thread does, and a one-off story has no arc.
4. **Selection:** importance first, as today. A top story that has history gets an arc; a new story gets a "why it matters" paragraph instead.
5. **Look-ahead:** only when an article states it (a scheduled meeting, a deadline, a rule taking effect), with its source. Otherwise it is left out.
6. **Scope:** the recommended column below. P0 = thread finder + arc writer + guards + replay A/B as the ship gate; P1 story memory after the replay measures repetition.
7. **Layout: pure prose, no labels.** No Berlanjut/Baru kicker, no "Kronologi:" line, no "Agenda berikutnya:" label. Two or three flowing paragraphs. Continuity is said in the prose ("Persoalan ini sudah di meja Presiden sejak September"), and a stated look-ahead is the closing sentence. The PM's recommendation (kicker + Kronologi + Agenda) was declined.

## Research

### Corpus probe (EXPERIMENTS.md 2026-10-13, `scripts/experiments/probe_story_arcs.py`)
On 2026-10-12's 6 leads, 30-day lookback:
- **Vectors work, entities don't:** NEWS_L1 vectors found a real arc for 4/6 (karhutla from the 24/9 ratas; Houthi from the 6/10 Jeddah attack; IHSG and emas daily series), and correctly found none for the new lobster ban. The entity route returns 0 for concept stories (emas, lobster, daya beli) and drifts through generic places (IHSG → Houthi via "Timur Tengah").
- **No cosine floor separates thread from topic:** 0.70 includes loose matches; 0.80 cuts Houthi from 9 days to 2. So retrieval must be wide, and the LLM must confirm membership, item by item, which the guards then check.
- **Running series** (IHSG, emas) return hundreds of near-identical daily items. An arc needs 2-4 turning points, not 30 days of closes.
- **KB entity duplicates** across languages (Arab Saudi / Saudi Arabia). Entities only become useful after the entity-links merge (#315, parked).

### Precedent formats (desk research)
| Format | What it does | What we take |
|---|---|---|
| Axios Smart Brevity | Short story + labelled context: "Why it matters", "The big picture", "What's next", "Catch up quick" | Context in one labelled line is skimmable; "What's next" is their most-reused label |
| Semafor Signal | Separates "The News" (fact) from "Know More" (context) and "The View From" (attributed views) | Separate fact from view. This is our trust rule: causes and views only with a source |
| NYT The Morning | One lead told as a narrative, then quick bullets | Precedent for "few deep + many short", which is exactly decision 2 |
| Google News Full Coverage, Particle | Machine-built "story so far" timelines across days | Automated timelines are expected; their known failure is linking unrelated stories, which is our drift risk |
| Indonesian outlets (Kompas, Tempo, Katadata) | "Kronologi", "Kilas balik", "Duduk perkara" boxes | Indonesian readers already know "Kronologi" as a label |

What readers of narrative briefings value, distilled:
1. **What is new first.** A returning reader must not re-read yesterday's back-story to find today's change.
2. **Context in a sentence or two,** not an essay.
3. **Fact clearly apart from interpretation.**
4. **A visible stopping point.** They know when they are done.

The biggest risk storytelling adds is **invented causality**: "IHSG fell *because* the rupiah weakened" reads naturally but is often not stated in any article.

### Research plan (one reader now, wider audience later)
- **Phase 1, done:** desk research + corpus probe (above).
- **Phase 2, concept test:** replay 2026-10-12 with the arc prompt. The owner reads it on the phone, then answers 3 questions: what did you learn that the current edition did not tell you; where did you stop; did anything feel invented.
- **Phase 3, blind A/B:** 5 replayed days (incl. consecutive days 10-08..10-12, to see repetition). Current vs arc edition, order randomised. The owner picks the one they would rather read, with a one-line reason.
- **Phase 4, diary:** for the first 7 delivered editions, the owner replies to the Telegram message with a score of 1-5 and "anything new to you? y/n".
- **Later, wider audience:** 5-8 interviews with target readers (investors, finance professionals). Guide:
  - warm-up;
  - how they follow the news today (sources, times, what they skip);
  - deep dive (the last story they followed over weeks: how did they catch up?);
  - reaction (two editions side by side);
  - wrap-up.

## Approaches
| | MVP: arc writer | **Recommended: arc writer + guards + A/B gate, then story memory** | Full vision |
|---|---|---|---|
| What | For the 3-4 top stories: L1 neighbours over 30 days, one per day, an arc prompt, the new layout | MVP + an item-by-item drift guard + number/date/agenda guards + a replay harness and the owner's A/B as the ship gate. **P1:** persist each day's featured stories (summary + vector) so an arc says what changed since the last edition and does not repeat its back-story | + entity-centric threads (after #315 merge/links), "Efek berantai", a Tanya Berita thread page, a weekly synthesis |
| Cost | +3-4 LLM calls/day (~10k tokens, < $0.01) | same; story memory adds a table, no calls | entity-links pass ~$20 one-off + new surfaces |
| Risk | drift and invented causes shipped unchecked; IHSG back-story repeats daily | measured before shipping | blocked on owner's price DB (#315) |
| Size | ~2-3 dev sessions | ~4-5 sessions (P0 3, P1 1-2) | multi-week |

**Recommendation: the middle column.** The probe shows the data supports arcs, and the cost is negligible, but storytelling raises the trust risk. A guard set and a blind A/B on replayed days are the cheapest way to know before the owner reads it daily. Story memory is P1. Build it once the replay of consecutive days measures how much the back-story repeats (it will, for IHSG and emas).

## Prioritised requirements
- **P0**
  - **Thread finder:** for each of the edition's top 3-4 stories, NEWS_L1 neighbours of the story's articles within 30 days before the date, wide floor (≈0.70, tuned in replay), at most one item per day (the most-reported), at most ~10 items, given to the model as dated snippets (DB headline + opening ~300 chars).
  - **Arc writer:** the prompt below; the model returns which timeline items belong to the thread (`alur`). A story with no `alur` is "Baru" and gets a "why it matters" paragraph.
  - **Guards** (extend SYS-80/82/87):
    - numbers ⊆ today's articles ∪ the chosen `alur` items;
    - every date written in `latar` ("24/9", "24 September") matches the date of a chosen `alur` item, or today's (no free dates);
    - every `alur` item passes a subject check against today's story (a shared name or 2 content words, `story_words`);
    - `agenda` empty unless its date/event appears in a source;
    - refuse, retry once, then fall back to today's current summary.
  - **Layout + copy:** below; the edition's word budget re-split (60-detik ~80, 3-4 arcs × ~170, Sekilas ~280).
  - **Replay harness + owner A/B** (Phases 2-3) as the ship gate.
- **P1**
  - **Story memory:** each delivered story persisted with its vector; an arc on a story featured in the last 7 days writes "since <date>" and does not repeat back-story sentences.
  - **Causal-claim check:** a sentence with *karena / akibat / dipicu / memicu / sehingga / imbas* must carry an attribution (*menurut, kata, ujar*) or be copied from an article.
- **P2:** entity signals (after #315: merged entities as a second drift check, "Terkait" names).
- **P3 / won't do now:** weekly synthesis, per-reader threads, web thread page, images/charts.

## User stories
- As a reader, I want each top story to tell me how it got here, so I understand today's event without having followed it for weeks.
- As a returning reader, I want what's new today first, so I don't re-read yesterday's back-story.
- As a reader, I want to know which stories are continuing and which are new, so I know where to pay attention.
- As a reader, I want "what's next" only when it is actually scheduled, so I can trust the look-ahead.
- As a reader, I want to trust every number and every "because", so causes are attributed and numbers come from the articles.

## Success criteria
1. **Preference (leading):** the owner prefers the arc edition on ≥ 4 of 5 blind replayed days.
2. **Arc precision:** ≥ 90% of the `alur` items used in `latar` judged "same thread" by hand (owner or QA) over 5 days (~40-60 items).
3. **Trust:**
   - 0 numbers or dates outside the sources (guard);
   - ≤ 1 factual error across the arc stories of 3 hand-checked editions;
   - 0 unattributed causal claims in the hand-check;
   - 100% of `agenda` lines traceable to an article sentence.
4. **Length:** edition ≤ 1,200 words every day; the owner finishes it on the phone in ≤ 5 minutes (3 editions).
5. **Coverage holds:** ≥ 5 of the day's 6 largest stories in an arc story or Sekilas (the existing criterion).
6. **Cost:** newsletter ≤ $0.05/day (existing CTO criterion).
7. **Diary (lagging):** average ≥ 4/5 over the first 7 editions, "learned something new" on ≥ 5/7.
8. **P1, repetition:** for a story featured on consecutive days, ≤ 30% of `latar` sentences repeat the previous day's.

## Copy (Bahasa Indonesia; all strings go to `core/newsletter_copy.py`)

### Arc story layout (owner decision 7: pure prose, no labels)
```
### Asap karhutla sampai negara tetangga, Prabowo rapat lagi

Presiden Prabowo Subianto memimpin rapat terbatas karhutla di Istana Negara, Senin (12/10),
bersama Panglima TNI dan Kepala BNPB. Menko Polkam Dudung Abdurachman menyebut asapnya
sudah sampai ke negara tetangga.

Persoalan ini sudah di meja Presiden sejak September. Pada 23/9 Sekretariat Kabinet
melaporkan 209 hektare lahan masih terbakar, dan sehari kemudian Prabowo menggelar rapat
pertama dengan memanggil para ahli. Titik panas sempat turun pada awal Oktober, lalu naik
lagi di Kalimantan Tengah dan Sumatra Selatan pekan lalu.

<agenda, only when an article states it, as a closing sentence with its source, e.g.
"Rapat lanjutan dijadwalkan Kamis (15/10), menurut Seskab.">

Diberitakan 14 portal · Baca di CNBC Indonesia →
```
(Illustrative. Written from the probe's headlines, not a model output.)

### New-story variant
```
### Ekspor benih lobster distop permanen, Satgas dibentuk

<hari_ini paragraph>

<why-it-matters paragraph: only impact stated by the articles or their sources>

Diberitakan 16 portal · Baca di CNBC Indonesia →
```

### Labels
None inside a story (owner decision 7). The PM's recommendation, declined, is kept here for the record: kicker *Berlanjut sejak <date>* / *Baru*, a **Kronologi:** line, and **Agenda berikutnya:**. The prose has to carry continuity on its own. That is a prompt requirement ("katakan sejak kapan persoalan ini berjalan"), and the A/B checks it.

| Element | Copy |
|---|---|
| Footer disclosure | *Ringkasan dan alur cerita ditulis AI dari artikel 30 hari terakhir dan bisa keliru; cek artikel aslinya.* (discloses the new 30-day reach) |

Kept as they are: "Hari Ini dalam 60 Detik", "Sekilas", "Diberitakan N portal", "Baca di <outlet> →". "Berita Utama" stays as the section name. "Mengapa penting:" disappears from arc stories: it becomes the new story's second paragraph.

### Localization / tone notes
- Dates in prose are "24/9" (the existing house rule); the date guard parses this form and "24 September".
- Time connectives ("sebelumnya", "sejak", "sepekan kemudian") are free. Causal ones are not (see the prompt).
- Prose gets more room than the old caps: hari_ini ≤ 60 words, latar ≤ 70 words, agenda ≤ 20 words, at most ~170 words per story.

## LLM prompt (draft for the architect/SDE; replaces `story_summary.PROMPT` for the edition's top stories only)
The full digest's per-cluster summaries are unchanged. The arc writer is a second call, for 3-4 stories.

```
Kamu redaktur briefing berita harian berbahasa Indonesia. Tugasmu menceritakan SATU berita utama
hari ini sebagai alur: apa yang terjadi hari ini, bagaimana sampai ke sini, dan agenda berikutnya
bila ada. Pembacamu cerdas tetapi sibuk dan membaca di ponsel.

Di bawah ada dua bagian:
- HARI INI: {n} artikel {tanggal} yang dikelompokkan mesin sebagai satu berita. Pengelompokan ini
  bisa salah.
- LINI MASA: {m} cuplikan berita bertanggal dari 30 hari sebelumnya, dicari mesin karena MIRIP.
  Mirip belum tentu satu alur.

LANGKAH
1. Tentukan SATU peristiwa hari ini yang dibahas paling banyak artikel HARI INI. Nomor artikel yang
   membahas peristiwa lain masukkan ke "tidak_terkait".
2. Dari LINI MASA, pilih HANYA cuplikan yang merupakan tahap sebelumnya dari peristiwa yang sama:
   yang memicu, mendahului, atau menjadi langkah sebelumnya. Berita lain yang hanya bertopik mirip
   (harga lain, tokoh yang sama di urusan lain, wilayah yang sama) BUKAN alur. Untuk berita harian
   yang berulang (penutupan IHSG, harga emas), pilih hanya titik balik, bukan setiap hari.
   Jika tidak ada yang cocok, "alur" kosong.
3. Tulis hanya dari teks di bawah. Jangan menambah fakta, angka, nama, jabatan, tanggal, sebab,
   atau dampak yang tidak tertulis.

ATURAN TULISAN
- Tulis sebagai cerita pendek yang mengalir: paragraf dengan kalimat yang bersambung, tanpa
  daftar, tanpa label, tanpa poin. Bahasa
  Indonesia baku, kalimat aktif, tanpa clickbait, tanpa tanda seru, tanpa pertanyaan retoris.
- Mulai dari yang BARU hari ini. Latar datang sesudahnya.
- Kata sebab-akibat ("karena", "akibat", "dipicu", "memicu", "sehingga", "imbas") HANYA boleh
  dipakai jika hubungan itu tertulis di teks, dan sebutkan siapa yang mengatakannya: "yang menurut
  analis Phintraco Sekuritas dipicu ...". Kata urutan waktu ("sebelumnya", "sejak", "sepekan
  kemudian") boleh dipakai tanpa sumber.
- Setiap fakta dari LINI MASA ditulis dengan tanggalnya, mis. "Pada 24/9, ...".
- Proyeksi, klaim, dan pendapat selalu diberi sumber. Jangan menyajikan proyeksi sebagai fakta.
- Salin angka persis seperti di teks. Jangan membulatkan, menjumlahkan, atau menghitung selisih
  sendiri: tulis angka yang tertulis saja.
- Rp tanpa spasi (Rp2.574.000), tanggal hari ini sebagai "Senin (12/10)", kode saham sekali dalam
  kurung: Telkom (TLKM).
- Jangan menulis fakta yang sama dua kali.

Balas HANYA dengan JSON valid, tanpa teks lain:
{{"judul": "...", "hari_ini": "...", "latar": "...", "agenda": "...", "sekilas": "...",
  "terkait": [0, 1], "tidak_terkait": [2], "alur": [3, 5, 8]}}

- judul: maks 10 kata. Apa yang berubah hari ini. Bukan salinan judul portal.
- hari_ini: 2-3 kalimat, maks 60 kata: apa yang terjadi hari ini, siapa, angka terpenting, dan
  bila ada satu kaitan terpenting dengan alur.
- latar: 2-3 kalimat, maks 70 kata.
  - Jika "alur" berisi cuplikan: ceritakan bagaimana peristiwa sampai ke hari ini, urut waktu,
    hanya dari cuplikan di "alur", setiap fakta bertanggal.
  - Jika "alur" kosong: tulis mengapa peristiwa ini penting, HANYA dampak yang disebut artikel atau
    narasumbernya; "" jika tidak ada.
  - Jika alur berjalan lebih dari beberapa hari, katakan sejak kapan persoalan ini berjalan.
- agenda: maks 20 kata. HANYA langkah berikutnya yang terjadwal atau sudah diumumkan dan tertulis
  di teks (tanggal rapat, tenggat, berlakunya aturan), dengan sumbernya. "" jika tidak ada.
  Jangan menebak.
- sekilas: 1 kalimat, maks 15 kata.
- alur: nomor cuplikan LINI MASA yang kamu pakai. Semua fakta di "latar" harus berasal dari
  cuplikan ini.
Batas kata di atas mutlak: jawaban yang melebihinya ditolak.

CONTOH JAWABAN
<one worked example from a past day that is never the day being written: SDE picks it in replay>

HARI INI
[0] <outlet> — <headline>\n<opening, 800 chars>
...
LINI MASA
[{n}] <Hari>, <d> <Mon> · <outlet> — <headline>\n<opening, 300 chars>
...
```
Indexes run on: today's articles are 0..n-1, the timeline n..n+m-1, so `terkait` and `alur` never collide.

## What we are NOT building
- A weekly edition.
- Theme or entity pages.
- Per-reader threads.
- Web or email delivery.
- Charts.
- Changes to clustering or to the full archive digest.
- Entity-links work (#315 stays parked).
- A timeline/Kronologi line or any in-story label (owner decision 7).

## Risks and early signals
| Risk | Early signal | Mitigation |
|---|---|---|
| Drift: unrelated past news woven into the arc | arc precision < 90% in Phase 3 hand-check | item-by-item `alur` confirmation + subject guard; tune the floor in replay |
| Invented causality | unattributed "karena" in hand-check | prompt rule; P1 causal-claim check |
| Repetition on consecutive days (IHSG, emas) | latar repeat share > 30% on 10-08..10-12 replay | P1 story memory |
| Pure prose hides that a story is continuing | owner misses the continuity in Phase 2 | prompt rule "sejak kapan"; revisit labels only on owner request |
| Word budget blown by prose | edition > 1,200 words | 3 arcs when long; Sekilas trims first (existing rule) |
| Fewer top stories hide a big event | coverage < 5/6 | the 6 largest are still guaranteed a Sekilas line (existing rule) |
| Owner doesn't prefer it | A/B < 4/5 | stop before scheduling; keep the current edition |

## 2026-10-16: owner decision, the time span stays invisible
- After reading arcs-v5, the owner finds the prose much more fluid. The reader can't tell that a back-story is stitched from several dates, and that is **accepted**. The owner chose "fine as it is" over a span line ("Mengikuti cerita sejak ..."), a "Latar" label, or more dates.
- **Do not add** a span marker or dates to the reader's text without a new owner ask.

## 2026-10-20: owner decisions after QA's audit
- **#401:** "terimbas" / "terpengaruh" followed by a cause need a quote; a bare "affected" use stays exempt (SYS-184 narrowed).
- **Closed word lists:** the owner agrees with QA that the send-backs fix the ticket's words, not the class (the omitted synonyms are more frequent than the added ones). The lexical gates need a design, brainstormed before more list fixes.

## 2026-11-10: owner decision on arc acceptance (#425, SYS-203 #457)
- **Aim, stated by the owner:** no fact is ever falsely claimed. A fallback (the story goes out as its fact-checked summary) costs story quality, never truth.
- **Decided (option B):** raise acceptance only by repairing refusals that are not about facts. The checks that guard facts are never loosened to raise acceptance: number, date, sebab, subject and alur.
- **Why not "loosen to 90%":** over the 20 final refusals (13 live, 7 replay), 13 are non-fact (length 6, style 5, json 2) and 7 are fact (sebab 4, date 2, number 1). Repairing every non-fact refusal still tops out at ~85% (replay) / ~89% (live). The old 90% target could only be met by loosening a fact check.
- **New target (replaces SYS-148's ">= 90% accepted"):**
  1. 0 fact checks loosened;
  2. on the replay, no fallback whose only refusals were repairable (length / style / structural json) and whose repair would have passed every check.
  The arc rate is reported, not targeted.
- **Scope of the repair:** deterministic, no model call.
  - Drop whole trailing sentences of an over-long field, or of a latar that breaks a style rule.
  - Drop out-of-range or duplicate indexes, and file unlisted articles as not related.
  - Re-run every check on the result. Accept only if all pass; otherwise fall back as today.
  - Never drop a sentence holding a negation, a hedge or a contrast word, because it may qualify what came before. Never cut inside a sentence, and never touch judul or sekilas.
- **Out of scope:** unparseable JSON, a third model call, and any change to a fact check.
- **P1.** #425 closes on the new Done-when, after the replay following SYS-203.

## 2026-11-11: owner decisions on SYS-203's replay (#457)
- **The two repaired arcs are accepted** (Houthi 10-11, IHSG 10-12 in `digests/preview/arcs-v8-203`): each still links today to its back-story, and nothing left became misleading. The owner's read in SYS-203's Done-when is done.
- **The negation block stays** (option A). A trailing sentence with "tidak" / "belum" is never dropped by the repair, even with no contrast word. Such a sentence can qualify an earlier one ("... berlaku Januari. Aturan itu belum diteken presiden."), and dropping it would make the story claim more than the source.
  - Cost: about 1 arc in 20 stays a summary (Perpres Ojol in the replay).
  - Rejected: B, where only hedges and contrast words block, since it reintroduces exactly that risk; and C, where a negation blocks only when the sentence points back, since it means more rules and is a word-list approach (ADR-031) for 1 story in 20.
- Revisit only if live editions show the block costing more often. Measuring that (a log line per blocked drop) is not ticketed; the owner has not asked for it.

## 2026-11-14: owner decisions on QA 2026-11-11's open questions
- **Contrast words in the repair: added (SYS-204 #462).** Kendati / kendatipun / sebaliknya / hanya saja / biarpun join ADR-033's never-drop contrast list. Why: a longer safeguard list means fewer repairs, never a false fact, and a cut "Kendati demikian ..." makes an arc more one-sided than its sources. ADR-031's freeze covers fact-gate lists, not this safeguard list. Cost: a few more arcs fall back to their summary.
- **Hedged completion backing a stated end: ticketed (SYS-206 #464, P2).** "diperkirakan selesai pada X" in a source must not back "diselesaikan pada X" in the prose. This is the hedged twin of SYS-201 (#455, negated end), and the two are best fixed together. Allowed under ADR-031: the risk is in arc output's fact backing, it is not a corpus-only synonym.

## 2026-11-15: owner decision on SYS-152 (#342) AC1 and AC4
- **AC4:** the "arcs accepted after retry >= 90%" line is retired (it was already replaced on 2026-11-10, ADR-033). AC4 now reads: 0 unattributed causes in the hand-check, the `kutipan` exact-match count reported, and the arc rate reported with no target. Measured: 0 unattributed, 46/46 quotes verbatim, 63% live (38/60), 65% replay (13/20). The 90% would have meant loosening the sebab gate, which is ruled out.
- **AC1:** OMC is refused, by owner decision 2026-10-17 (ADR-019, strict per half). It is not "kept".
- QA can close #342. `NEWSLETTER_ARCS` stays 0; turning it on is a separate decision tied to SYS-150 (#340).


## 2026-11-15 (later): owner decision, arcs go live soon; SYS-196 held behind a live watch
- **Arcs go live soon** (owner). Order: SYS-151 (#341, story memory) lands and QA passes, then `NEWSLETTER_ARCS=1`, tied to SYS-150's repetition share (#340). Without story memory a story featured on consecutive days retells its back-story.
- **ADR-031 stays** (owner chose option 2). The fact-gate word lists remain frozen. SYS-196 (#426) is **held, not closed**. Release it only when, in the 2 weeks after the flag is on, QA's reading of the live arc editions finds either (a) a false fact that got past a gate through an unlisted word, or (b) the live misses stay high (QA reports the count). Until then no spec approval, ADR, gold labelling or spot-check is spent.
- Cost accepted: a false fact can reach a reader inside those 2 weeks. Mitigation: QA reads every arc edition in the window and files any miss as a defect; the flag goes back to 0 on a confirmed false fact.
- **SYS-151 criteria** (derived from its Done-when, no change in meaning): replay repetition share <= 30% on 10-08..10-12 or a fresh consecutive window; no new unattributed fact and no more gate refusals than the same replay without memory (the old 90% arc-precision line is retired, ADR-033); unit tests for matching and the repeat guard, mutants killed.
- Paid replay: the dev says the cost first if the SumoPod balance cannot cover it.

## 2026-11-15 (later): SYS-89 (#250) scope, edition repeats
- Applies to the live 5-minute edition, independent of arcs. Deterministic check against the previous edition's shown stories (`_edition`), no schema change, no paid replay.
- AC1: on the stored 10-03 and 10-04 editions no top story repeats the previous edition's top story unless it carries a new fact (a number or event the earlier edition lacks).
- AC2: at most 3 of 24 Sekilas lines repeat the previous edition's.
- AC3: a story with a genuinely new number is not hidden (SYS-86's false-hide risk).
- Out of scope: the arcs path, SYS-151.

## 2026-11-15 (night): owner decision, QA reads the live arc editions
- **QA reads every live arc edition** in the 2 weeks after `NEWSLETTER_ARCS=1`. The owner does not. QA files each miss as a defect and reports the live-miss count for the SYS-196 trigger.
- Still open: whether any single confirmed false fact sends the flag back to 0 (PM recommends yes, per the 2026-11-10 "no false fact" aim).
- **Decided (owner, same night): any single confirmed false fact in a live arc edition sets `NEWSLETTER_ARCS` back to 0.** Dev fixes the cause and QA clears the flag to go back on. Cost accepted: arcs can pause for a day or two per miss.

## 2026-11-17: owner decision, SYS-151 (#341) AC1 same-story signal
**Problem:** a returning reader should get "what changed since the last edition" on a running story. Memory linked the Gibran story on 1 of 4 days, so the back-story repeated.
**Evidence** (EXPERIMENTS.md 2026-11-17, both entries, $0): `find_thread` keeps one article per past day. AC1 matched on `terkait_ids`, at most 6 of a 100-544-article cluster. Over the 8 largest stories a day, 11-10..13 (32 stories): **terkait_ids linked 6, the whole cluster linked 19**, with 0 clear wrong links and 1 borderline (same Gibran saga, a different sub-thread: MPR plenary -> 8-fraction impeachment). The unmatched stories were new ones.
**Decisions (owner, 2026-11-17):**
- **AC1 changed:** memory matches a past story when today's timeline holds any article id of that story's cluster, stored in `_edition.stories` as `cluster_ids` (no schema change). The red tests of 5d31083 stay, and dev adds new `test_ac1_*`.
- **AC4 kept as written until the replay.** The replay reports raw refusals **and** fallbacks (stories left without an arc) side by side. The owner then decides whether the refusal line should count fallbacks: with about 3x more links, the `repeat` guard fires more even when a retry fixes it.
**Declined:** keep AC1 as written (likely a third FAIL); match on yesterday's `alur_ids` (unmeasurable for free, and it never fires after a no-back-story arc).
**Risk:** a saga split into several clusters a day can link a sub-thread to its sibling. The prompt then shows a near story's latar, and the arc may skip a fact or be refused `repeat`. Watch it in the replay's hand check.
**Next:** dev builds new AC1 + the per-sentence guard (AC2 changed 2026-11-16), then the 11-09..13 `--seed 2` replay (~$0.75, cost stated first). QA round 3 of 3.

## 2026-11-17 (later): owner decision, SYS-151 (#341) AC4 after QA round 3 (NEEDS-DECISION)
**Problem:** AC4 failed as written on the 11-09..13 replay: refusals were 26 with memory vs 20 without, repetition could not be measured with memory (0 comparable sentences), and attribution was never hand-checked (B2 #483). Round 3 was the cap. Memory gates `NEWSLETTER_ARCS=1`.
**Evidence, read as the reader** (metrics.json, $0): the edition is the same with or without memory, with 12 vs 12 arcs built and 8 vs 8 fallbacks. Where memory engaged (4 of 16 stories), 2 fell back as `repeat`, so the reader got the plain summary instead of yesterday's back-story: the intended outcome, at the price of ~6 extra calls (cents). The baseline repeated 1 of 11 comparable sentences (9%), so this window has little repetition for memory to cut. A 4th replay would likely show the same, because the `date`/`sebab` gates refuse most arcs and memory needs yesterday's built latar to engage.
**Decision (owner, 2026-11-17): "memory works" means no harm.** AC4 changed:
- fallbacks, not raw refusals: 8 vs 8, met;
- 0 unattributed facts in the memory run's 12 arcs, by QA's free hand-check (`handcheck.csv` `attributed`);
- the repetition share leaves SYS-151 and is measured by QA on the live arc editions during the 2-week watch. Over 30% returns the flag to the owner. (It cannot gate SYS-151: SYS-151's pass is what starts that watch.)
**Declined:** another paid replay to prove memory cuts repetition (~$0.70, likely null again); waiving AC4 with no hand-check (skips the one free safety check, the clause tied to the one-false-fact rule).
**Success criteria:** the hand-check shows 0 unattributed facts, then QA closes #483 and #341, and the arcs flag can go on. Live watch: the repetition share is reported with the miss count.
**Risk:** n = 12 arcs is small for attribution, which the 2-week live watch backs up, as does the one-false-fact rule (flag to 0). If memory never engages live, it costs only a few extra calls, and the live repetition share shows whether that matters.
**Next:** QA re-checks the changed AC4 (round 3 continues, no new round). If the live repetition measure needs code, dev files it with /write-ticket before writing it.

