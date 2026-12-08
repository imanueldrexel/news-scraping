"""Per-ticket ledger and the deterministic half of the dev/QA contract (OPS-50).

The /qa-issue and /write-ticket skills call this; so do the Stop hook and
the git commit-msg hook. QA rules live in .claude/qa-rules.md; the dev hand-off
rule lives in the Stop hook's message (OPS-73).

  ticket.py show <ref>                 issue + ledger (+ ready-for-qa queue size, awaiting review / held)
  ticket.py init <ref>                 create tickets/<ID>.md from the issue's AC lines
                                       (legacy ticket: from its Done-when)
  ticket.py held [--today D] [--check] HELD tickets due by D (or with no 'Held until:' line);
                                       --check: labels and ledgers agree, else exit 1
  ticket.py verify <ref>               run the ledger's Verify command, exit with its code
  ticket.py dev-start <ref>            arm the Stop hook for this ticket
  ticket.py dev-stop                   disarm it
  ticket.py stop-hook                  Claude Code Stop hook (reads the hook JSON on stdin)
  ticket.py prompt-hook                UserPromptSubmit hook: a poteto-mode prompt with no ticket
                                       gets the write-ticket-first rule (OPS-75)
  ticket.py check-commit-msg <file>    git commit-msg hook: no auto-closing keywords, and a fix/feat/
                                       test/qa/exp/docs commit carries a 'Refs #N' footer (OPS-71)
  ticket.py lint-body <file>           an issue body in the bounded form, else exit 1 naming each defect
  ticket.py next-id <AREA>             the next free ID, e.g. OPS-72

<ref> is a ticket ID (SYS-152), a GitHub number (342) or #342.
"""
import base64
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TICKETS_DIR = "tickets"
STATE_DIR = Path(".claude") / "state"
MARKER = "active-ticket.json"
MAX_ROUNDS = 3
MAX_FORCED_CONTINUES = 3
MARKER_MAX_AGE_H = 24
VERIFY_TIMEOUT_S = 540
WATCHED_PATHS = ["newscrawler", "scripts", "tests", "__main__.py"]

ID_RE = re.compile(r"^\[([A-Z]+-\d+)\]")
AC_RE = re.compile(
    r"^\s*(?:[-*]\s+)?(?:\[[ xX]\]\s*)?\**AC(\d+)\**\s*(\[[^\]]+\])?\s*\**\s*:\**\s*(.+?)\s*$"
)
HEADING_RE = re.compile(r"^#{1,6}\s+(.*?)\s*$")
FIELD_RE = re.compile(r"^(?:[-*]\s+\*\*|\*\*(?=Done when))([^*:]+):?\*\*:?\s*(.*)$")
CLOSING_RE = re.compile(
    r"\b(close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?\s+(?:[\w.-]+/[\w.-]+)?#\d+", re.IGNORECASE
)
TICKET_COMMIT_RE = re.compile(r"^(fix|feat|test|qa|exp|docs)[(:]")
REFS_RE = re.compile(r"(?m)^Refs #\d+")
AC_KIND_RE = re.compile(r"^(unit|integration|owner|live:\s*\S.*|run:\s*\d+)$")
MAX_BODY_LINES = 40
READY_LABEL = "status: ready-for-qa"
HELD_LABEL = "status: qa-held"
HELD_UNTIL_RE = re.compile(r"(?m)^Held until:\s*(\d{4}-\d{2}-\d{2})")
STATUS_RE = re.compile(r"(?m)^Status:\s*(.*)$")
LEDGER_NUMBER_RE = re.compile(r"^# \S+ \(#(\d+)\)")


# ---------------------------------------------------------------- GitHub


def _gh():
    return shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"


def _gh_json(args):
    out = subprocess.run([_gh(), *args], capture_output=True, check=True, cwd=ROOT)
    return json.loads(out.stdout.decode("utf-8"))


def resolve(ref):
    """Return (number, ticket_id) for a ticket ID or GitHub number."""
    ref = ref.strip().lstrip("#")
    if ref.isdigit():
        issue = _gh_json(["issue", "view", ref, "--json", "number,title"])
        return issue["number"], ticket_id(issue["title"], issue["number"])
    hits = _gh_json(
        ["issue", "list", "--state", "all", "--search", f"[{ref}] in:title", "--json", "number,title"]
    )
    for issue in hits:
        if issue["title"].startswith(f"[{ref}]"):
            return issue["number"], ref
    raise SystemExit(f"ticket.py: no issue titled [{ref}]")


