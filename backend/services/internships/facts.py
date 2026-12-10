import re


DIRECTIONS = "Направления и статус набора"


FACT_PATTERNS = {
    "Статус набора": re.compile(r"на момент проверки нет открытых стажировок", re.I),
    "График и длительность": re.compile(
        r"час(?:а|ов)? в неделю|(?:тр[её]х|\d+) (?:до [а-яё\d]+ )?месяц|\d+\s*[–-]\s*\d+\s*(?:час|месяц)|"
        r"полный день|частичная занятость|гибк\w+ график|совмещ\w+.{0,30}(?:уч[её]б|стажиров)",
        re.I,
    ),
    "Формат и города": re.compile(
        r"удал[её]н|гибрид|офис\w*.{0,30}(?:москв|город)|в офисах|"
        r"в каких городах|проезд|оплатим билеты",
        re.I,
    ),
    "Оплата": re.compile(r"оплачиваем|зарплат|вознаграждени", re.I),
    "Кому подходит": re.compile(
        r"навыки —|профильн\w+ образован|опыт работы.{0,30}образован|гражданств|очн\w+ форм\w+ обучени|студент\w* .{0,35}(?:курс|вуз|университет)|"
        r"от \d+ лет|учишься|учитесь|вам (?:есть|исполнилось) \d+|кандидат\w+ из других городов",
        re.I,
    ),
    "Отбор и подача заявки": re.compile(
        r"подать заявк|подайте заявк|заполн\w+ (?:анкет|форм)|"
        r"тестов\w+ задани|видеоинтервью|этапы отбора|отборочн\w+ испытан|экзамен|собеседован|пройд\w+ (?:интервью|отбор)|"
        r"до \d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)"
        r"|набор.{0,25}круглый год",
        re.I,
    ),
}


def extract_facts(text: str) -> dict[str, list[str]]:
    lines = [line.removeprefix("## ").strip() for line in text.splitlines() if line.strip()]
    candidates: dict[str, dict[str, int]] = {category: {} for category in FACT_PATTERNS}
    directions = []
    for index, line in enumerate(lines):
        if line.casefold() in {"набор открыт", "набор закрыт"} and index + 1 < len(lines):
            title = lines[index + 1]
            if 2 <= len(title) <= 90 and title.casefold() not in {"набор открыт", "набор закрыт"}:
                directions.append(f"{title} — {line.lower()}.")
        if not 16 <= len(line) <= 460:
            continue
        evidence = line
        if line.endswith("?"):
            if index + 1 == len(lines) or len(lines[index + 1]) < 12 or lines[index + 1].endswith("?"):
                continue
            evidence += " " + lines[index + 1]
            if len(evidence) > 550:
                continue
        for category, pattern in FACT_PATTERNS.items():
            matches = pattern.findall(evidence)
            if not matches:
                continue
            score = 2 * len(matches) + 2 * ("?" in evidence) + 2 * bool(re.search(r"\d", evidence))
            candidates[category][evidence] = score
    selected = {}
    for category, entries in candidates.items():
        ranked = sorted(entries, key=entries.get, reverse=True)
        facts = []
        for fact in ranked:
            if all(fact not in old and old not in fact for old in facts):
                facts.append(fact)
            if len(facts) == 2:
                break
        if facts:
            selected[category] = facts
    if directions:
        selected[DIRECTIONS] = list(dict.fromkeys(directions))
    return selected
