"""OPS-72: what a replicate actually opened, from its stream-json transcript.

Separates text that was only *available* (CLAUDE.md and skill descriptions sit in the system
context) from text the agent *opened* (Read/Grep/Glob, a Skill invocation, a shell read), and
flags any path outside the run's own clone: a leak between conditions or from the main repo.
"""
import json
import re
import sys
from pathlib import Path, PureWindowsPath

SHELL_READ = re.compile(r"(?:cat|type|Get-Content|gc|head|tail|less|more|sed|awk|grep|rg|Select-String)\b")
ABS_PATH = re.compile(r"(?i)(?:[a-z]:[\\/]|/[a-z]/)[^\s\"'`|;<>]+")


def _win(p):
    p = p.strip().strip("\"'")
    m = re.match(r"^/([a-zA-Z])/(.*)$", p)  # Git Bash /c/Users/...
    if m:
        p = f"{m.group(1)}:/{m.group(2)}"
    return str(PureWindowsPath(p)).rstrip("\\")


def _norm(p):
    return _win(p).lower()


def _inside(path, root):
    return _norm(path) == _norm(root) or _norm(path).startswith(_norm(root) + "\\")


def _rel(path, root):
    if not re.match(r"(?i)^([a-z]:|/[a-z]/|\\)", path.strip()):
        return path.replace("\\", "/").lstrip("./")
    return _win(path)[len(_win(root)) + 1:].replace("\\", "/") if _inside(path, root) else None


def tool_uses(lines):
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") != "assistant":
            continue
        for block in event.get("message", {}).get("content", []):
            if block.get("type") == "tool_use":
                yield block.get("name"), block.get("input") or {}


def audit(lines, root, allowed_outside=()):
    """{"read": [...], "skills": [...], "edited": [...], "shell": n, "outside": [...]}"""
    read, skills, edited, outside, shell = [], [], [], [], 0
    allowed = [_norm(a) for a in allowed_outside]

    def note_path(p, bucket):
        rel = _rel(p, root)
        if rel is None:
            if not any(_norm(p).startswith(a) for a in allowed):
                outside.append(p)
        elif rel not in bucket:
            bucket.append(rel)

    for name, inp in tool_uses(lines):
        if name == "Read":
            note_path(inp.get("file_path", ""), read)
        elif name in ("Grep", "Glob"):
            if inp.get("path"):
                note_path(inp["path"], read)
        elif name in ("Edit", "Write", "NotebookEdit"):
            note_path(inp.get("file_path") or inp.get("notebook_path", ""), edited)
        elif name == "Skill":
            skills.append(inp.get("skill") or inp.get("command") or "?")
        elif name in ("Bash", "PowerShell"):
            shell += 1
            cmd = inp.get("command", "")
            for p in ABS_PATH.findall(cmd):
                note_path(p, read if SHELL_READ.search(cmd) else [])
            if SHELL_READ.search(cmd):
                for tok in re.findall(r"[\w./\\-]+\.md\b", cmd):
                    if not re.match(r"(?i)^([a-z]:|/[a-z]/)", tok):
                        note_path(tok, read)
    return {"read": read, "skills": skills, "edited": edited, "shell": shell, "outside": outside}


def init_event(lines):
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "system" and event.get("subtype") == "init":
            return event
    return {}


if __name__ == "__main__":
    transcript, root = sys.argv[1], sys.argv[2]
    print(json.dumps(audit(Path(transcript).read_text(encoding="utf-8").splitlines(), root), indent=1))
