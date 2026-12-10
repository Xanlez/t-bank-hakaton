# Backend API

FastAPI-приложение. Сборка в `backend/main.py`, маршруты в `backend/api/`, схемы в `backend/schemas/`. Интерактивная документация доступна по `/docs`.

## Эндпоинты

| Метод и путь | Назначение | Сессия | Код |
| --- | --- | --- | --- |
| `POST /api/routes` | Четыре маршрута по анкете | Не нужна | `api/routes.py:14-17` |
| `PUT /api/profile` | Сохранить ответы, выбранные маршруты и прогресс | Нужна | `api/routes.py:20-25` |
| `POST /api/register` | Создать аккаунт и открыть сессию | — | `api/auth.py:34-43` |
| `POST /api/login` | Открыть сессию | — | `api/auth.py:46-53` |
| `POST /api/logout` | Закрыть сессию | — | `api/auth.py:56-61` |
| `GET /api/session` | Текущий аккаунт и сохранённый план | Необязательна | `api/auth.py:27-31` |
| `GET /health` | Проверка соединения с PostgreSQL | — | `main.py:43-46` |
| `GET /`, `/anketa`, `/privacy`, `/consent`, `/cookies` | Отдают собранный фронтенд | — | `api/pages.py` |

Все `POST` и `PUT` требуют заголовок `X-Marshrut-Request: 1`, иначе ответ `403`. Ответы `/api/*` идут с `Cache-Control: no-store`.

## Путь запроса на подбор

```mermaid
sequenceDiagram
    participant B as Браузер
    participant A as api/routes.py
    participant S as schemas/routes.py
    participant G as route_generation.py
    B->>A: POST /api/routes с анкетой
    A->>S: Questionnaire, проверка по shared/questions.json
    S-->>A: 422, если ответы не из справочника
    A->>G: RoutePreferences, анкета без согласий
    G-->>A: GenerationResult, ровно 4 маршрута
    A-->>B: 200, четыре маршрута
```

## Схемы

| Схема | Что описывает | Где |
| --- | --- | --- |
| `Restrictions` | Онлайн, переезд, бюджет в рублях, часы в неделю (`1-2`, `3-5`, `6+`) | `schemas/routes.py:17-21` |
| `Goal` | Режим `known`: до четырёх целей и необязательный срок | `schemas/routes.py:24-34` |
| `Exploration` | Режим `explore`: по одному ответу в каждой паре карточек | `schemas/routes.py:37-47` |
| `Consent` | Возраст, согласие, подтверждение родителя для младше 18 | `schemas/routes.py:50-61` |
| `Questionnaire` | Вся анкета | `schemas/routes.py:64-81` |
| `Route`, `RouteStep`, `RouteSource` | Маршрут: до 12 шагов, до 5 источников | `schemas/routes.py:87-106` |
| `GenerationResult` | Ровно четыре маршрута с разными `id` | `schemas/routes.py:109-116` |
| `SavedPlan`, `QuizProfile` | План с прогрессом по маршрутам и тело `PUT /api/profile` | `schemas/routes.py:119-147` |

## Пример: `POST /api/routes`

Запрос:

```json
{
  "education": "school_10",
  "city": "Екатеринбург",
  "restrictions": {"online": true, "relocation": true, "budget": 0, "weekly_time": "3-5"},
  "preparation": "basics",
  "direction": {"mode": "known", "targets": ["admission", "competition"], "deadline": "2028-07-01"},
  "consent": {"age": "minor", "processing": true, "parent": true}
}
```

Ответ содержит маршруты `admission`, `competition`, `portfolio`, `practice`. Первый из них (получен запуском `generate_routes` на этом запросе):

```json
{
  "id": "admission",
  "title": "Поступление через ЕГЭ",
  "summary": "Сравни требования и собери график поступления.",
  "steps": [
    {"title": "Сравни две программы", "description": "Сравни, какие ЕГЭ и дополнительные испытания нужны по двум направлениям."},
    {"title": "Выбери формат подготовки", "description": "При подборе начни с города «Екатеринбург». Бесплатная подготовка."},
    {"title": "Спланируй продолжение", "description": "Распредели следующие шаги до 01.07.2028."}
  ],
  "format": "Очно в своём городе, онлайн, с переездом",
  "workload": "Ориентир 3–5 ч/нед.",
  "cost": "Бесплатная подготовка",
  "tradeoff": "Понадобится регулярная подготовка к испытаниям.",
  "sources": [
    {"title": "Университет «Сириус» — поступление", "url": "https://siriusuniversity.ru/admission/informatsiya-po-priemu/"}
  ]
}
```

## Пример: `PUT /api/profile`

```json
{
  "answers": { "...": "та же анкета, что в POST /api/routes" },
  "plan": {
    "routes": [ "... четыре маршрута из ответа POST /api/routes ..." ],
    "progress_by_route": {"admission": [0], "competition": []}
  }
}
```

Ключи `progress_by_route` означают выбранные маршруты, значения — индексы выполненных шагов.

## Ответ с аккаунтом

`/api/session`, `/api/register`, `/api/login` и `/api/profile` возвращают одну форму:

```json
{"account": {"email": "name@example.ru", "answers": null, "plan": null}}
```

Без сессии `GET /api/session` возвращает `{"account": null}`.

## Коды ошибок

| Код | Когда |
| --- | --- |
| `401` | Неверная почта или пароль; сохранение без сессии |
| `403` | Нет заголовка `X-Marshrut-Request: 1` |
| `409` | Аккаунт с такой почтой уже есть |
| `422` | Анкета или план не прошли проверку; пароль короче 10 символов |
| `429` | Превышен лимит попыток входа |
| `503` | PostgreSQL недоступен |

## Запуск без Docker

Нужны Python 3.12+ и PostgreSQL.

```sh
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
DATABASE_URL=postgresql://user:password@127.0.0.1:5432/marshrut \
  SESSION_COOKIE_SECURE=false .venv/bin/uvicorn backend.main:app --reload
```
