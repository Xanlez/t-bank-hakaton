# Парсер данных о поступлении

Сборщики МГУ и СПбГУ и снимки данных о приёмной кампании 2026 года перенесены из [Xanlez/t-bank-hakaton](https://github.com/Xanlez/t-bank-hakaton/tree/dc533e7863133e69cafdfb9438cc48676d33694d).

## Настройка

Парсер и консультант читают `.env` в корне проекта. При запуске значения, переданные в окружение процесса, имеют приоритет. Шаблон находится в [`.env.example`](../../../.env.example).

| Переменная | Назначение |
| --- | --- |
| `DATABASE_URL` | Основное подключение к PostgreSQL. |
| `PARSER_DATABASE_URL` | Отдельное подключение для парсера и консультанта. Пустое значение использует `DATABASE_URL`. |
| `PARSER_DATA_DIR` | Каталог для обновлённых снимков и экспорта. При запуске из Python по умолчанию используется `.parser-data/` в корне проекта. |
| `HADES_MODEL` | `Hades-5.0.0` по умолчанию или `Hades-5.1.0`. |
| `HADES_MODE` | `auto`, `backend`, `proxy` или `webchat`. По умолчанию `auto` пробует прямой бэкенд выбранной модели, затем веб-чат с выключенным поиском. |
| `HADES_500_URL` | Базовый адрес прямого бэкенда Hades 5.0.0 для режимов `backend` и `auto`. |
| `HADES_510_URL` | Базовый адрес прямого бэкенда Hades 5.1.0 для режимов `backend` и `auto`. |
| `HADES_PROXY_URL` | Базовый адрес прокси Hades для режима `proxy`. |
| `HADES_WEB_CHAT_URL` | Базовый адрес веб-чата Hades для режимов `webchat` и `auto`. |

Для режима `backend` заполните адрес выбранной модели. Для `proxy` и `webchat` заполните соответствующий адрес. Подставляйте базовый адрес, например `http://hades:8082`. Консультант сам добавляет путь API. Для импорта и `--dry-run` настройки Hades можно оставить пустыми.

## Импорт из Python

Из корня проекта создайте виртуальное окружение и заполните строку подключения в `.env` или передайте её в окружение.

```sh
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt -r backend/services/parser/requirements.txt
.venv/bin/python -m backend.services.parser.sync --skip-scrape
```

При первом импорте используются снимки из `data/`. После успешного сбора с сайтов импорт берёт сохранённые локальные снимки, если они доступны. Роль PostgreSQL должна иметь доступ к схеме `admissions` и право создать её, если её ещё нет.

Чтобы обновить данные с официальных страниц и PDF, запустите `.venv/bin/python -m backend.services.parser.sync`. При сбое источника его предыдущие записи сохраняются. Для пересборки файлов базы знаний при неизменных данных используется `--force-kb`.

## Данные и консультант

PostgreSQL хранит данные в `admissions.universities`, `admissions.programs`, `admissions.passing_scores` и `admissions.admission_sections`. История прогонов записывается в `admissions.sync_runs`. Экспорт содержит `knowledge_base/universities_kb.json` и Markdown-карточки вузов.

```sh
.venv/bin/python -m backend.services.parser.consult_agent --check
.venv/bin/python -m backend.services.parser.consult_agent \
  --dry-run -q "Какие экзамены нужны для 01.03.02 в МГУ?"
```

`--dry-run` выводит контекст из PostgreSQL. После настройки Hades уберите этот флаг для обычного запроса. Для точных вопросов консультант может собрать ответ прямо из БД. Добавьте `--llm-only`, чтобы проверить именно вызов модели. `--model` и `--mode` переопределяют настройки из окружения для одного вызова.
