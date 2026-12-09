<<<<<<< HEAD
# База данных (PostgreSQL) и база знаний о поступлении: МГУ и СПбГУ (2026)

Собранные с официальных сайтов приёмных комиссий и образовательных порталов структурированные данные о поступлении, правилах приёма, сроках, контактах, стоимости, проходных баллах и всех направлениях подготовки, сохраняемые в **PostgreSQL** (с автоматическим обновлением раз в 3 часа) и **базу знаний о вузах**.

## Структура проекта

```text
.
├── README.md
├── requirements.txt
├── docker-compose.yml      # Быстрый запуск локального PostgreSQL 16
├── scripts/
│   ├── scrape_msu.py       # Сборщик данных МГУ (cpk.msu.ru, msu.ru/entrance, PDF 2026)
│   ├── scrape_spbu.py      # Сборщик данных СПбГУ (abiturient.spbu.ru, spbu.ru, PDF 2026)
│   ├── db.py               # Схема, индексы, сравнение по SHA-256 хэшу и загрузчик в PostgreSQL
│   ├── build_kb.py         # Генератор базы знаний из PostgreSQL (JSON + Markdown)
│   ├── sync.py             # Пайплайн синхронизации раз в 3 часа (скрапинг -> PostgreSQL -> БЗ)
│   ├── print_all.py        # Вывод всех данных из PostgreSQL в консоль
│   └── consult_agent.py    # Консультант: PostgreSQL + API Project Hades (v5.0.0 / v5.1.0)
└── data/
    ├── knowledge_base/
    │   ├── universities_kb.json  # Структурированная база знаний (JSON)
    │   ├── msu.md                # Карточка МГУ (адрес, контакты, общежития, сводка)
    │   └── spbu.md               # Карточка СПбГУ (адрес, контакты, сводка)
    ├── msu/                # Сырые JSON и тексты 9 PDF-документов МГУ
    └── spbu/               # Сырые JSON и тексты 8 PDF-документов СПбГУ
```

## Таблицы PostgreSQL (БД `universities_db`)

Настройка подключения через переменную окружения:
- `DATABASE_URL` (по умолчанию `postgresql://postgres@127.0.0.1:5432/universities_db`)

Таблицы:
- `universities` — базовая информация о вузах (название, год основания, город, адрес, ректор, контакты, сайты, общежития).
- `programs` — 771 образовательная программа (443 МГУ + 328 СПбГУ) с `JSONB`-массивом `exams` (ЕГЭ/ДВИ, приоритеты, мин. баллы), местами и стоимостью.
- `passing_scores` — 241 запись проходных баллов на бюджет МГУ (2024–2026 гг.).
- `admission_sections` — 16 текстовых разделов (правила, календарь приёма, FAQ, олимпиады, квоты, контакты).
- `sync_runs` — журнал всех синхронизаций (время старта/завершения, статус, количество программ, `has_changes`, `diff_stats`, ошибки).

### Отслеживание изменений по хэшу
В таблицах `universities`, `programs`, `passing_scores` и `admission_sections` автоматически сохраняются поля:
- `content_hash` — SHA-256 хэш содержимого записи;
- `data_changed` (`BOOLEAN`) — `true`, если запись новая или изменилась при последней синхронизации, иначе `false`;
- `last_changed_at` — время последнего реального изменения.

## Установка зависимостей, запуск PostgreSQL и синхронизации

```bash
# 0. Создать виртуальное окружение и установить зависимости
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 1. Запустить PostgreSQL (например, через Docker или системный сервис)
docker compose up -d
# либо на Arch Linux: sudo systemctl enable --now postgresql

# 2. Загрузить данные в PostgreSQL и пересобрать базу знаний
.venv/bin/python3 scripts/sync.py --skip-scrape   # из уже скачанных JSON
.venv/bin/python3 scripts/sync.py                 # полный сбор с сайтов + загрузка в PostgreSQL
.venv/bin/python3 scripts/sync.py --force-kb      # принудительно пересобрать БЗ

# 3. Вывести всё из PostgreSQL в консоль
.venv/bin/python3 scripts/print_all.py
```

## Автообновление раз в 3 часа

```bash
# Фоновый цикл
python3 scripts/sync.py --daemon --interval-hours 3
```

Или через `cron`:
```cron
0 */3 * * * cd /home/xanlez/projects/t-bank-hakaton && /usr/bin/python3 scripts/sync.py >> data/sync.log 2>&1
```

## Интеграция с Project Hades (v5.0.0 / v5.1.0)

Скрипт `scripts/consult_agent.py` подключает PostgreSQL к моделям из локального `../Ai-Assistant` (без `4.1.2`):
- `HADES_PROXY_URL` (`http://localhost:8080/v1/chat/completions`) — единый RAG-прокси с маршрутизацией по полю `model` (`Hades-5.0.0`, `Hades-5.1.0`).
- Прямые бэкенды `llama-server` (сохраняют `system`-промпт с данными из PostgreSQL):
  - `Hades-5.0.0` (Flagship, `Q4_K_M`, по умолчанию) → `http://127.0.0.1:8082/v1/chat/completions`
  - `Hades-5.1.0` (Thinking) → `http://127.0.0.1:8083/v1/chat/completions`
- `HADES_WEB_CHAT_URL` (`http://localhost:7860/api/chat`) — API веб-чата `web_chat_hades.py`.

```bash
# Проверить доступность PostgreSQL и API Hades (8080, 8082, 8083, 7860)
.venv/bin/python3 scripts/consult_agent.py --check

# Задать вопрос (по умолчанию используется Hades-5.0.0 с контекстом 8K)
.venv/bin/python3 scripts/consult_agent.py -q "Какие ЕГЭ и сколько мест на ФКН / ВМК МГУ?"

# Интерактивный режим или выбор модели с рассуждениями (Hades-5.1.0)
.venv/bin/python3 scripts/consult_agent.py
.venv/bin/python3 scripts/consult_agent.py --model Hades-5.1.0 --mode proxy

# Посмотреть контекст из PostgreSQL без вызова модели
.venv/bin/python3 scripts/consult_agent.py --dry-run -q "Проходной балл ВМК МГУ"
```
=======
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
>>>>>>> master
