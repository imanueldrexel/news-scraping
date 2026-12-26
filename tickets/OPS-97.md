# OPS-97 (#751) -- Fast lane reads 0 items from a valid feed with a byte-order mark, UTF-16 or a leading newline
Status: in-dev
Round: 0 / 3
Red commit: (none yet)
Contract frozen: 2026-12-26

## Acceptance criteria (copied verbatim from the issue; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
| AC1 | unit | Given a one-item sitemap with a UTF-8 byte-order mark served as `text/xml` without a charset, when one poll cycle runs, then the item is read with its headline unchanged and `failed_fetches` does not count the fetch. | | no |
| AC2 | unit | Given a one-item sitemap encoded as UTF-16 with a byte-order mark, when one poll cycle runs, then the item is read with its headline unchanged and `failed_fetches` does not count the fetch. | | no |
| AC3 | unit | Given a one-item sitemap with a newline before the XML declaration, when one poll cycle runs, then the item is read and `failed_fetches` does not count the fetch. | | no |

## Verify
`venv\Scripts\python.exe -m pytest tests/unit/test_ops97_acceptance.py -q`

## Out of scope
- HTML pages, empty bodies and cut XML: they stay counted as failed.
- Compressed files served without `Content-Encoding`.

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
