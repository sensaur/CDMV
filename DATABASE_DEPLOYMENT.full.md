# Развёртывание базы (локальный Postgres + psql)

Живой чеклист рекомендуемого пути: **DDL CDM 5.3 + публичные CSV DeSynPUF + словари Athena** на уже установленном локальном PostgreSQL. Шаги выполняете вручную и сообщаете результат — статусы обновляем по ходу.

> **Имя схемы:** локально используем короткую схему `trn` (training). В материалах курса / OHDSI-in-a-Box схема называлась `cmsdesynpuf100kpostgres`.

**Цель:** схема `trn`, чтобы гонять запросы курса, например:

```sql
SELECT * FROM trn.concept WHERE concept_id = 313217;
```

Для учёбы можно начать с набора **1k** (`cmsdesynpuf1k`) вместо **100k** — меньше диск и время. Версия CDM: **5.3.x** (как в OHDSI-in-a-Box); индексы/PK — **после** загрузки данных.

## Сброс / начать с нуля

Чтобы заново прогнать весь чеклист с пустой базой (схема `trn` уйдёт вместе с БД):

```bash
psql -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'ohdsi' AND pid <> pg_backend_pid();"
```

```bash
psql -d postgres -c "DROP DATABASE IF EXISTS ohdsi;"
psql -d postgres -c "CREATE DATABASE ohdsi;"
```

Дальше — с шага **2** (создать схему `trn`), либо с шага **1**, если базу ещё не создавали.

## Легенда статусов

| Статус | Значение |
|--------|----------|
| `ожидание` | шаг ещё не начат |
| `в процессе` | шаг сейчас выполняется |
| `выполнено` | шаг завершён успешно |

У каждого шага ниже: `- **Статус:** …`

---

## Чеклист

### 1. Создать базу `ohdsi`

- **Статус:** выполнено

```bash
psql -d postgres -c "CREATE DATABASE ohdsi;"
```

### 2. Создать схему `trn`

- **Статус:** выполнено

```bash
psql -d ohdsi -c "CREATE SCHEMA trn;"
```

(Для набора 1k можно назвать схему иначе — главное согласовать имя со всеми последующими шагами.)

### 3. Скачать DDL OMOP CDM v5.3 для PostgreSQL

- **Статус:** выполнено

**DDL** = Data Definition Language (SQL, который создаёт таблицы и другие объекты схемы).

Исходники (upstream):  
https://github.com/OHDSI/CommonDataModel/tree/main/inst/ddl/5.3/postgresql  

Локально в репозитории курса: `sql/ddl/` (относительно корня CDMV):

- `sql/ddl/OMOPCDM_postgresql_5.3_ddl.sql` — таблицы (нужен сейчас)
- `sql/ddl/OMOPCDM_postgresql_5.3_primary_keys.sql`
- `sql/ddl/OMOPCDM_postgresql_5.3_constraints.sql`
- `sql/ddl/OMOPCDM_postgresql_5.3_indices.sql`

Файлы индексов/PK/constraints оставьте на шаги **после** загрузки данных.

### 4. Подставить имя схемы в DDL (или `search_path`)

- **Статус:** выполнено

В файлах `sql/ddl/` плейсхолдер уже заменён на схему `trn` (например `CREATE TABLE trn.person`).

> **Важно:** заменяйте `@cdmDatabaseSchema` на `trn` **без** символа `@`.  
> Неверно: `@trn` → Postgres выдаёт `syntax error at or near "@"`.  
> Верно: `trn` → объекты вида `trn.person`.  
> Неудачная попытка: подставили `@trn` вместо `trn`; DDL из‑за этого не выполнился.

Альтернатива без квалификации схемы — перед запуском:

```sql
SET search_path TO trn;
```

и убедитесь, что объекты создаются в нужной схеме.

### 5. Выполнить DDL (пустые таблицы CDM)

- **Статус:** выполнено

Успешно выполнено из корня репозитория CDMV (`CREATE TABLE` × 37):

```bash
psql -d ohdsi -f sql/ddl/OMOPCDM_postgresql_5.3_ddl.sql
```

Индексы и PK **не** создавайте сейчас — это шаги 19–20 после загрузки данных (статус там по-прежнему `ожидание`).

**Следующий шаг:** → догрузить **`concept_ancestor`** (шаг **14**, диск), затем **19–20** (PK / constraints / индексы).

### 6. Каталог для CSV (внутри репозитория)

- **Статус:** выполнено

