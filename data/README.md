# OMOP DeSynPUF CSV data (local, not committed)

Clinical CSV files live under this tree and are ignored by git. Default set: **100k** → `data/cmsdesynpuf100k/` (~0.9 GB compressed, `*.csv.gz`).

From repo root (download + decompress for `\copy`):

```bash
python3 scripts/download_synpuf.py --extract
```

Vocab dumps from Athena go in `data/vocab/` (also gitignored). Full deploy flow: [`../DATABASE_DEPLOYMENT.md`](../DATABASE_DEPLOYMENT.md).
