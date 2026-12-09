#!/usr/bin/env python3
"""Consultant agent connecting MongoDB admission data with Project Hades (v5.0.0 / v5.1.0) APIs."""

import argparse
import os
try:
    import readline  # noqa: F401
except ImportError:
    pass
import re
import sys
from pathlib import Path

if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db as mongo_db

HADES_PROXY_URL = os.getenv("HADES_PROXY_URL", "http://localhost:8080")
HADES_WEB_CHAT_URL = os.getenv("HADES_WEB_CHAT_URL", "http://localhost:7860")
DEFAULT_MODEL = os.getenv("HADES_MODEL", "Hades-5.0.0")

MODEL_BACKENDS = {
    "Hades-5.0.0": os.getenv("HADES_500_URL", "http://127.0.0.1:8082"),
    "Hades-5.1.0": os.getenv("HADES_510_URL", "http://127.0.0.1:8083"),
}

STOP_WORDS = {
    "как", "что", "где", "когда", "сколько", "какие", "какой", "какая",
    "для", "при", "или", "если", "есть", "надо", "нужно", "можно",
    "поступить", "поступление", "поступления", "вуз", "вуза", "университет",
    "мгу", "спбгу", "ломоносова", "бакалавриат", "магистратура", "специалитет",
    "направление", "направления", "программа", "программы", "обучение",
}


SYNONYMS = {
    "айти": ["информатик", "программир", "вычислительн", "программн", "данных", "интеллект", "кибернетик"],
    "аити": ["информатик", "программир", "вычислительн", "программн", "данных", "интеллект", "кибернетик"],
    "программист": ["информатик", "программир", "вычислительн", "программн"],
    "программирование": ["информатик", "программир", "вычислительн", "программн"],
    "разработчик": ["информатик", "программир", "программн"],
    "нейросети": ["интеллект", "машинн", "данных", "информатик"],
    "юрист": ["юриспруденц", "право"],
    "врач": ["лечебн", "медицин", "стоматолог", "фармац"],
    "экономист": ["экономик", "финанс", "менеджмент", "бизнес"],
}


def detect_filters(question: str) -> tuple[str | None, str | None, list[str]]:
    q = question.lower().replace("ё", "е")
    uni = None
    if "мгу" in q or "ломоносов" in q:
        uni = "msu"
    elif "спбгу" in q or "санкт-петербург" in q or "питер" in q:
        uni = "spbu"

    level = None
    if "магистр" in q:
        level = "master"
    elif "бакалавр" in q or "специалитет" in q or "егэ" in q or "дви" in q:
        level = "bachelor_specialist"

    raw_tokens = [
        t for t in re.findall(r"[a-zа-я0-9.]{2,}", q)
        if t not in STOP_WORDS
    ]
    expanded: list[str] = []
    for t in raw_tokens:
        if t in ("it", "ит"):
            expanded.extend(SYNONYMS["айти"])
        elif t in SYNONYMS:
            expanded.extend(SYNONYMS[t])
        else:
            expanded.append(t[:6] if len(t) > 6 else t)
    # Deduplicate preserving order
    seen = set()
    tokens = [x for x in expanded if not (x in seen or seen.add(x))]
    return uni, level, tokens[:10]


def get_universities_context(db, uni_slug: str | None = None) -> str:
    flt = {"slug": uni_slug} if uni_slug else {}
    blocks = []
    for u in db.universities.find(flt).sort("slug", 1):
        blocks.append(
            f"### {u['short_name']} ({u['slug'].upper()})\n"
            f"- Полное название: {u['full_name']}\n"
            f"- Адрес: {u.get('address')}\n"
            f"- Телефон ПК: {u.get('admission_phone')} | Email ПК: {u.get('admission_email')}\n"
            f"- График ПК: {u.get('admission_hours')}\n"
            f"- Сайт: {u.get('website')} | Приёмная комиссия: {u.get('admission_website')}"
        )
    return "\n\n".join(blocks)


def search_programs(db, tokens: list[str], uni_slug: str | None = None, level: str | None = None, limit: int = 8) -> list[dict]:
    flt: dict = {"program_name": {"$not": {"$regex": r"^в том числе", "$options": "i"}}}
    if uni_slug:
        flt["university_slug"] = uni_slug
    if level:
        flt["level"] = level

    if tokens:
        pattern = "|".join(re.escape(t) for t in tokens)
        regex = {"$regex": pattern, "$options": "i"}
        flt["$or"] = [
            {"program_name": regex},
            {"direction": regex},
            {"code": regex},
            {"faculty": regex},
            {"exams.subject": regex},
        ]

    return list(db.programs.find(flt).limit(limit))


