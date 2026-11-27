# CDMV — OMOP CDM на PostgreSQL

Репозиторий для пошагового развёртывания базы данных **OMOP CDM** на **PostgreSQL** в рамках курса EHDEN Academy / OHDSI.

Обзор курса: см. [`ABOUT_COURSE.md`](ABOUT_COURSE.md). Онлайн-ресурсы: [`ONLINE_RESOURCES.md`](ONLINE_RESOURCES.md). Как запрашивать CDM: [`HOW_TO_QUERY_THE_CDM.md`](HOW_TO_QUERY_THE_CDM.md). Introduction to Queries: [`INTRODUCTION_TO_QUERIES.md`](INTRODUCTION_TO_QUERIES.md). Развёртывание базы (локальный Postgres): [`DATABASE_DEPLOYMENT.md`](DATABASE_DEPLOYMENT.md).

## Структура

| Путь | Назначение |
|------|------------|
| `ABOUT_COURSE.md` | Описание курса EHDEN/OHDSI |
| `ONLINE_RESOURCES.md` | Ссылки на внешние материалы курса |
| `HOW_TO_QUERY_THE_CDM.md` | Как запрашивать CDM (схемы, примеры SQL) |
| `INTRODUCTION_TO_QUERIES.md` | Introduction to Queries (SynPUF, SQL, Query Library) |
| `DATABASE_DEPLOYMENT.md` | Живой чеклист локального развёртывания OMOP CDM (Postgres + psql) |
| `sql/` | SQL-скрипты пошагового развёртывания CDM |
| `scripts/` | Вспомогательные Python-скрипты |
| `.venv/` | Локальное виртуальное окружение Python |

## What fills `trn`

- **SynPUF** (`load_synpuf.py`): clinical tables + `drug_strength`; other CDM tables stay empty.
- **Athena** (`load_vocab.py`): vocab tables; skips `drug_strength` by default (already from SynPUF). Details: [`DATABASE_DEPLOYMENT.md`](DATABASE_DEPLOYMENT.md) §§9–10, 14.

## SynPUF load: column mapping

SynPUF CSV headers ≠ full OMOP CDM 5.3 table defs (missing newer columns and/or different order). Plain `\copy … CSV HEADER` without a column list fails on that mismatch.

`scripts/load_synpuf.py` intersects CSV header with the target table and `\copy`s only matching columns (explicit list). Affected: `condition_occurrence`, `device_exposure`, `drug_era`, `drug_exposure`, `measurement`, `observation`, `payer_plan_period`, `procedure_occurrence`.

## Окружение Python

```bash
cd ~/Desktop/CDMV
source .venv/bin/activate   # macOS / Linux
# или: .venv/bin/python scripts/hello_cdm.py
```

Проверка:

```bash
.venv/bin/python scripts/hello_cdm.py
```
