#!/usr/bin/env python3
"""Consultant agent connecting PostgreSQL admission data with Project Hades (v5.0.0 / v5.1.0) APIs."""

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
import db as pg_db

HADES_PROXY_URL = os.getenv("HADES_PROXY_URL", "http://localhost:8080")
HADES_WEB_CHAT_URL = os.getenv("HADES_WEB_CHAT_URL", "http://localhost:7860")
DEFAULT_MODEL = os.getenv("HADES_MODEL", "Hades-5.0.0")

MODEL_BACKENDS = {
    "Hades-5.0.0": os.getenv("HADES_500_URL", "http://127.0.0.1:8082"),
    "Hades-5.1.0": os.getenv("HADES_510_URL", "http://127.0.0.1:8083"),
}

STOP_WORDS = {
    "как", "что", "где", "когда", "сколько", "какие", "какой", "какая", "какое",
    "для", "при", "или", "если", "есть", "надо", "нужно", "можно", "связанные",
    "поступить", "поступление", "поступления", "вуз", "вуза", "университет",
    "мгу", "спбгу", "ломоносова", "бакалавриат", "магистратура", "специалитет",
    "направление", "направления", "направлениях", "специальность", "специальности",
    "программа", "программы", "обучение", "информационных", "технологиях", "технологии",
}

SYNONYMS = {
    "айти": ["информатик", "программир", "вычислительн", "программн", "данных", "интеллект", "кибернетик"],
    "аити": ["информатик", "программир", "вычислительн", "программн", "данных", "интеллект", "кибернетик"],
    "информацион": ["информатик", "программир", "вычислительн", "программн", "данных", "интеллект", "кибернетик"],
    "программист": ["информатик", "программир", "вычислительн", "программн"],
    "программирование": ["информатик", "программир", "вычислительн", "программн"],
    "разработчик": ["информатик", "программир", "программн"],
    "нейросети": ["интеллект", "машинн", "данных", "информатик"],
    "юрист": ["юриспруденц", "право"],
    "врач": ["лечебн", "медицин", "стоматолог", "фармац"],
    "экономист": ["экономик", "финанс", "менеджмент", "бизнес"],
    "вмк": ["вычислительной математики и кибернетики"],
    "мехмат": ["механико-математический"],
    "физфак": ["физический факультет"],
    "химфак": ["химический факультет"],
    "биофак": ["биологический факультет"],
    "эконом": ["экономический факультет"],
    "юрфак": ["юридический факультет"],
}


def detect_filters(question: str) -> tuple[str | None, str | None, list[str], bool]:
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

    wants_rules = any(w in q for w in ("срок", "дат", "календар", "документ", "правил", "квот", "олимпиад", "общежит", "адрес", "контакт", "телефон"))

    expanded: list[str] = []
    if "информационн" in q and "технолог" in q:
        expanded.extend(SYNONYMS["айти"])

    raw_tokens = [
        t for t in re.findall(r"[a-zа-я0-9.]{2,}", q)
        if t not in STOP_WORDS
    ]
    for t in raw_tokens:
        if t in ("it", "ит"):
            expanded.extend(SYNONYMS["айти"])
        elif t in SYNONYMS:
            expanded.extend(SYNONYMS[t])
        else:
            expanded.append(t[:6] if len(t) > 6 else t)

    seen = set()
    tokens = [x for x in expanded if not (x in seen or seen.add(x))]
    return uni, level, tokens[:10], wants_rules


def get_universities_context(conn, uni_slug: str | None = None) -> str:
    with conn.cursor() as cur:
        if uni_slug:
            cur.execute("SELECT * FROM universities WHERE slug = %s ORDER BY slug", (uni_slug,))
        else:
            cur.execute("SELECT * FROM universities ORDER BY slug")
        rows = cur.fetchall()
    return "\n".join(
        f"- {u['short_name']}: адрес {u.get('address')}, ПК тел. {u.get('admission_phone')}, "
        f"email {u.get('admission_email')}, сайт {u.get('admission_website')}"
        for u in rows
    )


