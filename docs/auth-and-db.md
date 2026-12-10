# Авторизация и база данных

Вход по почте и паролю, сессия в cookie, данные в PostgreSQL. Код: `backend/services/auth.py`, `backend/services/profiles.py`, `backend/db/`.

## Таблицы приложения

```mermaid
erDiagram
    accounts ||--o| profiles : has
    accounts ||--o{ sessions : has
    accounts {
        bigint id PK
        text email UK
        text password_hash
    }
    profiles {
        bigint account_id PK
        jsonb answers
        jsonb route_plan
        text consent_version
        timestamptz consent_recorded_at
        timestamptz updated_at
    }
    sessions {
        bytea token_hash PK
        bigint account_id FK
        timestamptz expires_at
    }
    auth_attempts {
        bytea bucket PK
        bigint window_start PK
        int attempts
    }
```

Модели находятся в `backend/db/models/`. Аккаунты и сессии лежат в `accounts.py`, снимки анкет в `onboarding.py`, расширенные данные профиля в `profile.py`, ручной каталог и очередь импорта в `catalog.py`. При старте `backend/db/schema.py` создаёт таблицы и применяет совместимые изменения к старым схемам. `backend/db/retention.py` удаляет просроченные записи при запуске и во время работы приложения.

## Как устроен вход

| Что | Как сделано | Где |
| --- | --- | --- |
| Пароль | Argon2 через `pwdlib`, минимум 10 символов при регистрации | `services/auth.py:15`, `api/auth.py:36` |
| Токен сессии | `token_urlsafe(32)`, в базе хранится SHA-256 | `services/auth.py:48-57` |
| Cookie | `marshrut_session`, `HttpOnly`, `SameSite=Lax`, 7 дней | `api/auth.py:23`, `config.py:7-10` |
| Защита от CSRF | Обязательный заголовок `X-Marshrut-Request: 1` на `POST` и `PUT` | `api/dependencies.py:11-17` |
| Лимит попыток | 150 на адрес клиента и 12 на почту за 10 минут | `services/auth.py:60-76` |
| Защита от перебора почт | Проверка пароля по фиктивному хэшу, если аккаунта нет | `services/auth.py:16`, `25-29` |

Известная проблема: адрес клиента берётся из `request.client.host`. За серверным Caddy это, вероятно, адрес прокси, и лимит 150 попыток становится общим на всех. Нужно проверить на сервере и при необходимости задать uvicorn доверенные прокси.

## Сохранение профиля

`store_profile` (`services/profiles.py:12-39`) делает upsert по `account_id`. Ответы анкеты и план пишутся целиком в `answers` и `route_plan`. Дата согласия обновляется, только если изменились ответы или версия согласия (`CONSENT_VERSION` в `config.py`).

Сервер не пересобирает маршруты при сохранении: он принимает план от браузера и проверяет только его форму.

## Переменные окружения

| Переменная | Назначение |
| --- | --- |
| `DATABASE_URL` | Подключение к PostgreSQL, обязательна |
| `SESSION_COOKIE_SECURE` | `false` для локального HTTP, по умолчанию `true` |
