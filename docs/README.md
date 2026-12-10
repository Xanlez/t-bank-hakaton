# Документация «Т-Будущее»

Документация разбита по модулям. Каждый файл отвечает на вопросы «что делает модуль», «где лежит код» и «что в нём пока заглушка».

| Документ | О чём |
| --- | --- |
| [frontend.md](frontend.md) | Главная, анкета, экран сравнения, вход |
| [backend-api.md](backend-api.md) | HTTP-эндпоинты, схемы запросов и ответов, примеры |
| [auth-and-db.md](auth-and-db.md) | Аккаунты, сессии, лимит попыток, таблицы PostgreSQL |
| [route-generation.md](route-generation.md) | Как сейчас собираются маршруты и чем это заменить |
| [parser.md](parser.md) | Сборщики МГУ и СПбГУ, схема `admissions`, консультант Hades |
| [deploy.md](deploy.md) | Docker, локальный запуск, сервер |
| [../security.md](../security.md) | Защита данных и 152-ФЗ |
| [../IDEAS.md](../IDEAS.md) | Идеи развития и сценарии для жюри |

## Как части связаны

```mermaid
flowchart LR
    user(["Пользователь"]) --> fe[Фронтенд<br/>React + Vite]
    fe -- "/api/*" --> api[FastAPI<br/>backend/api]
    api --> gen[Подбор маршрутов<br/>route_generation.py]
    api --> auth["Авторизация и профили<br/>services/auth.py, profiles.py"]
    auth --> db[(PostgreSQL<br/>схема public)]
    shared[shared/questions.json] --> fe
    shared --> api

    subgraph parser["Отдельная задача parser"]
        scr[Скраперы МГУ и СПбГУ] --> sync[sync.py]
        sync --> adm[(PostgreSQL<br/>схема admissions)]
        adm --> kb[build_kb.py<br/>база знаний]
        adm --> agent[consult_agent.py<br/>CLI]
        agent -.-> hades[Hades<br/>внешняя модель]
    end
```

Сайт и парсер сейчас не связаны: `POST /api/routes` не читает схему `admissions` и не вызывает Hades.

## Статус модулей

| Модуль | Статус |
| --- | --- |
| Фронтенд | Работает |
| API, авторизация, сохранение | Работает |
| Подбор маршрутов | Заглушка на пяти шаблонах |
| Парсер МГУ и СПбГУ | Работает отдельно от сайта |
| Консультант Hades | Только CLI, модель в репозиторий не входит |
| Деплой | Работает |
