"""SYS-116 (ADR-009): the one normaliser of organisation names for the listed-company anchor.
`listed_company_aliases.normalized_alias` is this function's output, so whatever looks a name up
there must call it too."""
import re
from typing import Callable, List, Mapping, MutableMapping, NamedTuple, Optional

_PUNCTUATION = re.compile(r"[^\w\s]")
_LEGAL_FORMS = re.compile(r"\b(?:perusahaan\s+perseroan|pt|tbk|persero|perseroan)\b", re.IGNORECASE)


def normalise_org(name: str) -> str:
    """Casefold, punctuation to spaces, drop the legal forms (PT, Tbk, Persero, Perseroan, and Persero spelt out as
    Perusahaan Perseroan, SYS-219), collapse spaces: 'PT Bank Rakyat Indonesia (Persero) Tbk.' -> 'bank rakyat
    indonesia', 'PERUSAHAAN PERSEROAN (PERSERO) PT WIJAYA KARYA TBK' -> 'wijaya karya', 'BBCA.JK' -> 'bbca jk'."""
    return " ".join(_LEGAL_FORMS.sub(" ", _PUNCTUATION.sub(" ", name.casefold())).split())


# Words that make "<alias> <branch word> ..." a branch of the company, not another company (SYS-117).
BRANCH_WORDS = frozenset("cabang kcp kcu kantor unit region regional kanwil wilayah".split())
_PARENTHESISED = re.compile(r"\(([^)]*)\)")


class Resolution(NamedTuple):
    tier: int                 # 1 alias, 2 alias + branch word, 3 no anchor
    ticker: Optional[str]


def _starts_with(tokens: List[str], alias: List[str]) -> bool:
    return len(tokens) >= len(alias) and tokens[:len(alias)] == alias


def _is_ticker_alias(alias: str, ticker: str) -> bool:
    t = ticker.casefold()
    return alias == t or alias == f"{t} jk"


def _ticker_written_upper(raw: str, alias: str, ticker: str) -> bool:
    tokens = _PUNCTUATION.sub(" ", raw).split()
    if alias == ticker.casefold():
        return tokens == [ticker]
    return len(tokens) == 2 and tokens[0] == ticker and tokens[1].casefold() == "jk"


def _match_anchor(raw: str, anchors: Mapping[str, str]) -> Optional[str]:
    """Match `raw` against `anchors`; a ticker alias (`<ticker>` / `<ticker> jk`) requires uppercase ticker (SYS-232)."""
    n = normalise_org(raw)
    ticker = anchors.get(n)
    if ticker is None:
        return None
    if _is_ticker_alias(n, ticker) and not _ticker_written_upper(raw, n, ticker):
        return None
    return ticker


class AnchorIndex(dict):
    """`anchors` (normalised alias -> ticker) indexed by the alias's words, so that `resolve` sorts them once and
    not for every name (SYS-388). Build it once per run; do not change it afterwards."""

    def __init__(self, anchors: Mapping[str, str]):
        super().__init__(anchors)
        self.by_words = {}    # words -> [(rank, alias, ticker)], rank 0 = the longest alias
        for rank, (alias, ticker) in enumerate(sorted(self.items(), key=lambda kv: -len(kv[0]))):
            self.by_words.setdefault(tuple(alias.split()), []).append((rank, alias, ticker))
        self.most_words = max(map(len, self.by_words), default=0)

    def candidates(self, tokens: List[str], leading: int) -> list:
        """The aliases whose words open `tokens` or `tokens[leading:]`, longest first."""
        found = set()
        for start in {0, leading}:
            for end in range(start, min(len(tokens), start + self.most_words) + 1):
                found.update(self.by_words.get(tuple(tokens[start:end]), ()))
        return sorted(found)


def resolve(name: str, model_ticker: Optional[str], anchors: Mapping[str, str]) -> Resolution:
    """The ticker a listed company's name earns, from `anchors` (normalised alias -> ticker) alone: the
    model's ticker is evidence of nothing (tier 3 drops it, SYS-117). A parenthesised part that is itself an
    alias of the company ("... Tbk (BRI)") is dropped before the name is read."""
    if not isinstance(anchors, AnchorIndex):
        anchors = AnchorIndex(anchors)
    kept = _PARENTHESISED.sub(lambda m: " " if _match_anchor(m.group(1), anchors) else m.group(0), name)
    ticker = _match_anchor(kept, anchors)
    if ticker:
        return Resolution(1, ticker)
    n = normalise_org(kept)
    tokens = n.split()
    raw_tokens = _LEGAL_FORMS.sub(" ", _PUNCTUATION.sub(" ", kept)).split()
    leading = 0
    while leading < len(tokens) and tokens[leading] in BRANCH_WORDS:
        leading += 1
    for _rank, alias, ticker in anchors.candidates(tokens, leading):    # the longest alias wins
        words = alias.split()
        if _starts_with(tokens, words) and len(tokens) > len(words) and tokens[len(words)] in BRANCH_WORDS:
            if not _is_ticker_alias(alias, ticker) or raw_tokens[0] == ticker:
                return Resolution(2, ticker)
        if leading and _starts_with(tokens[leading:], words):
            if not _is_ticker_alias(alias, ticker) or raw_tokens[leading] == ticker:
                return Resolution(2, ticker)
    return Resolution(3, None)


def find_organisation(ticker: Optional[str], tier: int, key: str, by_ticker: MutableMapping[str, int],
                      by_name: Mapping[str, int], attach: Callable[[int, str], bool]) -> Optional[int]:
    """The stored organisation a name stands for, or None (ADR-058): the holder of its ticker; else the one with
    its `normalise_org` key, unless that one holds another ticker. The company itself (tier 1) gives the match
    its ticker through `attach`, and `by_ticker` learns it; a branch (tier 2) gives nothing."""
    if ticker and ticker in by_ticker:
        return by_ticker[ticker]
    same = by_name.get(key) if key else None
    if same is None or not ticker:
        return same
    if same in by_ticker.values():
        return None
    if tier == 1 and attach(same, ticker):
        by_ticker[ticker] = same
    return same
