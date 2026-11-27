# OMOP DeSynPUF CSV data (local, not committed)

Clinical CSV files are downloaded into this tree and ignored by git.

| Dataset | Path | Notes |
|---------|------|--------|
| **100k (default)** | `data/cmsdesynpuf100k/` | Larger (~0.9 GB compressed); `*.csv.gz` |
| **1k (optional)** | `data/cmsdesynpuf1k/` | Smaller; on S3 these are mostly `CDM_*.csv.bz2` |

Download with:

```bash
# from repo root — 100k (default)
python3 scripts/download_synpuf.py

# optional 1k (smaller)
python3 scripts/download_synpuf.py --dataset cmsdesynpuf1k

# re-download and optionally decompress
python3 scripts/download_synpuf.py --force --extract
```

Keep files compressed until `\copy`, or pass `--extract` / run `gunzip` / `bunzip2` later (see `DATABASE_DEPLOYMENT.md`).
