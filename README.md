# Т-Будущее

Хакатонный прототип навигатора в ИТ. Главная доступна по `/`, анкета — по `/anketa`. После пяти шагов можно сравнить четыре демонстрационные стратегии, добавить несколько в план и отмечать выполненные задачи. Вход по электронной почте и паролю позволяет сохранять ответы, выбранные маршруты и прогресс в PostgreSQL.

## Структура проекта

- `frontend/` — React, настройки Vite, стили и статические файлы.
- `backend/main.py` — точка входа FastAPI.
- `backend/api/` — HTTP-маршруты, `backend/schemas/` — структуры и валидация API.
- `backend/services/` — авторизация, сохранение профиля и генерация маршрутов.
- `backend/db/` — модели SQLAlchemy, подключение и подготовка схемы PostgreSQL.
- `shared/questions.json` — варианты класса или курса и пары интересов для анкеты и серверной проверки.
- В корне лежат Dockerfile, Compose и настройки окружения.

## Локальный запуск в Docker

Из корня проекта запустите приложение и PostgreSQL. Локальная конфигурация работает без `.env`.

```sh
docker compose up --build -d
```

Сайт будет доступен по адресу `http://localhost:8080`. Если порт 8080 занят, укажите другой при запуске, например `MARSHRUT_PORT=8081 docker compose up --build -d`.

Команда `docker compose down` остановит сервисы и сохранит данные PostgreSQL в томе.

## Деплой

Docker Compose собирает React/Vite и отдаёт сборку через FastAPI. Панель должна передать `PROJECT_CONTAINER_NAME`, а внешний PostgreSQL должен быть доступен через `DATABASE_URL`. Скопируйте `.env.example` в `.env` и заполните параметры. Сеть `proxy_net` и маршрут Caddy до имени контейнера на порту 80 готовит сервер.

```sh
docker compose -f docker-compose.prod.yml up -d --build
```

При старте SQLAlchemy создаёт недостающие таблицы и дополняет раннюю схему профилей. Для подключения используется `DATABASE_URL` с адресом `postgresql://…` или `postgresql+psycopg://…`. В `/health` проверяется соединение с базой. В продакшене cookie сессии передаётся по HTTPS.

## Разработка

Нужны Node.js 22.12+, Python 3.12+ и PostgreSQL. Укажите строку подключения к локальной базе. Для HTTP на localhost установите `SESSION_COOKIE_SECURE=false`.

```sh
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
DATABASE_URL=postgresql://localhost/marshrut SESSION_COOKIE_SECURE=false \
  .venv/bin/uvicorn backend.main:app --reload
```

В другом терминале запустите Vite и откройте URL из вывода команды. Запросы к `/api` проксируются на FastAPI на порту 8000.

```sh
cd frontend
npm ci
npm run dev
```

## Генерация маршрутов

`POST /api/routes` принимает анкету и возвращает четыре маршрута. Точка подключения модели — `generate_routes` в `backend/services/route_generation.py`. Сейчас функция возвращает демонстрационные маршруты. Она получает только предпочтения для подбора. `PUT /api/profile` сохраняет снимок результата, выбранные маршруты и прогресс вошедшего пользователя. Контракт доступен в `/docs`.

Согласие взрослого и подтверждение родителя для несовершеннолетнего проверяются сервером как поля прототипа. Перед пилотом с реальными пользователями нужен согласованный процесс подтверждения полномочий родителя.

## Импорт данных о поступлении

Парсер МГУ и СПбГУ расположен в [backend/services/parser/](backend/services/parser/README.md). Для первого запуска можно загрузить снимки из репозитория в PostgreSQL и собрать JSON-базу знаний без запросов к сайтам вузов.

```sh
docker compose up --build -d
docker compose exec app python -m backend.services.parser.sync --skip-scrape
```

Парсер использует схему `admissions`. Сайт запускается отдельно от импорта. Формат базы знаний, обновление с сайтов и проверка контекста для модели описаны в [инструкции парсера](backend/services/parser/README.md).

## Документы

Исходники страниц `/privacy`, `/consent` и `/cookies` лежат в `policy_docs/`. Они отображаются как проекты. Перед использованием с реальными данными сверьте реквизиты оператора и функции из документов с фактической реализацией.
