"""SYS-116 (ADR-009): the one normaliser of organisation names for the listed-company anchor.
`listed_company_aliases.normalized_alias` is this function's output, so whatever looks a name up
there must call it too."""
import re
from typing import List, Mapping, NamedTuple, Optional

_PUNCTUATION = re.compile(r"[^\w\s]")
_LEGAL_FORMS = re.compile(r"\b(?:perusahaan\s+perseroan|pt|tbk|persero|perseroan)\b")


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


def resolve(name: str, model_ticker: Optional[str], anchors: Mapping[str, str]) -> Resolution:
    """The ticker a listed company's name earns, from `anchors` (normalised alias -> ticker) alone: the
    model's ticker is evidence of nothing (tier 3 drops it, SYS-117). A parenthesised part that is itself an
    alias of the company ("... Tbk (BRI)") is dropped before the name is read."""
    kept = _PARENTHESISED.sub(lambda m: " " if normalise_org(m.group(1)) in anchors else m.group(0), name)
    n = normalise_org(kept)
    if n in anchors:
        return Resolution(1, anchors[n])
    tokens = n.split()
    leading = 0
    while leading < len(tokens) and tokens[leading] in BRANCH_WORDS:
        leading += 1
    for alias, ticker in sorted(anchors.items(), key=lambda kv: -len(kv[0])):    # the longest alias wins
        words = alias.split()
        if _starts_with(tokens, words) and len(tokens) > len(words) and tokens[len(words)] in BRANCH_WORDS:
            return Resolution(2, ticker)
        if leading and _starts_with(tokens[leading:], words):
            return Resolution(2, ticker)
    return Resolution(3, None)
