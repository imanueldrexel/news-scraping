"""SYS-116 (ADR-009): the one normaliser of organisation names for the listed-company anchor.
`listed_company_aliases.normalized_alias` is this function's output, so whatever looks a name up
there must call it too."""
import re

_PUNCTUATION = re.compile(r"[^\w\s]")
_LEGAL_FORMS = re.compile(r"\b(?:pt|tbk|persero|perseroan)\b")


def normalise_org(name: str) -> str:
    """Casefold, punctuation to spaces, drop the legal forms (PT, Tbk, Persero, Perseroan), collapse spaces:
    'PT Bank Rakyat Indonesia (Persero) Tbk.' -> 'bank rakyat indonesia', 'BBCA.JK' -> 'bbca jk'."""
    return " ".join(_LEGAL_FORMS.sub(" ", _PUNCTUATION.sub(" ", name.casefold())).split())