def ticket_id(title, number):
    m = ID_RE.match(title)
    return m.group(1) if m else f"ISSUE-{number}"


# ---------------------------------------------------------------- parsing


def _sections(body):
    """Map a lower-cased heading/field name to its lines.

    Understands '## Heading' sections and the templates' '- **Field:** text' lines.
    """
    sections, current = {}, None
    for line in body.splitlines():
        h = HEADING_RE.match(line)
        f = FIELD_RE.match(line)
        if h:
            current = h.group(1).strip().rstrip(":").lower()
            sections[current] = []
        elif f:
            current = f.group(1).strip().lower()
            sections[current] = [f.group(2)] if f.group(2).strip() else []
        elif current is not None:
            sections[current].append(line)
    return sections


def _find(sections, *names):
    for key, lines in sections.items():
        if any(key.startswith(n) for n in names):
            return lines
    return []


def parse_acceptance(body):
    """[(id, kind, text)] from 'AC<n> [kind]: text' lines; indented lines continue the AC above."""
    found, current = [], None
    for line in body.splitlines():
        m = AC_RE.match(line)
        if m:
            current = [f"AC{m.group(1)}", (m.group(2) or "[?]").strip("[]"), m.group(3).strip()]
            found.append(current)
        elif current and line[:1].isspace() and line.strip():
            current[2] += " " + re.sub(r"^\s*[-*]\s+", "", line).strip()
        else:
            current = None
    return [tuple(f) for f in found]


def parse_done_when(body):
    """Legacy tickets: each top-level Done-when item becomes one criterion."""
    items = []
    for line in _find(_sections(body), "done when"):
        if not line.strip():
            continue
        top = re.match(r"^[-*]\s+(?:\[[ xX]\]\s*)?(.+)$", line)
        if top:
            items.append(top.group(1).strip())
        elif items:
            items[-1] += "; " + re.sub(r"^\s*[-*]\s+", "", line).strip()
        else:
            items.append(line.strip())
    return [(f"AC{i}", "?", text) for i, text in enumerate(items, 1)]


def parse_verify(text):
    for line in _find(_sections(text), "verify"):
        line = line.strip()
        if line:
            quoted = re.match(r"`([^`]+)`", line)  # "`cmd` (QA-chosen)": the note is not the command
            return quoted.group(1).strip() if quoted else line.strip("`").strip()
    return None


def parse_out_of_scope(body):
    return [l.strip() for l in _find(_sections(body), "out of scope") if l.strip()]


# ---------------------------------------------------------------- ledger


def ledger_path(tid, root=None):
    return Path(root or ROOT) / TICKETS_DIR / f"{tid}.md"


def render_ledger(tid, number, title, criteria, verify, out_of_scope, derived):
    cell = lambda s: s.replace("|", "\\|")  # noqa: E731
    rows = "\n".join(f"| {i} | {k} | {cell(t)} | | no |" for i, k, t in criteria)
    source = "derived from the issue's Done-when" if derived else "copied verbatim from the issue"
    oos = "\n".join(out_of_scope) if out_of_scope else "- (none listed)"
    return f"""# {tid} (#{number}) -- {title}
Status: in-dev
Round: 0 / {MAX_ROUNDS}
Red commit: (none yet)
Contract frozen: {dt.date.today().isoformat()}

## Acceptance criteria ({source}; never reword -- only the owner changes them)
| ID | Kind | Criterion | Check | Passes |
|----|------|-----------|-------|--------|
{rows}

## Verify
`{verify or "(none -- dev must add one before the red commit)"}`

## Out of scope
{oos}

## QA findings
| ID | Round | Kind | Cites | Reproduction | Status |
|----|-------|------|-------|--------------|--------|

## Dev log (newest first, 1-3 lines per session)
"""


