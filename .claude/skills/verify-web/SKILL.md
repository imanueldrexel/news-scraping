---
name: verify-web
description: Prove a change to the NewsAggregator web UI (newscrawler/web/, FastAPI + Jinja + htmx: "Tanya Berita" search on /, the /entitas entity pages, /api/health) works the way a reader uses it, on a private uvicorn on its own port with saved evidence. Use after any change under newscrawler/web/ or core/web_copy.py, before handing a web ticket to QA, or when asked to "check the site works". Never drives the owner's server on 127.0.0.1:8000.
---

# verify-web

The web UI is one FastAPI app (`newscrawler/web/app.py`). The reader uses it in a browser. Every interaction is an htmx HTTP request whose HTML fragment gets swapped into the page. This skill sends those same requests, with the same `HX-Request` header and form fields, to a **second** instance that it starts and stops itself. Then it checks the HTML that comes back by the template's stable ids.

Everything below runs from the repo root in PowerShell. The helper is
`.claude\skills\verify-web\scripts\verify_web.py`. In the commands it is `$v`:

```powershell
$v = ".claude\skills\verify-web\scripts\verify_web.py"
```

## Never touch the owner's instance

`127.0.0.1:8000` is the owner's server. It is started at logon by the "NewsAggregator Web Server" task (OPS-61) and may be served on their tailnet. It runs one worker, and conversations live in its memory (ADR-005). The helper refuses `--port 8000`. It only ever kills the pid it wrote to `reports\verify-web\.instance.json`. `smoke` records the :8000 listener pid before the run and checks it is the same after. Do not "restart the web server" to pick up a change: launch your own instance.

## Launch

```powershell
venv\Scripts\python.exe $v launch            # Postgres-only pages (/, /entitas, /api/health); ~10 s
venv\Scripts\python.exe $v launch --warm     # also loads MiniLM at start (needed by `drive search`); dense search reads Qdrant on :6333
```

- `launch` picks a free port and starts `venv\Scripts\python.exe -m uvicorn newscrawler.web.app:app --host 127.0.0.1 --port <free>` with `RAG_WARM_AT_STARTUP=0`, or `1` with `--warm`.
- Uvicorn's output goes to `reports\verify-web\<timestamp>\server.log`.
- It waits until `GET /api/health` answers HTTP 200 with `"status": "ok"`. That status means Postgres answered every stats query, not just that the port is open.
- It prints `ready: http://127.0.0.1:<port>`.
- It refuses to start a second instance while the first is still alive.
- Preconditions:
  - The Postgres container is up on `localhost:5431` (`docker ps` shows `newsaggregator-postgres` healthy).
  - `.env` is at the repo root.
- There is no seed step. The pages read the live `newsaggregator` DB read-only.
- Relaunch after every code change, because uvicorn runs without `--reload`.

## Doctor

```powershell
venv\Scripts\python.exe $v doctor
```

The doctor is read-only. Run it first whenever anything looks off. It checks that:
- the pid is alive;
- the port's listener is in our process tree (`venv\Scripts\python.exe` is a launcher, so the interpreter that binds the port is a child of the started pid);
- `git HEAD` still equals the commit at launch;
- `/api/health` returns 200 with `status: ok`;
- `articles_indexed > 0`.

A `degraded` health result names the failed metric in `errors`. That is a Postgres or table problem, not a web problem.

## Drive

```powershell
venv\Scripts\python.exe $v drive home
venv\Scripts\python.exe $v drive entitas [--query "Bank Indonesia"]
venv\Scripts\python.exe $v drive search --question "Apa keputusan Bank Indonesia soal suku bunga?"   # needs launch --warm
venv\Scripts\python.exe $v smoke [--query NAME]     # launch + doctor + drive entitas + cleanup, one command, exit 0 = PASS
venv\Scripts\python.exe $v smoke --lang both       # SYS-344: + every page kind in en and id, in Chrome (see below)
```

### The ID | EN toggle (`smoke --lang en|id|both`, SYS-344)

