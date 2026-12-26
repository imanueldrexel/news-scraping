# OPS-97 (#751) -- Fast lane reads 0 items from a valid feed with a byte-order mark, UTF-16 or a leading newline
Status: qa-passed
Round: 1 / 3
Red commit: 08ea26a
Contract frozen: 2026-12-26

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a one-item sitemap with a UTF-8 byte-order mark served as `text/xml` without a charset, when one poll cycle runs, then the item is read with its headline unchanged and `failed_fetches` does not count the fetch. | unit `test_ac1_*` | yes |
| AC2 | unit | Given a one-item sitemap encoded as UTF-16 with a byte-order mark, when one poll cycle runs, then the item is read with its headline unchanged and `failed_fetches` does not count the fetch. | unit `test_ac2_*` | yes |
| AC3 | unit | Given a one-item sitemap with a newline before the XML declaration, when one poll cycle runs, then the item is read and `failed_fetches` does not count the fetch. | unit `test_ac3_*` | yes |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops97_acceptance.py -q`

## Out of scope
- HTML pages, empty bodies and cut XML: they stay counted as failed.
- Compressed files served without `Content-Encoding`.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|
| N1 | 1 | NIT | - | a declared encoding name Python does not know raises in `is_feed_body`; same before; caught per source | noted |
| N2 | 1 | NIT | - | latin-1 garbling of a UTF-8 `text/xml` list: all live fast-lane lists send a charset, 0 garbled stored headlines; no ticket | noted |

## Dev log (newest first, 1-3 lines per session)
- 2026-12-26 QA r1: 34 live fast-lane lists: old and new text and items identical. VERDICT: PASS
- 2026-12-26 Dev: Bytes are used only where the decoded text is no XML. Fast-lane test files: 103 passed.