def search_programs(conn, tokens: list[str], uni_slug: str | None = None, level: str | None = None, per_uni: int = 5) -> list[dict]:
    slugs = [uni_slug] if uni_slug else ["msu", "spbu"]
    results = []
    pattern = "|".join(re.escape(t) for t in tokens) if tokens else None

    with conn.cursor() as cur:
        for slug in slugs:
            clauses = ["university_slug = %s", "program_name !~* '^в том числе'"]
            params: list = [slug]
            if level:
                clauses.append("level = %s")
                params.append(level)
            if pattern:
                clauses.append("(program_name ~* %s OR direction ~* %s OR COALESCE(code, '') ~* %s OR COALESCE(faculty, '') ~* %s)")
                params.extend([pattern, pattern, pattern, pattern])

            sql = f"SELECT * FROM programs WHERE {' AND '.join(clauses)} ORDER BY id LIMIT %s"
            params.append(per_uni)
            cur.execute(sql, params)
            results.extend(cur.fetchall())
    return results


def search_passing_scores(conn, tokens: list[str], uni_slug: str | None = None, limit: int = 8) -> list[dict]:
    clauses = []
    params: list = []
    if uni_slug:
        clauses.append("university_slug = %s")
        params.append(uni_slug)
    if tokens:
        pattern = "|".join(re.escape(t) for t in tokens)
        clauses.append("(program_name ~* %s OR COALESCE(faculty, '') ~* %s)")
        params.extend([pattern, pattern])

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM passing_scores {where} ORDER BY year DESC, id LIMIT %s"
    params.append(limit)
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def search_sections(conn, tokens: list[str], uni_slug: str | None = None, limit: int = 2) -> list[dict]:
    clauses = []
    params: list = []
    if uni_slug:
        clauses.append("university_slug = %s")
        params.append(uni_slug)
    if tokens:
        pattern = "|".join(re.escape(t) for t in tokens)
        clauses.append("(COALESCE(title, '') ~* %s OR COALESCE(content, '') ~* %s)")
        params.extend([pattern, pattern])

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM admission_sections {where} ORDER BY id LIMIT %s"
    params.append(limit)
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def build_rag_context(question: str) -> str:
    uni, level, tokens, wants_rules = detect_filters(question)
    with pg_db.get_conn() as conn:
        parts = []

        programs = search_programs(conn, tokens, uni, level, per_uni=5)
        if programs:
            prog_lines = ["Программы из базы данных:"]
            for p in programs:
                exams = ", ".join(
                    f"{e.get('subject') or e.get('raw')}"
                    + (f" ({e['format']})" if e.get("format") else "")
                    + (f" [мин.бюджет: {e['min_score_budget']}]" if e.get("min_score_budget") else "")
                    for e in (p.get("exams") or [])[:5]
                )
                tuition = f", стоимость РФ {p['tuition_rf_rub']} руб/год" if p.get("tuition_rf_rub") else ""
                uni_name = "МГУ" if p["university_slug"] == "msu" else "СПбГУ"
                lvl_name = "Магистратура" if p["level"] == "master" else "Бакалавриат/Специалитет"
                prog_lines.append(
                    f"- {uni_name} ({lvl_name}): {p.get('code') or ''} {p.get('program_name')} "
                    f"[{p.get('faculty') or ''}] — бюджет: {p.get('budget_seats_raw') or '—'}, "
                    f"платно: {p.get('paid_seats_raw') or '—'}{tuition}. Экзамены: {exams or 'см. правила'}."
                    + (f" Ссылка: {p['url']}" if p.get("url") else "")
                )
            parts.append("\n".join(prog_lines))

        scores = search_passing_scores(conn, tokens, uni, limit=8)
        if scores:
            score_lines = ["Проходные баллы МГУ:"]
            for s in scores:
                score_lines.append(
                    f"- {s['year']} г.: {s.get('program_name')} ({s.get('faculty') or ''}) — {s.get('passing_score')}"
                )
            parts.append("\n".join(score_lines))

        parts.append("Контакты и адреса приёмных комиссий:\n" + get_universities_context(conn, uni))
        if wants_rules or not programs:
            sections = search_sections(conn, tokens, uni, limit=2)
            for sec in sections:
                parts.append(f"{sec.get('title')} ({sec.get('source_url')}):\n{(sec.get('content') or '')[:1500]}")

        return "\n\n".join(parts)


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
    pg_ok = False
    try:
        with pg_db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                pg_ok = True
    except Exception:
        pass

    return {
        "postgresql (5432)": pg_ok,
        "hades_proxy (8080)": check_url_alive(HADES_PROXY_URL),
        "Hades-5.0.0 backend (8082)": check_url_alive(MODEL_BACKENDS["Hades-5.0.0"]),
        "Hades-5.1.0 backend (8083)": check_url_alive(MODEL_BACKENDS["Hades-5.1.0"]),
        "hades_webchat (7860)": check_url_alive(HADES_WEB_CHAT_URL),
    }