The UI chrome is English by default and Indonesian on `?lang=id` or the `ns2_lang` cookie. With `--lang`, `smoke` also:
- finds the 12 page kinds on the private instance (`/`, `/entitas`, an entity, `/grup`, a group, `/edisi`, an edition, the four SVG pages and `/jaringan`, whose Canvas must be painted: SYS-346) and GETs each with the language cookie: HTTP 200, `<html lang>` matches, exactly one `[data-lang-toggle]`;
- opens each in real headless Chrome (`scripts/cdp_layout.py`, DevTools protocol over `websocket-client`; no Playwright) at 1440x900, 768x1024, 700x900 and 375x812 (SYS-347 added 700x900), light and dark: 0 px horizontal overflow, no header control overlap, the toggle and the mobile "More" menu (links to /grup, /jaringan, /media/peta) at least 44x44 on mobile, the active code matches, 0 console errors, 0 requests to another host and 0 report-only policy violations (SYS-360);
- fails if `api_usage_log` moved.
A worktree without `.env` or `digests/` needs `NEWSLETTER_DIGESTS_DIR` and the DB variables in the process environment.


Each journey's steps, handles and end state are in `features/`. Read `features/README.md` first.

To check a new behaviour, add a step to the matching `drive_*` function in the helper. Assert on template ids, such as `#entity-name`, `a.entity-row-link`, `[id^=turn-]` and `li.timeline-moment`, never on position or wording, because the copy lives in `core/web_copy.py` and changes.

To drive a request the helper does not cover, call it with the htmx header yourself and save the body next to the run's evidence. For example:

```powershell
$b = (Get-Content reports\verify-web\.instance.json | ConvertFrom-Json).base
Invoke-WebRequest "$b/entitas?q=BBCA&jenis=ORGANIZATION" -Headers @{"HX-Request"="true"} -OutFile "<run_dir>\extra-entitas-bbca.html"
```

## Evidence

Each run writes `reports\verify-web\<timestamp>\`:
- `transcript.jsonl`: one line per request, with method, url, HX flag, form fields, status, ms and the body file;
- `NN-<step>.html|json`: every response body;
- `server.log`;
- `verdict.json`: every step with `ok` and a detail line, the git HEAD, and the overall `ok`.

Quote the `verdict.json` path and its PASS/FAIL line as the proof.

Proof standards:
- **Drive the reader's path.** Use the routes and form fields the templates send (`hx-get`, `hx-post`, `name=`), never a Python call into `QueryProcessor` or `entity_pages`.
- **Show the action and the state it led to.** For example, the search fragment, then the page its link opens, then the load-more fragment that page offers.
- **Check side effects as well as the HTML.** Every journey records the web UI's spend for the day (`api_usage_log`, `api_name LIKE 'web:%'`, calls and `cost_usd`) before and after, and fails if it moved. A read-only journey must spend nothing.
- **No mocks.** The DB and the indexes are the real ones.

## Cleanup

```powershell
venv\Scripts\python.exe $v cleanup
```

- Cleanup kills the started pid and its children (`taskkill /PID <pid> /T /F`, never by name).
- It waits until the port is free, then removes `.instance.json`.
- The evidence folders are kept.
- Run it after every failed attempt too. `launch` refuses while a previous instance is alive.
- Delete old `reports\verify-web\<timestamp>\` folders by hand when no ticket cites them.

## Not covered

- htmx's own JavaScript and `static/page.js` are not executed: Playwright is not in the venv, and adding it is a separate decision. A change to `page.js` needs its own check, such as the node + DOM-stub run QA used for SYS-282.
- The answer step, `POST /api/answer/{turn_id}`, is never called here, because each call spends DeepSeek money (`RAG_DAILY_COST_LIMIT_USD`). To check answers, use `scripts/experiments/replay_rag_answers.py --base <your base>` (OPERATIONS.md, "Replay check"). It spends, so say so before you run it.
- The crawl, the newsletter and Telegram have their own checks: `scripts/check_crawlers.py`, and the newsletter task in OPERATIONS.md.
