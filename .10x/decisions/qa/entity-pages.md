# QA: entity pages (ADR-034)

## 2026-11-21 (night): QA view on the dev run's open decisions
- **SYS-224:** the resume was safe (per-name cache saves, one fetch method for every record). AC4 `--report` is offline and reproducible. Residual risk for SYS-225: an exact match on a less-known person can be a namesake when Wikidata has only one item of that name. It cannot merge two entities by itself; SYS-225's 100-merge hand check is the gate. The 18 `kind` rows (mostly Polda) are queued, which is the conservative side.
- **SYS-135 AC4:** the frozen correctness test (member in the group on the latest KSEI as_of and in that week's news) is how the code builds the line, so it is close to tautological. The hand check can still catch extraction errors (a ticker tagged on an article that does not name the company) and show the state-group problem. Precision can be judged on lines rebuilt from stored editions (a subset of terkait articles can miss members, but cannot invent one).
- **Wording change before QA:** burns no round; the acceptance tests read `copy.GROUP_TERKAIT`, and AC1's "Terkait" stays the first word.
