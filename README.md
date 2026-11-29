# CDMV — OMOP CDM на PostgreSQL

Репозиторий для пошагового развёртывания базы данных **OMOP CDM** на **PostgreSQL** в рамках курса EHDEN Academy / OHDSI.

Обзор курса: [`ABOUT_COURSE.md`](ABOUT_COURSE.md). Онлайн-ресурсы: [`ONLINE_RESOURCES.md`](ONLINE_RESOURCES.md). Как запрашивать CDM: [`HOW_TO_QUERY_THE_CDM.md`](HOW_TO_QUERY_THE_CDM.md). Introduction to Queries: [`INTRODUCTION_TO_QUERIES.md`](INTRODUCTION_TO_QUERIES.md). **Развёртывание (чеклист команд):** [`DATABASE_DEPLOYMENT.md`](DATABASE_DEPLOYMENT.md).

## Структура

| Путь | Назначение |
|------|------------|
| `ABOUT_COURSE.md` | Описание курса EHDEN/OHDSI |
| `ONLINE_RESOURCES.md` | Ссылки на внешние материалы курса |
| `HOW_TO_QUERY_THE_CDM.md` | Как запрашивать CDM (схемы, примеры SQL) |
| `INTRODUCTION_TO_QUERIES.md` | Introduction to Queries (SynPUF, SQL, Query Library) |
| `DATABASE_DEPLOYMENT.md` | Локальное развёртывание OMOP CDM (Postgres + psql), одна команда на шаг |
| `sql/ddl/` | DDL CDM 5.3 для PostgreSQL (схема `trn`) |
| `scripts/` | `download_synpuf.py`, `load_synpuf.py`, `load_vocab.py`, … |
| `data/` | SynPUF / Athena CSV (в `.gitignore`, не коммитить) |
| `.venv/` | Локальное виртуальное окружение Python |

## What fills `trn`

- **SynPUF** (`scripts/load_synpuf.py`): clinical tables + `drug_strength`; other CDM tables stay empty.
- **Athena** (`scripts/load_vocab.py`): vocab tables; skips `drug_strength` by default (already from SynPUF). Unmapped Athena extras (e.g. `CONCEPT_CPT4`) are SKIP’d — some FK constraints may fail without CPT4; expected for the course path.
- Full command sequence: [`DATABASE_DEPLOYMENT.md`](DATABASE_DEPLOYMENT.md).

## SynPUF load: column mapping

SynPUF CSV headers ≠ full OMOP CDM 5.3 table defs (missing newer columns and/or different order). Plain `\copy … CSV HEADER` without a column list fails on that mismatch.

`scripts/load_synpuf.py` intersects CSV header with the target table and `\copy`s only matching columns (explicit list). Affected: `condition_occurrence`, `device_exposure`, `drug_era`, `drug_exposure`, `measurement`, `observation`, `payer_plan_period`, `procedure_occurrence`.

## Окружение Python

```bash
cd ~/Desktop/CDMV
```

```bash
source .venv/bin/activate
```

```bash
.venv/bin/python scripts/hello_cdm.py
```
