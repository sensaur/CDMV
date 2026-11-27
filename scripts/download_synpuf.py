#!/usr/bin/env python3
"""Download CMS DeSynPUF OMOP CSV archives into the repo data/ tree.

Default source: https://synpuf-omop.s3.amazonaws.com/cmsdesynpuf100k/
Optional small set: --dataset cmsdesynpuf1k

Discovers compressed CSV objects under the prefix (.csv.gz and/or .csv.bz2).
Idempotent: skips existing files unless --force. Optional --extract decompresses.

Uses curl when available (reliable TLS on macOS), else urllib.
"""

from __future__ import annotations

import argparse
import gzip
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

BUCKET_BASE = "https://synpuf-omop.s3.amazonaws.com"
DATASETS = ("cmsdesynpuf1k", "cmsdesynpuf100k")
S3_NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}

# Skip alternate CDM version snapshots when a base or preferred file exists.
VERSIONED_SKIP = re.compile(
    r"CDM_[A-Z_]+(?P<ver>\d+\.\d+(?:\.\d+)?)\.csv\.(?:gz|bz2)$",
    re.IGNORECASE,
)

# Known 100k .csv.gz names (fallback if listing fails).
KNOWN_GZ_TABLES = (
    "care_site",
    "condition_era",
    "condition_occurrence",
    "death",
    "device_exposure",
    "drug_era",
    "drug_exposure",
    "drug_strength",
    "location",
    "measurement",
    "observation",
    "observation_period",
    "payer_plan_period",
    "person",
    "procedure_occurrence",
    "provider",
    "visit_occurrence",
)


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def have_curl() -> bool:
    return shutil.which("curl") is not None


def fetch_bytes(url: str, timeout: int = 120) -> bytes:
    """GET url → bytes (curl preferred for TLS on stock macOS Python)."""
    if have_curl():
        proc = subprocess.run(
            ["curl", "-fsSL", "--max-time", str(timeout), url],
            check=False,
            capture_output=True,
        )
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip() or f"exit {proc.returncode}"
            raise RuntimeError(f"curl failed for {url}: {err}")
        return proc.stdout
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.read()


def list_keys(dataset: str) -> list[str]:
    """List object keys under dataset/ via S3 ListBucket (v1 XML)."""
    url = f"{BUCKET_BASE}/?prefix={dataset}/&delimiter=/"
    body = fetch_bytes(url, timeout=60)
    root = ET.fromstring(body)
    keys: list[str] = []
    for contents in root.findall("s3:Contents", S3_NS):
        key_el = contents.find("s3:Key", S3_NS)
        if key_el is not None and key_el.text:
            keys.append(key_el.text)
    return keys


def is_compressed_csv(key: str, dataset: str) -> bool:
    name = key[len(dataset) + 1 :] if key.startswith(dataset + "/") else key
    if not name or name.endswith("/"):
        return False
    lower = name.lower()
    return lower.endswith(".csv.gz") or lower.endswith(".csv.bz2")


def unversioned_name(name: str) -> str:
    """CDM_FOO5.2.2.csv.bz2 -> CDM_FOO.csv.bz2."""
    return re.sub(
        r"(CDM_[A-Z_]+)\d+\.\d+(?:\.\d+)?(\.csv\.(?:gz|bz2))$",
        r"\1\2",
        name,
        flags=re.IGNORECASE,
    )


def filter_clinical_keys(keys: list[str], dataset: str) -> list[str]:
    """Keep compressed CSVs; drop empty prefix; prefer CDM 5.3.1 over base/5.2.x."""
    candidates = [k for k in keys if is_compressed_csv(k, dataset)]
    basenames = {Path(k).name for k in candidates}

    selected: list[str] = []
    for key in candidates:
        name = Path(key).name
        m = VERSIONED_SKIP.match(name)
        if m:
            ver = m.group("ver")
            base = unversioned_name(name)
            if ver.startswith("5.2"):
                continue
            if base in basenames and ver != "5.3.1":
                continue
        selected.append(key)

    # If both CDM_X.csv.bz2 and CDM_X5.3.1.csv.bz2 exist, prefer 5.3.1.
    by_stem: dict[str, list[str]] = {}
    for key in selected:
        name = Path(key).name
        stem = unversioned_name(name).lower()
        by_stem.setdefault(stem, []).append(key)

    final: list[str] = []
    for group in by_stem.values():
        preferred = [k for k in group if re.search(r"5\.3\.1\.csv\.", Path(k).name)]
        final.extend(preferred if preferred else group)
    return sorted(final)


