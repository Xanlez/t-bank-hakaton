# Парсеры навигаторов Госуслуг

Два сборщика справочников Госуслуг, приведённые к архитектуре проекта:
читают открытые JSON-эндпоинты и пишут результат в PostgreSQL через
`SQLAlchemy` и общий движок из [`backend/db/session.py`](../../db/session.py).

| Модуль | Что собирает | Схема PostgreSQL |
| --- | --- | --- |
| `build_vuznavigator` | вузы, специальности, цены, календарь приёма (vuznavigator) | `vuznavigator` |
| `build_sponavigator` | организации СПО, специальности и места | `sponavigator` |

Повторный запуск идемпотентен: справочники обновляются по естественным
ключам, организации и программы — по своим идентификаторам, связи
перезаписываются для обработанных записей.

Модели вузов и СПО находятся в `backend/db/models/gosuslugi/vuz/` и `backend/db/models/gosuslugi/spo/`. Скрипты `build_*navigator.py` загружают данные и управляют последовательностью импорта. `normalize_*.py` преобразуют поля Госуслуг, `crud/` записывает организации, программы и связи, а `backend/db/crud/bulk.py` содержит общие операции пакетной записи. DDL представлений и подготовка схем остались в `schemas.py`.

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
.venv\Scripts\python -m backend.services.gosuslugi_parsers.build_vuznavigator --limit 20      # быстрый тест
.venv\Scripts\python -m backend.services.gosuslugi_parsers.build_vuznavigator --no-events --no-links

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

- `--year` — год приёмной кампании, по умолчанию текущий год.
- `--size` — размер страницы списка.
- `--workers` — число потоков для карточек, программ, календаря и ссылок.
- `--program-page-size` — размер страницы образовательных программ.
- `--event-page-size` — размер страницы календаря приёма.
- `--limit` — обработать только первые N вузов (0 — все), удобно для проверки.
- `--no-programs` — не загружать специальности и цены.
- `--no-events` — не загружать календарь приёма.
- `--no-links` — не загружать полезные ссылки карточек.
- `--json` — путь к плоской JSON-выгрузке вузов; пустая строка отключает запись.
- `--json-programs` — путь к JSON-выгрузке специальностей и цен (по умолчанию не пишется).
- `--no-json` — не писать JSON-выгрузки (удобно в PowerShell, где `""` теряется).

Вузы загружаются порциями во временный файл. После успешной загрузки всех порций данные публикуются
одной транзакцией. Если источник отдал только часть страниц, действующий каталог остаётся прежним.
Полный импорт публикует одну кампанию и удаляет из активного каталога отсутствующие в новом снимке
организации, программы и события. Запуск с `--limit` или `--no-*` обновляет часть опубликованной
кампании. Для смены года в заполненном каталоге нужен полный импорт.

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
| `specialties` | Укрупнённые специальности ОКСО (код + название), `UNIQUE(code)`. |
| `directions` | Направления подготовки, `UNIQUE(code)`, FK → `specialties`. |
| `education_forms` | Формы обучения: очная, очно-заочная, заочная. |
| `place_types` | Типы мест: КЦП, особая/отдельная/целевая квота, платные. |
| `program_variants` | Конкретные образовательные программы с длительностью в месяцах. |
| `programs` | Предложения вуза: специальность, уровень, форма, тип мест, места, **цена за год**. |
| `program_directions` | M:N программа ↔ направление подготовки. |
| `program_variants_link` | M:N программа ↔ вариант программы. |
| `admission_events` | Этапы приёмной кампании: сроки, уровень, форма, тип мест. |
| `organization_links` | Полезные ссылки карточки: правила приёма, олимпиады, достижения, VK. |
| `meta` | Параметры последней выгрузки. |

Цены хранятся в `programs.cost_of_study` и `programs.cost_of_study_foreigner`
как `numeric(14,2)` — стоимость обучения за год в рублях. Для бюджетных мест
источник отдаёт `0`; при анализе цен используйте фильтр `cost_of_study > 0`.

Представления:

| Представление | Содержимое |
| --- | --- |
| `v_organizations` | Плоская карточка вуза + число программ, специальностей и минимальная цена. |
| `v_count_by_region` | Число организаций и филиалов по регионам. |
| `v_programs` | Все предложения: вуз, город, специальность, уровень, форма, тип мест, цена, направления, названия программ. |
| `v_organization_specialties` | Специальности вуза со числом программ, мест, диапазоном цен. |
| `v_specialty_prices` | Сводка цен по специальностям: вузы, программы, min/avg/max цена, места. |

```sql
SELECT * FROM vuznavigator.v_organizations LIMIT 10;
SELECT * FROM vuznavigator.v_organization_specialties
 WHERE organization_id = 87 ORDER BY min_cost NULLS LAST;
SELECT * FROM vuznavigator.v_specialty_prices ORDER BY avg_cost DESC NULLS LAST LIMIT 20;
SELECT specialty, min(cost_of_study), max(cost_of_study)
  FROM vuznavigator.v_programs WHERE cost_of_study > 0
 GROUP BY specialty ORDER BY 2 DESC LIMIT 20;
```

## Что именно даёт `educational-programs/items`

`POST /api/vuz-navigator/public/v1/<ГОД>/educational-programs/items` с телом
`{"educationLevelsIds": [], "oksoCodes": [], "educationFormsIds": [],
"subjectsEgeIds": [], "orgId": <id>}` возвращает по одному предложению вуза:

- `oksoCode` / `oksoName` — специальность;
- `directions` — направления подготовки с кодами;
- `programs` — конкретные программы и срок обучения в месяцах;
- `educationLevelId` / `educationFormId` / `placeTypeId` — уровень, форма, тип мест;
- `numberPlaces` — количество мест;
- `costOfStudy` / `costOfStudyForeigner` — цена за год;
- набор флагов: портфолио, медосмотр, иностранцы, только ВО/СПО и т.п.;
- `ds` / `topDs` / `topDsStar` — бейджи витрины «Data Science», «Топ Data Science»,
  «Топ Data Science со звездой» (по CSS-классам `tag-data-science-*`); в БД это
  колонки `data_science`, `top_data_science`, `top_data_science_star`.

Вступительные испытания (предметы и минимальные баллы) отдаёт только
эндпоинт `educational-programs` с обязательными `educationLevelId` и
`oksoCode`, то есть отдельным запросом на каждую пару «уровень + специальность».
В выгрузку они не включены, чтобы не делать десятки тысяч запросов.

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
