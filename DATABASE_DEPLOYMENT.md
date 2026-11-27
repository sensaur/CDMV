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

**Следующий шаг:** → **6** (каталог для CSV), затем **7** (скачать CSV).

### 6. Создать каталог для CSV

- **Статус:** ожидание ← **сейчас**

```bash
mkdir -p ~/omop-data/cmsdesynpuf100k && cd ~/omop-data/cmsdesynpuf100k
```

Для пробы: `~/omop-data/cmsdesynpuf1k` и URL с `cmsdesynpuf1k`.

### 7. Скачать клинические CSV (пример + остальные таблицы)

- **Статус:** ожидание ← сразу после шага 6

Публичные данные:

- Open Data: `https://synpuf-omop.s3.amazonaws.com/cmsdesynpuf100k/` (и `cmsdesynpuf1k/`) — [registry.opendata.aws/cmsdesynpuf-omop](https://registry.opendata.aws/cmsdesynpuf-omop/)
- Тот же набор: `https://ohdsi-sample-data.s3.amazonaws.com/cmsdesynpuf100k/`

Пример одного файла:

```bash
curl -LO https://synpuf-omop.s3.amazonaws.com/cmsdesynpuf100k/person.csv.gz
```

Скачайте так же остальные таблицы из листинга bucket, в т.ч.:  
`care_site`, `person`, `visit_occurrence`, `condition_occurrence`, `drug_exposure`, `procedure_occurrence`, `observation`, `measurement`, `observation_period`, `payer_plan_period`, `provider`, `location`, `death`, `device_exposure`, `condition_era`, `drug_era`, …  

**Диск (порядок величин):** клинические CSV 100k сжатые ≈ **0,9 GB**; после распаковки — несколько GB. Словари Athena — ещё отдельно.

### 8. Распаковать CSV (`gunzip`)

- **Статус:** ожидание

```bash
gunzip -k person.csv.gz
# аналогично для остальных *.csv.gz
```

### 9. Загрузить `person` через `\copy`

- **Статус:** ожидание

```bash
psql -d ohdsi -c "\copy trn.person FROM '~/omop-data/cmsdesynpuf100k/person.csv' CSV HEADER"
```

### 10. Загрузить остальные клинические таблицы через `\copy`

- **Статус:** ожидание

Повторите `\copy` для каждой скачанной таблицы (те же пути и схема).  
Если ошибка по колонкам: имена в старых CSV иногда чуть отличаются от свежего DDL — смотрите заголовок CSV и задайте явный список колонок (как в скриптах OHDSI). Цикл можно обернуть в маленький Python-скрипт.

### 11. Зарегистрироваться на Athena

- **Статус:** ожидание

Клинические CSV **не содержат** полный `CONCEPT` / `CONCEPT_RELATIONSHIP`.  
Регистрация: [athena.ohdsi.org](https://athena.ohdsi.org/). Стандартные vocabularies — бесплатно; часть (например CPT4) требует лицензии / UMLS API key для описаний.

Старый набор `ohdsi-sample-data/vocab/` (≈2018) для учёбы по словарям хуже свежего Athena.

### 12. Скачать нужные vocabularies с Athena

- **Статус:** ожидание

Выберите и скачайте пакет словарей (стандартный набор для запросов курса к `concept` и связям). Сохраните архив рядом с данными, например в `~/omop-data/vocab/`.

### 13. Распаковать TSV словарей

- **Статус:** ожидание

Распакуйте файлы vocabulary (обычно TSV: `CONCEPT.csv`, `CONCEPT_RELATIONSHIP.csv`, и т.д. — имена как в выгрузке Athena).

### 14. Загрузить vocab-таблицы через `\copy` (TSV)

- **Статус:** ожидание

Пример формата:

```bash
psql -d ohdsi -c "\copy trn.concept FROM '~/omop-data/vocab/CONCEPT.csv' DELIMITER E'\t' CSV HEADER"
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
