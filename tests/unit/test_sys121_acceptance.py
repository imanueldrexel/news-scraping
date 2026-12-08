"""SYS-121 (#298, ADR-009): the KSEI > 1% holder file -- layout check and holder classification."""
import importlib.util
import os
from datetime import datetime

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HEADER = ["DATE", "SHARE_CODE", "ISSUER_NAME", "INVESTOR_NAME", "INVESTOR_CLASSIFICATION", "CONTROLLER_OR_AFFILIATE",
          "LOCAL_FOREIGN", "NATIONALITY", "DOMICILE", "HOLDINGS_SCRIPLESS", "HOLDINGS_SCRIP", "TOTAL_HOLDING_SHARES",
          "PERCENTAGE"]


def _script():
    spec = importlib.util.spec_from_file_location("ingest_ksei_ownership", os.path.join(
        ROOT, "scripts", "ingest_ksei_ownership.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _xlsx(tmp_path, header, rows):
    """The real file's layout: two disclaimer rows, [PUBLIC], a blank row, the header on row 5."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    for line in (["Disclaimer"], ["Disclaimer (EN)"], ["[PUBLIC]"], [None], header):
        ws.append(line)
    for row in rows:
        ws.append([row.get(column) for column in header])
    path = str(tmp_path / "ksei.xlsx")
    wb.save(path)
    return path


def test_ac1_a_missing_column_raises_before_any_write(tmp_path, monkeypatch):
    row = {"DATE": datetime(2026, 10, 30), "SHARE_CODE": "BBCA", "ISSUER_NAME": "BANK CENTRAL ASIA Tbk",
           "INVESTOR_NAME": "PT Dwimuria Investama Andalan", "INVESTOR_CLASSIFICATION": "Corporate"}
    path = _xlsx(tmp_path, [c for c in HEADER if c != "PERCENTAGE"], [row])
    script = _script()
    connected = []
    monkeypatch.setattr(script, "SQLAlchemyClient", lambda *a, **k: connected.append(1))
    from newscrawler.core.ksei_ownership import KseiLayoutError
    with pytest.raises(KseiLayoutError, match="PERCENTAGE"):
        script.main([path, "--apply"])
    assert connected == []


def test_ac2_custodians_and_the_public_are_custodian_a_company_is_holder():
    from newscrawler.core.ksei_ownership import holder_kind
    assert holder_kind("UBS AG SINGAPORE S/A PT RAJAWALI CAPITAL", None) == "custodian"
    assert holder_kind("HSBC-FUND SERVICES GOVERNMENT OF NORWAY", None) == "custodian"
    assert holder_kind("MASYARAKAT", None) == "custodian"
    assert holder_kind("PT Dwimuria Investama Andalan", None) == "holder"


def test_ac5_the_controller_flag_is_kept_and_custodian_wins():
    from newscrawler.core.ksei_ownership import holder_kind
    assert holder_kind("PERSADA CAPITAL INVESTAMA PT", "AFFILIATE OF THE CONTROLLER") == "affiliate"
    assert holder_kind("PT Dwimuria Investama Andalan", "CONTROLLER") == "controller"
    assert holder_kind("UOB KAY HIAN PRIVATE LIMITED", "CONTROLLER") == "custodian"
