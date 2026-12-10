import json
import re
from argparse import ArgumentParser

from .db import connect
from .facts import DIRECTIONS, FACT_PATTERNS


# Ignore question wording that otherwise ranks generic internship pages first.
QUESTION_WORDS = re.compile(
    r"\b(?:найди(?:те)?|покажи(?:те)?|ищу|есть|ли|где|какие|какая|какую|как|мне|"
    r"можно|можешь|могу|подробнее|расскажи|попасть|про|найти|стажиров\w*|стаж[её]р\w*)\b", re.IGNORECASE,
)


QUESTION_TOPICS = (
    ("График и длительность", r"час|график|длит|совмещ|нагрузк"),
    ("Формат и города", r"удал|очно|гибрид|город|офис|переезд"),
    ("Оплата", r"оплат|зарплат|платят|вознагражд"),
    ("Кому подходит", r"требован|возраст|гражданств|каком курсе|школьник"),
    ("Отбор и подача заявки", r"отбор|заявк|собесед|экзамен|дедлайн|срок"),
)


EMPLOYERS = re.compile(
    r"(?P<vk>\b(?:vk|вк|вконтакте)\b)"
    r"|(?P<ozon>\b(?:ozon|озон(?:а|е|у|ом)?)(?:\s+tech)?\b)"
    r"|(?P<yandex>\b(?:young\s*&&\s*)?(?:yandex|яндекс(?:а|е|у|ом)?)\b)"
    r"|(?P<t_start>\bт[-‑– ]старт(?:а|е|у|ом)?\b)",
    re.I,
)


def parse_employers(question: str) -> tuple[list[str], str]:
    employers = list(dict.fromkeys(match.lastgroup.replace("_", "-") for match in EMPLOYERS.finditer(question)))
    return employers, EMPLOYERS.sub(" ", question)


def answer(question: str) -> dict:
    employers, question = parse_employers(question)
    words = re.findall(r"[^\W_]+", QUESTION_WORDS.sub(" ", question).lower())
    terms = " | ".join(words)
    topics = [name for name, pattern in QUESTION_TOPICS if re.search(pattern, question, re.I)]
    with connect() as conn:
        results = conn.execute("""
            WITH query AS (
                SELECT to_tsquery('russian', %s) AS terms
            )
            SELECT s.name AS source, p.url, p.title, p.excerpt, p.fetched_at, (to_jsonb(p)->'facts') AS facts,
                   COALESCE((to_jsonb(p)->>'is_snapshot')::boolean, false) AS is_snapshot
            FROM internship_pages p
            JOIN internship_sources s ON s.slug = p.source_slug
            CROSS JOIN query q
            CROSS JOIN LATERAL (
                SELECT to_tsvector('russian', translate(
                    COALESCE(to_jsonb(p)->'facts'->>%s, ''),
                    'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ',
                    'абвгдеёжзийклмнопрстуфхцчшщъыьэюя'
                )) @@ q.terms AS matches
            ) direction
            WHERE s.enabled AND (cardinality(%s::text[]) = 0 OR s.slug = ANY(%s::text[])) AND (
                numnode(q.terms) = 0 OR p.search_document @@ q.terms OR direction.matches
                OR (to_jsonb(p)->'facts') ?| %s::text[]
            )
            ORDER BY direction.matches DESC,
                     ts_rank(p.search_document, q.terms) DESC NULLS LAST,
                     ((to_jsonb(p)->'facts') ?| %s::text[]) DESC NULLS LAST,
                     (p.url = rtrim(s.url, '/')) DESC, p.fetched_at DESC, p.url
            LIMIT 15
            """, (terms, DIRECTIONS, employers, employers, topics, topics)).fetchall()
        missing_sources = []
        if employers:
            missing_sources = conn.execute("""
                SELECT s.name FROM internship_sources s
                WHERE s.enabled AND s.slug = ANY(%s::text[])
                  AND NOT EXISTS (SELECT 1 FROM internship_pages p WHERE p.source_slug = s.slug)
                ORDER BY s.name
                """, (employers,)).fetchall()

    keywords = [word.lower()[:max(4, len(word) - 2)] for word in words if len(word) >= 4]
    unique_results = []
    seen = set()
    for item in results:
        facts = item.pop("facts") or {}
        directions = facts.get(DIRECTIONS, [])
        relevant = [
            direction for direction in directions
            if any(keyword in direction.split(" — ")[0].lower() for keyword in keywords)
        ]
        if directions:
            facts[DIRECTIONS] = (relevant or directions)[:4]
        order = dict.fromkeys([*topics, DIRECTIONS, "Направления", *FACT_PATTERNS])
        item["details"] = []
        displayed = set()
        for label in order:
            values = [value for value in facts.get(label, []) if value not in displayed]
            if not values:
                continue
            if label not in topics and label != DIRECTIONS:
                values = values[:1]
            displayed.update(values)
            item["details"].append({"label": label, "text": " ".join(values)})
        focused = [detail["text"] for detail in item["details"] if detail["label"] in topics]
        if relevant and not focused:
            focused = relevant
        evidence = focused or [detail["text"] for detail in item["details"]] or [item["excerpt"]]
        identity = (item["source"], tuple(evidence))
        if identity not in seen:
            seen.add(identity)
            unique_results.append(item)
        if len(unique_results) == 5:
            break

    message = (
        "Нашёл материалы о стажировках. Сверь сроки, требования и статус набора на сайте работодателя."
        if unique_results else
        "В каталоге пока нет материалов по этому запросу. Попробуй указать направление или работодателя."
    )
    if missing_sources:
        names = ", ".join(row["name"] for row in missing_sources)
        notice = f"В эту базу ещё не загружены материалы следующих источников: {names}. Нужен импорт."
        message = f"{message} {notice}" if unique_results else notice
    return {"message": message, "results": unique_results}


def main():
    parser = ArgumentParser(description="Агент по стажировкам")
    parser.add_argument("question")
    args = parser.parse_args()
    if not 2 <= len(args.question.strip()) <= 300:
        parser.error("Вопрос должен содержать от 2 до 300 символов.")
    print(json.dumps(answer(args.question), ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
