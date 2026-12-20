#!/usr/bin/env python3
"""OPS-88 (#704, ADR-051): One-way private read-only newsaggregator -> Stock Signal 2.0
shadow feature exporter and broadened price-free CI boundary guard.

Hard architectural guarantees:
- Strictly read-only DB access (`transaction_read_only = on`, 0 DB writes).
- Point-in-time anti-lookahead guard (`as_of <= trade_date` and `published_at <= cutoff_ts`),
  raising `LookaheadViolationError` in strict mode on any future timestamp.
- Zero price or return columns permitted in any exported feature schema.
- Gracefully skips any missing optional/unbuilt table (`ksei_ownership_deltas`,
  `event_framing_scores`, `disclosure_media_links`, `company_board_members`, etc.).
- Deterministic Parquet + CSV + `manifest.json` output under `--out`.

Usage:
    venv\\Scripts\\python.exe scripts/export_springboard_features.py --as-of 2026-12-18 --out <dir>
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import os
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env", override=False)

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logger = logging.getLogger("export_springboard_features")

WIB = timezone(timedelta(hours=7))


class LookaheadViolationError(ValueError):
    """Raised in strict mode when any feature row has as_of > trade_date or published_at > cutoff_ts."""


class ForbiddenColumnError(ValueError):
    """Raised when any feature table schema contains a forbidden price or return column."""


class ReadOnlyViolationError(RuntimeError):
    """Raised when the PostgreSQL session is not verified as transaction_read_only = on."""


# Exact 7-entry allowlist for the ADR-051 / OPS-88 static CI price-firewall scan.
PRICE_BOUNDARY_ALLOWLIST: tuple[str, ...] = (
    "newscrawler/core/price_source.py",
    "newscrawler/core/market_strip.py",
    "newscrawler/core/newsletter_edition.py",
    "newscrawler/core/newsletter_generator.py",
    "newscrawler/core/signal_engine.py",
    "scripts/export_springboard_features.py",
    "scripts/experiments/",
)

FORBIDDEN_BOUNDARY_TERMS: tuple[str, ...] = (
    "PriceSource",
    "price_source",
    "parquet",
    "ohlcv",
    "yfinance",
    "yahoo",
)

_BOUNDARY_RE = re.compile(
    "|".join(re.escape(term) for term in FORBIDDEN_BOUNDARY_TERMS),
    re.IGNORECASE,
)

_FORBIDDEN_COL_RE = re.compile(
    r"(^|_)(open|high|low|close|adj_close|ohlc|ohlcv|price|prices|vwap|return|returns|ret|fwd_ret|log_ret|cum_ret|pct_chg|price_change)(_|$|\d+d)",
    re.IGNORECASE,
)

_SCAN_EXTENSIONS = frozenset({".py", ".sql", ".sh", ".ps1"})


@dataclass(frozen=True)
class FeatureTableSpec:
    name: str
    as_of_col: Optional[str]
    published_at_col: Optional[str]
    order_by: tuple[str, ...]
    columns: Optional[tuple[str, ...]] = None  # None = discover from DB cursor & validate price-free


# Core + optional/contingent tables per ADR-051 §3.
# Any table absent in the database is skipped cleanly.
FEATURE_TABLE_SPECS: tuple[FeatureTableSpec, ...] = (
    FeatureTableSpec(
        name="entity_effective_ownership",
        as_of_col="as_of",
        published_at_col=None,
        order_by=("as_of", "holder_entity_id", "target_entity_id"),
        columns=(
            "as_of",
            "holder_entity_id",
            "target_entity_id",
            "direct_pct",
            "effective_pct",
            "hop_count",
            "top_paths",
            "is_cycle_member",
        ),
    ),
    FeatureTableSpec(
        name="entity_structural_gaps",
        as_of_col="as_of",
        published_at_col=None,
        order_by=("as_of", "entity_a", "entity_b", "gap_kind"),
        columns=(
            "as_of",
            "entity_a",
            "entity_b",
            "gap_kind",
            "weight",
            "evidence_count",
        ),
    ),
    FeatureTableSpec(
        name="entity_drift_bridges",
        as_of_col="as_of",
        published_at_col=None,
        order_by=("as_of", "entity_a", "entity_b"),
        columns=(
            "as_of",
            "entity_a",
            "entity_b",
            "pair_class",
            "articles_14d",
            "outlets_14d",
            "sample_sitemap_ids",
        ),
    ),
    FeatureTableSpec(
        name="early_warning_signals",
        as_of_col=None,
        published_at_col="first_seen_at",
        order_by=("first_seen_at", "watch_id", "story_key", "signal_id"),
        columns=(
            "signal_id",
            "watch_id",
            "story_key",
            "entity_id",
            "novelty_z",
            "blast_score",
            "velocity_groups",
            "ews_score",
            "tier",
            "first_seen_at",
            "emitted_at",
        ),
    ),
    FeatureTableSpec(
        name="ksei_ownership_deltas",
        as_of_col="curr_as_of",
        published_at_col="detected_at",
        order_by=("curr_as_of", "prev_as_of", "holder_entity_id", "target_entity_id"),
        columns=(
            "delta_id",
            "prev_as_of",
            "curr_as_of",
            "holder_entity_id",
            "target_entity_id",
            "prev_pct",
            "curr_pct",
            "delta_pct",
            "delta_kind",
            "news_30d_count",
            "is_unreported",
            "detected_at",
        ),
    ),
    FeatureTableSpec(
        name="event_framing_scores",
        as_of_col="as_of",
        published_at_col="published_at",
        order_by=("as_of", "entity_id"),
        columns=None,
    ),
    FeatureTableSpec(
        name="disclosure_media_links",
        as_of_col="as_of",
        published_at_col="published_at",
        order_by=("as_of",),
        columns=None,
    ),
    FeatureTableSpec(
        name="company_board_members",
        as_of_col="as_of",
        published_at_col=None,
        order_by=("as_of", "ticker", "person_registry_key", "role_title"),
        columns=(
            "as_of",
            "ticker",
            "entity_id",
            "person_registry_key",
            "full_name",
            "role_title",
            "is_commissioner",
            "is_independent",
            "linked_person_entity_id",
        ),
    ),
)

FEATURE_SPEC_BY_NAME: dict[str, FeatureTableSpec] = {
    spec.name: spec for spec in FEATURE_TABLE_SPECS
}


def _is_allowlisted(rel_posix: str) -> bool:
    for entry in PRICE_BOUNDARY_ALLOWLIST:
        if entry.endswith("/"):
            if rel_posix.startswith(entry):
                return True
        elif rel_posix == entry:
            return True
    return False


def scan_price_boundary(repo_root: Path) -> list[tuple[str, list[str]]]:
    """Scan `newscrawler/` and `scripts/` for any forbidden price/lake reference outside
    the exact 7-entry `PRICE_BOUNDARY_ALLOWLIST`. Returns sorted list of `(rel_path, hits)`."""
    root = Path(repo_root)
    violations: list[tuple[str, list[str]]] = []
    for subdir in ("newscrawler", "scripts"):
        base = root / subdir
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if "__pycache__" in path.parts:
                continue
            if path.suffix.lower() not in _SCAN_EXTENSIONS:
                continue
            rel = path.relative_to(root).as_posix()
            if _is_allowlisted(rel):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            matches = sorted({m.group(0) for m in _BOUNDARY_RE.finditer(text)})
            if matches:
                violations.append((rel, matches))
    return violations


def validate_schema_price_free(columns: Sequence[str], *, table_name: str = "") -> None:
    """Reject any schema containing price or return columns."""
    bad = [c for c in columns if _FORBIDDEN_COL_RE.search(c)]
    if bad:
        ctx = f" in table '{table_name}'" if table_name else ""
        raise ForbiddenColumnError(f"Forbidden price/return column(s){ctx}: {bad}")


def _coerce_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value[:10])
    raise TypeError(f"Cannot coerce {value!r} to date")


def _coerce_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime(value.year, value.month, value.day, 0, 0, 0, tzinfo=timezone.utc)
    elif isinstance(value, str):
        s = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
    else:
        raise TypeError(f"Cannot coerce {value!r} to datetime")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def default_cutoff_ts(trade_date: date) -> datetime:
    """End of `trade_date` in WIB (23:59:59.999999+07:00), normalized to UTC."""
    return datetime(
        trade_date.year,
        trade_date.month,
        trade_date.day,
        23,
        59,
        59,
        999999,
        tzinfo=WIB,
    ).astimezone(timezone.utc)


def filter_and_validate_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    trade_date: date,
    cutoff_ts: Optional[datetime] = None,
    strict: bool = False,
    as_of_field: Optional[str] = "as_of",
    published_at_field: Optional[str] = "published_at",
    table_name: str = "",
) -> list[dict[str, Any]]:
    """Filter/validate rows against `as_of <= trade_date` and `published_at <= cutoff_ts`.
    In strict mode, any future timestamp raises `LookaheadViolationError`.
    Also enforces that zero price or return columns appear in any row."""
    effective_cutoff = (
        _coerce_datetime(cutoff_ts) if cutoff_ts is not None else default_cutoff_ts(trade_date)
    )
    kept: list[dict[str, Any]] = []
    for row in rows:
        row_dict = dict(row)
        validate_schema_price_free(list(row_dict.keys()), table_name=table_name)

        if as_of_field and as_of_field in row_dict and row_dict[as_of_field] is not None:
            row_as_of = _coerce_date(row_dict[as_of_field])
            if row_as_of > trade_date:
                if strict:
                    raise LookaheadViolationError(
                        f"Lookahead violation in '{table_name}': {as_of_field}={row_as_of} > trade_date={trade_date}"
                    )
                continue

        if published_at_field and published_at_field in row_dict and row_dict[published_at_field] is not None:
            row_pub = _coerce_datetime(row_dict[published_at_field])
            if row_pub > effective_cutoff:
                if strict:
                    raise LookaheadViolationError(
                        f"Lookahead violation in '{table_name}': {published_at_field}={row_pub.isoformat()} > cutoff_ts={effective_cutoff.isoformat()}"
                    )
                continue

        kept.append(row_dict)
    return kept


def _normalize_cell(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, datetime):
        return _coerce_datetime(value).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    return value


def _sort_rows(rows: list[dict[str, Any]], columns: Sequence[str], order_by: Sequence[str]) -> list[dict[str, Any]]:
    sort_cols = [c for c in order_by if c in columns] + [c for c in columns if c not in order_by]

    def _key(r: dict[str, Any]) -> tuple[tuple[int, str], ...]:
        return tuple((0, "") if r.get(c) is None else (1, str(r.get(c))) for c in sort_cols)

    return sorted(rows, key=_key)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _write_table_files(
    *,
    table_name: str,
    columns: Sequence[str],
    rows: list[dict[str, Any]],
    out_dir: Path,
) -> dict[str, Any]:
    validate_schema_price_free(columns, table_name=table_name)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Normalize every cell deterministically
    norm_rows = [{col: _normalize_cell(r.get(col)) for col in columns} for r in rows]
    spec = FEATURE_SPEC_BY_NAME.get(table_name)
    order_by = spec.order_by if spec else tuple(columns)
    norm_rows = _sort_rows(norm_rows, columns, order_by)

    # Write deterministic CSV
    csv_path = out_dir / f"{table_name}.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(columns), lineterminator="\n")
        writer.writeheader()
        for r in norm_rows:
            writer.writerow({c: "" if r[c] is None else r[c] for c in columns})

    # Write deterministic Parquet via PyArrow
    pq_path = out_dir / f"{table_name}.parquet"
    if columns:
        pydict = {col: [r[col] for r in norm_rows] for col in columns}
        if not norm_rows:
            schema = pa.schema([(col, pa.string()) for col in columns])
            table = pa.Table.from_pydict(pydict, schema=schema)
        else:
            table = pa.Table.from_pydict(pydict)
    else:
        table = pa.table({})
    pq.write_table(table, pq_path, compression="snappy")

    return {
        "row_count": len(norm_rows),
        "columns": list(columns),
        "parquet_file": pq_path.name,
        "parquet_sha256": _sha256_file(pq_path),
        "csv_file": csv_path.name,
        "csv_sha256": _sha256_file(csv_path),
    }


def export_from_tables(
    tables: Mapping[str, Optional[Sequence[Mapping[str, Any]]]],
    *,
    trade_date: date,
    out_dir: Path,
    cutoff_ts: Optional[datetime] = None,
    strict: bool = False,
    read_only_verified: bool = True,
) -> dict[str, Any]:
    """Export in-memory table mapping to deterministic Parquet, CSV, and `manifest.json`.
    Tables mapped to `None` (or known optional tables omitted) are recorded in `skipped_tables`."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    effective_cutoff = (
        _coerce_datetime(cutoff_ts) if cutoff_ts is not None else default_cutoff_ts(trade_date)
    )

    exported_meta: dict[str, Any] = {}
    skipped: list[str] = []

    all_names = sorted(set(FEATURE_SPEC_BY_NAME.keys()) | set(tables.keys()))
    for name in all_names:
        raw_rows = tables.get(name)
        if raw_rows is None:
            skipped.append(name)
            continue

        spec = FEATURE_SPEC_BY_NAME.get(name)
        as_of_field = spec.as_of_col if spec else "as_of"
        pub_field = spec.published_at_col if spec else "published_at"

        filtered = filter_and_validate_rows(
            raw_rows,
            trade_date=trade_date,
            cutoff_ts=effective_cutoff,
            strict=strict,
            as_of_field=as_of_field,
            published_at_field=pub_field,
            table_name=name,
        )

        if spec and spec.columns is not None:
            columns = list(spec.columns)
        elif filtered:
            columns = list(filtered[0].keys())
        elif raw_rows:
            columns = list(raw_rows[0].keys())
        else:
            columns = []

        exported_meta[name] = _write_table_files(
            table_name=name,
            columns=columns,
            rows=filtered,
            out_dir=out_path,
        )

    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "contract": "ops88-springboard-shadow-export",
        "as_of": trade_date.isoformat(),
        "cutoff_ts": effective_cutoff.isoformat(),
        "read_only_verified": bool(read_only_verified),
        "db_writes": 0,
        "price_columns_present": False,
        "tables": exported_meta,
        "skipped_tables": sorted(skipped),
    }

    manifest_path = out_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def _ensure_readonly_session(conn) -> None:
    """Verify PostgreSQL session has `transaction_read_only = on`.
    If not already enabled and the connection is idle, switches it to read-only.
    Raises `ReadOnlyViolationError` if read-only cannot be verified."""
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        val = str(cur.fetchone()[0]).strip().lower()
    if val != "on":
        conn.rollback()
        conn.set_session(readonly=True)
        with conn.cursor() as cur:
            cur.execute("SHOW transaction_read_only")
            val = str(cur.fetchone()[0]).strip().lower()
    if val != "on":
        raise ReadOnlyViolationError(
            f"Expected transaction_read_only = on, got {val!r}"
        )