def clean_reply(text: str) -> str:
    text = re.split(r"\n+\s*Вопрос\s*:", text, maxsplit=1)[0].strip()
    seen_lines: set[str] = set()
    out_lines: list[str] = []
    for line in text.splitlines():
        norm = re.sub(r"\s+", " ", line).strip()
        if len(norm) > 20 and norm in seen_lines:
            continue
        if len(norm) > 20:
            seen_lines.add(norm)
        out_lines.append(line)
    return "\n".join(out_lines).strip()


def call_hades_backend(question: str, context: str, model: str) -> str:
    """Direct call to llama-server backend (8082/8083)."""
    backend_url = MODEL_BACKENDS.get(model, MODEL_BACKENDS["Hades-5.0.0"])
    system_prompt = (
        f"Ты — {model}, консультант приёмной комиссии МГУ и СПбГУ. "
        "Перечисляй ТОЛЬКО программы, коды, баллы и цены из предоставленных фактов. "
        "Запрещено выдумывать программы или отправлять пользователя искать на сайт, если программы уже перечислены в фактах."
    )
    user_prompt = (
        f"Факты из базы данных:\n{context}\n\n"
        f"Вопрос: {question}\n"
        f"Ответь чётко по фактам выше на русском языке:"
    )
    resp = requests.post(
        f"{backend_url.rstrip('/')}/v1/chat/completions",
        headers={"Content-Type": "application/json"},
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.15,
            "repeat_penalty": 1.12,
            "max_tokens": 700,
            "stop": ["\nВопрос:", "\n\nВопрос:", "<|im_end|>"],
            "stream": False,
        },
        timeout=180,
    )
    resp.raise_for_status()
    return clean_reply(resp.json()["choices"][0]["message"]["content"])


def call_hades_proxy(question: str, context: str, model: str) -> str:
    """Call Hades Multi-Model RAG Proxy (8080) with model routing (5.0.0 / 5.1.0)."""
    augmented_user = (
        f"Факты из базы данных МГУ и СПбГУ:\n{context}\n\n"
        f"Запрос абитуриента: «{question}».\n"
        f"Дай краткий и законченный ответ (5–8 пунктов, 1 строка на программу, без повторов) строго по фактам выше:"
    )
    resp = requests.post(
        f"{HADES_PROXY_URL.rstrip('/')}/v1/chat/completions",
        headers={"Content-Type": "application/json"},
        json={
            "model": model,
            "messages": [{"role": "user", "content": augmented_user}],
            "temperature": 0.2,
            "repeat_penalty": 1.15,
            "max_tokens": 1024,
            "stop": ["\nВопрос:", "\n\nВопрос:", "<|im_end|>"],
            "stream": False,
        },
        timeout=180,
    )
    resp.raise_for_status()
    return clean_reply(resp.json()["choices"][0]["message"]["content"])


def call_hades_webchat(question: str, context: str) -> str:
    """Call web_chat_hades.py API (7860/api/chat)."""
    augmented_msg = (
        f"Факты из базы данных МГУ и СПбГУ:\n{context}\n\n"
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
    parser = argparse.ArgumentParser(description="Консультант по поступлению (PostgreSQL + Project Hades 5.0.0/5.1.0).")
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
    parser.add_argument("--check", action="store_true", help="Проверить доступность PostgreSQL и всех API Hades")
    parser.add_argument("--dry-run", action="store_true", help="Показать контекст из PostgreSQL без вызова Hades")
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
