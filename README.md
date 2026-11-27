# CDMV — OMOP CDM на PostgreSQL

Репозиторий для пошагового развёртывания базы данных **OMOP CDM** на **PostgreSQL** в рамках курса EHDEN Academy / OHDSI.

Обзор курса: см. [`ABOUT_COURSE.md`](ABOUT_COURSE.md). Онлайн-ресурсы: [`ONLINE_RESOURCES.md`](ONLINE_RESOURCES.md).

## Структура

| Путь | Назначение |
|------|------------|
| `ABOUT_COURSE.md` | Описание курса EHDEN/OHDSI |
| `ONLINE_RESOURCES.md` | Ссылки на внешние материалы курса |
| `sql/` | SQL-скрипты пошагового развёртывания CDM |
| `scripts/` | Вспомогательные Python-скрипты |
| `.venv/` | Локальное виртуальное окружение Python |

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
