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
