"""Dynamic AI interview powered by Hades: live answer-dependent questions + analyst agent."""

import json
import re
from typing import Any

import requests

from ..config import ROOT
from .assistant import MAX_REPLY_LENGTH, ChatUnavailable, _model_endpoint, ask_hades_chat
from .parser.config import HADES_MODE, HADES_MODEL

_QUESTIONS_META = json.loads((ROOT / "shared/questions.json").read_text(encoding="utf-8"))
_EDU_LABELS = {
    code: title
    for group in _QUESTIONS_META.get("education", {}).values()
    for code, title in group.items()
}
_GOAL_LABELS = {item["id"]: item["title"] for item in _QUESTIONS_META.get("goals", [])}
_TARGET_LABELS = {item["id"]: item["title"] for item in _QUESTIONS_META.get("targets", [])}
_DIR_LABELS = {
    opt["id"]: opt["title"]
    for group in _QUESTIONS_META.get("directions", [])
    for opt in group.get("options", [])
}
_WEEKLY_LABELS = _QUESTIONS_META.get("weekly_time", {})


def _describe_profile(profile: dict[str, Any]) -> str:
    """Format onboarding profile in natural Russian without raw JSON field names."""
    parts: list[str] = []
    edu = profile.get("education")
    if edu:
        parts.append(f"Уровень обучения: {_EDU_LABELS.get(edu, edu)}")
    city = profile.get("city_name") or profile.get("city")
    if city:
        reloc = profile.get("relocation")
        if reloc is None and isinstance(profile.get("restrictions"), dict):
            reloc = profile["restrictions"].get("relocation")
        reloc_note = " (готов к переезду)" if reloc is True else (" (без переезда)" if reloc is False else "")
        parts.append(f"Город: {city}{reloc_note}")
    goals = profile.get("goals") or (
        profile.get("direction", {}).get("targets") if isinstance(profile.get("direction"), dict) else None
    )
    if goals:
        labels = [_GOAL_LABELS.get(g) or _TARGET_LABELS.get(g) or g for g in goals]
        parts.append(f"Цели: {', '.join(labels)}")
    directions = profile.get("directions")
    if directions:
        parts.append(f"Направления из анкеты: {', '.join(_DIR_LABELS.get(d, d) for d in directions)}")
    elif isinstance(profile.get("direction"), dict) and profile["direction"].get("text"):
        parts.append(f"Интерес из анкеты: {profile['direction']['text']}")
    weekly = profile.get("weekly_time") or (
        profile.get("restrictions", {}).get("weekly_time") if isinstance(profile.get("restrictions"), dict) else None
    )
    if weekly:
        parts.append(f"Время на подготовку: {_WEEKLY_LABELS.get(weekly, weekly)} в неделю")
    if isinstance(profile.get("paid_ok"), bool):
        parts.append("Рассматривает платное обучение" if profile["paid_ok"] else "Ориентируется на бюджет")
    return "; ".join(parts) if parts else "данные анкеты минимальны"


_FILLER_STEMS = {
    "какие", "какой", "какая", "каких", "именн", "счита", "рамка", "проце",
    "текущ", "учебы", "учебе", "вашег", "твоем", "твоег", "наибо", "самым",
    "самые", "котор", "когда", "почем", "зачем",
}


def _norm_question(text: str) -> str:
    return " ".join(re.findall(r"[а-яёa-z0-9]+", text.casefold()))


def _question_stems(text: str) -> set[str]:
    words = re.findall(r"[а-яёa-z0-9]+", text.casefold())
    stems = {w[:5] for w in words if len(w) >= 4} - _FILLER_STEMS
    return stems or {w[:4] for w in words if len(w) >= 3}


