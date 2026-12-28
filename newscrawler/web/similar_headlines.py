"""SYS-382: in-memory word matching of a pasted link or headline against recent headlines.

No model, no embedding, no fetch. Score = 2 x IDF weight of the shared words /
(IDF weight of the input + IDF weight of the headline). Sharing words does not make two headlines the same story.
"""
import math
import re
from collections import defaultdict
from typing import Iterable, List, Set
from urllib.parse import unquote, urlsplit

MIN_WORDS = 4
MIN_SHARED = 3
MIN_SCORE = 0.50
MAX_RESULTS = 5

_WORD_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    "ada adalah agar akan atau bagi bahwa belum bisa dalam dan dari dengan di hari hingga ini itu jadi jika juga "
    "karena ke lagi lalu masih namun oleh pada para pun saat saja sampai se sebagai serta soal sudah tak tapi "
    "telah tetapi tidak untuk usai yaitu yakni yang".split()
)
_SECOND_LEVEL = frozenset({"ac", "co", "go", "my", "or", "sch", "web"})
_IDN_TAIL_RE = re.compile(r"-00-[a-z0-9]{5,6}-[a-z0-9]{6}$")


def content_words(value: str) -> Set[str]:
    return {w for w in _WORD_RE.findall((value or "").lower()) if len(w) > 1 and w not in _STOPWORDS}


def _is_article_id(word: str) -> bool:
    if word.isdigit():
        return len(word) >= 6
    # random ids mix letters and digits more than once ("n0bcgvvm"); "covid19" and "g20" do not
    return len(word) >= 6 and len(re.findall(r"\d+|[a-z]+", word)) >= 3


def slug_words(link: str) -> Set[str]:
    """The content words of the link's wordiest path segment, without article ids."""
    best: Set[str] = set()
    for segment in urlsplit(link).path.split("/"):
        segment = re.sub(r"\.(html?|php)$", "", unquote(segment).lower())
        words = {w for w in content_words(_IDN_TAIL_RE.sub("", segment)) if not _is_article_id(w)}
        if len(words) >= len(best):
            best = words
    return best


def site_of(link: str) -> str:
    """The registrable domain of a link ("news.detik.com" -> "detik.com"), or "" when it has none."""
    try:
        labels = (urlsplit(link).hostname or "").split(".")
    except ValueError:
        return ""
    keep = 3 if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL else 2
    return ".".join(labels[-keep:])


class HeadlineIndex:
    """Each item is a dict with at least `source`, `link`, `headline` and `moment` (datetime or None)."""

    def __init__(self, items: Iterable[dict]):
        self._items: List[dict] = list(items)
        words = [content_words(item["headline"]) for item in self._items]
        self._postings = defaultdict(list)
        for i, found in enumerate(words):
            for w in found:
                self._postings[w].append(i)
        self._n = len(self._items)
        self._idf = {w: self._weight(len(ids)) for w, ids in self._postings.items()}
        self._unseen = self._weight(0)
        self._totals = [sum(self._idf[w] for w in found) for found in words]
        self._sites = [site_of(item["link"]) for item in self._items]

    def _weight(self, df: int) -> float:
        return math.log((self._n + 1) / (df + 1)) + 1.0

    def match(self, words: Set[str], exclude_site: str = "") -> List[dict]:
        """Best first, at most MAX_RESULTS, one per portal, never from `exclude_site`."""
        if len(words) < MIN_WORDS:
            return []
        total = sum(self._idf.get(w, self._unseen) for w in words)
        shared, weight = defaultdict(int), defaultdict(float)
        for w in words:
            for i in self._postings.get(w, ()):
                shared[i] += 1
                weight[i] += self._idf[w]
        scored = []
        for i, n in shared.items():
            if n < MIN_SHARED or (exclude_site and self._sites[i] == exclude_site):
                continue
            score = 2 * weight[i] / (total + self._totals[i])
            if score >= MIN_SCORE - 1e-9:
                scored.append((score, i))
        scored.sort(key=lambda s: (-s[0], s[1]))
        out, portals = [], set()
        for _score, i in scored:
            portal = str(self._items[i]["source"] or "").upper()
            if portal not in portals:
                portals.add(portal)
                out.append(self._items[i])
                if len(out) == MAX_RESULTS:
                    break
        return out
