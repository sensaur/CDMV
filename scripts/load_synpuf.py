#!/usr/bin/env python3
"""Load extracted SynPUF OMOP CSVs into a Postgres CDM schema via psql \\copy.

Defaults: database ohdsi, schema trn, data dir data/cmsdesynpuf100k/.
Maps each *.csv filename stem to a table in the target schema (person.csv → trn.person).

SynPUF CSV headers often differ from the full CDM 5.3 table (extra/missing columns
or different order). This script reads each CSV header, intersects with
information_schema columns for the target table, and runs:

  \\copy trn.table (col1, col2, ...) FROM 'file.csv' CSV HEADER

using only matching columns in CSV order. CSV-only columns are skipped (via a
temp staging table when needed); table-only columns stay NULL.

Logs to stdout and appends the same lines to logs/load_synpuf_YYYYMMDD_HHMMSS.log.
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

DEFAULT_DB = "ohdsi"
DEFAULT_SCHEMA = "trn"
DEFAULT_DATA_DIR = "data/cmsdesynpuf100k"

# CDM_PERSON5.3.1 / observation_period5.3.1 → strip trailing version suffix.
_VERSION_SUFFIX = re.compile(r"\d+\.\d+(?:\.\d+)?$", re.IGNORECASE)
_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Load SynPUF *.csv files into Postgres CDM schema via psql \\copy."
    )
    p.add_argument(
        "--dbname",
        default=DEFAULT_DB,
        help=f"Postgres database name (default: {DEFAULT_DB})",
    )
    p.add_argument(
        "--schema",
        default=DEFAULT_SCHEMA,
        help=f"Target schema (default: {DEFAULT_SCHEMA})",
    )
    p.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help=f"Directory with extracted *.csv (default: <repo>/{DEFAULT_DATA_DIR})",
    )
    p.add_argument(
        "--truncate",
        action="store_true",
        help="TRUNCATE each target table before \\copy (idempotent reload)",
    )
    p.add_argument(
        "--tables",
        default=None,
        help=(
            "Comma-separated table names to load (default: all CSVs with a matching "
            "table). Example: --tables condition_occurrence,drug_era"
        ),
    )
    p.add_argument(
        "--fail-fast",
        action="store_true",
        help="Stop on first table failure (default: continue and summarize)",
    )
    p.add_argument(
        "--log-dir",
        type=Path,
        default=None,
        help="Directory for load logs (default: <repo>/logs)",
    )
    return p.parse_args(argv)


class TeeLogger:
    """Write the same line to stdout and a log file."""

    def __init__(self, log_path: Path) -> None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self.path = log_path
        self._fh = open(log_path, "a", encoding="utf-8")

    def close(self) -> None:
        self._fh.close()

    def log(self, msg: str = "", *, err: bool = False) -> None:
        stream = sys.stderr if err else sys.stdout
        print(msg, file=stream, flush=True)
        self._fh.write(msg + "\n")
        self._fh.flush()


def sql_literal(path: Path) -> str:
    """Single-quoted path for psql, escaping embedded quotes."""
    return "'" + str(path).replace("'", "''") + "'"


def sql_ident(name: str) -> str:
    """Quote a SQL identifier if needed; CDM names are plain lowercase."""
    lower = name.lower()
    if _IDENT.match(lower):
        return lower
    return '"' + name.replace('"', '""') + '"'


def qualify(schema: str, table: str) -> str:
    return f"{sql_ident(schema)}.{sql_ident(table)}"


def run_psql(
    dbname: str,
    sql: str,
    *,
    tuples_only: bool = False,
) -> subprocess.CompletedProcess[str]:
    cmd = ["psql", "-d", dbname, "-v", "ON_ERROR_STOP=1"]
    if tuples_only:
        cmd.extend(["-t", "-A"])
    cmd.extend(["-c", sql])
    return subprocess.run(
        cmd,
        check=False,
        capture_output=True,
        text=True,
    )


def list_schema_tables(dbname: str, schema: str) -> set[str]:
    sql = (
        "SELECT table_name FROM information_schema.tables "
        f"WHERE table_schema = '{schema}' AND table_type = 'BASE TABLE';"
    )
    proc = run_psql(dbname, sql, tuples_only=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Could not list tables in {schema}: {err}")
    return {line.strip().lower() for line in proc.stdout.splitlines() if line.strip()}


def list_table_columns(dbname: str, schema: str, table: str) -> list[str]:
    """Return column names for schema.table in ordinal order (lowercase)."""
    return list(list_table_column_types(dbname, schema, table).keys())


def list_table_column_types(dbname: str, schema: str, table: str) -> dict[str, str]:
    """Return {column_name: format_type} for schema.table in ordinal order."""
    sql = (
        "SELECT a.attname, pg_catalog.format_type(a.atttypid, a.atttypmod) "
        "FROM pg_catalog.pg_attribute a "
        "JOIN pg_catalog.pg_class c ON c.oid = a.attrelid "
        "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
        f"WHERE n.nspname = '{schema}' AND c.relname = '{table}' "
        "AND a.attnum > 0 AND NOT a.attisdropped "
        "ORDER BY a.attnum;"
    )
    proc = run_psql(dbname, sql, tuples_only=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Could not list columns for {schema}.{table}: {err}")
    result: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        # tuples-only aligned: attname|format_type
        if "|" not in line:
            continue
        name, typ = line.split("|", 1)
        result[name.strip().lower()] = typ.strip()
    if not result:
        raise RuntimeError(f"No columns found for {schema}.{table}")
    return result


def read_csv_header(csv_path: Path) -> list[str]:
    """Read the first row of a CSV as column names (lowercase, stripped)."""
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        try:
            row = next(reader)
        except StopIteration as exc:
            raise RuntimeError(f"Empty CSV: {csv_path}") from exc
    cols = [c.strip().lower() for c in row]
    if not cols or all(c == "" for c in cols):
        raise RuntimeError(f"CSV has empty header: {csv_path}")
    # Detect duplicates (would break COPY column lists / temp DDL).
    seen: set[str] = set()
    dupes: list[str] = []
    for c in cols:
        if c in seen and c not in dupes:
            dupes.append(c)
        seen.add(c)
    if dupes:
        raise RuntimeError(f"Duplicate CSV header columns in {csv_path.name}: {dupes}")
    return cols


def map_columns(
    csv_cols: list[str], table_cols: list[str]
) -> tuple[list[str], list[str], list[str]]:
    """Intersect CSV header with table columns.

    Returns (matched_in_csv_order, skipped_csv_cols, null_table_cols).
    """
    table_set = set(table_cols)
    csv_set = set(csv_cols)
    matched = [c for c in csv_cols if c in table_set]
    skipped = [c for c in csv_cols if c not in table_set]
    nulls = [c for c in table_cols if c not in csv_set]
    return matched, skipped, nulls


def stem_candidates(stem: str) -> list[str]:
    """Produce candidate table names from a CSV stem (handles CDM_* / versioned 1k names)."""
    raw = stem.strip()
    lower = raw.lower()
    cands: list[str] = [lower]
    no_cdm = lower[4:] if lower.startswith("cdm_") else lower
    if no_cdm not in cands:
        cands.append(no_cdm)
    stripped = _VERSION_SUFFIX.sub("", no_cdm)
    if stripped and stripped not in cands:
        cands.append(stripped)
    # Drop trailing underscore left by version strip (rare).
    stripped2 = stripped.rstrip("_")
    if stripped2 and stripped2 not in cands:
        cands.append(stripped2)
    return cands


def resolve_table(stem: str, tables: set[str]) -> str | None:
    for cand in stem_candidates(stem):
        if cand in tables:
            return cand
    return None


def table_row_count(dbname: str, schema: str, table: str) -> int | None:
    q = qualify(schema, table)
    proc = run_psql(dbname, f"SELECT COUNT(*) FROM {q};", tuples_only=True)
    if proc.returncode != 0:
        return None
    text = proc.stdout.strip()
    try:
        return int(text)
    except ValueError:
        return None


def parse_copy_rows(stdout: str, stderr: str) -> int | None:
    """Parse COPY N from psql output (may appear on stdout or stderr)."""
    blob = (stdout or "") + "\n" + (stderr or "")
    m = re.search(r"COPY\s+(\d+)", blob, re.IGNORECASE)
    if m:
        return int(m.group(1))
    return None


def truncate_table(dbname: str, schema: str, table: str) -> None:
    q = qualify(schema, table)
    proc = run_psql(dbname, f"TRUNCATE TABLE {q};")
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(err)


def column_list_sql(cols: list[str]) -> str:
    return ", ".join(sql_ident(c) for c in cols)


def copy_csv_mapped(
    dbname: str,
    schema: str,
    table: str,
    csv_path: Path,
    csv_cols: list[str],
    matched: list[str],
    skipped: list[str],
    col_types: dict[str, str],
) -> tuple[int, str]:
    """\\copy matching columns only. Stage via temp table if CSV has extras.

    Returns (exit_code, combined_output).
    """
    if not matched:
        raise RuntimeError(
            f"No overlapping columns between {csv_path.name} and {schema}.{table}"
        )

    q = qualify(schema, table)
    cols_sql = column_list_sql(matched)
    path_sql = sql_literal(csv_path)

    if not skipped:
        # HEADER is discarded; column list maps CSV fields positionally in file order.
        sql = f"\\copy {q} ({cols_sql}) FROM {path_sql} CSV HEADER"
        proc = run_psql(dbname, sql)
        out = ((proc.stdout or "") + (proc.stderr or "")).strip()
        return proc.returncode, out

    # Extra CSV columns: stage with target types for matched cols (+ text for
    # CSV-only), \\copy into staging, then INSERT overlapping columns.
    staging = f"_synpuf_load_{table}"
    staging_q = sql_ident(staging)
    def_parts: list[str] = []
    for c in csv_cols:
        if c in col_types:
            def_parts.append(f"{sql_ident(c)} {col_types[c]}")
        else:
            def_parts.append(f"{sql_ident(c)} text")
    col_defs = ", ".join(def_parts)
    insert_cols = column_list_sql(matched)
    select_cols = ", ".join(sql_ident(c) for c in matched)

    script = f"""
