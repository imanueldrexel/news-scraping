# Entity-event attachment judging guide (SYS-289, frozen)

Each item pairs one entity `<Entity> (<Type>)` with one timeline event (`event_id`, date, label, article count, central count), showing representative articles from the event and the article(s) where `<Entity>` appears in the headline or lead.

The question: if a reader opens `<Entity>`'s news timeline, does this event genuinely belong there as a real event/moment in `<Entity>`'s history?

**valid**: The event as a whole is genuinely about `<Entity>`, or `<Entity>` is a substantive protagonist, direct participant, decision-maker, appointee, target, or core party of the real-world occurrence. Examples:
- a genuine 1-article moment reporting an action, announcement, corporate action, or case involving `<Entity>`;
- a multi-article event where `<Entity>` is a genuine protagonist or co-protagonist (e.g., an outgoing/incoming CEO in a board shakeup, a ministry leading a policy, one of two parties in a deal/dispute/merger);
- an event whose core articles centrally cover `<Entity>`'s role in that occurrence.

**false_attachment**: `<Entity>` is NOT a real protagonist or subject of the event as a whole. Examples:
- **cross-entity roundup / schedule / listicle bridge leak**: a multi-issuer or multi-topic roundup (e.g., *"Jadwal RUPS Hari Ini: BYAN Rombak Pengurus, PTRO Bahas Rights Issue"*, market wraps, or news recaps) briefly names `<Entity>` in one item/bullet, causing a large event about another entity (`BYAN`) to attach to `<Entity>` (`PTRO`);
- **peripheral commentator / analyst / observer / spokesperson**: `<Entity>` (an analyst, observer, politician, association, or official) only comments on, reacts to, or gives an opinion about someone else's event in 1–2 side articles, while the main event is about other actors;
- **passing backdrop / peer / venue / tangential mention**: `<Entity>` appears only as background context, a benchmark/peer, a regulator/venue mentioned in passing, or a minor side detail in one article of a larger event about another topic/entity;
- **wrong entity / name collision**: the mention refers to a different entity or homonym.

Rules: strict. Judge whether the **event as a whole** belongs on `<Entity>`'s timeline, not merely whether `<Entity>` was named in the headline/lead of one member article. Answer `unsure` only when the shown headlines and leads say nothing either way.
