"""Rank catalogue records against the user's interests and stated constraints."""

import re

from .internships.db import connect
from .parser.db import get_read_conn

# Users describe IT topics in everyday language. Catalogue titles also use academic terms.
TOPICS = (
    (r"аналити|анализ данн|\bsql\b", ("аналитик", "анализ данных")),
    (r"программир|разработ|backend|бэкенд|python|java", ("программирование", "разработка", "программная инженерия")),
    (r"машинн|искусственн|нейросет", ("машинное обучение", "искусственный интеллект")),
    (r"интерфейс|дизайн|ux/ui", ("дизайн", "интерфейс")),
)
STOP = set("хочу интересует интересуют люблю нравится было хотелось больше пока знаю учить изучать изучить заниматься "
           "работать делать меня есть очень чтобы например научиться интересны лучше особенно".split())


def search_terms(value):
    value = value.casefold()
    words = [word for word in re.findall(r"[а-яёa-z0-9]+", value) if len(word) >= 3 and word not in STOP]
    for pattern, aliases in TOPICS:
        if re.search(pattern, value):
            words.extend(aliases)
    return list(dict.fromkeys(words))


def find_programs(focus, detail, city, relocation, preference):
    with get_read_conn() as db:
        return db.exec_driver_sql("""
            WITH candidates AS (
                SELECT u.slug, u.full_name AS organization, u.city, p.program_name AS title,
                       coalesce(nullif(p.url, ''), nullif(u.admission_website, ''), u.website) AS url,
                       p.budget_seats, p.study_form, p.program_key,
                       to_tsvector('russian', concat_ws(' ', p.program_name, p.direction, u.short_name)) AS doc
                FROM programs p JOIN universities u ON u.slug = p.university_slug
                WHERE nullif(trim(p.program_name), '') IS NOT NULL AND p.level = 'bachelor_specialist'
                  AND (%s OR lower(trim(u.city)) = lower(trim(%s)))
                  AND (%s <> 'budget' OR p.budget_seats > 0)
            ), scored AS (
                SELECT c.*, (SELECT count(*) FROM unnest(%s::text[]) t
                             WHERE doc @@ plainto_tsquery('russian', t)) AS focus_hits,
                            (SELECT count(*) FROM unnest(%s::text[]) t
                             WHERE doc @@ plainto_tsquery('russian', t)) AS detail_hits FROM candidates c
            ), per_university AS (
                SELECT DISTINCT ON (slug) * FROM scored WHERE focus_hits > 0
                ORDER BY slug, detail_hits DESC, focus_hits DESC, program_key
            )
            SELECT organization, title, url, city, budget_seats, study_form FROM per_university
            ORDER BY detail_hits DESC, focus_hits DESC, organization, slug LIMIT 5
        """, (relocation, city, preference, search_terms(focus), search_terms(detail))).mappings().all()


def find_internships(focus, detail, city, relocation, preference):
    with connect() as db:
        return db.execute("""
            WITH candidates AS (
                SELECT s.name AS organization, p.title, p.url, p.excerpt,
                       to_tsvector('russian', concat_ws(' ', p.title, p.excerpt, p.facts::text)) AS doc,
                       concat_ws(' ', p.title, p.excerpt, p.facts->>'Формат и города') AS location
                FROM internship_pages p JOIN internship_sources s ON s.slug = p.source_slug
                WHERE s.enabled
            ), scored AS (
                SELECT c.*, (SELECT count(*) FROM unnest(%s::text[]) t
                             WHERE doc @@ plainto_tsquery('russian', t)) AS focus_hits,
                            (SELECT count(*) FROM unnest(%s::text[]) t
                             WHERE doc @@ plainto_tsquery('russian', t)) AS detail_hits
                FROM candidates c
                WHERE (location ~* 'удал[её]н|дистанцион' OR
                       (%s <> 'remote' AND (%s OR to_tsvector('russian', location) @@ plainto_tsquery('russian', %s))))
            )
            SELECT organization, title, url, left(excerpt, 320) AS excerpt
            FROM scored WHERE focus_hits > 0 ORDER BY detail_hits DESC, focus_hits DESC, url LIMIT 5
        """, (search_terms(focus), search_terms(detail), preference, relocation, city)).fetchall()