DROP TABLE IF EXISTS {staging_q};
CREATE TEMP TABLE {staging_q} ({col_defs});
\\copy {staging_q} ({column_list_sql(csv_cols)}) FROM {path_sql} CSV HEADER
INSERT INTO {q} ({insert_cols}) SELECT {select_cols} FROM {staging_q};
DROP TABLE IF EXISTS {staging_q};
"""
    proc = subprocess.run(
        ["psql", "-d", dbname, "-v", "ON_ERROR_STOP=1", "-f", "-"],
        input=script,
        check=False,
        capture_output=True,
        text=True,
    )
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return proc.returncode, out


def discover_csvs(data_dir: Path) -> list[Path]:
    """Plain *.csv only (not .csv.gz / .csv.bz2)."""
    files = sorted(
        p for p in data_dir.iterdir() if p.is_file() and p.suffix.lower() == ".csv"
    )
    return files


def parse_tables_filter(raw: str | None) -> set[str] | None:
    if raw is None or not raw.strip():
        return None
    names = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return names or None


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = repo_root()
    data_dir = (args.data_dir or (root / DEFAULT_DATA_DIR)).resolve()
    log_dir = (args.log_dir or (root / "logs")).resolve()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = log_dir / f"load_synpuf_{stamp}.log"
    tables_filter = parse_tables_filter(args.tables)

    if shutil.which("psql") is None:
        print("psql not found on PATH; install PostgreSQL client tools.", file=sys.stderr)
        return 1

    if not data_dir.is_dir():
        print(f"Data directory not found: {data_dir}", file=sys.stderr)
        return 1

    logger = TeeLogger(log_path)
    try:
        logger.log(f"=== SynPUF load {stamp} ===")
        logger.log(f"Database: {args.dbname}")
        logger.log(f"Schema:   {args.schema}")
        logger.log(f"Data dir: {data_dir}")
        logger.log(f"Truncate: {args.truncate}")
        logger.log(f"Tables:   {', '.join(sorted(tables_filter)) if tables_filter else '(all)'}")
        logger.log(f"Fail-fast:{args.fail_fast}")
        logger.log(f"Log file: {log_path}")
        logger.log("")

        try:
            tables = list_schema_tables(args.dbname, args.schema)
        except RuntimeError as exc:
            logger.log(f"FATAL: {exc}", err=True)
            return 1

        if not tables:
            logger.log(f"FATAL: no tables found in schema {args.schema}", err=True)
            return 1

        if tables_filter:
            unknown = sorted(tables_filter - tables)
            if unknown:
                logger.log(
                    f"FATAL: --tables names not in schema {args.schema}: {', '.join(unknown)}",
                    err=True,
                )
                return 1

        csvs = discover_csvs(data_dir)
        if not csvs:
            logger.log(f"No *.csv files in {data_dir}", err=True)
            return 1

        logger.log(f"Found {len(csvs)} CSV file(s); schema has {len(tables)} table(s).")
        logger.log("")

        loaded = 0
        skipped = 0
        failed = 0
        results: list[str] = []
        filter_seen: set[str] = set()

        for csv_path in csvs:
            stem = csv_path.stem
            table = resolve_table(stem, tables)
            if table is None:
                if tables_filter is None:
                    skipped += 1
                    msg = f"SKIP  {csv_path.name}: no matching table for stem '{stem}'"
                    logger.log(msg)
                    results.append(msg)
                continue

            if tables_filter is not None and table not in tables_filter:
                continue
            filter_seen.add(table)

            qname = qualify(args.schema, table)
            logger.log(f"--- START {csv_path.name} → {qname} ---")
            t0 = datetime.now()

            try:
                csv_cols = read_csv_header(csv_path)
                col_types = list_table_column_types(args.dbname, args.schema, table)
                table_cols = list(col_types.keys())
                matched, skipped_csv, null_table = map_columns(csv_cols, table_cols)

                logger.log(
                    f"  columns: CSV={len(csv_cols)} table={len(table_cols)} "
                    f"matched={len(matched)}"
                )
                if skipped_csv:
                    logger.log(f"  skipped CSV columns (not in table): {', '.join(skipped_csv)}")
                else:
                    logger.log("  skipped CSV columns (not in table): (none)")
                if null_table:
                    logger.log(
                        f"  table columns left NULL (not in CSV): {', '.join(null_table)}"
                    )
                else:
                    logger.log("  table columns left NULL (not in CSV): (none)")
                logger.log(f"  \\copy column list ({len(matched)}): {', '.join(matched)}")

                before = table_row_count(args.dbname, args.schema, table)
                if before is not None:
                    logger.log(f"  rows before: {before}")
                if before and before > 0 and not args.truncate:
                    logger.log(
                        f"  WARN: {qname} is non-empty ({before} rows); "
                        "loading will APPEND. Pass --truncate for a clean reload.",
                        err=True,
                    )

                if args.truncate:
                    logger.log(f"  truncating {qname} ...")
                    truncate_table(args.dbname, args.schema, table)

                rc, copy_out = copy_csv_mapped(
                    args.dbname,
                    args.schema,
                    table,
                    csv_path,
                    csv_cols,
                    matched,
                    skipped_csv,
                    col_types,
                )
                if copy_out:
                    logger.log(f"  psql: {copy_out}")

                if rc != 0:
                    raise RuntimeError(copy_out or f"psql exit {rc}")

                copy_n = parse_copy_rows(copy_out, "")
                after = table_row_count(args.dbname, args.schema, table)
                t1 = datetime.now()
                elapsed = (t1 - t0).total_seconds()

                count_bits = []
                if copy_n is not None:
                    count_bits.append(f"COPY {copy_n}")
                if after is not None:
                    count_bits.append(f"COUNT(*)={after}")
                counts = ", ".join(count_bits) if count_bits else "row count n/a"

                ok_msg = (
                    f"OK    {csv_path.name} → {qname} ({counts}) "
                    f"[{elapsed:.1f}s]"
                )
                logger.log(f"--- END   {csv_path.name} SUCCESS ---")
                logger.log(ok_msg)
                results.append(ok_msg)
                loaded += 1
            except Exception as exc:
                t1 = datetime.now()
                elapsed = (t1 - t0).total_seconds()
                err_text = str(exc).strip() or repr(exc)
                fail_msg = (
                    f"FAIL  {csv_path.name} → {qname} [{elapsed:.1f}s]: {err_text}"
                )
                logger.log(f"--- END   {csv_path.name} FAILURE ---", err=True)
                logger.log(fail_msg, err=True)
                results.append(fail_msg)
                failed += 1
                if args.fail_fast:
                    logger.log("Fail-fast: stopping after first error.", err=True)
                    break

            logger.log("")

        if tables_filter is not None:
            missing_csv = sorted(tables_filter - filter_seen)
            for name in missing_csv:
                skipped += 1
                msg = f"SKIP  (no CSV for --tables entry '{name}' in {data_dir})"
                logger.log(msg)
                results.append(msg)

        logger.log("=== Summary ===")
        logger.log(f"Loaded:  {loaded}")
        logger.log(f"Skipped: {skipped}")
        logger.log(f"Failed:  {failed}")
        for line in results:
            logger.log(f"  {line}")
        logger.log(f"Log file: {log_path}")

        return 1 if failed else 0
    finally:
        logger.close()


if __name__ == "__main__":
    raise SystemExit(main())
