# Развёртывание базы (локальный Postgres + psql)

Живой чеклист рекомендуемого пути: **DDL CDM 5.3 + публичные CSV DeSynPUF + словари Athena** на уже установленном локальном PostgreSQL. Шаги выполняете вручную и сообщаете результат — статусы обновляем по ходу.

> **Имя схемы:** локально используем короткую схему `trn` (training). В материалах курса / OHDSI-in-a-Box схема называлась `cmsdesynpuf100kpostgres`.

**Цель:** схема `trn`, чтобы гонять запросы курса, например:

```sql
SELECT * FROM trn.concept WHERE concept_id = 313217;
```

Для учёбы можно начать с набора **1k** (`cmsdesynpuf1k`) вместо **100k** — меньше диск и время. Версия CDM: **5.3.x** (как в OHDSI-in-a-Box); индексы/PK — **после** загрузки данных.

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

Индексы и PK **не** создавайте сейчас — это шаги 19–20 после `\copy` (статус там по-прежнему `ожидание`).

**Следующий шаг:** → **9** (загрузить `person` через `\copy`).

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
python3 scripts/download_synpuf.py --dataset cmsdesynpuf1k

# перекачать заново; опционально сразу распаковать
python3 scripts/download_synpuf.py --force --extract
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

### 9. Загрузить `person` через `\copy`

- **Статус:** в процессе ← **сейчас**

Из корня репозитория CDMV:

```bash
psql -d ohdsi -c "\copy trn.person FROM 'data/cmsdesynpuf100k/person.csv' CSV HEADER"
```

(Для набора 1k: `data/cmsdesynpuf1k/CDM_PERSON.csv`.)

Пути относительно корня репозитория, если `psql` запускаете оттуда; иначе укажите абсолютный путь.

**Следующая команда (сейчас):** загрузить `person` в `trn.person` командой выше.

### 10. Загрузить остальные клинические таблицы через `\copy`

- **Статус:** ожидание ← сразу после шага 9

Повторите `\copy` для каждой скачанной таблицы (те же пути под `data/` и схема `trn`).  
Если ошибка по колонкам: имена в старых CSV иногда чуть отличаются от свежего DDL — смотрите заголовок CSV и задайте явный список колонок (как в скриптах OHDSI). Цикл можно обернуть в маленький Python-скрипт.

### 11. Зарегистрироваться на Athena

- **Статус:** ожидание

Клинические CSV **не содержат** полный `CONCEPT` / `CONCEPT_RELATIONSHIP`.  
Регистрация: [athena.ohdsi.org](https://athena.ohdsi.org/). Стандартные vocabularies — бесплатно; часть (например CPT4) требует лицензии / UMLS API key для описаний.

Старый набор `ohdsi-sample-data/vocab/` (≈2018) для учёбы по словарям хуже свежего Athena.

### 12. Скачать нужные vocabularies с Athena

- **Статус:** ожидание

Выберите и скачайте пакет словарей (стандартный набор для запросов курса к `concept` и связям). Сохраните архив рядом с данными, например в `data/vocab/` (тоже под `data/`, не коммитится).

### 13. Распаковать TSV словарей

- **Статус:** ожидание

Распакуйте файлы vocabulary (обычно TSV: `CONCEPT.csv`, `CONCEPT_RELATIONSHIP.csv`, и т.д. — имена как в выгрузке Athena).

### 14. Загрузить vocab-таблицы через `\copy` (TSV)

- **Статус:** ожидание

Пример формата:

```bash
psql -d ohdsi -c "\copy trn.concept FROM 'data/vocab/CONCEPT.csv' DELIMITER E'\t' CSV HEADER"
```

Повторите для остальных vocab-таблиц той же схемы (`concept_relationship`, `vocabulary`, `domain`, `concept_class`, … — по составу вашей выгрузки).

### 15. (Опционально) Проверить `search_path` для сессии

- **Статус:** ожидание

Чтобы не писать схему в каждом запросе:

```sql
SET search_path TO trn;
```

(Постоянный default schema — по желанию, см. [HOW_TO_QUERY_THE_CDM.md](HOW_TO_QUERY_THE_CDM.md).)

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

- **Статус:** ожидание

Выполните соответствующий SQL из DDL CDM 5.3 для PostgreSQL **после** `\copy` (быстрее, чем до загрузки).

### 20. Создать индексы CDM (после загрузки)

- **Статус:** ожидание

Аналогично — индексы из пакета DDL 5.3 применяйте **после** данных.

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
