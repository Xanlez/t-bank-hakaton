# Фронтенд

React 19 и Vite 7 без роутера и без менеджера состояния. Код лежит в `frontend/src/`. Собранный фронтенд отдаёт FastAPI.

## Файлы

| Файл | Что в нём |
| --- | --- |
| `main.jsx` | Корень приложения, шапка, главная, состояние сессии и выбор страницы |
| `AccountDialog.jsx` | Общий вход, регистрация и профиль |
| `Quiz.jsx`, `quiz/` | Пять шагов анкеты, преобразование ответов, сравнение и выбор стратегии |
| `Admin.jsx`, `admin/` | Навигация админки, каталог с журналом импорта и управление ролями |
| `api.js` | Обёртка над `fetch`: префикс `/api`, заголовок `X-Marshrut-Request: 1`, разбор ошибок |
| `PolicyDocument.jsx` | Страницы `/privacy`, `/consent`, `/cookies` из Markdown в `policy_docs/` |
| `policy-links.js` | Список страниц с документами |
| `style.css` | Все стили |
| `../../shared/questions.json` | Справочник классов, целей и карточек интересов, общий с бэкендом |

## Страницы

| Путь | Экран |
| --- | --- |
| `/` | Главная с призывом «Подобрать маршрут» |
| `/anketa` | Анкета, затем сравнение и план |
| `/privacy`, `/consent`, `/cookies` | Проекты документов |
| `/#/admin` | Панель администратора с доступом по роли |

## Шаги анкеты

| Шаг | Что спрашивает | Поля формы |
| --- | --- | --- |
| 1 | Класс или курс СПО, город | `education`, `city` |
| 2 | Онлайн, переезд, часы в неделю, бюджет | `online`, `relocation`, `weeklyTime`, `budgetMode`, `budget` |
| 3 | До четырёх целей из пяти или «ещё выбираю» | `targets`, `mode` |
| 4 | Опыт в ИТ. В режиме «знаю цель» ещё срок, в режиме «ещё выбираю» три пары карточек | `preparation`, `deadline`, `interests` |
| 5 | Возраст и согласия | `age`, `processing`, `parent` |

## Поток экранов

```mermaid
stateDiagram-v2
    state "Анкета" as quiz
    state "Сравнение и план" as compare
    state "Вход" as login
    [*] --> quiz
    quiz --> compare: POST /api/routes
    compare --> quiz: Изменить ответы
    compare --> login: Сохранить план без аккаунта
    login --> compare: POST /api/login или /api/register с выбором
    compare --> compare: PATCH /api/onboarding для гостя
```

- `toQuestionnaire` и `fromQuestionnaire` в `quiz/questionnaire.js` переводят форму в формат API и обратно.
- `Quiz.jsx` восстанавливает снимок из `GET /api/onboarding` или план из `GET /api/session`. Выбор гостя записывает `PATCH /api/onboarding`.
- `AccountDialog.jsx` передаёт отложенный выбор при регистрации или входе. Если сессия уже есть, `main.jsx` отправляет выбор через `PUT /api/profile`.

## Перенос прогресса при изменении ответов

`updatePlan` в `quiz/questionnaire.js` сохраняет выбранную стратегию, если она есть в новом ответе. Для ранее сохранённого прогресса он переносит отметку, когда совпадают заголовок и описание шага. Текущий экран сравнения позволяет выбрать стратегию.

## Запуск для разработки

```sh
cd frontend
npm ci
npm run dev
```

Dev-сервер Vite проксирует `/api` на `http://127.0.0.1:8000` (`vite.config.js`).
