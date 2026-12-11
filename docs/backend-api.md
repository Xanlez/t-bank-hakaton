# Backend API

FastAPI-приложение. Сборка в `backend/main.py`, маршруты в `backend/api/`, схемы в `backend/schemas/`. Интерактивная документация доступна по `/docs`.

## Эндпоинты

| Метод и путь | Назначение | Сессия | Код |
| --- | --- | --- | --- |
| `POST /api/routes` | Четыре маршрута и ID временного онбординга | Не нужна | `api/routes.py` |
| `GET /api/onboarding`, `PATCH /api/onboarding` | Восстановить временный снимок или сохранить выбранную стратегию | Гостевая cookie | `api/routes.py` |
| `PUT /api/profile` | Перенести временный снимок в аккаунт или изменить выбор | Нужна | `api/routes.py` |
| `POST /api/register` | Создать аккаунт и открыть сессию | — | `api/auth.py:34-43` |
| `POST /api/login` | Открыть сессию | — | `api/auth.py:46-53` |
| `POST /api/logout` | Закрыть сессию | — | `api/auth.py:56-61` |
| `GET /api/session` | Текущий аккаунт и сохранённый план | Необязательна | `api/auth.py:27-31` |
| `GET /api/admin/catalog/{kind}`, `POST /api/admin/catalog/{kind}` | Каталог с фильтрами и добавление ручной записи | Администратор | `api/admin.py` |
| `GET /api/admin/imports/{kind}`, `POST /api/admin/imports/{kind}` | История и постановка импорта в очередь. Тип `vuz` принимает `campaign_year` в теле запроса. Для `spo` год не указывается. | Администратор | `api/admin.py` |
| `GET /api/admin/users`, `PUT /api/admin/users/role` | Поиск пользователей и назначение ролей | Администратор | `api/admin.py` |
| `GET /health` | Проверка соединения с PostgreSQL | — | `main.py` |
| `GET /`, `/anketa`, `/privacy`, `/consent`, `/cookies` | Отдают собранный фронтенд | — | `api/pages.py` |

Записывающие запросы API требуют заголовок `X-Marshrut-Request: 1`, иначе сервер возвращает `403`. Ответы `/api/*` идут с `Cache-Control: no-store`.

Если год запуска вузов опущен, применяется текущий год сервера. Повторный запуск за тот же год возвращает активное задание. Запрос за другой год во время активного импорта возвращает `409`. Ответ каталога содержит `campaign_year` опубликованного снимка, если год известен.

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
    A-->>B: 200, четыре маршрута, onboarding_id и гостевая cookie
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
| `SavedPlan`, `OnboardingSelection` | Сохранённый снимок маршрутов и выбор для `PUT /api/profile` | `schemas/routes.py` |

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

Ответ содержит маршруты `admission`, `competition`, `portfolio`, `practice`. В каждой стратегии предлагается от 4 до 8 шагов. Первый из них (получен запуском `generate_routes` на этом запросе):

```json
{
  "id": "admission",
  "title": "Поступление через ЕГЭ",
  "summary": "Сравни требования и собери график поступления.",
  "steps": [
    {"title": "Сравни две программы", "description": "Сравни, какие ЕГЭ и дополнительные испытания нужны по двум направлениям."},
    {"title": "Выбери формат подготовки", "description": "При подборе начни с города «Екатеринбург». Бесплатная подготовка."},
    {"title": "Проверь свой уровень", "description": "Реши пробный вариант или посмотри образец вступительного испытания. Отметь темы, которые нужно повторить."},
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
    "onboarding_id": "1e4644cb-a624-44cb-b92f-1d3349550404",
    "progress_by_route": {"admission": []}
}
```

При переносе временного снимка передай `onboarding_id` из ответа подбора и его гостевую cookie. Для изменения выбора в сохранённом снимке передай `onboarding_id: null`. Запрос содержит одну выбранную стратегию. Массив индексов поддерживает сохранённый прогресс.

## Ответ с аккаунтом

`/api/session`, `/api/register`, `/api/login` и `/api/profile` возвращают одну форму:

```json
{"account": {"email": "name@example.ru", "role": "user", "answers": null, "plan": null}}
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
