# Парсер данных о поступлении

Исходный сборщик и снимки данных о МГУ и СПбГУ перенесены из [Xanlez/t-bank-hakaton](https://github.com/Xanlez/t-bank-hakaton/tree/dc533e7863133e69cafdfb9438cc48676d33694d). В комплекте данные приёмной кампании 2026 года. По этим снимкам можно проверить импорт и поиск, а даты и условия для нового набора нужно сверять с сайтами вузов.

## Запуск в Docker

Из корня проекта:

```sh
docker compose up --build -d
docker compose exec app python -m backend.services.parser.sync --skip-scrape
```

Команда загружает сохранённые снимки. При первом запуске используются файлы из `backend/services/parser/data/`. После успешного сбора с сайтов последующие импорты могут брать сохранённые локальные снимки. Повторный запуск сопоставляет записи по хэшу содержимого.

В серверной конфигурации используйте `docker compose -f docker-compose.prod.yml exec app …`.

## Что получает модель

- PostgreSQL хранит данные в `admissions.universities`, `admissions.programs`, `admissions.passing_scores` и `admissions.admission_sections`. История прогонов записывается в `admissions.sync_runs`.
- Экспорт содержит `knowledge_base/universities_kb.json` и Markdown-карточки вузов. В Docker они хранятся в `/var/lib/tfuture-parser` в отдельном томе.
- Модуль `consult_agent` умеет подобрать контекст из PostgreSQL. `--dry-run` выводит контекст без обращения к Hades. Генератор маршрутов сайта подключается к этому набору отдельно.

```sh
docker compose exec app python -m backend.services.parser.consult_agent --dry-run -q "Какие экзамены нужны для 01.03.02 в МГУ?"
docker compose exec app python -m backend.services.parser.print_all --uni spbu --level master
```

Для вызовов модели нужны адреса доступного из контейнера Hades. Консультант читает `HADES_PROXY_URL`, `HADES_500_URL`, `HADES_510_URL` и `HADES_WEB_CHAT_URL`. Модуль консультанта и генератор маршрутов FastAPI запускаются через разные точки входа.

## Обновление с сайтов

```sh
docker compose exec app python -m backend.services.parser.sync
```

Сборщик читает официальные страницы и PDF, формирует снимки и загружает целые снимки по каждому вузу. При сбое источника его предыдущие записи сохраняются. Частичный или неудачный прогон возвращает ненулевой код и записывается в `admissions.sync_runs`. Для пересборки файлов базы знаний при неизменных данных используется `--force-kb`.

## Запуск без Docker

```sh
.venv/bin/pip install -r backend/requirements.txt -r backend/services/parser/requirements.txt
DATABASE_URL=postgresql://localhost/marshrut .venv/bin/python -m backend.services.parser.sync --skip-scrape
```

Для отдельной базы задайте `PARSER_DATABASE_URL`. По умолчанию используется `DATABASE_URL`. Роль подключения должна иметь доступ к схеме `admissions` и возможность создать её при первом запуске, если её ещё нет. Для вывода файлов можно задать `PARSER_DATA_DIR`. При запуске без Docker по умолчанию используется `.parser-data/` в корне проекта.
