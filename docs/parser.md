# Парсер и консультант

Пакет `backend/services/parser/` собирает данные о поступлении в МГУ и СПбГУ, грузит их в PostgreSQL и готовит контекст для модели Hades. Запускается отдельной задачей и с сайтом не связан. Настройка и переменные окружения описаны в [README парсера](../backend/services/parser/README.md).

## Конвейер

```mermaid
flowchart LR
    s1[scrape_msu.py] --> snap["Снимки JSON<br/>data/msu, data/spbu"]
    s2[scrape_spbu.py] --> snap
    snap --> sync[sync.py<br/>проверка снимка]
    sync --> db[(db.py<br/>схема admissions)]
    db --> kb["build_kb.py<br/>universities_kb.json и Markdown"]
    db --> ag[consult_agent.py]
    ag --> f{"Точный вопрос?"}
    f -- да --> t[Шаблонный ответ из БД]
    f -- нет --> h["Контекст для Hades"]
```

## Файлы

| Файл | Что делает |
| --- | --- |
| `scrape_msu.py`, `scrape_spbu.py` | Собирают страницы и PDF приёмных комиссий |
| `sync.py` | Запускает сбор или берёт готовые снимки, грузит в базу, пишет историю прогонов |
| `db.py` | Схема `admissions`, upsert и сравнение записей по SHA-256 |
| `build_kb.py` | Выгружает `universities_kb.json` и карточки вузов |
| `consult_agent.py` | CLI-консультант: поиск по базе, шаблонные ответы, вызов Hades |
| `print_all.py` | Печатает содержимое базы в консоль |
| `config.py` | Переменные окружения и пути к данным |
| `data/` | Снимки приёмной кампании 2026 года |

## Снимки в репозитории

| Вуз | Бакалавриат и специалитет | Магистратура | Проходные баллы |
| --- | --- | --- | --- |
| МГУ | 311 записей | 132 записи | 2024, 2025, 2026 |
| СПбГУ | 131 запись | 197 записей | нет |

## Таблицы схемы `admissions`

```mermaid
erDiagram
    universities ||--o{ programs : has
    universities ||--o{ passing_scores : has
    universities ||--o{ admission_sections : has
    programs {
        text program_key UK
        text level
        text code
        text program_name
        text faculty
        int budget_seats
        int paid_seats
        jsonb exams
        text content_hash
    }
    passing_scores {
        int year
        text faculty
        text program_name
        text passing_score
    }
    admission_sections {
        text section_key
        text title
        text content
        text source_url
    }
    sync_runs {
        timestamptz started_at
        text status
        jsonb diff_stats
    }
```

У каждой записи есть `content_hash`, `data_changed` и `last_changed_at`: при импорте запись обновляется, только если изменился её хэш.

## Команды

```sh
# Импорт готовых снимков
docker compose run --rm --build parser

# Контекст для вопроса без вызова модели
docker compose run --rm parser -m backend.services.parser.consult_agent \
  --dry-run -q "Какие экзамены нужны для 01.03.02 в МГУ?"

# Проверка доступности базы и адресов Hades
docker compose run --rm parser -m backend.services.parser.consult_agent --check
```

`sync.py` принимает `--skip-scrape`, `--force-kb`, `--daemon` и `--interval-hours`.

## Hades

Hades — внешняя модель, в репозиторий не входит. Консультант умеет три режима: прямой бэкенд (`/v1/chat/completions`), прокси и веб-чат. Адреса задаются переменными `HADES_500_URL`, `HADES_510_URL`, `HADES_PROXY_URL`, `HADES_WEB_CHAT_URL`. Без них работают импорт, `--dry-run` и шаблонные ответы.

## Ограничения

- Источников кейса (Т-Образование, ОЦ «Сириус», НТУ «Сириус») парсер не собирает.
- `POST /api/routes` данные парсера не использует.
- Консультант отдаёт проходные баллы прошлых лет. По условиям кейса сервис не прогнозирует баллы, поэтому в интерфейсе их нельзя подавать как ориентир на будущее.