def export_from_connection(
    conn,
    *,
    trade_date: date,
    out_dir: Path,
    cutoff_ts: Optional[datetime] = None,
    strict: bool = False,
) -> dict[str, Any]:
    """Read-only export from a PostgreSQL connection to deterministic Parquet/CSV + manifest.
    Enforces `transaction_read_only = on` (0 DB writes) and gracefully skips absent tables."""
    _ensure_readonly_session(conn)
    effective_cutoff = (
        _coerce_datetime(cutoff_ts) if cutoff_ts is not None else default_cutoff_ts(trade_date)
    )

    table_data: dict[str, Optional[list[dict[str, Any]]]] = {}
    for spec in FEATURE_TABLE_SPECS:
        with conn.cursor() as cur:
            # Unqualified to_regclass finds both public tables and session-local TEMP tables
            cur.execute("SELECT to_regclass(%s)", (spec.name,))
            reg = cur.fetchone()[0]
            if reg is None:
                table_data[spec.name] = None
                continue

            if spec.columns is not None:
                col_sql = ", ".join(spec.columns)
            else:
                col_sql = "*"

            # Build strictly read-only SELECT query.
            # In non-strict mode, filter in SQL as well as in Python;
            # in strict mode, fetch all rows so Python's LookaheadViolationError catches any future row.
            where_clauses: list[str] = []
            params: list[Any] = []
            if not strict:
                if spec.as_of_col is not None:
                    where_clauses.append(f"{spec.as_of_col} <= %s")
                    params.append(trade_date)
                if spec.published_at_col is not None:
                    where_clauses.append(f"({spec.published_at_col} IS NULL OR {spec.published_at_col} <= %s)")
                    params.append(effective_cutoff)

            sql = f"SELECT {col_sql} FROM {spec.name}"
            if where_clauses:
                sql += " WHERE " + " AND ".join(where_clauses)
            if spec.order_by:
                # Only apply ORDER BY for known fixed columns to avoid failing on dynamic temp schemas
                if spec.columns is not None:
                    sql += " ORDER BY " + ", ".join(spec.order_by)

            cur.execute(sql, params)
            col_names = [desc[0] for desc in cur.description]
            validate_schema_price_free(col_names, table_name=spec.name)
            fetched = cur.fetchall()
            table_data[spec.name] = [dict(zip(col_names, row)) for row in fetched]

    return export_from_tables(
        table_data,
        trade_date=trade_date,
        out_dir=out_dir,
        cutoff_ts=effective_cutoff,
        strict=strict,
        read_only_verified=True,
    )


