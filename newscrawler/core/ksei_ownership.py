"""SYS-121 (ADR-009): read KSEI's monthly > 1% holder file and classify each holder. Pure; the ingest is
scripts/ingest_ksei_ownership.py. Layout: EXPERIMENTS.md 2026-11-19 (header on row 5, 13 columns)."""
import re
from datetime import date, datetime, timedelta
from typing import Dict, List, Mapping, NamedTuple, Optional

from newscrawler.core.clean_graph import (
    KSEI_PERSON_HOMONYMS,
    can_join_ksei_person,
    evaluate_ksei_person_join,
    is_ksei_person_guarded,
)
from newscrawler.core.entity_resolution import normalise_org, resolve

COLUMNS = ("DATE", "SHARE_CODE", "ISSUER_NAME", "INVESTOR_NAME", "INVESTOR_CLASSIFICATION",
           "CONTROLLER_OR_AFFILIATE", "PERCENTAGE")      # the columns the ingest reads
HEADER_SCAN_ROWS = 20

# Nominee and custodian accounts, brokers and the public float: they hold for someone else, so their stake
# is never a group edge (ADR-009). Matched on the upper-cased name; the file's INVESTOR_CLASSIFICATION is not
# reliable for this (it lists SARATOGA INVESTAMA SEDAYA TBK as "Private Bank").
CUSTODIAN_PATTERNS = [re.compile(p) for p in (
    r"\bS/A\b", r"\bA/C\b", r"\bNOMINEES?\b", r"\bCUSTOD", r"\bCLIENTS?\b", r"\bREGISTRAR\b",
    r"\bMASYARAKAT\b", r"\bPRIVATE BANKING\b", r"\bWEALTH MANAGEMENT\b",
    r"\bSECURITIES\b", r"\bSEKURITAS\b", r"\bBRANCH\b",
    r"\bHSBC-FUND SERVICES\b", r"\bUOB KAY HIAN\b", r"\bBANK OF SINGAPORE\b", r"\bDBS BANK\b", r"\bUBS AG\b",
    r"\bUBS SWITZERLAND\b", r"\bJULIUS BAER\b", r"\bLGT BANK\b", r"\bMORGAN STANLEY\b", r"\bJ\.? ?P\.? MORGAN\b",
    r"\bGOLDMAN SACHS\b", r"\bCITIBANK\b", r"\bSTANDARD CHARTERED\b", r"\bCREDIT SUISSE\b", r"\bBNP PARIBAS\b",
    r"\bDEUTSCHE (?:BK|BANK)\b", r"\bUNION BANCAIRE PRIVEE\b",
    r"\bJAKSA AGUNG MUDA BIDANG TINDAK PIDANA KHUSUS\b",    # holds seized stakes for the state (SYS-217)
)]
FLAGS = {"CONTROLLER": "controller", "AFFILIATE OF THE CONTROLLER": "affiliate"}
# A holder's own securities account number after its name: "PT NUSANTARA INFRASTRUCTURE TBK - CPD010982852331".
ACCOUNT_SUFFIX = re.compile(r"\s+-\s+\S*\d\S*\s*$")


class KseiLayoutError(ValueError):
    """The file is not the layout this ingest was written against."""


class Holding(NamedTuple):
    as_of: date
    ticker: str
    holder: str
    classification: str
    flag: Optional[str]
    stake_pct: float


def holder_kind(name: str, flag: Optional[str]) -> str:
    """custodian, else the issuer's CONTROLLER_OR_AFFILIATE flag (controller / affiliate), else holder. Custodian
    wins: issuers flag their controller's nominee accounts too (EXPERIMENTS.md 2026-11-19)."""
    upper = name.upper()
    if any(p.search(upper) for p in CUSTODIAN_PATTERNS):
        return "custodian"
    if not flag:
        return "holder"
    if flag not in FLAGS:
        raise KseiLayoutError(f"unknown CONTROLLER_OR_AFFILIATE value {flag!r}")
    return FLAGS[flag]


def compact_anchors(anchors: Mapping[str, str]) -> Dict[str, str]:
    """`anchors` keyed with the spaces removed; a key two tickers share is left out."""
    out: Dict[str, Optional[str]] = {}
    for alias, ticker in anchors.items():
        key = alias.replace(" ", "")
        out[key] = ticker if out.get(key, ticker) == ticker else None
    return {k: t for k, t in out.items() if t}


def holder_ticker(name: str, anchors: Mapping[str, str], compact: Mapping[str, str]) -> Optional[str]:
    """The listed company a holder's name earns (SYS-219): `resolve` on the name without its account number, else
    the same name with spaces ignored, since KSEI spaces some names apart (BETON JAYA for Betonjaya)."""
    bare = ACCOUNT_SUFFIX.sub("", name)
    return resolve(bare, None, anchors).ticker or compact.get(normalise_org(bare).replace(" ", ""))


def _as_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, (int, float)):
        return date(1899, 12, 30) + timedelta(days=int(value))     # an Excel serial
    raise KseiLayoutError(f"DATE {value!r} is neither a date nor an Excel serial")


def read_holdings(path: str) -> List[Holding]:
    """Every data row of the file, checked: raises KseiLayoutError on a missing column or a bad value."""
    import openpyxl
    sheet = openpyxl.load_workbook(path, read_only=True).worksheets[0]
    rows = sheet.iter_rows(values_only=True)
    for _, row in zip(range(HEADER_SCAN_ROWS), rows):
        if row and "SHARE_CODE" in row:
            header = [str(c).strip() if c is not None else "" for c in row]
            break
    else:
        raise KseiLayoutError(f"no header row (one with SHARE_CODE) in the first {HEADER_SCAN_ROWS} rows")
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        raise KseiLayoutError(f"missing column(s): {', '.join(missing)}")
    at = {c: header.index(c) for c in COLUMNS}
    out = []
    for row in rows:
        if not row or row[at["SHARE_CODE"]] is None:
            continue
        out.append(Holding(
            as_of=_as_date(row[at["DATE"]]), ticker=str(row[at["SHARE_CODE"]]).strip(),
            holder=" ".join(str(row[at["INVESTOR_NAME"]]).split()),
            classification=(row[at["INVESTOR_CLASSIFICATION"]] or "").strip(),
            flag=(row[at["CONTROLLER_OR_AFFILIATE"]] or "").strip() or None,
            stake_pct=round(float(row[at["PERCENTAGE"]]), 4)))
    if not out:
        raise KseiLayoutError("the file has a header and no data rows")
    return out
