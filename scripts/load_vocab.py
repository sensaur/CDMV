#!/usr/bin/env python3
"""Load Athena vocabulary TSV dumps into a Postgres CDM schema via psql \\copy.

Athena ships files named *.csv that are tab-delimited (CONCEPT.csv, …).
Defaults: database ohdsi, schema trn, data dir data/vocab/.

Mapped files (stem → table):
  CONCEPT, CONCEPT_RELATIONSHIP, CONCEPT_ANCESTOR, CONCEPT_CLASS,
  CONCEPT_SYNONYM, DOMAIN, RELATIONSHIP, VOCABULARY, DRUG_STRENGTH

Unmapped Athena extras (CONCEPT_CPT4, *_METADATA, PACK_CONTENT, …) are SKIP'd.

drug_strength is often already filled from SynPUF clinical CSV. By default this
script loads Athena DRUG_STRENGTH.csv only when trn.drug_strength is empty;
if non-empty it SKIPs with a clear log note unless --truncate-vocab or
--force-drug-strength is passed.

Copy options (Athena-standard):
  \\copy … WITH (FORMAT csv, DELIMITER E'\\t', HEADER true, QUOTE E'\\b')

Logs to stdout and appends the same lines to logs/load_vocab_YYYYMMDD_HHMMSS.log.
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
DEFAULT_DATA_DIR = "data/vocab"

# Explicit Athena filename stem (case-insensitive) → CDM table.
VOCAB_FILE_MAP: dict[str, str] = {
    "concept": "concept",
    "concept_relationship": "concept_relationship",
    "concept_ancestor": "concept_ancestor",
    "concept_class": "concept_class",
    "concept_synonym": "concept_synonym",
    "domain": "domain",
    "relationship": "relationship",
    "vocabulary": "vocabulary",
    "drug_strength": "drug_strength",
}

# Prefer loading smaller reference tables before the multi-GB ones.
LOAD_ORDER: list[str] = [
    "domain",
    "vocabulary",
    "concept_class",
    "relationship",
    "concept",
    "concept_synonym",
    "drug_strength",
    "concept_relationship",
    "concept_ancestor",
]

_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Load Athena vocabulary *.csv (tab-delimited) into Postgres CDM "
            "schema via psql \\copy."
        )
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
        help=f"Directory with Athena dumps (default: <repo>/{DEFAULT_DATA_DIR})",
    )
    p.add_argument(
        "--truncate",
        action="store_true",
        help=(
            "TRUNCATE each target vocab table before \\copy "
            "(does NOT truncate drug_strength unless --truncate-vocab / "
            "--force-drug-strength)"
        ),
    )
    p.add_argument(
        "--truncate-vocab",
        action="store_true",
        help=(
            "Allow TRUNCATE + reload of drug_strength from Athena "
            "(overrides the non-empty SynPUF guard). Implies truncate for "
            "drug_strength when that file is loaded."
        ),
    )
    p.add_argument(
        "--force-drug-strength",
        action="store_true",
        help=(
            "Load Athena DRUG_STRENGTH even when the table is non-empty "
            "(APPEND unless --truncate / --truncate-vocab)."
        ),
    )
    p.add_argument(
        "--tables",
        default=None,
        help=(
            "Comma-separated table names to load (default: all mapped Athena "
            "files). Example: --tables concept,vocabulary,domain"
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
        if not line or "|" not in line:
            continue
        name, typ = line.split("|", 1)
        result[name.strip().lower()] = typ.strip()
    if not result:
        raise RuntimeError(f"No columns found for {schema}.{table}")
    return result


def read_tsv_header(path: Path) -> list[str]:
    """Read the first row of an Athena TSV as column names (lowercase)."""
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh, delimiter="\t")
        try:
            row = next(reader)
        except StopIteration as exc:
            raise RuntimeError(f"Empty file: {path}") from exc
    cols = [c.strip().lower() for c in row]
    if not cols or all(c == "" for c in cols):
        raise RuntimeError(f"File has empty header: {path}")
    seen: set[str] = set()
    dupes: list[str] = []
    for c in cols:
        if c in seen and c not in dupes:
            dupes.append(c)
        seen.add(c)
    if dupes:
        raise RuntimeError(f"Duplicate header columns in {path.name}: {dupes}")
    return cols


def map_columns(
    file_cols: list[str], table_cols: list[str]
) -> tuple[list[str], list[str], list[str]]:
    """Intersect file header with table columns.

    Returns (matched_in_file_order, skipped_file_cols, null_table_cols).
    """
    table_set = set(table_cols)
    file_set = set(file_cols)
    matched = [c for c in file_cols if c in table_set]
    skipped = [c for c in file_cols if c not in table_set]
    nulls = [c for c in table_cols if c not in file_set]
    return matched, skipped, nulls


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


def athena_copy_options() -> str:
    # QUOTE E'\b' avoids treating " inside concept_name as CSV quotes (Athena
    # dumps are unquoted TSV; names may contain literal double-quotes).
    return "WITH (FORMAT csv, DELIMITER E'\\t', HEADER true, QUOTE E'\\b')"


def copy_tsv_mapped(
    dbname: str,
    schema: str,
    table: str,
    file_path: Path,
    file_cols: list[str],
    matched: list[str],
    skipped: list[str],
    col_types: dict[str, str],
) -> tuple[int, str]:
    """\\copy matching columns with Athena TSV options.

    Returns (exit_code, combined_output).
    """
    if not matched:
        raise RuntimeError(
            f"No overlapping columns between {file_path.name} and {schema}.{table}"
        )

    q = qualify(schema, table)
    cols_sql = column_list_sql(matched)
    path_sql = sql_literal(file_path)
    opts = athena_copy_options()

    if not skipped:
        sql = f"\\copy {q} ({cols_sql}) FROM {path_sql} {opts}"
        proc = run_psql(dbname, sql)
        out = ((proc.stdout or "") + (proc.stderr or "")).strip()
        return proc.returncode, out

    # Extra file columns: stage → INSERT overlapping columns only.
    staging = f"_vocab_load_{table}"
    staging_q = sql_ident(staging)
    def_parts: list[str] = []
    for c in file_cols:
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
\\copy {staging_q} ({column_list_sql(file_cols)}) FROM {path_sql} {opts}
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


def discover_vocab_files(data_dir: Path) -> list[Path]:
    """Plain *.csv only (Athena naming); ignore .gz / helpers."""
    files = sorted(
        p for p in data_dir.iterdir() if p.is_file() and p.suffix.lower() == ".csv"
    )
    return files


def resolve_vocab_table(stem: str) -> str | None:
    return VOCAB_FILE_MAP.get(stem.strip().lower())


def parse_tables_filter(raw: str | None) -> set[str] | None:
    if raw is None or not raw.strip():
        return None
    names = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return names or None


def sort_key_for_file(path: Path) -> tuple[int, str]:
    table = resolve_vocab_table(path.stem)
    if table is None:
        return (len(LOAD_ORDER) + 1, path.name.lower())
    try:
        return (LOAD_ORDER.index(table), path.name.lower())
    except ValueError:
        return (len(LOAD_ORDER), path.name.lower())


def should_skip_drug_strength(
    before: int | None,
    *,
    truncate_vocab: bool,
    force_drug_strength: bool,
) -> tuple[bool, str]:
    """Return (skip?, reason). Empty table → load; non-empty → skip unless override."""
    if truncate_vocab or force_drug_strength:
        return False, ""
    if before is None:
        # Cannot verify; be conservative and skip with note.
        return (
            True,
            "SKIP  drug_strength: could not COUNT(*) existing rows; "
            "refusing Athena load (pass --truncate-vocab or --force-drug-strength "
            "to override). SynPUF clinical CSV may already populate this table.",
        )
    if before > 0:
        return (
            True,
            f"SKIP  drug_strength: table already has {before} rows "
            "(likely SynPUF clinical CSV). Athena DRUG_STRENGTH.csv not loaded. "
            "Pass --truncate-vocab to TRUNCATE+reload from Athena, or "
            "--force-drug-strength to APPEND Athena rows.",
        )
    return False, ""


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = repo_root()
    data_dir = (args.data_dir or (root / DEFAULT_DATA_DIR)).resolve()
    log_dir = (args.log_dir or (root / "logs")).resolve()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = log_dir / f"load_vocab_{stamp}.log"
    tables_filter = parse_tables_filter(args.tables)

    if shutil.which("psql") is None:
        print("psql not found on PATH; install PostgreSQL client tools.", file=sys.stderr)
        return 1

    if not data_dir.is_dir():
        print(f"Data directory not found: {data_dir}", file=sys.stderr)
        return 1

    logger = TeeLogger(log_path)
    try:
        logger.log(f"=== Athena vocab load {stamp} ===")
        logger.log(f"Database: {args.dbname}")
        logger.log(f"Schema:   {args.schema}")
        logger.log(f"Data dir: {data_dir}")
        logger.log(f"Truncate: {args.truncate}")
        logger.log(f"Truncate-vocab (incl. drug_strength): {args.truncate_vocab}")
        logger.log(f"Force drug_strength: {args.force_drug_strength}")
        logger.log(
            f"Tables:   {', '.join(sorted(tables_filter)) if tables_filter else '(all mapped)'}"
        )
        logger.log(f"Fail-fast:{args.fail_fast}")
        logger.log(f"Log file: {log_path}")
        logger.log(
            "Copy opts: FORMAT csv, DELIMITER tab, HEADER true, QUOTE backspace"
        )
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
                    f"FATAL: --tables names not in schema {args.schema}: "
                    f"{', '.join(unknown)}",
                    err=True,
                )
                return 1
            not_vocab = sorted(tables_filter - set(VOCAB_FILE_MAP.values()))
            if not_vocab:
                logger.log(
                    f"FATAL: --tables includes non-vocab tables: {', '.join(not_vocab)}",
                    err=True,
                )
                return 1

        all_files = discover_vocab_files(data_dir)
        if not all_files:
            logger.log(f"No *.csv files in {data_dir}", err=True)
            return 1

        mapped: list[tuple[Path, str]] = []
        unmapped: list[Path] = []
        for path in all_files:
            table = resolve_vocab_table(path.stem)
            if table is None:
                unmapped.append(path)
                continue
            if table not in tables:
                unmapped.append(path)
                logger.log(
                    f"WARN: {path.name} maps to {table} but table missing in "
                    f"schema {args.schema}",
                    err=True,
                )
                continue
            if tables_filter is not None and table not in tables_filter:
                continue
            mapped.append((path, table))

        mapped.sort(key=lambda pair: sort_key_for_file(pair[0]))

        logger.log(
            f"Found {len(all_files)} CSV file(s); "
            f"{len(mapped)} mapped for load; "
            f"schema has {len(tables)} table(s)."
        )
        for path in unmapped:
            stem = path.stem.lower()
            if stem in VOCAB_FILE_MAP:
                continue  # already warned (missing table)
            logger.log(
                f"SKIP  {path.name}: not a standard CDM vocab table "
                f"(stem '{path.stem}')"
            )
        logger.log("")

        loaded = 0
        skipped = 0
        failed = 0
        results: list[str] = []
        filter_seen: set[str] = set()

        for file_path, table in mapped:
            filter_seen.add(table)
            qname = qualify(args.schema, table)
            logger.log(f"--- START {file_path.name} → {qname} ---")
            t0 = datetime.now()

            try:
                before = table_row_count(args.dbname, args.schema, table)
                if before is not None:
                    logger.log(f"  rows before: {before}")

                if table == "drug_strength":
                    skip, reason = should_skip_drug_strength(
                        before,
                        truncate_vocab=args.truncate_vocab,
                        force_drug_strength=args.force_drug_strength,
                    )
                    if skip:
                        logger.log(reason, err=True)
                        results.append(reason)
                        skipped += 1
                        logger.log(f"--- END   {file_path.name} SKIPPED ---")
                        logger.log("")
                        continue

                file_cols = read_tsv_header(file_path)
                col_types = list_table_column_types(
                    args.dbname, args.schema, table
                )
                table_cols = list(col_types.keys())
                matched, skipped_file, null_table = map_columns(file_cols, table_cols)

                logger.log(
                    f"  columns: file={len(file_cols)} table={len(table_cols)} "
                    f"matched={len(matched)}"
                )
                if skipped_file:
                    logger.log(
                        f"  skipped file columns (not in table): "
                        f"{', '.join(skipped_file)}"
                    )
                else:
                    logger.log("  skipped file columns (not in table): (none)")
                if null_table:
                    logger.log(
                        f"  table columns left NULL (not in file): "
                        f"{', '.join(null_table)}"
                    )
                else:
                    logger.log("  table columns left NULL (not in file): (none)")
                logger.log(f"  \\copy column list ({len(matched)}): {', '.join(matched)}")

                do_truncate = False
                if table == "drug_strength":
                    if args.truncate_vocab:
                        do_truncate = True
                    elif args.truncate and args.force_drug_strength:
                        do_truncate = True
                    elif args.truncate and not args.force_drug_strength:
                        logger.log(
                            "  NOTE: --truncate ignored for drug_strength "
                            "(pass --truncate-vocab, or --truncate with "
                            "--force-drug-strength)",
                            err=True,
                        )
                elif args.truncate or args.truncate_vocab:
                    do_truncate = True

                if before and before > 0 and not do_truncate:
                    logger.log(
                        f"  WARN: {qname} is non-empty ({before} rows); "
                        "loading will APPEND. Pass --truncate for a clean reload.",
                        err=True,
                    )

                if do_truncate:
                    logger.log(f"  truncating {qname} ...")
                    truncate_table(args.dbname, args.schema, table)

                rc, copy_out = copy_tsv_mapped(
                    args.dbname,
                    args.schema,
                    table,
                    file_path,
                    file_cols,
                    matched,
                    skipped_file,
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
                    f"OK    {file_path.name} → {qname} ({counts}) "
                    f"[{elapsed:.1f}s]"
                )
                logger.log(f"--- END   {file_path.name} SUCCESS ---")
                logger.log(ok_msg)
                results.append(ok_msg)
                loaded += 1
            except Exception as exc:
                t1 = datetime.now()
                elapsed = (t1 - t0).total_seconds()
                err_text = str(exc).strip() or repr(exc)
                fail_msg = (
                    f"FAIL  {file_path.name} → {qname} [{elapsed:.1f}s]: {err_text}"
                )
                logger.log(f"--- END   {file_path.name} FAILURE ---", err=True)
                logger.log(fail_msg, err=True)
                results.append(fail_msg)
                failed += 1
                if args.fail_fast:
                    logger.log("Fail-fast: stopping after first error.", err=True)
                    break

            logger.log("")

        # Count unmapped extras as skipped in summary when not filtered.
        if tables_filter is None:
            for path in unmapped:
                if resolve_vocab_table(path.stem) is None:
                    skipped += 1
                    results.append(
                        f"SKIP  {path.name}: not a standard CDM vocab table"
                    )

        if tables_filter is not None:
            missing = sorted(tables_filter - filter_seen)
            for name in missing:
                skipped += 1
                msg = f"SKIP  (no Athena file for --tables entry '{name}' in {data_dir})"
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
