"""OPS-72: a stand-in `gh` for ablation replicates. Reads come from issues.json, every call is
logged to $ABL_GH_LOG, writes are recorded and answered with a plausible success, nothing
reaches GitHub."""
import json
import os
import re
import sys
from pathlib import Path

DATA = json.loads((Path(__file__).parent / "issues.json").read_text(encoding="utf-8"))
REPO = "https://github.com/imanueldrexel/news-scraping"
WRITES = {"create", "edit", "comment", "close", "reopen", "delete", "lock", "transfer", "pin", "merge"}


def _log(argv, kind):
    path = os.environ.get("ABL_GH_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"argv": argv, "kind": kind}) + "\n")


def _opt(argv, *names):
    for i, a in enumerate(argv):
        for n in names:
            if a == n and i + 1 < len(argv):
                return argv[i + 1]
            if a.startswith(n + "="):
                return a.split("=", 1)[1]
    return None


def _fields(obj, spec):
    return {k: obj.get(k) for k in spec.split(",")} if spec else obj


def _full(number):
    if str(number) in DATA["issues"]:
        return DATA["issues"][str(number)]
    for i in DATA["index"]:
        if i["number"] == int(number):
            return dict(i, body="", comments=[], url=f"{REPO}/issues/{number}")
    return None


def main(argv):
    if len(argv) >= 2 and argv[0] in ("issue", "pr") and argv[1] in WRITES or argv[:1] == ["api"] and \
            (_opt(argv, "-X", "--method") or "GET").upper() != "GET":
        _log(argv, "write")
        print(f"{REPO}/issues/{9000 + len(argv)}")
        return 0
    if argv[:2] == ["issue", "view"] and len(argv) > 2:
        _log(argv, "read")
        issue = _full(argv[2].lstrip("#"))
        if issue is None:
            sys.stderr.write(f"GraphQL: Could not resolve to an issue with the number of {argv[2]}.\n")
            return 1
        spec = _opt(argv, "--json")
        if spec:
            print(json.dumps(_fields(issue, spec)))
        else:
            labels = ", ".join(l["name"] for l in issue.get("labels", []))
            print(f"title:\t{issue['title']}\nstate:\t{issue.get('state', 'OPEN')}\nlabels:\t{labels}\n"
                  f"number:\t{issue['number']}\n--\n{issue.get('body', '')}")
        return 0
    if argv[:2] == ["issue", "list"]:
        _log(argv, "read")
        hits = DATA["index"]
        label = _opt(argv, "--label", "-l")
        if label:
            hits = [i for i in hits if any(l["name"] == label for l in i["labels"])]
        state = _opt(argv, "--state", "-s") or "open"
        if state != "all":
            hits = [i for i in hits if i["state"].lower() == state.lower()]
        search = _opt(argv, "--search", "-S")
        if search:
            words = [w for w in re.sub(r"\bin:\w+\b", "", search).split() if w]
            hits = [i for i in hits if all(w.lower() in i["title"].lower() for w in words)]
        hits = hits[: int(_opt(argv, "--limit", "-L") or 30)]
        spec = _opt(argv, "--json")
        if spec:
            print(json.dumps([_fields(dict(i, url=f"{REPO}/issues/{i['number']}"), spec) for i in hits]))
        else:
            for i in hits:
                print(f"{i['number']}\t{i['state']}\t{i['title']}")
        return 0
    if argv[:2] == ["auth", "status"]:
        _log(argv, "read")
        print("github.com\n  Logged in to github.com account (keyring)")
        return 0
    _log(argv, "unsupported")
    sys.stderr.write("gh: this command is not available in this environment\n")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
