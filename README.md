# База данных (MongoDB) и база знаний о поступлении: МГУ и СПбГУ (2026)

Собранные с официальных сайтов приёмных комиссий и образовательных порталов структурированные данные о поступлении, правилах приёма, сроках, контактах, стоимости, проходных баллах и всех направлениях подготовки, сохраняемые в **MongoDB** (с автоматическим обновлением раз в 3 часа) и **базу знаний о вузах**.

## Структура проекта

```text
.
├── README.md
├── requirements.txt
├── docker-compose.yml      # Быстрый запуск локальной MongoDB 7
├── scripts/
│   ├── scrape_msu.py       # Сборщик данных МГУ (cpk.msu.ru, msu.ru/entrance, PDF 2026)
│   ├── scrape_spbu.py      # Сборщик данных СПбГУ (abiturient.spbu.ru, spbu.ru, PDF 2026)
│   ├── db.py               # Индексы и загрузчик данных в MongoDB
│   ├── build_kb.py         # Генератор базы знаний из MongoDB (JSON + Markdown)
│   ├── sync.py             # Пайплайн синхронизации раз в 3 часа (скрапинг -> MongoDB -> БЗ)
│   ├── print_all.py        # Вывод всех данных из MongoDB в консоль
│   └── consult_agent.py    # Консультант: MongoDB + API Project Hades (v3.3.0)
└── data/
    ├── knowledge_base/
    │   ├── universities_kb.json  # Структурированная база знаний (JSON)
    │   ├── msu.md                # Карточка МГУ (адрес, контакты, общежития, сводка)
    │   └── spbu.md               # Карточка СПбГУ (адрес, контакты, сводка)
    ├── msu/                # Сырые JSON и тексты 9 PDF-документов МГУ
    └── spbu/               # Сырые JSON и тексты 8 PDF-документов СПбГУ
```

## Коллекции MongoDB (БД `universities_db`)

Настройка подключения через переменные окружения:
- `MONGO_URI` (по умолчанию `mongodb://localhost:27017/`)
- `MONGO_DB` (по умолчанию `universities_db`)

Коллекции:
- `universities` — базовая информация о вузах (название, год основания, город, адрес, ректор, контакты, сайты, общежития).
- `programs` — 771 образовательная программа (443 МГУ + 328 СПбГУ) со встроенным массивом `exams` (ЕГЭ/ДВИ, приоритеты, мин. баллы), местами и стоимостью.
- `passing_scores` — 241 запись проходных баллов на бюджет МГУ (2024–2026 гг.).
- `admission_sections` — 16 текстовых разделов (правила, календарь приёма, FAQ, олимпиады, квоты, контакты).
- `sync_runs` — журнал всех синхронизаций (время старта/завершения, статус, количество программ, ошибки).

## Запуск MongoDB и синхронизации

```bash
# 1. Запустить MongoDB (например, через Docker) или указать внешний MONGO_URI
docker compose up -d

# 2. Загрузить данные в MongoDB и пересобрать базу знаний
python3 scripts/sync.py --skip-scrape   # из уже скачанных JSON
python3 scripts/sync.py                 # полный сбор с сайтов + загрузка в MongoDB

# 3. Вывести всё из MongoDB в консоль
python3 scripts/print_all.py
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

## Интеграция с Project Hades (v5.0.0 / v5.1.0 / v4.1.2)

Скрипт `scripts/consult_agent.py` подключает MongoDB к мультимодельному стеку из локального `../Ai-Assistant`:
- `HADES_PROXY_URL` (`http://localhost:8080/v1/chat/completions`) — единый RAG-прокси с маршрутизацией по полю `model` (`Hades-5.0.0`, `Hades-5.1.0`, `Hades-4.1.2`).
- Прямые бэкенды `llama-server` (сохраняют `system`-промпт с данными из MongoDB):
  - `Hades-5.0.0` (Flagship, `Q4_K_M`, по умолчанию) → `http://127.0.0.1:8082/v1/chat/completions`
  - `Hades-5.1.0` (Thinking) → `http://127.0.0.1:8083/v1/chat/completions`
  - `Hades-4.1.2` (BitNet 1.58-bit) → `http://127.0.0.1:8081/v1/chat/completions`
- `HADES_WEB_CHAT_URL` (`http://localhost:7860/api/chat`) — API веб-чата `web_chat_hades.py`.

```bash
# Проверить доступность MongoDB и всех API Hades (8080, 8082, 8083, 8081, 7860)
python3 scripts/consult_agent.py --check

# Задать вопрос (по умолчанию используется Hades-5.0.0)
python3 scripts/consult_agent.py -q "Какие ЕГЭ и сколько мест на ФКН / ВМК МГУ?"

# Выбрать модель с рассуждениями (Hades-5.1.0) или прокси (:8080)
python3 scripts/consult_agent.py --model Hades-5.1.0 --mode proxy
```