def _connect_readonly():
    import psycopg2

    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", "5431")),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
        options="-c default_transaction_read_only=on",
    )
    conn.set_session(readonly=True)
    return conn


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="OPS-88 one-way read-only shadow feature exporter for Stock Signal 2.0"
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        required=True,
        help="Trade date cutoff YYYY-MM-DD (strictly exports rows with as_of <= trade_date)",
    )
    parser.add_argument(
        "--cutoff-ts",
        type=str,
        default=None,
        help="Optional ISO-8601 timestamp cutoff (defaults to 23:59:59.999999+07:00 on --as-of)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output directory for deterministic Parquet, CSV, and manifest.json",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Raise LookaheadViolationError if any table contains rows after --as-of / --cutoff-ts",
    )
    args = parser.parse_args(argv)
    cutoff = _coerce_datetime(args.cutoff_ts) if args.cutoff_ts else None

    conn = _connect_readonly()
    try:
        manifest = export_from_connection(
            conn,
            trade_date=args.as_of,
            out_dir=args.out,
            cutoff_ts=cutoff,
            strict=args.strict,
        )
    except Exception:
        logger.exception("springboard shadow feature export failed")
        return 1
    finally:
        conn.close()

    exported_summary = ", ".join(
        f"{k}={v['row_count']}" for k, v in sorted(manifest["tables"].items())
    )
    print(
        f"springboard_export [read_only] as_of={manifest['as_of']} "
        f"exported=({exported_summary}) skipped={manifest['skipped_tables']} "
        f"db_writes={manifest['db_writes']} out={args.out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