def init(ref):
    number, tid = resolve(ref)
    path = ledger_path(tid)
    if path.exists():
        print(f"exists: {path.relative_to(ROOT)}")
        return 0
    issue = _gh_json(["issue", "view", str(number), "--json", "title,body"])
    body = issue["body"] or ""
    criteria, derived = parse_acceptance(body), False
    if not criteria:
        criteria, derived = parse_done_when(body), True
    if not criteria:
        raise SystemExit(f"ticket.py: #{number} has neither AC lines nor a Done-when; write them first")
    title = ID_RE.sub("", issue["title"]).strip()
    path.parent.mkdir(exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(render_ledger(tid, number, title, criteria, parse_verify(body), parse_out_of_scope(body), derived))
    print(f"created: {path.relative_to(ROOT)} ({len(criteria)} criteria{', derived' if derived else ''})")
    return 0


def show(ref):
    number, tid = resolve(ref)
    issue = _gh_json(["issue", "view", str(number), "--json", "number,title,state,labels,body,comments"])
    labels = ", ".join(l["name"] for l in issue["labels"])
    print(f"# #{issue['number']} {issue['title']}\nState: {issue['state']} | Labels: {labels}\n")
    print(issue["body"] or "(empty body)")
    for c in issue["comments"][-2:]:
        print(f"\n--- comment by {c['author']['login']} {c['createdAt'][:10]} ---\n{c['body']}")
    path = ledger_path(tid)
    print(f"\n===== LEDGER {TICKETS_DIR}/{tid}.md =====")
    print(path.read_text(encoding="utf-8") if path.exists() else "NO LEDGER YET (ticket.py init)")
    queue = _gh_json(["issue", "list", "--label", READY_LABEL, "--limit", "200", "--json", "number,labels"])
    held_count = sum(1 for i in queue if HELD_LABEL in {l["name"] for l in i["labels"]})
    print(f"\nready-for-qa queue: {len(queue)} (awaiting review {len(queue) - held_count}, held {held_count})")
    return 0


# ---------------------------------------------------------------- held


def held(args):
    """List open qa-held tickets that are due (Held until <= today) or undated; --check audits labels."""
    today = dt.date.fromisoformat(args[args.index("--today") + 1]) if "--today" in args else dt.date.today()
    issues = _gh_json(["issue", "list", "--label", HELD_LABEL, "--state", "open", "--limit", "200",
                       "--json", "number,title"])
    held_numbers, problems = set(), []
    for issue in sorted(issues, key=lambda i: i["number"]):
        tid = ticket_id(issue["title"], issue["number"])
        held_numbers.add(issue["number"])
        path = ledger_path(tid)
        m = HELD_UNTIL_RE.search(path.read_text(encoding="utf-8")) if path.exists() else None
        if m is None:
            print(f"no date  {tid} (#{issue['number']})")
            problems.append(f"{tid}: labelled '{HELD_LABEL}' but its ledger has no 'Held until:' line")
        elif dt.date.fromisoformat(m.group(1)) <= today:
            print(f"due      {tid} (#{issue['number']})  held until {m.group(1)}")
    if "--check" not in args:
        return 0
    for path in sorted((Path(ROOT) / TICKETS_DIR).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        status, number = STATUS_RE.search(text), LEDGER_NUMBER_RE.match(text)
        if status and "HELD" in status.group(1) and not (number and int(number.group(1)) in held_numbers):
            problems.append(f"{path.stem}: ledger Status says HELD but the open issue lacks '{HELD_LABEL}'")
    for p in problems:
        print(f"CHECK FAIL  {p}")
    print(f"held --check: {len(held_numbers)} qa-held, {len(problems)} problem(s)")
    return 1 if problems else 0


# ---------------------------------------------------------------- verify


def _verify_argv(cmd):
    """Verify lines are written in PowerShell, the owner's shell (`A; if ($?) { B }`), OPS-70."""
    if os.name != "nt":
        return ["sh", "-c", cmd]
    # a command that cannot be launched sets $? false but leaves $LASTEXITCODE unset or 0 (#631)
    script = f"{cmd}\nexit $(if (-not $? -and -not $LASTEXITCODE) {{ 1 }} else {{ $LASTEXITCODE }})"
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return [shutil.which("pwsh") or "powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]


def run_verify(tid, root=ROOT, capture=False, timeout=VERIFY_TIMEOUT_S):
    path = ledger_path(tid, root)
    cmd = parse_verify(path.read_text(encoding="utf-8")) if path.exists() else None
    if not cmd or cmd.startswith("("):
        return None, f"{path.name}: no Verify command"
    try:
        p = subprocess.run(_verify_argv(cmd), cwd=root, capture_output=capture, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 1, f"Verify timed out after {timeout}s: {cmd}"
    out = (p.stdout or b"").decode("utf-8", "replace") + (p.stderr or b"").decode("utf-8", "replace")
    return p.returncode, out


def verify(ref):
    _, tid = resolve(ref)
    rc, msg = run_verify(tid)
    if rc is None:
        print(msg)
        return 1
    return rc


# ---------------------------------------------------------------- Stop hook


def _marker_path(root):
    return Path(root) / STATE_DIR / MARKER


def _read_marker(root):
    try:
        return json.loads(_marker_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_marker(root, marker):
    path = _marker_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(marker), encoding="utf-8")


def dev_start(ref, root=ROOT):
    number, tid = resolve(ref)
    _write_marker(root, {"ticket": tid, "number": number, "started": dt.datetime.now().isoformat(),
                         "session": None, "blocks": 0})
    print(f"Stop hook armed for {tid}: a turn cannot end while its Verify is red.")
    return 0


def dev_stop(root=ROOT):
    _marker_path(root).unlink(missing_ok=True)
    print("Stop hook disarmed.")
    return 0


def tree_state(root):
    """Hash of HEAD plus every uncommitted change under the watched paths."""
    git = lambda *a: subprocess.run(["git", *a], cwd=root, capture_output=True).stdout  # noqa: E731
    h = hashlib.sha256(git("rev-parse", "HEAD"))
    h.update(git("diff", "HEAD", "--", *WATCHED_PATHS))
    for name in sorted(git("ls-files", "--others", "--exclude-standard", "--", *WATCHED_PATHS).split()):
        h.update(name)
        try:
            h.update((Path(root) / name.decode()).read_bytes())
        except OSError:
            pass
    return h.hexdigest()


TICKET_WORK_RE = re.compile(r"^(?:tickets/([A-Z]+-\d+)\.md|tests/unit/test_([a-z]+)(\d+)_acceptance\.py)$")
HANDOFF_SEEN = "handoff-reminded"


def _handoff_reminder(root):
    """Uncommitted ticket work with no armed marker: remind once per tree state (OPS-73)."""
    out = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=root, capture_output=True, text=True).stdout
    ids, h = [], hashlib.sha256()
    for line in out.splitlines():
        path = line[3:].strip().strip('"').split(" -> ")[-1]
        m = TICKET_WORK_RE.match(path)
        if not m:
            continue
        tid = m.group(1) or f"{m.group(2).upper()}-{m.group(3)}"
        if tid not in ids:
            ids.append(tid)
        h.update(line.encode())
        try:
            h.update((Path(root) / path).read_bytes())
        except OSError:
            pass
    if not ids:
        return None
    seen = Path(root) / STATE_DIR / HANDOFF_SEEN
    state = h.hexdigest()
    try:
        if seen.read_text(encoding="utf-8") == state:
            return None
    except OSError:
        pass
    seen.parent.mkdir(parents=True, exist_ok=True)
    seen.write_text(state, encoding="utf-8")
    lines = []
    for tid in ids:
        try:
            m = LEDGER_NUMBER_RE.match(ledger_path(tid, root).read_text(encoding="utf-8"))
        except OSError:
            m = None
        n = f"#{m.group(1)}" if m else "#<issue>"
        lines.append(
            f"{tid} ({n}): ticket work is uncommitted. Hand it off: commit the acceptance tests alone as "
            f"`test({tid}): acceptance tests (red)`, then the change as `fix|feat(<area>): [{tid}] <what>`, "
            f"each with footer `Refs {n}`; set the ledger's `Status: in-qa`; comment on {n} one line per AC "
            f"(test -> result) and add the label `status: ready-for-qa`. Never close the issue. "
            "If you were told not to commit, say so and stop.")
    return "\n".join(lines)


def stop_hook_decision(payload, root=ROOT):
    """None to let the turn end, else the block reason."""
    if re.search(r"(?m)^\s*VERDICT:", payload.get("last_assistant_message") or ""):
        return None  # a QA turn: never push QA into fixing code
    marker = _read_marker(root)
    if not marker:
        return _handoff_reminder(root)
    try:
        age = dt.datetime.now() - dt.datetime.fromisoformat(marker["started"])
    except (KeyError, ValueError):
        return None
    if age > dt.timedelta(hours=MARKER_MAX_AGE_H):
        return None
    session = payload.get("session_id")
    if marker.get("session") is None and session:
        marker["session"] = session  # the first session to stop after dev-start owns the marker
    elif marker.get("session") and session and marker["session"] != session:
        return None
    if payload.get("stop_hook_active") and marker.get("blocks", 0) >= MAX_FORCED_CONTINUES:
        marker["blocks"] = 0
        _write_marker(root, marker)
        return None
    state = tree_state(root)
    cache = Path(root) / STATE_DIR / f"last-green-{marker['ticket']}"
    if cache.exists() and cache.read_text(encoding="utf-8") == state:
        _write_marker(root, marker)
        return None
    rc, out = run_verify(marker["ticket"], root, capture=True)
    if rc is None or rc == 0:
        if rc == 0:
            cache.write_text(state, encoding="utf-8")
        marker["blocks"] = 0
        _write_marker(root, marker)
        return None
    marker["blocks"] = marker.get("blocks", 0) + 1
    _write_marker(root, marker)
    tail = "\n".join(out.strip().splitlines()[-40:])
    return (
        f"{marker['ticket']}: Verify is red (forced continue {marker['blocks']}/{MAX_FORCED_CONTINUES}). "
        "Fix the code; do not edit or delete the red-commit acceptance tests. "
        "If the test itself is wrong, stop and say why.\nLast output:\n" + tail
    )


def stop_hook(root=ROOT):
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return 0
    reason = stop_hook_decision(payload, root)
    if reason:
        print(json.dumps({"decision": "block", "reason": reason}))
    return 0


# ---------------------------------------------------------------- prompt hook

POTETO_RE = re.compile(r"(?:^|\s)/(?:pstack:)?poteto-mode\b")
NAMED_TICKET_RE = re.compile(r"\b(?:SYS|SRC|OPS|DBT)-\d+\b|#\d+")  # not UTF-8, SHA-256 (OPS-76)


def prompt_hook_context(prompt):
    """A poteto-mode prompt naming no ticket: the ticket-first rule (OPS-75), else None."""
    if not POTETO_RE.search(prompt or "") or NAMED_TICKET_RE.search(prompt):
        return None
    return (
        "Ticket first (OPS-75): this poteto-mode task names no ticket. If it will change code, config or "
        "data, file it with the write-ticket skill (.claude/skills/write-ticket/SKILL.md: duplicate check, "
        "`ticket.py next-id`, `lint-body`, `gh issue create`) before any code, put `XXX-NN (#N)` in the "
        "restated goal, then `ticket.py init` and `ticket.py dev-start` it. A pure question or "
        "investigation needs no ticket.")


def prompt_hook():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0
    text = prompt_hook_context(payload.get("prompt"))
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}))
    return 0


