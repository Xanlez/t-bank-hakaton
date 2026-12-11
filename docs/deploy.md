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
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Учётные данные для создания базового администратора при запуске. Пароль от 16 до 128 символов. |
| `ADMIN_BOOTSTRAP_SYNC_EXISTING` | При `true` запуск применяет пароль из `.env` и роль `admin` к существующему аккаунту с `ADMIN_EMAIL`. По умолчанию `false`. |
| `PARSER_DATABASE_URL` | Отдельная база для парсера, необязательна |
| `HADES_*` | Настройки модели для консультанта, см. [parser.md](parser.md) |

## Админка и обновление каталога

Кнопка «Войти» и сессия общие для всех аккаунтов. После входа аккаунт с ролью `admin` получает доступ к `/#/admin` через кнопку в шапке или в профиле.

Чтобы создать базового администратора при запуске, заполни `ADMIN_EMAIL` и `ADMIN_PASSWORD` в `.env`. Эти параметры используются только при создании аккаунта. Если аккаунт с этой почтой уже есть, приложение сохранит его пароль и роль. Назначить роль существующему аккаунту можно с сервера:

```sh
docker compose -p site -f docker-compose.prod.yml exec app python -m backend.services.admin_roles grant 'you@example.com'
```

Для локального запуска подойдёт `docker compose exec app python -m backend.services.admin_roles grant 'you@example.com'`. Чтобы снять роль с сервера, замени `grant` на `revoke`. После обновления страницы кнопка «Админка» появится рядом с профилем. На странице «Пользователи» администраторы могут назначать других администраторов и снимать права. Сервер проверяет роль по текущей сессии при каждом административном запросе и защищает роль последнего администратора.

Чтобы восстановить доступ к базовому аккаунту, задай `ADMIN_BOOTSTRAP_SYNC_EXISTING=true` и пересоздай приложение. При смене пароля старые сессии аккаунта закрываются. После восстановления верни значение `false`, чтобы дальнейшие изменения пароля и роли через приложение сохранялись после перезапуска. Аккаунт продолжит работать с паролем, сохранённым в виде хэша в PostgreSQL. На сервере используй HTTPS с `SESSION_COOKIE_SECURE=true`.

Сервис `navigator_worker` автоматически забирает задания из PostgreSQL и запускает парсеры Госуслуг. В проде Compose запускает его вместе с `app`, оба сервиса используют один `DATABASE_URL`. Роль БД должна иметь права на создание и обновление схем `vuznavigator` и `sponavigator`. Сервису нужен сетевой доступ к Госуслугам и PostgreSQL.

На вкладке «Вузы» укажи год кампании и запусти обновление. История показывает год задания и обновляет журнал по мере загрузки. Прогресс доходит до 100% после успешной публикации. При неполной выгрузке история показывает предупреждение, а действующий каталог остаётся доступен. Если статус остаётся «В очереди», проверь состояние обработчика командой `docker compose -p site -f docker-compose.prod.yml ps -a navigator_worker` и его журнал командой `docker compose -p site -f docker-compose.prod.yml logs --tail=100 navigator_worker`.

Ручные записи хранятся в `manual_organizations`. Каталог админки показывает их рядом с импортированными организациями. Для использования ручных записей в подборе нейросети понадобится подключить таблицу на стороне генератора.

## Проверка

`GET /health` выполняет `SELECT 1` и возвращает `{"status": "ok"}`. Этот же адрес использует healthcheck в обоих compose-файлах.
