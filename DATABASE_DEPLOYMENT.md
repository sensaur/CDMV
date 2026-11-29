# Развёртывание базы (локальный Postgres + psql)

Рекомендуемый путь: **OMOP CDM 5.3** + SynPUF **100k** + vocab **Athena** → схема `trn` в БД `ohdsi`.

> В материалах курса / OHDSI-in-a-Box схема называлась `cmsdesynpuf100kpostgres`; локально — короткая `trn`.

**Цель:**

```sql
SELECT * FROM trn.concept WHERE concept_id = 313217;
```

Все команды — из корня репозитория CDMV. По умолчанию: БД `ohdsi`, схема `trn`, SynPUF `data/cmsdesynpuf100k/`, vocab `data/vocab/`.

Статусы: `ожидание` · `в процессе` · `выполнено` — обновляйте по ходу.

---

## 0. Сброс (опционально)

- **Статус:** ожидание

Чтобы начать с пустой БД (схема `trn` уйдёт вместе с ней):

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

## 3. SynPUF: скачать и распаковать (если ещё нет данных)

- **Статус:** ожидание

Нужны распакованные `*.csv` в `data/cmsdesynpuf100k/` (~0,9 GB сжатые; `data/` в `.gitignore`). Если каталог уже заполнен — пропустите шаг.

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

CPT4 без UMLS/лицензии обычно не попадает в полный `CONCEPT` — это нормально для учебного прогона; часть FK на шаге 8 может упасть.

## 6. Vocab: загрузить → `trn`

- **Статус:** ожидание

Полная загрузка mapped Athena-файлов. `drug_strength` по умолчанию **SKIP**, если таблица уже заполнена SynPUF. Файлы вроде `CONCEPT_CPT4.csv` скрипт пропускает (`SKIP`). Нужен свободный диск под `concept_ancestor`.

```bash
python3 scripts/load_vocab.py
```

## 7. Grants (если DBeaver под `postgres`)

- **Статус:** ожидание

```bash
psql -d ohdsi -c "GRANT USAGE ON SCHEMA trn TO postgres; GRANT SELECT ON ALL TABLES IN SCHEMA trn TO postgres; ALTER DEFAULT PRIVILEGES IN SCHEMA trn GRANT SELECT ON TABLES TO postgres;"
```

## 8. Primary keys

- **Статус:** ожидание

Только после загрузки данных (включая vocab).

```bash
psql -d ohdsi -f sql/ddl/OMOPCDM_postgresql_5.3_primary_keys.sql
```

## 9. Constraints (FK)

- **Статус:** ожидание

Без CPT4 (и при неполном vocab) часть FK **ожидаемо** падает — для курса это нормально; PK и основные таблицы уже на месте.

```bash
psql -d ohdsi -f sql/ddl/OMOPCDM_postgresql_5.3_constraints.sql
```

## 10. Индексы (опционально)

- **Статус:** ожидание

Опционально и долго на полном 100k + vocab. Можно пропустить для учёбы; ускоряет тяжёлые запросы.

```bash
psql -d ohdsi -f sql/ddl/OMOPCDM_postgresql_5.3_indices.sql
```

## 11. Проверка

- **Статус:** ожидание

```bash
psql -d ohdsi -c "SET search_path TO trn; SELECT COUNT(*) FROM person;"
```

```bash
psql -d ohdsi -c "SELECT * FROM trn.concept WHERE concept_id = 313217;"
```
