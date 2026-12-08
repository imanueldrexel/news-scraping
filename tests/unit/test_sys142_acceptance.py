"""SYS-142 (#324): a split paragraph's last window must not be almost all overlap
(81 words -> [80, 21], 1 new word). Windows are even instead: every one between
50 and 80 words at max 80 / overlap 20, each adding at least 30 new words."""
import pytest

from newscrawler.core.chunker import _split_with_overlap

MAX, OVERLAP = 80, 20


def _windows(n):
    words = [f"w{i}" for i in range(n)]
    return words, [w.split() for w in _split_with_overlap(" ".join(words), MAX, OVERLAP)]


@pytest.mark.parametrize("n", [81, 100, 161, 400])
def test_ac1_every_window_is_between_50_and_80_words(n):
    _, windows = _windows(n)
    sizes = [len(w) for w in windows]
    assert all(50 <= s <= 80 for s in sizes), sizes


@pytest.mark.parametrize("n", [81, 100, 161, 400])
def test_ac2_windows_overlap_add_new_words_and_cover_the_paragraph(n):
    words, windows = _windows(n)
    index = {w: i for i, w in enumerate(words)}
    spans = [(index[w[0]], index[w[-1]] + 1) for w in windows]
    # each window is a contiguous run of the paragraph
    assert all(w == words[s:e] for w, (s, e) in zip(windows, spans))
    assert spans[0][0] == 0 and spans[-1][1] == n
    for (s0, e0), (s1, e1) in zip(spans, spans[1:]):
        assert s0 < s1, "windows are in order"
        assert e0 - s1 >= OVERLAP, f"consecutive windows share {e0 - s1} words"
        assert e1 - e0 >= 30, f"window adds only {e1 - e0} new words"


@pytest.mark.parametrize("n", [1, 15, 79, 80])
def test_ac3_a_paragraph_up_to_max_is_one_window_equal_to_it(n):
    text = " ".join(f"w{i}" for i in range(n))
    assert _split_with_overlap(text, MAX, OVERLAP) == [text]
