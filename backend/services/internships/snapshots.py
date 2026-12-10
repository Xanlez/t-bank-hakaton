"""Reviewed program conditions from public employer pages, separate from live vacancies."""

from psycopg.types.json import Jsonb


REVIEWED_AT = "2026-12-10T00:00:00+03:00"
OZON_FACTS = {
    "Кому подходит": [
        "Ozon Tech приглашает студентов технических специальностей: 2–5 курс бакалавриата "
        "или специалитета, 1–2 курс магистратуры."
    ],
    "График и длительность": [
        "Полный рабочий день со сдвигом рабочих часов для совмещения с учёбой. "
        "Срочный договор на шесть месяцев."
    ],
    "Формат и города": [
        "Стажировка проходит в России: гибридно в городах с офисом Ozon Tech или удалённо."
    ],
    "Оплата": ["Стажировка оплачивается."],
    "Отбор и подача заявки": ["После успешного технического интервью приглашают на стажировку."],
}


SNAPSHOTS = {
    "t-start": ("Стажировка Т-Старт", {
        "График и длительность": ["График от 20 до 40 часов в неделю можно согласовать с командой."],
        "Формат и города": ["Доступны удалённый формат и работа в офисе. Условия зависят от позиции."],
        "Оплата": ["Стажировка оплачивается."],
        "Направления": ["Примеры направлений: аналитик и ИТ-аналитик."],
        "Отбор и подача заявки": ["Выберите направление на сайте. Даты экзаменов сообщат по почте."],
    }),
    "yandex": ("Оплачиваемая стажировка в Яндексе", {
        "График и длительность": ["Обычно 3–6 месяцев, от 20 до 40 часов в неделю. Гибкий график согласуют с командой."],
        "Формат и города": ["Обычно работа в офисе. Гибрид и удалёнка возможны по договорённости с командой."],
        "Оплата": ["Участникам программы платят зарплату."],
        "Направления": ["Примеры направлений: аналитика данных, бэкенд, фронтенд, тестирование и машинное обучение."],
        "Отбор и подача заявки": ["Заявку можно подать через сайт программы. Наличие места зависит от направления."],
    }),
    "vk": ("Стажировка VK", {
        "График и длительность": ["Программы на 3 или 6 месяцев. В учебное время от 20 часов в неделю."],
        "Формат и города": ["Офисный, гибридный или удалённый формат зависит от позиции."],
        "Кому подходит": ["Профильное образование будет плюсом. Опыт работы зависит от требований вакансии."],
        "Отбор и подача заявки": ["Этапы зависят от позиции. Возможны тест, профильное задание и собеседования."],
    }),
    "ozon": ("Стажировка в Ozon Tech", OZON_FACTS),
}


def seed_snapshots(conn, default_sources):
    with conn.cursor() as cursor:
        cursor.executemany("""
            INSERT INTO internship_pages (source_slug, url, title, excerpt, facts, fetched_at, is_snapshot)
            SELECT slug, %s, %s, %s, %s, %s, true
            FROM internship_sources WHERE slug = %s AND url = %s
            ON CONFLICT (source_slug, url) DO UPDATE SET
                title = EXCLUDED.title, excerpt = EXCLUDED.excerpt, facts = EXCLUDED.facts,
                fetched_at = EXCLUDED.fetched_at, is_snapshot = true
            WHERE internship_pages.facts = '{}'::jsonb
               OR (internship_pages.source_slug = 'ozon' AND NOT internship_pages.is_snapshot
                   AND internship_pages.fetched_at = EXCLUDED.fetched_at
                   AND internship_pages.excerpt = EXCLUDED.excerpt)
            """, [
                (
                    url.rstrip("/"), title,
                    "\n".join(fact for group in facts.values() for fact in group),
                    Jsonb(facts), REVIEWED_AT, slug, url,
                )
                for slug, _, url in default_sources
                for title, facts in (SNAPSHOTS[slug],)
            ])