Данные кладём **в репозиторий**, не в домашний каталог. Раньше в чеклисте фигурировал путь `~/omop-data/...` — это **home directory** (`~` = `/Users/<you>/` на Mac), а не корень диска `/`.

Рекомендуемые пути (от корня CDMV):

| Набор | Путь |
|-------|------|
| **100k (по умолчанию)** | `data/cmsdesynpuf100k/` |
| **1k (опционально, меньше)** | `data/cmsdesynpuf1k/` |

Каталог `data/` в `.gitignore` (скачанные CSV не коммитим). Описание — `data/README.md`. Создавать вручную не обязательно: скрипт шага 7 создаст нужную папку.

Фактически: каталог `data/cmsdesynpuf100k/` создан скриптом шага 7.

### 7. Скачать клинические CSV (скрипт)

- **Статус:** выполнено

Публичные данные:

- Open Data: `https://synpuf-omop.s3.amazonaws.com/cmsdesynpuf1k/` и `.../cmsdesynpuf100k/` — [registry.opendata.aws/cmsdesynpuf-omop](https://registry.opendata.aws/cmsdesynpuf-omop/)
- Тот же набор 100k: `https://ohdsi-sample-data.s3.amazonaws.com/cmsdesynpuf100k/`

Из корня репозитория CDMV:

```bash
# 100k (default) → data/cmsdesynpuf100k/
python3 scripts/download_synpuf.py

# опционально 1k (меньше) → data/cmsdesynpuf1k/
# python3 scripts/download_synpuf.py --dataset cmsdesynpuf1k

# перекачать заново; опционально сразу распаковать
# python3 scripts/download_synpuf.py --force --extract
```

Скрипт сам листит bucket и качает сжатые CSV (для **100k** — `*.csv.gz`; для **1k** на `synpuf-omop` — в основном `CDM_*.csv.bz2`). Уже скачанные файлы пропускает, пока не передать `--force`.

Вручную одним файлом (если нужно):

```bash
curl -LO https://synpuf-omop.s3.amazonaws.com/cmsdesynpuf100k/person.csv.gz
# сохранить в data/cmsdesynpuf100k/
```

**Диск (порядок величин):** клинические CSV 100k сжатые ≈ **0,9 GB**; после распаковки — несколько GB. Набор 1k — заметно меньше. Словари Athena — ещё отдельно.

Успешно: `python3 scripts/download_synpuf.py --extract` для **cmsdesynpuf100k** (17 файлов, с распаковкой).

### 8. Распаковать CSV (`gunzip` / `bunzip2`)

- **Статус:** выполнено

Сделано через `--extract` у скрипта шага 7. Если понадобится вручную без скрипта:

```bash
# 100k (.csv.gz)
cd data/cmsdesynpuf100k && gunzip -k *.csv.gz

# 1k (.csv.bz2) — пример
cd data/cmsdesynpuf1k && bunzip2 -k CDM_PERSON.csv.bz2
```

Для `\copy` нужны уже распакованные `.csv`.

### 9–10. Загрузить клинические CSV (`scripts/load_synpuf.py`)

- **Статус:** выполнено ← **17/17 OK** (`cmsdesynpuf100k` → `trn.*`)

Скачивание и распаковка (**шаги 7–8**) уже были **выполнены**. Загрузка всех `*.csv` из `data/cmsdesynpuf100k/` в схему `trn` через скрипт (внутри — `psql \copy`, без лишних Python-зависимостей).

**Итог загрузки:** `Loaded: 17`, `Skipped: 0`, `Failed: 0` (лог `logs/load_synpuf_20261127_174446.log`). Маппинг колонок (header ∩ DDL) отработал; ранее падавшие 8 таблиц тоже OK.

| CSV → `trn.*` | COPY rows |
|---------------|----------:|
| care_site | 320 545 |
| condition_era | 9 788 262 |
| condition_occurrence | 12 695 221 |
| death | 4 635 |
| device_exposure | 202 805 |
| drug_era | 5 365 324 |
| drug_exposure | 5 423 469 |
| drug_strength | 2 430 381 |
| location | 3 185 |
| measurement | 2 909 229 |
| observation | 1 655 312 |
| observation_period | 90 217 |
| payer_plan_period | 334 751 |
| person | 100 000 |
| procedure_occurrence | 11 897 410 |
| provider | 905 492 |
| visit_occurrence | 4 785 453 |

**Что заполняет `load_synpuf.py`:** `care_site`, `condition_era`, `condition_occurrence`, `death`, `device_exposure`, `drug_era`, `drug_exposure`, `drug_strength` (из SynPUF CSV), `location`, `measurement`, `observation`, `observation_period`, `payer_plan_period`, `person`, `procedure_occurrence`, `provider`, `visit_occurrence`. Остальные CDM-таблицы остаются пустыми.

**Важно — маппинг колонок:** заголовки SynPUF CSV часто **не совпадают** с полным DDL CDM 5.3 (лишние/отсутствующие поля или другой порядок). `\copy table FROM ... CSV HEADER` **игнорирует имена** в header и кладёт поля **по позиции** — при расхождении это даёт «column … does not exist» или type errors (дата в `*_concept_id`, код в `visit_detail_id`).

Скрипт для каждого CSV:
1. читает header;
2. пересекает его с колонками `trn.<table>` (`information_schema`);
3. выполняет `\copy trn.table (col1, col2, …) FROM … CSV HEADER` только по совпавшим колонкам **в порядке CSV**;
4. логирует skipped CSV-колонки и table-колонки, оставшиеся NULL;
5. если в CSV есть лишние колонки (нет в таблице) — грузит через TEMP-таблицу и `INSERT … SELECT` только overlapping columns.

Из корня репозитория CDMV (повтор / перезагрузка при необходимости):

```bash
# все CSV → trn.*; лог в stdout и logs/load_synpuf_YYYYMMDD_HHMMSS.log
python3 scripts/load_synpuf.py

# чистая перезагрузка (TRUNCATE перед каждой таблицей)
# python3 scripts/load_synpuf.py --truncate

# только выбранные таблицы
# python3 scripts/load_synpuf.py --truncate --tables condition_occurrence,device_exposure,drug_era,drug_exposure,measurement,observation,payer_plan_period,procedure_occurrence

# остановиться на первой ошибке
# python3 scripts/load_synpuf.py --fail-fast

# другой каталог / БД / схема
# python3 scripts/load_synpuf.py --data-dir data/cmsdesynpuf1k --dbname ohdsi --schema trn
```

Поведение:

- По умолчанию: БД `ohdsi`, схема `trn`, каталог `data/cmsdesynpuf100k`
- Для каждого `*.csv` (не `.gz`) stem файла → таблица (`person.csv` → `trn.person`); нет таблицы — `SKIP` в логе
- `--tables a,b,c` — загрузить только указанные таблицы
- Без `--truncate`: если таблица непустая — предупреждение (данные допишутся / APPEND)
- При ошибке: текст в логе; по умолчанию продолжает со следующей таблицы (`--fail-fast` — стоп)
- Каталог `logs/` в `.gitignore`
- `drug_strength` в наборе SynPUF часто дублирует vocab-таблицу; если уже загрузилась — оставляем как есть

Вручную одной таблицей **с явным списком колонок** (если нужно):

```bash
# НЕ безопасно без списка колонок, если header ≠ DDL:
# psql -d ohdsi -c "\copy trn.person FROM 'data/cmsdesynpuf100k/person.csv' CSV HEADER"

# Предпочтительно — как делает скрипт (пример):
psql -d ohdsi -c "\copy trn.person (person_id, gender_concept_id, year_of_birth, ...) FROM 'data/cmsdesynpuf100k/person.csv' CSV HEADER"
```

**Следующий шаг:** → догрузить **`concept_ancestor`** (шаг **14**, после освобождения диска), затем **19–20** (PK / constraints / индексы). Опциональные проверки: **15–18**.

### 11. Зарегистрироваться на Athena

- **Статус:** выполнено

Клинические CSV **не содержат** полный `CONCEPT` / `CONCEPT_RELATIONSHIP`.  
Регистрация: [athena.ohdsi.org](https://athena.ohdsi.org/). Стандартные vocabularies — бесплатно; часть (например CPT4) требует лицензии / UMLS API key для описаний.

Старый набор `ohdsi-sample-data/vocab/` (≈2018) для учёбы по словарям хуже свежего Athena.

### 12. Скачать нужные vocabularies с Athena

- **Статус:** выполнено

Пакет словарей скачан и лежит в `data/vocab/` (под `data/`, не коммитится).

### 13. Распаковать TSV словарей

- **Статус:** выполнено

Файлы Athena уже распакованы в `data/vocab/`. Имена вида `CONCEPT.csv`, но формат — **TSV** (таб-разделитель, первая строка — header). Типичный набор:

| Файл | → `trn.*` |
|------|-----------|
| `CONCEPT.csv` | `concept` |
| `CONCEPT_RELATIONSHIP.csv` | `concept_relationship` |
| `CONCEPT_ANCESTOR.csv` | `concept_ancestor` |
| `CONCEPT_CLASS.csv` | `concept_class` |
| `CONCEPT_SYNONYM.csv` | `concept_synonym` |
| `DOMAIN.csv` | `domain` |
| `RELATIONSHIP.csv` | `relationship` |
| `VOCABULARY.csv` | `vocabulary` |
| `DRUG_STRENGTH.csv` | `drug_strength` (см. защиту ниже) |

Лишние файлы выгрузки (`CONCEPT_CPT4.csv`, `*_METADATA.csv`, `PACK_CONTENT.csv`, `cpt4.jar`, …) скрипт загрузки **пропускает** (`SKIP`). CPT4-описания при необходимости подмешиваются в `CONCEPT.csv` утилитой Athena (`cpt.sh` / `cpt.bat` + UMLS API key) **до** загрузки.

### 14. Загрузить vocab-таблицы (`scripts/load_vocab.py`)

- **Статус:** в процессе / ожидание ← **почти готово; ждём место на диске для `concept_ancestor`**

Скрипт `scripts/load_vocab.py` грузит Athena TSV в схему `trn` через `psql \copy` (без лишних Python-зависимостей), с логом в stdout и `logs/load_vocab_YYYYMMDD_HHMMSS.log`.

**Итог прогона** (`logs/load_vocab_20261127_182353.log`): `Loaded: 7`, `Skipped: 5`, `Failed: 1` — в целом vocab load **почти OK**, упал только ancestor из‑за диска.

| Таблица | Статус | Примечание |
|--------|--------|------------|
| `concept` | выполнено | COPY 6 475 446 |
| `concept_relationship` | выполнено | COPY 39 786 214 |
| `concept_synonym` | выполнено | COPY 2 805 060 |
| `domain` / `vocabulary` / `concept_class` / `relationship` | выполнено* | см. дубликаты ниже |
| `drug_strength` | SKIP | уже из SynPUF (2 430 381) |
| `concept_ancestor` | в процессе / ожидание | **FAIL:** `No space left on device` (COPY оборвался ~на строке 40 981 001) |

\*Мелкие таблицы (`domain`, `vocabulary`, `concept_class`, `relationship`) уже были частично заполнены (smoke-test). Повторная загрузка **без** `--truncate` сделала **APPEND** → сейчас примерно **×2** строк (50→100, 59→118, 433→866, 724→1448). Для чистого состояния: `python3 scripts/load_vocab.py --truncate --tables domain,vocabulary,concept_class,relationship`.

**Блокер `concept_ancestor`:** Postgres — `could not extend file …: No space left on device`. Освободить диск (данные Postgres / WAL / временные файлы), затем догрузить только ancestor, например:

```bash
python3 scripts/load_vocab.py --truncate --tables concept_ancestor
```

**Что заполняет `load_vocab.py`:** `concept`, `concept_relationship`, `concept_ancestor`, `concept_class`, `concept_synonym`, `domain`, `relationship`, `vocabulary`. По умолчанию **не** грузит `drug_strength` (уже из SynPUF). Smoke-test мог заранее заполнить мелкие таблицы (`vocabulary` / `domain` / `concept_class` / `relationship`).

**Формат `\copy` (Athena-standard):**

```text
\copy trn.<table> (col1, …) FROM '…' WITH (FORMAT csv, DELIMITER E'\t', HEADER true, QUOTE E'\b')
```

`QUOTE E'\b'` нужен, потому что дампы Athena **не** квотируют поля, а в `concept_name` / synonym бывают литеральные `"`.

**Важно — `drug_strength`:** в шаге 9–10 уже загружено **2 430 381** строк из SynPUF clinical CSV. По умолчанию скрипт **не** перезаписывает эту таблицу из Athena: если `trn.drug_strength` непустая — `SKIP` с пояснением в логе. Загрузка Athena `DRUG_STRENGTH.csv` только если таблица пустая, либо с `--truncate-vocab` (TRUNCATE + reload) / `--force-drug-strength` (APPEND).

Из корня репозитория CDMV:

```bash
# все mapped Athena-файлы → trn.*; drug_strength SKIP если уже заполнена SynPUF
python3 scripts/load_vocab.py

# чистая перезагрузка vocab-таблиц (drug_strength по-прежнему защищена)
# python3 scripts/load_vocab.py --truncate

# перезаписать и drug_strength из Athena (осторожно: сотрёт SynPUF-версию)
# python3 scripts/load_vocab.py --truncate --truncate-vocab

# только выбранные таблицы
# python3 scripts/load_vocab.py --truncate --tables concept,concept_relationship,vocabulary

# остановиться на первой ошибке
# python3 scripts/load_vocab.py --fail-fast
```

Поведение:

- По умолчанию: БД `ohdsi`, схема `trn`, каталог `data/vocab`
- Маппинг: stem файла → таблица (`CONCEPT.csv` → `trn.concept`); неизвестные файлы — `SKIP`
- Header ∩ колонки DDL; `\copy` только по совпавшим колонкам (как в `load_synpuf.py`)
- `--truncate` — TRUNCATE vocab-таблиц **кроме** `drug_strength` (нужен `--truncate-vocab` или `--truncate` + `--force-drug-strength`)
- Даты Athena вида `YYYYMMDD` Postgres принимает в `date`-колонки как есть
- Большие файлы (`CONCEPT_RELATIONSHIP` ≈ 2 GB, `CONCEPT_ANCESTOR` ≈ 1,6 GB) грузятся долго — это нормально

Вручную одной таблицей (эквивалент скрипта):

```bash
psql -d ohdsi -c "\copy trn.concept FROM 'data/vocab/CONCEPT.csv' WITH (FORMAT csv, DELIMITER E'\t', HEADER true, QUOTE E'\b')"
```

### 15. (Опционально) Проверить `search_path` для сессии

- **Статус:** ожидание

Чтобы не писать схему в каждом запросе:

```sql
SET search_path TO trn;
```

(Постоянный default schema — по желанию, см. [HOW_TO_QUERY_THE_CDM.md](HOW_TO_QUERY_THE_CDM.md).)

### (Опционально) DBeaver: `permission denied for schema trn`

- **Статус:** ожидание ← troubleshooting при необходимости

**Причина:** схему создал/загрузил OS-пользователь; DBeaver подключился как `postgres`.

**Исправление** (выдать права роли `postgres`):

```bash
psql -d ohdsi -c "GRANT USAGE ON SCHEMA trn TO postgres; GRANT SELECT ON ALL TABLES IN SCHEMA trn TO postgres; ALTER DEFAULT PRIVILEGES IN SCHEMA trn GRANT SELECT ON TABLES TO postgres;"
```

Либо подключитесь в DBeaver тем же OS-пользователем, который создал схему.

### 16. Проверка: `COUNT(*)` по `person`

- **Статус:** ожидание

```sql
SET search_path TO trn;
SELECT COUNT(*) FROM person;
```

### 17. Проверка: `concept_id = 313217`

- **Статус:** ожидание

```sql
SELECT * FROM concept WHERE concept_id = 313217;
-- или явно:
SELECT * FROM trn.concept WHERE concept_id = 313217;
```

### 18. (Опционально) Прогнать SQL из Tutorial-CDM / Query Library

- **Статус:** ожидание

- [Tutorial-CDM materials/sql](https://github.com/OHDSI/Tutorial-CDM/tree/master/materials/sql)
- [Query Library](https://data.ohdsi.org/QueryLibrary/) (диалект PostgreSQL) — полезно параллельно, даже без полной базы

### 19. Создать primary keys / constraints (после загрузки)

- **Статус:** ожидание ← **после завершения шага 14 (`concept_ancestor`)**

Выполните соответствующий SQL из DDL CDM 5.3 для PostgreSQL **после** `\copy` (быстрее, чем до загрузки):

```bash
psql -d ohdsi -f sql/ddl/OMOPCDM_postgresql_5.3_primary_keys.sql
psql -d ohdsi -f sql/ddl/OMOPCDM_postgresql_5.3_constraints.sql
```

### 20. Создать индексы CDM (после загрузки)

- **Статус:** ожидание ← **после шага 19**

Аналогично — индексы из пакета DDL 5.3 применяйте **после** данных:

```bash
psql -d ohdsi -f sql/ddl/OMOPCDM_postgresql_5.3_indices.sql
```

### 21. Зафиксировать итог развёртывания

- **Статус:** ожидание

Кратко отметить у себя: какая версия набора (1k / 100k), схема, что vocab с Athena загружены, проверочные запросы 16–17 прошли. Дальше — упражнения курса на этой базе.

---

## Краткие ограничения (на память)

| Тема | Факт |
|------|------|
| Готовый Postgres-dump 100k «как в Box» | Публично одним дампом **не обнаружен** |
| Публичные CSV OMOP DeSynPUF | **Да** — S3 `synpuf-omop` и `ohdsi-sample-data` |
| Старый FTP OHDSI SynPUF | **Не работает** |
| Словари | Отдельно с Athena; лицензии на часть vocab |
| Версия CDM | Для этих CSV держитесь **5.3** |
