"""SYS-219 (#488) acceptance AC1: a KSEI holder that is itself a listed company resolves to that company's
ticker from the listed-company anchors (core/reference/listed_company_aliases.csv), the way
scripts/ingest_ksei_ownership.py resolves a holder (`resolve(holder, None, anchors)`)."""
import csv
import os

import pytest

from newscrawler.core.entity_resolution import normalise_org, resolve

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ALIASES_CSV = os.path.join(ROOT, "newscrawler", "core", "reference", "listed_company_aliases.csv")


def _anchors(tickers):
    with open(ALIASES_CSV, encoding="utf-8", newline="") as f:
        rows = csv.DictReader(line for line in f if not line.startswith("#"))
        return {normalise_org(r["alias"]): r["ticker"] for r in rows if r["ticker"] in tickers}


@pytest.mark.parametrize("holder,ticker", [
    ("PERUSAHAAN PERSEROAN (PERSERO) PT WIJAYA KARYA TBK", "WIKA"),
    ("PT Perusahaan Perseroan (Persero) Bank Negara Indonesia", "BBNI"),
    ("PT Reliance Sekuritas Indonesia Tbk", "RELI"),
])
def test_ac1_a_listed_company_holding_shares_resolves_to_its_own_ticker(holder, ticker):
    anchors = _anchors({"WIKA", "BBNI", "RELI"})
    assert "wijaya karya" in anchors     # the WIKA anchor the criterion names: `Wijaya Karya (Persero) Tbk.`
    assert resolve(holder, None, anchors).ticker == ticker
