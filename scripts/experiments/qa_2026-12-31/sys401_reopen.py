"""QA of SYS-401: open, scroll, close, scroll, open again (real taps). Exit 1 = the reopen moved the summary >8px."""
import os
import sys

sys.path.insert(0, os.path.join(os.getcwd(), "scripts"))
import check_web_ux as c  # noqa: E402


def reopen(ux):
    ux.open("/edisi/2026-12-30", "id", (390, 844))
    count = ux.js(f"(() => ({{n: {c.DRAWERS}.length}}))()")["n"]
    for i in range(count):
        ux.open("/edisi/2026-12-30", "id", (390, 844))
        first = ux.wait(c.AIM_JS % (i, 0, 0))
        if not first["reachable"]:
            continue
        c._tap_drawer(ux, i, first)
        c._tap_drawer(ux, i, ux.wait(c.AIM_JS % (i, 200, 1)))    # already open: AIM only scrolls; this tap closes
        again = ux.wait(c.AIM_JS % (i, 400, 0))                  # already closed: AIM only scrolls
        if again["reachable"]:
            after = c._tap_drawer(ux, i, again)
            ux.check(again["name"], "a reopened arc summary moves at most 8px", abs(after["top"] - again["top"]) <= 8,
                     f"{again['top']:.0f}->{after['top']:.0f}px")


c.COMMANDS["reopen"] = (reopen, "QA SYS-401")
sys.exit(c.main(["reopen"]))