# ---------------------------------------------------------------- commit-msg


def closing_keywords(message):
    lines = [l for l in message.splitlines() if not l.startswith("#")]
    return [m.group(0) for m in CLOSING_RE.finditer("\n".join(lines))]


MIGRATION_FILE_RE = re.compile(r"^scripts/migrate_[^/]+\.sql$")
INTEGRATION_RUN_RE = re.compile(r"tests/integration\b.*\b\d+ passed")
RED_SUBJECT_RE = re.compile(r"^test\(([A-Z]+-\d+)\): acceptance tests \(red\)")
OWNER_CAP_RE = re.compile(r"(?m)^Queue-cap: owner\b")
QUEUE_CAP = 6


def _staged_changes(root=ROOT):
    out = subprocess.run(["git", "diff", "--cached", "--name-status"], cwd=root, capture_output=True, text=True).stdout
    return [tuple(line.split("\t")[:2]) for line in out.splitlines() if "\t" in line]


def awaiting_review(root=ROOT):
    """Ticket IDs whose ledger is in-qa and not HELD: the queue QA still has to review (OPS-74)."""
    ids = []
    for ledger in sorted((Path(root) / "tickets").glob("*.md")):
        m = re.search(r"(?m)^Status:\s*(.*)$", ledger.read_text(encoding="utf-8", errors="replace"))
        if m and m.group(1).startswith("in-qa") and "HELD" not in m.group(1):
            ids.append(ledger.stem)
    return ids


