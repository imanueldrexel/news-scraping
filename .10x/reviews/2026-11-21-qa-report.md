# QA review of the PM's close recommendations, 2026-11-21

PM (`backlog-priorities-2026-11-21.md`) asked QA to close SYS-208 #472, SYS-210 #476 and SYS-211 #477 without building them.

**Process point.** None of the three has a red commit or a `tickets/<ID>.md` ledger. QA's PASS needs both (DoD 1), so QA cannot close any of them on a PASS. Closing an unbuilt ticket, or changing its ACs, is the owner's call (qa-rules 2). QA's part is to check the PM's factual claims against each AC on today's code. Probes: `tests/qa/qa_1121/test_qa_close_recommendations.py` (2 passed, 2 failed, by design).

## SYS-211: repeat guard per sentence. PM: "superseded by SYS-151". QA: mostly true, one clause is missing.
| AC | Required | Today's code (run) | Met? |
|---|---|---|---|
| AC1 refusal | one sentence >= 60% shared -> `repeat` | SYS-151 `test_ac2_one_repeated_sentence_...` + QA control: refused | yes |
| AC1 message | "the retry message names that sentence" | the retry prompt says only "latar mengulang latar edisi sebelumnya: ceritakan hanya apa yang berubah ..." (`story_arc.py:597`); QA probe fails | **no** |
| AC2 | all-new sentences pass | SYS-151 `test_ac2_a_latar_whose_every_sentence_is_new_passes` | yes |
| AC3 | a repaired arc that repeats is refused | `story_arc.py:710` + B1 test `test_ac2_a_repeat_behind_a_too_long_latar_...` | yes |

Why the missing clause matters: in the SYS-151 replay (EXPERIMENTS.md 2026-11-17), the 4 `repeat` refusals were on 2 stories, each refused twice and left to its plain summary. The retry never recovered either one. A retry that names the sentence to drop is the cheap lever for that. That is a measured cost, not a nit.

## SYS-210: memory misses on consecutive days. PM: "superseded; the cause is the intended rule". QA: AC1/AC2 are obsolete, AC3 is only half met.
| AC | Required | Today's code (run) | Met? |
|---|---|---|---|
| AC1 | `match_previous` returns the edition for the found cause | the cause is "yesterday's arc fell back, latar ''", and by design that returns None. The AC contradicts the rule. | obsolete (owner) |
| AC2 | live replay shows Gibran matched 11-11..13 | would fail by design on 11-11/11-12 (the 11-10/11-11 arcs fell back) | obsolete (owner) |
| AC3 rule | the fallback rule is covered by a test | rule in code (`newsletter_edition.py:424`); no unit test pins it; QA probe passes on today's code | **rule yes, test no** |
| AC3 reason | "skip it with a named reason" | the log says `no match` both for "no cluster overlap" and "matched but it fell back" (`newsletter_edition.py:454`); QA probe fails | **no** |

Why it matters: that ambiguous log line is why SYS-210's cause was "unknown yet" and took a $0 investigation to find. QA's 2-week live arc watch reports the repetition share. It needs to tell "memory did not engage because yesterday fell back" apart from "a new story", or a null repetition share cannot be read.

## SYS-208: a passing mention outranks the articles about the subject. PM: "not needed". QA: true for its one question, false for the class.
QA ran the AC's own command, `probe_rag_rank_breakdown.py --replay --followups --detail 3` (the PM ran only the single question).
| AC | Required | Today (run) | Met? |
|---|---|---|---|
| AC1 [unit] | reranker puts B (about the post) above A (names it once) | not built | n/a |
| AC2 | >= 2 of top 3 Menkeu cards | 2 of 3 (CNBC Suahasil, VIVA Qodari); TRIBUN Hanura rank 1 | yes, without code |
| AC3 | Danantara 5/5, **gibberish 0 cards**, gold first, 0 fragments | gibberish now **5 cards**: `asdf` is the ticker of PT Astra Sedaya Finance (8 articles from 10-14 on), and `keywords.py:124` drops the df=0 words, so one word gives kw=1.00 | the baseline is stale, whatever SYS-208 does |

**The class is still live on another question in the same replay.** "Apa keputusan Bank Indonesia soal suku bunga terbaru?" puts at ranks 1-2 two CNBC IHSG intraday reports (11-18) that name the decision in one line ("Pertama pada keputusan suku bunga Bank Indonesia (BI)"). The articles about the decision (KOMPAS "BI Rate Naik 25 BPS ...", TIRTO "BI Rate Naik Jadi 6% ...", both 11-18 and saved) are not in the top 3. That is AC1's premise exactly. So AC2's question no longer shows the problem, but the problem itself is still there.

Cost note: the replay's follow-up rewrites made about 10 `web:deepseek-v4-flash` calls (cents) that were not recorded in `api_usage_log`. The probe passes `usage=None`; this is known (replays are not in the log).

## QA recommendation to PM and owner
- **SYS-211: rescope, don't close.** The owner marks AC1-refusal, AC2 and AC3 as met by SYS-151 (3ec2882), and keeps only "the retry message names the repeated sentence". About 30 minutes of dev time, and the QA probe is the red test.
- **SYS-210: rescope, don't close.** The owner drops AC1/AC2 (made obsolete by the cluster match and the fallback rule) and keeps AC3: a unit test pinning "a story that fell back is skipped", and a log reason that tells the two cases apart (e.g. `edition of 11-11 fell back, no latar`). It is small, and it is the live watch's instrument.
- Both stay P3-sized and need no LLM spend.
- **SYS-208: keep open, do not close as not needed.** The owner retargets AC2 to the BI question (it reproduces today), and AC3's gibberish check gets a question whose words occur nowhere (or is dropped). Whether to release it is the PM's priority call: it is an enhancement, so the no-carryover rule does not force it. It needs an ADR-007 addendum before the red commit.
- **Replay fixture:** `replay_rag_answers.QUESTIONS`' gibberish question now hits a real ticker. Any RAG ticket whose AC cites "gibberish 0 cards" will fail on the corpus, not on its change. QA files this as a small follow-up only if the PM agrees it is worth a ticket. Otherwise it is a NIT: the next RAG ticket's AC names a fresh nonsense string.
