"""Load and format user onboarding/profile context from PostgreSQL for Hades personalization."""

import json
import os
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..config import ROOT
from ..db.models import Account, Exam, Onboarding, ProfileDetails, UserOnboarding
from ..db.session import create_database_engine
from .onboarding import find_draft

_QUESTIONS = json.loads((ROOT / "shared/questions.json").read_text(encoding="utf-8"))
_EDUCATION_LABELS: dict[str, str] = {
    code: title
    for group in _QUESTIONS.get("education", {}).values()
    for code, title in group.items()
}
_TARGET_LABELS: dict[str, str] = {
    item["id"]: item["title"] for item in _QUESTIONS.get("targets", [])
}
_GOAL_LABELS: dict[str, str] = {
    item["id"]: item["title"] for item in _QUESTIONS.get("goals", [])
}
_INTEREST_PAIR_LABELS: dict[str, str] = {
    pair["id"]: pair["title"] for pair in _QUESTIONS.get("interests", [])
}
_INTEREST_OPTION_LABELS: dict[str, dict[str, str]] = {
    pair["id"]: {opt["id"]: opt["title"] for opt in pair.get("options", [])}
    for pair in _QUESTIONS.get("interests", [])
}
_DIRECTION_LABELS: dict[str, str] = {
    opt["id"]: opt["title"]
    for group in _QUESTIONS.get("directions", [])
    for opt in group.get("options", [])
}
_FORMAT_LABELS: dict[str, str] = _QUESTIONS.get("formats", {})
_WEEKLY_TIME_LABELS: dict[str, str] = _QUESTIONS.get("weekly_time", {})
_DEADLINE_LABELS: dict[str, str] = _QUESTIONS.get("deadlines", {})
_PREPARATION_LABELS = {
    "start": "с нуля",
    "basics": "есть базовые знания",
    "experience": "уже есть опыт и проекты",
}
_EXAM_TYPE_LABELS = {"ege": "ЕГЭ", "oge": "ОГЭ"}


class ProfileContext(str):
    """Prompt text with the next action derived from saved route progress."""

    def __new__(cls, prompt: str, next_step: str | None):
        context = super().__new__(cls, prompt)
        context.next_step = next_step
        return context


