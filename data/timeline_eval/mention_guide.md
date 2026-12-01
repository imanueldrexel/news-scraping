# Mention judging guide (SYS-269, ADR-036)

A **mention** is one span of one article about one real-world occurrence (one event, announcement, ruling, visit,
statement or incident), listed by an extractor with a `quote` copied from the article, `who`, `what`, `when` and a
`role` (`primary`: the article is about it; `background`: the article only recalls it). The question: **is it a real
occurrence the article reports, stated correctly?**

**real**: all of these hold.
- The article reports the occurrence (as something that happened, was said, was decided or was announced); it is not
  the writer's analysis, a forecast, a wish, a generic claim, a question or a section of boilerplate.
- `who` is the actor the article gives for it, `what` is what the article says that actor did or what happened, and
  `when` (a date, or `unstated`) does not contradict the article.
- A number, name or place in `what` is the one the article gives.

**wrong**: any of these.
- The article does not report this occurrence (not in the text, or it is the article's opinion, forecast or generic
  statement).
- It is reported, but the actor, the act, the date, a number or a place is stated wrongly (a swapped actor, a
  changed figure, a different day).
- `what` merges two occurrences, or is too vague to name one occurrence.

Rules: strict. Check each field against the article text, argument by argument (who, what, when). A paraphrase is
fine; a changed fact is not. The `quote` is a pointer to the span, not the thing judged. Answer `unsure` only when the
article text does not settle it.
