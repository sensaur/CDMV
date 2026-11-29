# Развёртывание базы (локальный Postgres + psql)

Рекомендуемый путь: **OMOP CDM 5.3** + SynPUF **100k** + vocab **Athena** → схема `trn` в БД `ohdsi`.

> В материалах курса / OHDSI-in-a-Box схема называлась `cmsdesynpuf100kpostgres`; локально — короткая `trn`.

**Цель:**

```sql
SELECT * FROM trn.concept WHERE concept_id = 313217;
```

Все команды — из корня репозитория CDMV. Полный бэкап прежнего чеклиста: [`DATABASE_DEPLOYMENT.full.md`](DATABASE_DEPLOYMENT.full.md).

Статусы: `ожидание` · `в процессе` · `выполнено` — обновляйте по ходу.

---

## 0. Сброс (опционально)

- **Статус:** ожидание

```bash
psql -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'ohdsi' AND pid <> pg_backend_pid();"
```

```bash
psql -d postgres -c "DROP DATABASE IF EXISTS ohdsi;"
```

## 1. База и схема

- **Статус:** ожидание

```bash
psql -d postgres -c "CREATE DATABASE ohdsi;"
```

```bash
psql -d ohdsi -c "CREATE SCHEMA trn;"
```

## 2. DDL (пустые таблицы)

- **Статус:** ожидание

В `sql/ddl/` плейсхолдер уже заменён на `trn`. PK / constraints / indexes — **после** загрузки данных.

```bash
psql -d ohdsi -f sql/ddl/OMOPCDM_postgresql_5.3_ddl.sql
```

## 3. SynPUF: скачать и распаковать

- **Статус:** ожидание

→ `data/cmsdesynpuf100k/` (~0,9 GB сжатые; каталог `data/` в `.gitignore`).

```bash
python3 scripts/download_synpuf.py --extract
```

## 4. SynPUF: загрузить → `trn`

- **Статус:** ожидание

Клинические таблицы + `drug_strength`. Маппинг колонок (header ∩ DDL) делает скрипт.

```bash
python3 scripts/load_synpuf.py
```

## 5. Vocab: Athena → `data/vocab/`

- **Статус:** ожидание

Скачайте стандартные vocabularies с [athena.ohdsi.org](https://athena.ohdsi.org/) и распакуйте TSV в `data/vocab/` (`CONCEPT.csv`, `CONCEPT_RELATIONSHIP.csv`, `CONCEPT_ANCESTOR.csv`, …).

## 6. Vocab: загрузить → `trn`

- **Статус:** ожидание

`drug_strength` по умолчанию SKIP (уже из SynPUF). Для PK/FK нужен полный vocab, включая `concept_ancestor` (крупный файл — нужен свободный диск).

```bash
python3 scripts/load_vocab.py
```

## 7. Grants (если DBeaver под `postgres`)

- **Статус:** ожидание

```bash
psql -d ohdsi -c "GRANT USAGE ON SCHEMA trn TO postgres; GRANT SELECT ON ALL TABLES IN SCHEMA trn TO postgres; ALTER DEFAULT PRIVILEGES IN SCHEMA trn GRANT SELECT ON TABLES TO postgres;"
```

## 8. Primary keys и constraints

- **Статус:** ожидание

Только после полной загрузки (включая vocab). FK упадут без полного `concept` / `concept_ancestor`.

```bash
psql -d ohdsi -f sql/ddl/OMOPCDM_postgresql_5.3_primary_keys.sql
```

```bash
psql -d ohdsi -f sql/ddl/OMOPCDM_postgresql_5.3_constraints.sql
```

## 9. Индексы

- **Статус:** ожидание

```bash
psql -d ohdsi -f sql/ddl/OMOPCDM_postgresql_5.3_indices.sql
```

## 10. Проверка

- **Статус:** ожидание

```bash
psql -d ohdsi -c "SET search_path TO trn; SELECT COUNT(*) FROM person; SELECT * FROM concept WHERE concept_id = 313217;"
```