def _format_answers_lines(answers: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    edu = answers.get("education")
    if edu:
        edu_label = _EDUCATION_LABELS.get(edu, edu)
        if answers.get("spo_specialty_code"):
            edu_label = f"{edu_label} ({answers['spo_specialty_code']})"
        lines.append(f"- Образование: {edu_label}")

    city = answers.get("city_name") or answers.get("city")
    restrictions = answers.get("restrictions") if isinstance(answers.get("restrictions"), dict) else {}
    reloc = answers["relocation"] if isinstance(answers.get("relocation"), bool) else restrictions.get("relocation")
    if city:
        reloc_text = ", готов к переезду" if reloc is True else (", без переезда" if reloc is False else "")
        lines.append(f"- Город: {city}{reloc_text}")

    rest_parts: list[str] = []
    if answers.get("format"):
        rest_parts.append(_FORMAT_LABELS.get(answers["format"], answers["format"]))
    elif isinstance(restrictions.get("online"), bool):
        rest_parts.append("онлайн подходит" if restrictions["online"] else "только очно")

    if isinstance(answers.get("paid_ok"), bool):
        rest_parts.append("платное рассматривает" if answers["paid_ok"] else "только бюджет")
    elif isinstance(restrictions.get("budget"), int):
        budget = restrictions["budget"]
        rest_parts.append("только бюджет" if budget == 0 else f"бюджет до {budget:,} ₽/год".replace(",", " "))

    weekly = answers.get("weekly_time") or restrictions.get("weekly_time")
    if weekly:
        rest_parts.append(f"время: {_WEEKLY_TIME_LABELS.get(weekly, weekly)}")
    if rest_parts:
        lines.append(f"- Условия: {', '.join(rest_parts)}")

    prep = answers.get("preparation")
    if prep:
        lines.append(f"- Подготовка: {_PREPARATION_LABELS.get(prep, prep)}")

    if answers.get("goals"):
        lines.append(f"- Цели: {', '.join(_GOAL_LABELS.get(g, g) for g in answers['goals'])}")
    if answers.get("deadline"):
        lines.append(f"- Срок: {_DEADLINE_LABELS.get(answers['deadline'], answers['deadline'])}")
    if answers.get("directions"):
        lines.append(f"- Выбранные направления: {', '.join(_DIRECTION_LABELS.get(d, d) for d in answers['directions'])}")

    direction = answers.get("direction") if isinstance(answers.get("direction"), dict) else {}
    if direction.get("mode") == "known":
        targets = [_TARGET_LABELS.get(t, t) for t in direction.get("targets") or []]
        if targets:
            lines.append(f"- Цели: {', '.join(targets)}")
        if direction.get("text"):
            lines.append(f"- Запрос пользователя: {direction['text']}")
        if direction.get("deadline"):
            lines.append(f"- Ориентир по сроку: {direction['deadline']}")
    elif direction.get("mode") == "explore":
        interests = direction.get("interests") or {}
        chosen = [
            f"{_INTEREST_PAIR_LABELS.get(k, k)}: {_INTEREST_OPTION_LABELS.get(k, {}).get(v, v)}"
            for k, v in interests.items()
        ]
        if chosen:
            lines.append(f"- Интересы: {'; '.join(chosen)}")
    return lines


def _format_route_progress(plan: dict[str, Any] | None) -> list[str]:
    if not isinstance(plan, dict):
        return []
    routes = [r for r in plan.get("routes") or [] if isinstance(r, dict) and r.get("title")]
    progress = plan.get("progress_by_route")
    if progress is None and plan.get("selected_route_id"):
        progress = {plan["selected_route_id"]: plan.get("completed_steps", [])}
    lines = []
    for route in routes:
        route_id = route.get("id")
        if not isinstance(progress, dict) or route_id not in progress:
            continue
        lines.append(f"- Выбранный маршрут: {route['title']}")
        completed = progress[route_id] or []
        steps = route.get("steps") or []
        for index, step in enumerate(steps):
            if isinstance(step, dict) and step.get("title") and index not in completed:
                lines.append(f"- Следующий шаг маршрута: {step['title']}. {step.get('description') or ''}".rstrip())
                break
        else:
            if steps and all(i in completed for i in range(len(steps))):
                lines.append(f"- Завершённый маршрут: {route['title']}. Все шаги выполнены.")
    if not lines and routes:
        lines.append("- Предложенные варианты маршрута: " + ", ".join(r["title"] for r in routes[:4]))
    return lines


def build_user_context(
    db: Session,
    *,
    account: Account | None = None,
    onboarding_token: str | None = None,
) -> str:
    """Return a concise Russian summary of the user's onboarding/profile data, or '' if unavailable."""
    lines: list[str] = []
    answers: dict[str, Any] | None = None
    route_plan: dict[str, Any] | None = None

    admission_directions = []
    if account is not None:
        details = db.get(ProfileDetails, account.id)
        if details is not None:
            if details.display_name:
                lines.append(f"- Имя: {details.display_name}")
            if details.target_institutions:
                lines.append(f"- Целевые учебные заведения: {', '.join(details.target_institutions)}")
            if details.programming_languages:
                lines.append(f"- Языки программирования: {', '.join(details.programming_languages)}")

        typed = db.get(Onboarding, account.id)
        if typed is not None:
            edu = _EDUCATION_LABELS.get(typed.education, typed.education)
            if typed.spo_specialty_code:
                edu = f"{edu} ({typed.spo_specialty_code})"
            lines.append(f"- Образование: {edu}")
            reloc = ", готов к переезду" if typed.relocation else ", без переезда"
            lines.append(f"- Город: {typed.city_name}{reloc}")
            fmt = _FORMAT_LABELS.get(typed.format, typed.format)
            wt = _WEEKLY_TIME_LABELS.get(typed.weekly_time, typed.weekly_time)
            paid = "платное рассматривает" if typed.paid_ok else "только бюджет"
            lines.append(f"- Условия: {fmt}, {paid}, время: {wt}")
            if typed.goals:
                lines.append(f"- Цели: {', '.join(_GOAL_LABELS.get(g, g) for g in typed.goals)}")
            if typed.deadline:
                lines.append(f"- Срок: {_DEADLINE_LABELS.get(typed.deadline, typed.deadline)}")
            if typed.directions:
                directions = [_DIRECTION_LABELS.get(d, d) for d in typed.directions]
                lines.append(f"- Выбранные направления: {', '.join(directions)}")
                if "admission_university" in typed.goals:
                    admission_directions = directions

        user_ob = db.get(UserOnboarding, account.id)
        if user_ob is not None:
            if typed is None and isinstance(user_ob.answers, dict):
                answers = user_ob.answers
            route_plan = user_ob.route_plan

        exams = db.scalars(select(Exam).where(Exam.account_id == account.id).limit(10)).all()
        if exams:
            exam_str = ", ".join(
                f"{_EXAM_TYPE_LABELS.get(e.exam_type, e.exam_type)} {e.subject}: {e.score}"
                for e in exams
            )
            lines.append(f"- Сданные экзамены: {exam_str}")
    elif onboarding_token:
        draft = find_draft(db, onboarding_token)
        if draft is not None:
            answers = draft.answers if isinstance(draft.answers, dict) else None
            route_plan = draft.route_plan if isinstance(draft.route_plan, dict) else None

    if answers:
        lines.extend(_format_answers_lines(answers))

    progress_lines = _format_route_progress(route_plan)
    lines.extend(progress_lines)
    next_step = next((line.removeprefix("- Следующий шаг маршрута: ") for line in progress_lines
                      if line.startswith("- Следующий шаг маршрута: ")), None)
    if not next_step and admission_directions and any(line.startswith("- Завершённый маршрут:") for line in progress_lines):
        directions_text = ", ".join(admission_directions)
        next_step = (
            f"Для поступления по направлению «{directions_text}» "
            "сверь свои результаты ЕГЭ с требованиями выбранной программы на сайте приёмной комиссии. "
            "Запиши, какие предметы уже сданы и к каким ещё нужно подготовиться."
        )

    if not lines:
        return ""
    return ProfileContext(
        "Данные о пользователе из анкеты и профиля (учитывай их в ответе, "
        "исходи из выбранного направления. На вопрос о следующем шаге назови одно конкретное действие для этой цели. "
        "Продолжай с первого невыполненного шага. Если маршрут завершён, предложи новое действие после него. "
        "Не предлагай заново выбирать известное направление или повторять выполненное):\n"
        + "\n".join(lines),
        next_step,
    )


def load_user_context_from_env(*, account_id: int | None = None, email: str | None = None) -> str:
    """Load user context from DATABASE_URL for CLI scripts."""
    if (account_id is None and not email) or not os.environ.get("DATABASE_URL"):
        return ""
    engine = create_database_engine()
    try:
        with Session(engine) as db:
            if account_id is not None:
                account = db.get(Account, account_id)
            else:
                account = db.scalar(select(Account).where(Account.email == email.strip().lower()))
            if account is None:
                return ""
            return build_user_context(db, account=account)
    except SQLAlchemyError as error:
        print(f"Предупреждение: не удалось подключиться к БД ({error.__class__.__name__}), запускаю без персонализации.")
        return ""
    finally:
        engine.dispose()
