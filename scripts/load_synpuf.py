#!/usr/bin/env python3
"""Load extracted SynPUF OMOP CSVs into a Postgres CDM schema via psql \\copy.

Defaults: database ohdsi, schema trn, data dir data/cmsdesynpuf100k/.
Maps each *.csv filename stem to a table in the target schema (person.csv → trn.person).
Skips CSVs with no matching table (documented in the log). Prefer psql (no extra deps).

Logs to stdout and appends the same lines to logs/load_synpuf_YYYYMMDD_HHMMSS.log.
"""

from __future__ import annotations

import argparse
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


def qualify(schema: str, table: str) -> str:
    return f"{schema}.{table}"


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


def copy_csv(dbname: str, schema: str, table: str, csv_path: Path) -> tuple[int, str]:
    """Run \\copy ... CSV HEADER. Returns (exit_code, combined_output)."""
    q = qualify(schema, table)
    # \copy is a psql meta-command; path is client-side.
    sql = f"\\copy {q} FROM {sql_literal(csv_path)} CSV HEADER"
    proc = run_psql(dbname, sql)
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return proc.returncode, out


def discover_csvs(data_dir: Path) -> list[Path]:
    """Plain *.csv only (not .csv.gz / .csv.bz2)."""
    files = sorted(
        p for p in data_dir.iterdir() if p.is_file() and p.suffix.lower() == ".csv"
    )
    return files


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = repo_root()
    data_dir = (args.data_dir or (root / DEFAULT_DATA_DIR)).resolve()
    log_dir = (args.log_dir or (root / "logs")).resolve()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = log_dir / f"load_synpuf_{stamp}.log"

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

        for csv_path in csvs:
            stem = csv_path.stem
            table = resolve_table(stem, tables)
            if table is None:
                skipped += 1
                msg = f"SKIP  {csv_path.name}: no matching table for stem '{stem}'"
                logger.log(msg)
                results.append(msg)
                continue

            qname = qualify(args.schema, table)
            logger.log(f"--- START {csv_path.name} → {qname} ---")
            t0 = datetime.now()

            try:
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

                rc, copy_out = copy_csv(args.dbname, args.schema, table, csv_path)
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