def _is_duplicate(candidate: str, asked: list[str]) -> bool:
    cand_norm = _norm_question(candidate)
    if len(cand_norm) < 8:
        return True
    cand_stems = _question_stems(candidate)
    for prev in asked:
        if cand_norm == _norm_question(prev):
            return True
        prev_stems = _question_stems(prev)
        if cand_stems and prev_stems:
            overlap = len(cand_stems & prev_stems) / min(len(cand_stems), len(prev_stems))
            if overlap >= 0.6:
                return True
    return False


def _call_hades_messages(
    messages: list[dict[str, str]],
    *,
    model: str = HADES_MODEL,
    mode: str = HADES_MODE,
    max_tokens: int = 220,
    temperature: float = 0.45,
) -> str:
    transport, url = _model_endpoint(model, mode)
    try:
        if transport == "backend":
            response = requests.post(
                url + "/v1/chat/completions",
                json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "stream": False,
                },
                timeout=(5, 120),
            )
            response.raise_for_status()
            reply = response.json()["choices"][0]["message"]["content"]
        else:
            labels = {"system": "Инструкция интервьюера", "user": "Кандидат", "assistant": "Интервьюер"}
            transcript = "\n\n".join(f"{labels[m['role']]}: {m['content']}" for m in messages)
            response = requests.post(
                url + "/api/chat",
                json={"message": transcript, "use_search": False, "history": []},
                timeout=(5, 90),
            )
            response.raise_for_status()
            data = response.json()
            reply = data.get("reply") or data.get("response")
        if not isinstance(reply, str) or not reply.strip():
            raise ValueError("Empty model response")
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        raise ChatUnavailable("Hades не ответил. Проверь адрес и состояние сервера модели.") from error
    return reply.strip()[:MAX_REPLY_LENGTH]


def _extract_question_or_done(raw: str, *, can_finish: bool) -> tuple[bool, str | None]:
    text = raw.strip()
    if not text:
        return False, None

    # Check JSON output if the model returned structured JSON
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                if parsed.get("done") is True and can_finish:
                    return True, None
                q_val = parsed.get("question")
                if isinstance(q_val, str) and q_val.strip():
                    text = q_val.strip()
        except ValueError:
            pass

    cleaned_upper = text.strip(" \t\n\"'«».*").upper()
    if can_finish and (
        cleaned_upper in {"ГОТОВО", "DONE", "ДОСТАТОЧНО", "ХВАТИТ"}
        or cleaned_upper.startswith(("ГОТОВО.", "ГОТОВО!", "DONE."))
    ):
        return True, None

    # Clean markdown / speaker prefixes
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    joined = " ".join(lines)
    joined = re.sub(
        r"^(?:интервьюер|вопрос(?:\s*\d+)?|следующий вопрос|assistant)\s*[:—-]\s*",
        "",
        joined,
        flags=re.IGNORECASE,
    ).strip(" \"'«»*")

    if "?" not in joined:
        return False, None

    # Extract the question sentence ending with '?' (ignoring preamble statements like "Понял тебя.")
    before_q = joined.split("?", 1)[0].strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!])\s+", before_q) if s.strip()]
    question_body = sentences[-1] if sentences else before_q
    question_body = re.sub(r"^[-•*\d.)\s]+", "", question_body).strip(" \"'«»*")
    question_body = re.sub(
        r"^(?:конечно,?\s*|спасибо,?\s*|понял(?:а)?,?\s*|отлично,?\s*|хорошо,?\s*|а\s+)+",
        "",
        question_body,
        flags=re.IGNORECASE,
    ).strip()
    if question_body:
        question_body = question_body[0].upper() + question_body[1:]
    if len(question_body) < 10:
        return False, None
    question = question_body[:240].rstrip("?.! ") + "?"
    return False, question