def search_passing_scores(db, tokens: list[str], uni_slug: str | None = None, limit: int = 8) -> list[dict]:
    flt: dict = {}
    if uni_slug:
        flt["university_slug"] = uni_slug
    if tokens:
        pattern = "|".join(re.escape(t) for t in tokens)
        regex = {"$regex": pattern, "$options": "i"}
        flt["$or"] = [{"program_name": regex}, {"faculty": regex}]
    return list(db.passing_scores.find(flt).sort("year", -1).limit(limit))


def search_sections(db, tokens: list[str], uni_slug: str | None = None, limit: int = 2) -> list[dict]:
    flt: dict = {}
    if uni_slug:
        flt["university_slug"] = uni_slug
    if tokens:
        pattern = "|".join(re.escape(t) for t in tokens)
        regex = {"$regex": pattern, "$options": "i"}
        flt["$or"] = [{"title": regex}, {"content": regex}]
    return list(db.admission_sections.find(flt).limit(limit))


def build_rag_context(question: str) -> str:
    uni, level, tokens = detect_filters(question)
    client, db = mongo_db.get_db()
    try:
        parts = ["## Базовая информация о вузах\n" + get_universities_context(db, uni)]

        programs = search_programs(db, tokens, uni, level, limit=8)
        if programs:
            prog_lines = ["## Найденные программы и направления в БД"]
            for p in programs:
                exams = ", ".join(
                    f"{e.get('subject') or e.get('raw')}"
                    + (f" ({e['format']})" if e.get("format") else "")
                    + (f" [мин: {e['min_score_budget']}]" if e.get("min_score_budget") else "")
                    for e in (p.get("exams") or [])
                )
                tuition = f" | Стоимость РФ: {p['tuition_rf_rub']} руб./год" if p.get("tuition_rf_rub") else ""
                prog_lines.append(
                    f"- [{p['university_slug'].upper()} | {p['level']}] {p.get('code') or '—'} {p.get('program_name')}\n"
                    f"  Факультет/группа: {p.get('faculty') or '—'} | Бюджет: {p.get('budget_seats_raw') or '—'} | "
                    f"Платно: {p.get('paid_seats_raw') or '—'}{tuition}\n"
                    f"  ВИ/ЕГЭ: {exams or 'см. правила'}"
                    + (f"\n  URL: {p['url']}" if p.get("url") else "")
                )
            parts.append("\n".join(prog_lines))

        scores = search_passing_scores(db, tokens, uni, limit=8)
        if scores:
            score_lines = ["## Проходные баллы (из БД)"]
            for s in scores:
                score_lines.append(
                    f"- [{s['year']}] {s.get('faculty') or '—'} | {s.get('program_name')} -> {s.get('passing_score')}"
                )
            parts.append("\n".join(score_lines))

        sections = search_sections(db, tokens, uni, limit=2)
        if sections:
            sec_lines = ["## Релевантные разделы правил приёма"]
            for sec in sections:
                sec_lines.append(
                    f"### {sec.get('title')} ({sec.get('source_url')})\n"
                    f"{(sec.get('content') or '')[:1200]}"
                )
            parts.append("\n".join(sec_lines))

        return "\n\n".join(parts)
    finally:
        client.close()


def check_url_alive(url: str) -> bool:
    for path in ("/health", "/v1/models", "/"):
        try:
            r = requests.get(f"{url.rstrip('/')}{path}", headers={"User-Agent": "Hades"}, timeout=2)
            if r.status_code < 500:
                return True
        except Exception:
            continue
    return False


def check_services() -> dict[str, bool]:
    mongo_ok = False
    try:
        client, _ = mongo_db.get_db()
        client.admin.command("ping")
        client.close()
        mongo_ok = True
    except Exception:
        pass

    return {
        "mongodb (27017)": mongo_ok,
        "hades_proxy (8080)": check_url_alive(HADES_PROXY_URL),
        "Hades-5.0.0 backend (8082)": check_url_alive(MODEL_BACKENDS["Hades-5.0.0"]),
        "Hades-5.1.0 backend (8083)": check_url_alive(MODEL_BACKENDS["Hades-5.1.0"]),
        "hades_webchat (7860)": check_url_alive(HADES_WEB_CHAT_URL),
    }


