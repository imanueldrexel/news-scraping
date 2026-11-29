"""SYS-258 follow-up ($0): which slots make the pure moments frame-split? Reads r10_frames_v2_dev_b.json (dev B's
moments, panel labels and cached v2 frames) and dev A's moments from r8_frames_dev.json, plus article publication
dates (read-only DB), and counts, per moment, the set of slots in conflict across ALL its pairs.

    venv\Scripts\python.exe scripts/experiments/timeline_r10_recount.py

Writes nothing; no model call.
"""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r10_frames_v2 as r10  # noqa: E402
import timeline_r8_frames as r8  # noqa: E402

SLOT = {"conflicting_event_date": "date", "conflicting_number": "number", "different_actor": "actor",
        "different_action": "action"}


def pair_slots(a, b, pa, pb):
    """Every slot in conflict for one pair (frame_conflict_v2 reports only the first)."""
    out = set()
    probes = {"date": dict(actor_id=None, actor_branch=None, action="other", key_numbers=[]),
              "number": dict(actor_id=None, actor_branch=None, action="other", event_date=None, date_kind=None),
              "actor": dict(action="other", event_date=None, date_kind=None, key_numbers=[]),
              "action": dict(actor_id=None, actor_branch=None, event_date=None, date_kind=None, key_numbers=[])}
    for slot, blank in probes.items():
        fa, fb = a._replace(**blank), b._replace(**blank)
        reason = r10.frame_conflict_v2(fa, fb, pa, pb)
        if reason:
            out.add(SLOT[reason])
    return out


def summarise(moments, frames, rows):
    rep = {}
    for label in ("pure", "mixed"):
        ms = [m for m in moments if m["panel"] == label]
        cnt, n_split = Counter(), 0
        for m in ms:
            fs = [(frames[str(s)], r8._publication_date(rows[s].published_at)) for s in m["sids"] if str(s) in frames]
            slots = set()
            for i, (fa, pa) in enumerate(fs):
                for fb, pb in fs[i + 1:]:
                    slots |= pair_slots(r10.FrameV2(**fa), r10.FrameV2(**fb), pa, pb)
            if slots:
                n_split += 1
                cnt[tuple(sorted(slots))] += 1
        rep[label] = {"n": len(ms), "split_any": n_split, "by_slot_set": {"+".join(k): v for k, v in cnt.most_common()}}
        only_actor_date = sum(v for k, v in cnt.items() if set(k) <= {"actor", "date"})
        rep[label]["split_only_actor_or_date"] = only_actor_date
        rep[label]["split_without_actor"] = sum(v for k, v in cnt.items() if set(k) - {"actor"})
    return rep


def main():
    b = json.load(open(os.path.join(te.OUT_DIR, "r10_frames_v2_dev_b.json"), encoding="utf-8"))
    a = json.load(open(os.path.join(te.OUT_DIR, r8.FRAME_REPORT), encoding="utf-8"))
    db = te.client()
    sids = sorted({s for m in b["moments"] + a["moments"] for s in m["sids"]})
    rows = r10.load_rows_by_ids(db, sids)
    print("dev B", json.dumps(summarise(b["moments"], b["frames"], rows), indent=1))
    print("dev A", json.dumps(summarise(a["moments"], b["frames"], rows), indent=1))


if __name__ == "__main__":
    main()