def fallback_keys(dataset: str) -> list[str]:
    if dataset == "cmsdesynpuf100k":
        return [f"{dataset}/{t}.csv.gz" for t in KNOWN_GZ_TABLES]
    # 1k public objects are CDM_*.csv.bz2 (no lowercase .csv.gz listing).
    tables = (
        "CARE_SITE",
        "CONDITION_ERA",
        "CONDITION_OCCURRENCE",
        "DEATH",
        "DEVICE_EXPOSURE",
        "DRUG_ERA",
        "DRUG_EXPOSURE",
        "LOCATION",
        "MEASUREMENT",
        "OBSERVATION",
        "OBSERVATION_PERIOD5.3.1",
        "PERSON",
        "PROCEDURE_OCCURRENCE5.3.1",
        "PROVIDER",
        "VISIT_OCCURRENCE",
    )
    return [f"{dataset}/CDM_{t}.csv.bz2" for t in tables]


def download_file(url: str, dest: Path, force: bool) -> str:
    if dest.exists() and not force:
        return "skip"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".partial")
    try:
        if have_curl():
            proc = subprocess.run(
                [
                    "curl",
                    "-fL",
                    "--max-time",
                    "600",
                    "-o",
                    str(tmp),
                    url,
                ],
                check=False,
                capture_output=True,
            )
            if proc.returncode != 0:
                err = proc.stderr.decode("utf-8", errors="replace").strip() or f"exit {proc.returncode}"
                raise RuntimeError(err)
        else:
            data = fetch_bytes(url, timeout=600)
            tmp.write_bytes(data)
        tmp.replace(dest)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise
    return "ok"


def extract_archive(path: Path, force: bool) -> str:
    if path.name.endswith(".csv.gz"):
        out = path.with_suffix("")  # strip .gz -> .csv
        opener = gzip.open
    elif path.name.endswith(".csv.bz2"):
        import bz2

        out = Path(str(path)[: -len(".bz2")])  # *.csv.bz2 -> *.csv
        opener = bz2.open
    else:
        return "n/a"

    if out.exists() and not force:
        return "skip"
    with opener(path, "rb") as src, open(out, "wb") as dst:
        while True:
            chunk = src.read(1024 * 1024)
            if not chunk:
                break
            dst.write(chunk)
    return "ok"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Download SynPUF OMOP CSV archives into data/<dataset>/."
    )
    p.add_argument(
        "--dataset",
        choices=DATASETS,
        default="cmsdesynpuf100k",
        help="S3 prefix / local folder under data/ (default: cmsdesynpuf100k)",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Re-download (and re-extract if --extract) even if files exist",
    )
    p.add_argument(
        "--extract",
        action="store_true",
        help="Decompress .csv.gz / .csv.bz2 after download (optional; \\copy needs .csv)",
    )
    p.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Override output directory (default: <repo>/data/<dataset>)",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    dataset = args.dataset
    out_dir = args.out_dir or (repo_root() / "data" / dataset)
    out_dir = out_dir.resolve()

    print(f"Dataset: {dataset}", flush=True)
    print(f"Output:  {out_dir}", flush=True)
    print(f"Source:  {BUCKET_BASE}/{dataset}/", flush=True)

    try:
        keys = filter_clinical_keys(list_keys(dataset), dataset)
        if not keys:
            print("Listing returned no compressed CSV; using known fallback list.", flush=True)
            keys = fallback_keys(dataset)
    except (urllib.error.URLError, ET.ParseError, TimeoutError, RuntimeError, OSError) as exc:
        print(f"Listing failed ({exc}); using known fallback list.", flush=True)
        keys = fallback_keys(dataset)

    if not keys:
        print("No files to download.", file=sys.stderr)
        return 1

    print(f"Files:   {len(keys)}", flush=True)
    errors = 0
    for key in keys:
        name = Path(key).name
        url = f"{BUCKET_BASE}/{key}"
        dest = out_dir / name
        try:
            status = download_file(url, dest, force=args.force)
            print(f"  [{status:4}] {name}", flush=True)
            if args.extract and status in ("ok", "skip"):
                est = extract_archive(dest, force=args.force)
                print(f"         extract -> {est}", flush=True)
        except Exception as exc:
            errors += 1
            print(f"  [fail] {name}: {exc}", file=sys.stderr, flush=True)

    if errors:
        print(f"Done with {errors} error(s).", file=sys.stderr, flush=True)
        return 1
    print("Done.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
