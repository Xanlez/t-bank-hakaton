# Парсеры навигаторов Госуслуг

Два сборщика справочников Госуслуг, приведённые к архитектуре проекта:
читают открытые JSON-эндпоинты и пишут результат в PostgreSQL через
`SQLAlchemy` и общий движок из [`backend/db/session.py`](../../db/session.py).

| Модуль | Что собирает | Схема PostgreSQL |
| --- | --- | --- |
| `build_vuznavigator` | вузы и филиалы (vuznavigator) | `vuznavigator` |
| `build_sponavigator` | организации СПО, специальности и места | `sponavigator` |

Повторный запуск идемпотентен: справочники обновляются по естественным
ключам, организации и программы — по своим идентификаторам, связи
перезаписываются для обработанных записей.

Константы парсеров находятся в `config.py`, DDL представлений — в `schemas.py`.

## Настройка

Скрипты читают `.env` в корне проекта (в том числе без установленного
`python-dotenv`) и переменные окружения процесса. Уже заданные переменные
окружения имеют приоритет над `.env`.

| Переменная | Назначение |
| --- | --- |
| `PARSER_DATABASE_URL` | Отдельное подключение для парсеров. Пустое значение использует `DATABASE_URL`. |
| `DATABASE_URL` | Основное подключение к PostgreSQL. |
| `PARSER_DATA_DIR` | Каталог для JSON-выгрузки вузов. По умолчанию `.parser-data/vuznavigator/`. |

Парсеры работают только с PostgreSQL. Если `DATABASE_URL` не задан, скрипт
завершится с подсказкой, что заполнить, без traceback. Нужен драйвер `psycopg`
из `backend/requirements.txt` — запускайте из `.venv` проекта.

Пример для локального PostgreSQL:

```sh
DATABASE_URL=postgresql://marshrut:marshrut-local@127.0.0.1:5432/marshrut
```

Роль PostgreSQL должна иметь доступ к схемам `vuznavigator` / `sponavigator` и
право создать их, если их ещё нет.

## Запуск

Из корня проекта:

```sh
.venv\Scripts\python -m backend.services.gosuslugi_parsers.build_vuznavigator
.venv\Scripts\python -m backend.services.gosuslugi_parsers.build_vuznavigator --year 2026 --workers 12
.venv\Scripts\python -m backend.services.gosuslugi_parsers.build_vuznavigator --no-json

.venv\Scripts\python -m backend.services.gosuslugi_parsers.build_sponavigator
.venv\Scripts\python -m backend.services.gosuslugi_parsers.build_sponavigator --page-size 1000
```

На Linux/macOS замените `.venv\Scripts\python` на `.venv/bin/python`.

Оба парсера одной командой (из корня проекта):

```sh
.venv\Scripts\python scripts\fill_navigators_db.py
.venv\Scripts\python scripts\fill_navigators_db.py --only spo
.venv\Scripts\python scripts\fill_navigators_db.py --dry-run
```

Параметры `build_vuznavigator`:

- `--year` — год приёмной кампании, по умолчанию `2026`.
- `--size` — размер страницы списка.
- `--workers` — число потоков для загрузки карточек.
- `--json` — путь к плоской JSON-выгрузке; пустая строка отключает запись.
- `--no-json` — не писать JSON-выгрузку (удобно в PowerShell, где `""` теряется).

Параметры `build_sponavigator`:

- `--org-page-size` — размер страницы организаций.
- `--page-size` — размер страницы специальностей.

Оба модуля принимают `--database-url`; по умолчанию используется
`PARSER_DATABASE_URL` или `DATABASE_URL`.

## Схема `vuznavigator`

| Таблица | Назначение |
| --- | --- |
| `countries` | Страны, `UNIQUE(name)`. |
| `regions` | Регионы, FK → `countries`. |
| `cities` | Города, `UNIQUE(name, region_id)`, FK → `regions`. |
| `websites` | Сайты, `UNIQUE(url)`, переиспользуются филиалами. |
| `education_levels` | Справочник уровней образования с `sort_order`. |
| `organizations` | Вузы и филиалы, PK = `organizationId`, FK → `cities`, `websites`, self. |
| `organization_education_levels` | M:N организация ↔ уровень образования. |
| `meta` | Параметры последней выгрузки. |

Представления: `vuznavigator.v_organizations` (плоская карточка) и
`vuznavigator.v_count_by_region` (число организаций и филиалов по регионам).

## Схема `sponavigator`

| Таблица | Назначение |
| --- | --- |
| `regions`, `cities` | География, `UNIQUE(name, region_id)`. |
| `education_levels`, `admission_bases` | Справочники уровней и баз приёма. |
| `form_education`, `form_payment`, `budget_levels` | Формы обучения и оплаты, уровни бюджета. |
| `specialties` | Специальности, `UNIQUE(code)`. |
| `organizations` | Организации СПО, PK = `okpo`, FK → `cities`, `regions`. |
| `programs` | Программы/специальности с местами, PK = `id` Госуслуг. |
| `subjects`, `program_subjects` | Предметы и связь M:N с программами. |
| `qualifications`, `program_qualifications` | Квалификации и связь M:N с программами. |
| `meta` | Параметры последней выгрузки. |

Представления: `sponavigator.v_programs`, `sponavigator.v_organizations` и
`sponavigator.v_summary`.

```sql
SELECT * FROM vuznavigator.v_count_by_region LIMIT 10;
SELECT * FROM sponavigator.v_summary;
```
