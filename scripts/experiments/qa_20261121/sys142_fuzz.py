"""QA 2026-11-21, SYS-142: _split_with_overlap over n = 1..2000 at several (max, overlap) pairs.
Checks: terminates, every window <= max, windows cover the paragraph in order, consecutive windows share
exactly `overlap` words, and at 80/20 every split window has >= 50 words and adds >= 30 new ones."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from newscrawler.core.chunker import _split_with_overlap  # noqa: E402

bad = []
for mx, ov in [(80, 20), (450, 50), (100, 10), (10, 3), (5, 1), (3, 1), (60, 30)]:
    worst_len, worst_new = 10 ** 9, 10 ** 9
    for n in range(1, 2001):
        words = [f"w{i}" for i in range(n)]
        wins = [w.split() for w in _split_with_overlap(" ".join(words), mx, ov)]
        flat_ok = wins[0][0] == "w0" and wins[-1][-1] == f"w{n - 1}"
        pos = [int(w[0][1:]) for w in wins]
        for a, b, s in zip(wins, wins[1:], pos[1:]):
            if a[-ov:] != b[:ov] or int(a[-1][1:]) - ov + 1 != s:
                flat_ok = False
        if any(len(w) > mx for w in wins) or not flat_ok:
            bad.append((mx, ov, n, [len(w) for w in wins]))
        if len(wins) > 1:
            worst_len = min(worst_len, min(len(w) for w in wins))
            worst_new = min(worst_new, min(len(b) - ov for b in wins[1:]))
    print(f"max {mx} overlap {ov}: smallest split window {worst_len}, fewest new words {worst_new}")
print("violations:", len(bad), bad[:5])
