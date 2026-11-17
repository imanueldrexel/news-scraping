"""SYS-116 (#293) acceptance: the listed-company anchor. The loader refuses an alias file that maps one
normalised alias to two tickers or names a ticker the company file lacks, and the committed CSVs give
every company a legal and a ticker alias."""
import importlib.util
import os
from unittest.mock import MagicMock

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COMPANIES = "ticker,legal_name,sector,listing_date,delisting_date\nZZQA,Uji Satu Tbk.,,2001-02-03,\nZZQB,Uji Dua Tbk.,,,\n"


def _loader():
    spec = importlib.util.spec_from_file_location(
        "load_listed_companies", os.path.join(ROOT, "scripts", "load_listed_companies.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _files(tmp_path, aliases):
    companies, alias_file = tmp_path / "companies.csv", tmp_path / "aliases.csv"
    companies.write_text(COMPANIES, encoding="utf-8")
    alias_file.write_text("alias,ticker,kind\n" + aliases, encoding="utf-8")
    return str(companies), str(alias_file)


def test_ac1_one_normalised_alias_for_two_tickers_is_refused_and_nothing_is_written(tmp_path):
    loader, conn = _loader(), MagicMock()
    companies, aliases = _files(tmp_path, "Uji Satu,ZZQA,short\nPT. UJI  SATU,ZZQB,short\n")
    with pytest.raises(loader.ListedCompaniesError, match="uji satu"):
        loader.load(conn, companies, aliases)
    assert not conn.mock_calls


def test_ac1_an_alias_of_a_ticker_missing_from_the_company_file_is_refused_and_nothing_is_written(tmp_path):
    loader, conn = _loader(), MagicMock()
    companies, aliases = _files(tmp_path, "Uji Satu,ZZQA,short\nUji Tiga,ZZQC,short\n")
    with pytest.raises(loader.ListedCompaniesError, match="ZZQC"):
        loader.load(conn, companies, aliases)
    assert not conn.mock_calls


def test_ac3_the_committed_csvs_give_every_company_a_legal_and_a_ticker_alias():
    from newscrawler.core.entity_resolution import normalise_org
    loader = _loader()
    companies = loader.read_companies(loader.COMPANIES_CSV)
    aliases = loader.read_aliases(loader.ALIASES_CSV)
    loader.validate(companies, aliases)
    kinds = {}
    for row in aliases:
        kinds.setdefault(row["ticker"], set()).add(row["kind"])
    assert len(companies) > 900
    assert [c["ticker"] for c in companies if not {"legal", "ticker"} <= kinds.get(c["ticker"], set())] == []
    by_alias = {normalise_org(row["alias"]): row["ticker"] for row in aliases}
    assert [by_alias.get(normalise_org(a)) for a in ("bri", "bca", "bbca.jk", "antam", "pgn", "garuda indonesia")] == \
        ["BBRI", "BBCA", "BBCA", "ANTM", "PGAS", "GIAA"]
