"""QA ledger edit helper: exact one-time replacements in tickets/<ID>.md plus an appended QA section."""
import json, sys
path, spec = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8"))
text = open(path, encoding="utf-8", newline="").read()
for old, new in spec.get("replace", []):
    assert text.count(old) == 1, (old, text.count(old))
    text = text.replace(old, new, 1)
if spec.get("append"):
    text = text.rstrip("\n") + "\n\n" + spec["append"].rstrip("\n") + "\n"
open(path, "w", encoding="utf-8", newline="").write(text)
print("ok", path)