def call_hades_backend(question: str, context: str, model: str) -> str:
    """Direct call to llama-server backend (8082/8083/8081) — preserves custom system prompt."""
    backend_url = MODEL_BACKENDS.get(model, MODEL_BACKENDS["Hades-5.0.0"])
    system_prompt = (
        f"Ты — {model}, консультант для абитуриентов МГУ имени М.В. Ломоносова и СПбГУ. "
        "Отвечай точно на русском языке строго по фактам из базы данных ниже. "
        "Если точных данных нет, скажи об этом и укажи контакты приёмной комиссии.\n\n"
        f"{context}"
    )
    resp = requests.post(
        f"{backend_url.rstrip('/')}/v1/chat/completions",
        headers={"Content-Type": "application/json"},
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": question},
            ],
            "temperature": 0.25,
            "max_tokens": 512,
            "stream": False,
        },
        timeout=90,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def call_hades_proxy(question: str, context: str, model: str) -> str:
    """Call Hades Multi-Model RAG Proxy (8080) with model routing (5.0.0 / 5.1.0 / 4.1.2)."""
    augmented_user = (
        f"Вот актуальные данные из базы данных МГУ и СПбГУ:\n{context}\n\n"
        f"Вопрос абитуриента: {question}\n"
        f"Дай точный и структурированный ответ на русском языке строго по этим данным:"
    )
    resp = requests.post(
        f"{HADES_PROXY_URL.rstrip('/')}/v1/chat/completions",
        headers={"Content-Type": "application/json"},
        json={
            "model": model,
            "messages": [{"role": "user", "content": augmented_user}],
            "temperature": 0.25,
            "max_tokens": 512,
            "stream": False,
        },
        timeout=90,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def call_hades_webchat(question: str, context: str) -> str:
    """Call web_chat_hades.py API (7860/api/chat)."""
    augmented_msg = (
        f"Контекст из базы данных МГУ и СПбГУ:\n{context}\n\n"
        f"Вопрос абитуриента: {question}"
    )
    resp = requests.post(
        f"{HADES_WEB_CHAT_URL.rstrip('/')}/api/chat",
        headers={"Content-Type": "application/json"},
        json={"message": augmented_msg, "use_search": False, "history": []},
        timeout=90,
    )
    resp.raise_for_status()
    data = resp.json()
    return data.get("reply") or data.get("response") or str(data)


def ask_hades(question: str, model: str = DEFAULT_MODEL, mode: str = "auto", dry_run: bool = False) -> str:
    context = build_rag_context(question)
    if dry_run:
        return f"[DRY-RUN | model={model} | mode={mode}]\n\n{context}"

    if mode == "backend":
        return call_hades_backend(question, context, model)
    if mode == "proxy":
        return call_hades_proxy(question, context, model)
    if mode == "webchat":
        return call_hades_webchat(question, context)

    # auto: prefer direct model backend (preserves system prompt), then proxy 8080, then webchat 7860
    backend_url = MODEL_BACKENDS.get(model, MODEL_BACKENDS["Hades-5.0.0"])
    if check_url_alive(backend_url):
        return call_hades_backend(question, context, model)
    if check_url_alive(HADES_PROXY_URL):
        return call_hades_proxy(question, context, model)
    if check_url_alive(HADES_WEB_CHAT_URL):
        return call_hades_webchat(question, context)

    raise RuntimeError(
        f"Ни один из API Hades не доступен ({backend_url}, {HADES_PROXY_URL}, {HADES_WEB_CHAT_URL}). "
        "Запустите ./start_hades_arch.sh в Ai-Assistant или используйте --dry-run."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Консультант по поступлению (MongoDB + Project Hades 5.0.0/5.1.0).")
    parser.add_argument("-q", "--question", help="Одиночный вопрос (иначе — интерактивный чат)")
    parser.add_argument(
        "--model",
        choices=list(MODEL_BACKENDS.keys()),
        default=DEFAULT_MODEL,
        help="Модель Hades (по умолчанию: Hades-5.0.0)",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "backend", "proxy", "webchat"],
        default="auto",
        help="Какой API Hades использовать (по умолчанию: auto)",
    )
    parser.add_argument("--check", action="store_true", help="Проверить доступность MongoDB и всех API Hades")
    parser.add_argument("--dry-run", action="store_true", help="Показать контекст из MongoDB без вызова Hades")
    args = parser.parse_args()

    if args.check:
        for name, ok in check_services().items():
            print(f"  {name}: {'OK' if ok else 'OFFLINE'}")
        return

    if args.question:
        print(ask_hades(args.question, model=args.model, mode=args.mode, dry_run=args.dry_run))
        return

    print(f"Консультант ({args.model}, mode={args.mode}). Введите вопрос (или 'exit'):")
    while True:
        try:
            q = input("\nВы: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q or q.lower() in {"exit", "quit", "q"}:
            break
        try:
            print(f"\n{args.model}:", ask_hades(q, model=args.model, mode=args.mode, dry_run=args.dry_run))
        except Exception as e:
            print(f"\nОшибка: {e}")


if __name__ == "__main__":
    main()