def check_commit_msg(path, root=ROOT):
    message = Path(path).read_text(encoding="utf-8", errors="replace")
    hits = closing_keywords(message)
    if hits:
        sys.stderr.write(
            f"commit-msg: {', '.join(hits)} would auto-close the issue on merge. "
            "Only QA closes tickets: use 'Refs #N'.\n"
        )
        return 1
    lines = [l for l in message.splitlines() if not l.startswith("#")]
    subject = next((l for l in lines if l.strip()), "")
    if TICKET_COMMIT_RE.match(subject) and not REFS_RE.search("\n".join(lines)):
        sys.stderr.write(
            f"commit-msg: '{subject.split(':')[0]}' is ticket work: add a 'Refs #N' footer naming its issue "
            "(issue first, OPS-71).\n"
        )
        return 1
    body = "\n".join(lines)
    added = [p for s, p in _staged_changes(root) if s.startswith("A") and MIGRATION_FILE_RE.match(p)]
    if added and not INTEGRATION_RUN_RE.search(body):
        sys.stderr.write(
            f"commit-msg: {', '.join(added)} is a new migration (DBT-22): run "
            "venv\\Scripts\\python.exe -m pytest tests/integration -q and quote its line in the message, "
            "e.g. 'tests/integration: 291 passed, 1 skipped'.\n"
        )
        return 1
    red = RED_SUBJECT_RE.match(subject)
    if red and not OWNER_CAP_RE.search(body):
        queue = [t for t in awaiting_review(root) if t != red.group(1)]
        if len(queue) >= QUEUE_CAP:
            sys.stderr.write(
                f"commit-msg: {len(queue)} tickets await QA review ({', '.join(queue)}); the cap is {QUEUE_CAP}. "
                "Reviews, not code, are the bottleneck: stop here. If the owner asked for a burn-down, add the "
                "trailer 'Queue-cap: owner'.\n"
            )
            return 1
    return 0