def generate_next_question(
    *,
    kind: str,
    focus: str,
    strengths: list[str],
    profile: dict[str, Any],
    history: list[dict[str, str]],
) -> dict[str, Any]:
    """Generate the next interview question dynamically via Hades based on previous answers (no canned templates)."""
    if len(history) >= 4:
        return {"done": True, "question": None}

    if kind == "both":
        target_goal = "подобрать и сравнить программы в вузе и стажировки, а также составить план действий"
        growth_hint = "экзамены/предметы для вуза и практические навыки для стажировки"
        choice_hint = "совмещении учёбы в вузе и первой стажировки (теория, практика, формат команды)"
    elif kind == "university":
        target_goal = "подобрать программу в вузе и план поступления"
        growth_hint = "экзамены, профильные предметы или пробелы"
        choice_hint = "вузовской программы (теория, наука, проектные лаборатории или индустрия)"
    else:
        target_goal = "подобрать стажировку и план подготовки"
        growth_hint = "недостающие технические навыки или практику"
        choice_hint = "стажировки и команды"
    profile_summary = _describe_profile(profile)
    asked = [turn["question"] for turn in history]
    can_finish = len(history) >= 2
    step_num = len(history) + 1

    angle_by_step = {
        0: (
            f"Узнай, что именно кандидат уже пробовал делать руками, решать или изучать в теме «{focus}» "
            "(без готовых шаблонов, одним живым вопросом)."
        ),
        1: (
            "Углубись в конкретику последнего ответа кандидата: спроси про детали упомянутого им инструмента, "
            "проекта, предмета, олимпиады или про то, какие именно задачи ему ближе всего."
        ),
        2: (
            "Если картина опыта, сильных сторон и пробелов уже полная — ответь одним словом ГОТОВО. "
            f"Иначе, опираясь на диалог, спроси про конкретную зону роста или подготовку ({growth_hint})."
        ),
        3: (
            "Если информации уже достаточно для сильного персонального плана — ответь одним словом ГОТОВО. "
            f"Иначе задай один финальный вопрос про главный ориентир кандидата при выборе {choice_hint}, "
            "связав вопрос с его прошлыми ответами."
        ),
    }

    system_prompt = (
        f"Ты — дружелюбный ИИ-наставник «Т‑Будущее», проводишь короткое собеседование (до 4 уточняющих вопросов, сейчас вопрос {step_num}), "
        f"чтобы {target_goal}.\n"
        f"Анкета кандидата: {profile_summary}.\n"
        "Жёсткие правила:\n"
        "- Обращайся ТОЛЬКО на «ты» (никогда не используй «вы/ваш»).\n"
        "- Задавай РОВНО ОДИН конкретный вопрос (10–20 слов), напрямую отталкиваясь от слов кандидата.\n"
        "- Тон дружелюбный и уважительный, без сомнений в способностях кандидата и без вводных слов («Конечно», «Пожалуйста», «Отлично»).\n"
        "- Не повторяй уже обсуждённые темы и не спрашивай город, возраст или класс/курс.\n"
        "- Выведи ТОЛЬКО сам вопрос со знаком «?» на конце (или одно слово ГОТОВО, когда это разрешено задачей шага).\n"
        f"Задача текущего шага: {angle_by_step[len(history)]}"
    )

    goal_phrase = (
        "подобрать и сравнить программы в вузе и стажировки"
        if kind == "both"
        else ("подобрать программу в вузе" if kind == "university" else "подобрать стажировку")
    )
    intro = f"Привет! Я хочу {goal_phrase}, мне интересна тема «{focus}»."
    if strengths and not history:
        intro += f" Сильные стороны: {', '.join(strengths)}."
    intro += " Проведи со мной собеседование: задай первый вопрос про мой опыт, знания или практику по этой теме."

    messages: list[dict[str, str]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": intro},
    ]
    for idx, turn in enumerate(history):
        messages.append({"role": "assistant", "content": turn["question"]})
        user_reply = turn["answer"]
        if idx == 0 and strengths:
            user_reply = f"[Отмеченные сильные стороны: {', '.join(strengths)}] {user_reply}"
        messages.append({"role": "user", "content": user_reply})

    for attempt in range(3):
        temp = 0.45 if attempt == 0 else 0.72
        call_messages = list(messages)
        if attempt > 0:
            last_answer = history[-1]["answer"] if history else focus
            forbid = "; ".join(f"«{q}»" for q in asked) if asked else "общие шаблоны"
            call_messages.append({
                "role": "system",
                "content": (
                    f"Предыдущая попытка не подошла или повторила старый вопрос ({forbid}). "
                    f"Сформулируй совершенно другой, конкретный вопрос на русском со знаком «?», отталкиваясь от слов кандидата: «{last_answer}»"
                    + (" (или ответь ГОТОВО, если информации уже достаточно)." if can_finish else ".")
                ),
            })
        raw = _call_hades_messages(call_messages, temperature=temp, max_tokens=160)
        done, question = _extract_question_or_done(raw, can_finish=can_finish)
        if done:
            return {"done": True, "question": None}
        if question and not _is_duplicate(question, asked):
            return {"done": False, "question": question}

    if len(history) >= 1:
        return {"done": True, "question": None}
    raise ChatUnavailable("Не удалось сгенерировать вопрос собеседования. Попробуй ещё раз.")


