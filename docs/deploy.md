# Запуск и деплой

Один образ: Vite собирает фронтенд, FastAPI отдаёт его и обслуживает API. Требования панели деплоя описаны в [instruction_for_deploy](../instruction_for_deploy) и кратко в [AGENTS.md](../AGENTS.md).

## Стадии Dockerfile

```mermaid
flowchart LR
    fe["frontend<br/>node:22-alpine, npm run build"] --> app
    dep["dependencies<br/>venv и backend/requirements.txt"] --> app["app<br/>uvicorn на 0.0.0.0:80"]
    dep --> pdep["parser-dependencies<br/>плюс parser/requirements.txt"]
    pdep --> parser["parser<br/>sync.py --skip-scrape"]
```

В образ `app` пакет парсера не копируется. Оба образа работают от пользователя `10001`.

## Локально

```sh
docker compose up --build -d --wait
curl -fsS http://localhost:8080/health
```

| Сервис | Что это |
| --- | --- |
| `app` | Сайт на `127.0.0.1:${MARSHRUT_PORT:-8080}` |
| `db` | PostgreSQL 16, том `postgres_data` |
| `parser` | Профиль `parser`, запускается вручную, том `parser_data` |

Файл `.env` для локального запуска не нужен. Если порт занят: `MARSHRUT_PORT=8081 docker compose up --build -d --wait`.

## На сервере

```sh
cp .env.example .env   # заполнить DATABASE_URL и PROJECT_CONTAINER_NAME
docker compose -f docker-compose.prod.yml up --build -d --wait
```

- PostgreSQL внешний, подключение по `DATABASE_URL`.
- Контейнер подключён к внешней сети `proxy_net`, TLS и порты 80 и 443 обслуживает серверный Caddy.
- `SESSION_COOKIE_SECURE=true` для HTTPS.
- Импорт снимков парсера: `docker compose -f docker-compose.prod.yml run --rm --build parser`.

## Переменные окружения

| Переменная | Назначение |
| --- | --- |
| `PROJECT_CONTAINER_NAME` | Имя контейнера, по которому Caddy направляет трафик |
| `DATABASE_URL` | Подключение к PostgreSQL |
| `SESSION_COOKIE_SECURE` | `true` на сервере, `false` локально |
| `PARSER_DATABASE_URL` | Отдельная база для парсера, необязательна |
| `HADES_*` | Настройки модели для консультанта, см. [parser.md](parser.md) |

## Проверка

`GET /health` выполняет `SELECT 1` и возвращает `{"status": "ok"}`. Этот же адрес использует healthcheck в обоих compose-файлах.
