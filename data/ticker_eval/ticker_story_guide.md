# Ticker story judging guide (SYS-295, ADR-037 E4)

Each item pairs two Indonesian news articles that both concern one IDX listed company `<Ticker> (<Company>)`, published within a few days of each other or further apart. A subscriber gets one alert per story: when two articles are the same story, the second is folded into the first alert as a silent edit and sends no new notification.

The question: do A and B report **the same story** about `<Ticker> (<Company>)`?

**same**: both articles report one real-world event, announcement or development of the company:
- the same outlet's or different outlets' copies or rewrites of one piece of news (one press release, one disclosure, one earnings report, one RUPS, one deal, one suspension notice);
- one article adds detail, quotes or analyst reaction to the same event the other reports, without reporting a new event.

**different**: a subscriber who read A would still want an alert for B:
- a different event of the same company (e.g. a dividend announcement vs. a quarterly result; a rights-issue plan vs. its later pricing; a suspension vs. its lifting);
- a later step of a process that is news by itself (RUPS approval, then the payment schedule; a plan, then the signed deal; results, then a guidance change);
- a different period's figures (Q2 results vs. Q3 results), or a daily stock-move story on a different day;
- one article is about the company, the other only about its sector, the index or another company.

Rules: strict. A shared company name, ticker or topic word is not enough; compare the events. Answer `unsure` only when the headlines and leads say nothing either way.