def _fallback_summary(
    *,
    kind: str,
    focus: str,
    detail: str,
    strengths: list[str],
    profile: dict[str, Any],
) -> dict[str, Any]:
    strengths_text = ", ".join(strengths) if strengths else focus
    edu = str(profile.get("education") or "")
    is_senior = edu in {"school_10", "school_11"}
    is_spo = edu.startswith("spo_")
    if kind == "both":
        steps = [
            f"Опирайся на сильные стороны ({strengths_text}) и сравни 2–3 вузовские программы и стартовые стажировки по теме «{focus}».",
            (
                "Сверь условия поступления после СПО и требования стажёрских отборов в ИТ-компаниях."
                if is_spo
                else "Проверь перечень ЕГЭ / олимпиад для вузов и базовые требования к стажёрам по выбранному стеку."
            ),
            f"Сделай небольшой практический проект по теме «{detail}» — он усилит и портфолио для стажировки, и базу для учёбы.",
            "Сопоставь учебную нагрузку программ с графиком стажировок, чтобы выбрать оптимальный маршрут.",
        ]
    elif kind == "university":
        steps = [
            f"Опирайся на сильные стороны ({strengths_text}) и выбери 2–3 профильные программы по теме «{focus}».",
            (
                "Уточни правила приёма после СПО и доступные внутренние испытания в выбранных вузах."
                if is_spo
                else "Проверь перечень ЕГЭ или внутренних вступительных испытаний и проходные баллы прошлых лет."
            ),
            f"Углуби практику по запросу «{detail}»: реши 2–3 типовые задачи или разбери учебный план программы.",
            (
                "Отметь дедлайны приёмной кампании и олимпиад, которые дают льготы при поступлении."
                if is_senior
                else "Составь календарь подготовки и собери мини-проект по выбранному направлению."
            ),
        ]
    else:
        steps = [
            f"Упакуй свои сильные стороны ({strengths_text}) в короткое резюме и описание 1–2 учебных проектов.",
            f"Подтяни практические навыки по теме «{detail}» на реальных задачах.",
            "Откликнись на 3–5 подходящих стажировок и сравни требования к тестовому заданию и собеседованию.",
            "Запланируй еженедельные слоты на подготовку к алгоритмическим и техническим секциям.",
        ]
    return {
        "strengths_summary": f"Твоя опора сейчас — {strengths_text}. Это хорошая база для роста в направлении «{focus}».",
        "next_steps": steps,
    }


def _flatten_text(value: Any) -> str:
    if isinstance(value, str):
        return " ".join(value.split()).strip()
    if isinstance(value, dict):
        parts = [_flatten_text(v) for v in value.values()]
        return " ".join(p for p in parts if p)
    if isinstance(value, list):
        parts = [_flatten_text(v) for v in value]
        return " ".join(p for p in parts if p)
    return str(value).strip() if value is not None else ""


