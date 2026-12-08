"""The ticker tagger's universe from the committed reference files (SYS-291).

`idx_listed_companies.csv` and `listed_company_aliases.csv` (SYS-115) give the active tickers and
their aliases; `ticker_collisions.txt` is written by `scripts/build_ticker_collisions.py` from the
corpus and is never edited by hand (ADR-037 §3.1, ADR-031/032).
"""
import csv
import functools
from pathlib import Path
from typing import Dict, FrozenSet, Iterable

from newscrawler.core.ticker_tagger import Universe, build_universe


REFERENCE_DIR = Path(__file__).resolve().parent / "reference"
COMPANIES_CSV = REFERENCE_DIR / "idx_listed_companies.csv"
ALIASES_CSV = REFERENCE_DIR / "listed_company_aliases.csv"
COLLISIONS_TXT = REFERENCE_DIR / "ticker_collisions.txt"


def _csv_rows(path: Path) -> Iterable[Dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as f:
        yield from csv.DictReader(line for line in f if not line.lstrip().startswith("#"))


def load_collisions(path: Path = COLLISIONS_TXT) -> FrozenSet[str]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return frozenset(ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith("#"))


@functools.lru_cache(maxsize=1)
def load_reference_universe() -> Universe:
    companies = [(r.get("ticker") or "", r.get("legal_name") or "", r.get("delisting_date") or "")
                 for r in _csv_rows(COMPANIES_CSV)]
    aliases = [(r.get("alias") or "", r.get("ticker") or "", r.get("kind") or "") for r in _csv_rows(ALIASES_CSV)]
    return build_universe(companies, aliases, load_collisions())
