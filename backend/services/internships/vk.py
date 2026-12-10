import json
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup


def vacancy_text(url: str, html: str) -> str:
    if urlsplit(url).hostname != "internship.vk.company":
        return ""
    data = BeautifulSoup(html, "lxml").find("script", id="__NEXT_DATA__")
    if not data or not data.string:
        return ""
    try:
        page = json.loads(data.string)["props"]["pageProps"]["page"]
        vacancies = page["vacancies"]
    except (ValueError, KeyError, TypeError):
        return ""

    if not isinstance(vacancies, list):
        return ""

    units = {unit["id"]: unit["name"] for unit in page.get("units", [])}
    skills = page.get("skills", {})
    internships = [row for row in vacancies if row.get("internship_type") == "internship"]
    lines = []
    if not internships or all(row.get("is_opened") is False for row in internships):
        lines.append("В списке VK на момент проверки нет открытых стажировок.")
    for vacancy in internships:
        title = vacancy.get("title")
        if not title:
            continue
        if isinstance(vacancy.get("is_opened"), bool):
            lines.extend(["Набор открыт" if vacancy["is_opened"] else "Набор закрыт", title])
        format_label = {
            "hybrid": "гибридный", "remote": "удалённый", "office": "офисный",
        }.get(vacancy.get("format"))
        if format_label:
            lines.append(f"{title}: формат работы — {format_label}; город — {vacancy.get('city') or 'не указан'}.")
        employment = {"full_time": "полный день", "part_time": "частичная занятость"}.get(vacancy.get("employment"))
        start, end = vacancy.get("date_work_starts"), vacancy.get("date_work_ends")
        if employment:
            lines.append(f"{title}: график — {employment}" + (f"; период — {start} — {end}." if start and end else "."))
        names = [skills.get(str(skill), {}).get("name") for skill in vacancy.get("skills", [])]
        names = [name for name in names if name]
        if names:
            team = units.get(vacancy.get("business_unit"), "VK")
            lines.append(f"{title}, {team}: навыки — {', '.join(names)}.")
    for item in page.get("faq_items") or []:
        question = item.get("question") or ""
        response = item.get("answer") or ""
        if question and response:
            first_paragraph = response.splitlines()[0]
            text = BeautifulSoup(first_paragraph, "lxml").get_text(" ", strip=True)
            lines.extend([question.strip(), re.sub(r"\s+", " ", text)])
    return "\n".join(lines)