# ---------------------------------------------------------------- issue bodies


def lint_body(body):
    """The bounded ticket form (OPS-50/OPS-71): every defect named, [] when the body is fine."""
    failures = []
    acs = parse_acceptance(body)
    if not 2 <= len(acs) <= 5:
        failures.append(f"{len(acs)} acceptance criteria: a ticket has 2-5 (split it, or add one)")
    for ac_id, kind, _ in acs:
        if not AC_KIND_RE.match(kind.strip()):
            failures.append(f"{ac_id} has kind [{kind}]: use unit, integration, live: <cmd>, run: N or owner")
    verify = [l for l in _find(_sections(body), "verify") if l.strip() and not l.strip().startswith("<!--")]
    if len(verify) != 1:
        failures.append(f"## Verify has {len(verify)} command lines: exactly one, that exits 0")
    if not parse_out_of_scope(body):
        failures.append("no ## Out of scope list: name the neighbouring cases this ticket does not cover")
    lines = body.strip().splitlines()
    if len(lines) > MAX_BODY_LINES:
        failures.append(f"more than {MAX_BODY_LINES} lines ({len(lines)}): design goes in an ADR")
    return failures


def lint_body_file(path):
    failures = lint_body(Path(path).read_text(encoding="utf-8"))
    for f in failures:
        print(f"lint-body: {f}")
    return 1 if failures else 0


def next_id(area):
    titles = _gh_json(
        ["issue", "list", "--state", "all", "--search", f"[{area}-", "--limit", "1000", "--json", "title"]
    )
    nums = [int(m.group(1)) for t in titles for m in [re.match(rf"^\[{area}-(\d+)\]", t["title"])] if m]
    return f"{area}-{max(nums, default=0) + 1}"


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not argv:
        print(__doc__)
        return 2
    cmd, args = argv[0], argv[1:]
    table = {
        "show": lambda: show(args[0]),
        "init": lambda: init(args[0]),
        "held": lambda: held(args),
        "verify": lambda: verify(args[0]),
        "dev-start": lambda: dev_start(args[0]),
        "dev-stop": dev_stop,
        "stop-hook": stop_hook,
        "prompt-hook": prompt_hook,
        "check-commit-msg": lambda: check_commit_msg(args[0]),
        "lint-body": lambda: lint_body_file(args[0]),
        "next-id": lambda: print(next_id(args[0])) or 0,
    }
    if cmd not in table:
        print(__doc__)
        return 2
    return table[cmd]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