def _normalize_steps(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    steps: list[str] = []
    for item in value:
        text = _flatten_text(item)
        cleaned = re.sub(r"^(?:шаг\s*\d+[:.)-]?\s*|\d+[.)]\s*|[-•]\s*)", "", text, flags=re.IGNORECASE).strip()
        text = cleaned or text
        if text:
            steps.append(text)
    return steps[:5]


def analyze_interview(
    *,
    kind: str,
    focus: str,
    detail: str,
    strengths: list[str],
    profile: dict[str, Any],
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Run dedicated analyst agent (Hades) to summarize strengths and build a 4-step action plan."""
    subject = (
        "поступления в вуз и параллельного выбора стажировки"
        if kind == "both"
        else ("поступления в вуз" if kind == "university" else "выхода на стажировку")
    )
    profile_summary = _describe_profile(profile)
    dialogue = (
        "\n".join(f"- Вопрос: {t['question']}\n  Ответ: {t['answer']}" for t in history)
        if history
        else detail
    )
    prompt = (
        f"Ты отдельный агент-аналитик собеседований. На основе анкеты и диалога собеседования для {subject} "
        "сформулируй сильные стороны кандидата и конкретный план из 4 шагов «что делать дальше» на русском языке, обращаясь на «ты». "
        "Учитывай конкретные технологии, предметы, проекты и пробелы, которые кандидат упомянул в ответах. "
        "Верни СТРОГО JSON без markdown-обёртки и без вложенных словарей: "
        '{"strengths_summary": "одна связная строка из 2-3 предложений на русском", '
        '"next_steps": ["шаг 1", "шаг 2", "шаг 3", "шаг 4"]}.\n'
        "Поле strengths_summary должно быть обычной строкой (НЕ объектом/словарём).\n"
        f"Анкета: {profile_summary}\n"
        f"Интерес: {focus}\n"
        f"Выбранные сильные стороны: {', '.join(strengths) or 'не указаны'}\n"
        f"Диалог собеседования:\n{dialogue}"
    )
    try:
        raw = ask_hades_chat(prompt)
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        parsed = json.loads(match.group(0) if match else raw)
        summary = _flatten_text(parsed.get("strengths_summary"))
        steps = _normalize_steps(parsed.get("next_steps"))
        if summary and steps:
            return {"strengths_summary": summary, "next_steps": steps}
    except (ChatUnavailable, ValueError, TypeError, AttributeError):
        pass
    return _fallback_summary(kind=kind, focus=focus, detail=detail, strengths=strengths, profile=profile)


def _clean_step_pair(raw_step: Any, index: int) -> dict[str, str] | None:
    if isinstance(raw_step, dict):
        raw_title = _flatten_text(raw_step.get("title") or raw_step.get("name") or raw_step.get("step"))
        raw_desc = _flatten_text(raw_step.get("description") or raw_step.get("details") or raw_step.get("action") or raw_step.get("text"))
    else:
        raw_title = ""
        raw_desc = _flatten_text(raw_step)

    raw_title = re.sub(r"^(?:шаг\s*\d+[:.)-]?\s*|\d+[.)]\s*|[-•]\s*)", "", raw_title, flags=re.IGNORECASE).strip()
    raw_desc = re.sub(r"^(?:шаг\s*\d+[:.)-]?\s*|\d+[.)]\s*|[-•]\s*)", "", raw_desc, flags=re.IGNORECASE).strip()

    if not raw_title and not raw_desc:
        return None
    if not raw_title:
        words = raw_desc.split()
        raw_title = " ".join(words[:4]).rstrip(",.:;—-")
    if not raw_desc:
        raw_desc = raw_title
    if len(raw_title) > 52:
        words = raw_title.split()
        short = " ".join(words[:4]).rstrip(",.:;—-")
        if raw_desc == raw_title:
            raw_desc = raw_title
        raw_title = short or raw_title[:50]

    return {
        "title": (raw_title[:95] or f"Этап {index}"),
        "description": (raw_desc[:480] or raw_title[:95]),
    }


def generate_model_routes(
    *,
    kind: str,
    focus: str,
    detail: str,
    strengths: list[str],
    profile: dict[str, Any],
    history: list[dict[str, str]] | None,
    base_routes: list[dict[str, Any]],
    universities: list[Any],
    internships: list[Any],
) -> list[dict[str, Any]] | None:
    """Use Hades to populate personalized comparison roadmaps (e.g. university admission vs internship)."""
    profile_summary = _describe_profile(profile)
    dialogue = (
        "\n".join(f"- Вопрос: {t['question']}\n  Ответ: {t['answer']}" for t in history)
        if history
        else detail
    )
    uni_brief = ", ".join(
        f"{u.get('organization')} («{u.get('title')}», {u.get('city') or ''})".strip(", ")
        for u in universities[:3]
    ) or "подходящие профильные вузы"
    intern_brief = ", ".join(
        f"{i.get('organization')} («{i.get('title')}»)"
        for i in internships[:3]
    ) or "стажёрские программы ИТ-компаний"

    if kind == "internship":
        order = ["practice", "admission", "hybrid"]
    else:
        order = ["admission", "practice", "hybrid"]

    base_by_id = {r.get("id"): r for r in base_routes if isinstance(r, dict) and r.get("id")}
    sample_base = next(iter(base_by_id.values()), {})
    default_format = sample_base.get("format") or "Онлайн или очно"
    default_cost = sample_base.get("cost") or "С учётом условий анкеты"
    weekly = profile.get("weekly_time") or "3-5"
    default_workload = f"Ориентир {weekly} ч/нед."

    system_prompt = (
        "Ты — ИИ-архитектор образовательных и карьерных маршрутов «Т‑Будущее». "
        "По итогам анкеты и собеседования заполни 3 разные персональные дорожные карты (роудмапы) для сравнения стратегий:\n"
        "1) «admission» — фокус ТОЛЬКО на поступлении в вуз (предметы, экзамены/испытания, олимпиады, подача в вуз);\n"
        "2) «practice» — фокус ТОЛЬКО на быстром выходе на ИТ-стажировку без смешивания с поступлением (стек, Git/командный пет-проект, задачи отбора, отклик в компанию);\n"
        "3) «hybrid» — пошаговое совмещение: сначала поступление в вуз, затем подготовка к стажировке на каникулах или старших курсах.\n"
        "Требования:\n"
        "- Пиши строго на русском языке, обращаясь на «ты».\n"
        "- Обязательно используй конкретику из ответов кандидата (его языки, проекты, слабые темы, найденные вузы и компании).\n"
        "- В поле summary (1 предложение) опиши стратегию, а в поле tradeoff («Что учесть», 1 предложение) — честное сравнение плюсов и минусов относительно альтернативы (фундаментальный вуз vs быстрая стажировка в индустрии).\n"
        "- В КАЖДОМ из 3 маршрутов создай РОВНО 4 разных последовательных шага от первого действия до цели: "
        "шаг 1 — закрыть пробел/базу из ответов, шаг 2 — практика или проект, шаг 3 — пробник/резюме/тестовое, шаг 4 — подача в вуз или прохождение отбора.\n"
        "- В каждом шаге поле title — короткое действие (2–4 слова, до 38 символов), поле description — что конкретно сделать (1–2 предложения).\n"
        "- Верни СТРОГО валидный JSON без markdown-обёртки:\n"
        '{"recommended": "admission", "routes": ['
        '{"id": "admission", "title": "...", "summary": "...", "workload": "...", "tradeoff": "...", '
        '"steps": [{"title": "...", "description": "..."}, {"title": "...", "description": "..."}, '
        '{"title": "...", "description": "..."}, {"title": "...", "description": "..."}]}, '
        '{"id": "practice", "title": "...", "summary": "...", "workload": "...", "tradeoff": "...", '
        '"steps": [{"title": "...", "description": "..."}, {"title": "...", "description": "..."}, '
        '{"title": "...", "description": "..."}, {"title": "...", "description": "..."}]}, '
        '{"id": "hybrid", "title": "...", "summary": "...", "workload": "...", "tradeoff": "...", '
        '"steps": [{"title": "...", "description": "..."}, {"title": "...", "description": "..."}, '
        '{"title": "...", "description": "..."}, {"title": "...", "description": "..."}]}'
        "]}"
    )
    user_prompt = (
        f"Анкета кандидата: {profile_summary}\n"
        f"Выбранный фокус: {focus}\n"
        f"Приоритет сравнения: {'поступление в вуз и стажировка' if kind == 'both' else ('поступление в вуз' if kind == 'university' else 'стажировка')}\n"
        f"Сильные стороны: {', '.join(strengths) or 'определи по ответам'}\n"
        f"Диалог собеседования:\n{dialogue}\n"
        f"Найденные в базе вузы: {uni_brief}\n"
        f"Найденные в базе стажировки: {intern_brief}\n"
        f"Рекомендуемый первый маршрут по выбору пользователя: {order[0]}"
    )

    try:
        raw = _call_hades_messages(
            [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            max_tokens=1200,
            temperature=0.3,
        )
        cleaned_json = re.sub(r",(\s*[}\]])", r"\1", raw)
        match = re.search(r"\{.*\}", cleaned_json, re.DOTALL)
        parsed = json.loads(match.group(0) if match else cleaned_json)
        raw_list = parsed.get("routes") if isinstance(parsed, dict) else None
        if not isinstance(raw_list, list) or len(raw_list) < 2:
            return None

        built: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for idx, item in enumerate(raw_list[:4]):
            if not isinstance(item, dict):
                continue
            rid = re.sub(r"[^a-z0-9_-]", "", str(item.get("id") or "").casefold()) or f"route-{idx + 1}"
            if rid in seen_ids:
                continue
            steps_raw = item.get("steps")
            if not isinstance(steps_raw, list):
                continue
            steps = [s for i, r_s in enumerate(steps_raw[:8], 1) if (s := _clean_step_pair(r_s, i))]
            if len(steps) < 2:
                continue
            base = base_by_id.get(rid, sample_base)
            title = _flatten_text(item.get("title"))[:95] or base.get("title") or "Персональный маршрут"
            summary = _flatten_text(item.get("summary"))[:340] or base.get("summary") or "Маршрут по итогам собеседования."
            workload = _flatten_text(item.get("workload"))[:115] or base.get("workload") or default_workload
            tradeoff = _flatten_text(item.get("tradeoff"))[:195] or base.get("tradeoff")
            cost = (
                "Бюджетные или платные программы" if rid == "admission" and profile.get("paid_ok")
                else ("Ориентир на бюджетные места" if rid == "admission" else "Оплачиваемая стажировка / бесплатный отбор" if rid == "practice" else default_cost)
            )[:115]
            built.append({
                "id": rid,
                "title": title,
                "summary": summary,
                "steps": steps,
                "format": (base.get("format") or default_format)[:115],
                "workload": workload,
                "cost": cost,
                "tradeoff": tradeoff,
                "sources": list(base.get("sources") or []),
            })
            seen_ids.add(rid)

        if len(built) < 2:
            return None

        rec_id = str(parsed.get("recommended") or "").casefold()
        priority = [rec_id, *order] if rec_id and kind == "both" else [*order, rec_id]
        built.sort(key=lambda r: (priority.index(r["id"]) if r["id"] in priority else len(priority)))
        return built
    except (ChatUnavailable, ValueError, TypeError, KeyError, AttributeError):
        return None
