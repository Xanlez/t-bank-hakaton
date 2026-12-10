# Документация «Т-Будущее»

Документация разбита по модулям. Каждый файл отвечает на вопросы «что делает модуль», «где лежит код» и «что в нём пока заглушка».

| Документ | О чём |
| --- | --- |
| [architecture.md](architecture.md) | Границы модулей, результаты аудита и следующие шаги |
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
    api --> auth["Авторизация и анкеты<br/>services/auth.py, onboarding.py"]
    auth --> db[(PostgreSQL<br/>схема public)]
    api --> jobs["Каталог и задания импорта"]
    jobs --> db
    worker["navigator_worker"] --> jobs
    worker --> catalog[(PostgreSQL<br/>vuznavigator, sponavigator)]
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

Админка запускает импорт Госуслуг через `navigator_worker`. Сборщики МГУ и СПбГУ и консультант Hades работают отдельно. Подбор маршрутов пока использует шаблоны.

## Статус модулей

| Модуль | Статус |
| --- | --- |
| Фронтенд | Работает |
| API, авторизация, сохранение | Работает |
| Подбор маршрутов | Заглушка на пяти шаблонах |
| Парсер МГУ и СПбГУ | Работает отдельно от сайта |
| Консультант Hades | Только CLI, модель в репозиторий не входит |
| Деплой | Локальный и серверный Compose. Серверному приложению нужен доступ к PostgreSQL хоста. |
