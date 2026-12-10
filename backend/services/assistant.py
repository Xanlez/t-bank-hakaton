"""Model-only chat, independent of the admissions and internship databases."""

import argparse
from typing import TypedDict

import requests

from .parser.config import HADES_MODE, HADES_MODEL, HADES_WEB_CHAT_URL, MODEL_BACKENDS, MODEL_ENDPOINT_NAMES


CHAT_MODES = ("auto", "backend", "webchat")
MAX_HISTORY = 8
MAX_QUESTION_LENGTH = 2000
MAX_REPLY_LENGTH = 8000
SYSTEM_MESSAGE = (
    "Ты — русскоязычный помощник Т-Будущее. Отвечай естественно и прямо, учитывай предыдущие реплики. "
    "Помогай разобраться в поступлении, образовании и стажировках. "
    "Если не знаешь актуальных сроков, условий или статуса набора, скажи об этом. "
    "Не выдумывай ссылки и не утверждай, что проверил свежие данные."
)


class Turn(TypedDict):
    question: str
    reply: str


class ChatUnavailable(RuntimeError):
    pass


def _model_endpoint(model: str, mode: str) -> tuple[str, str]:
    if model not in MODEL_BACKENDS:
        raise ChatUnavailable("Укажи Hades-5.0.0 или Hades-5.1.0 в HADES_MODEL.")
    if mode not in CHAT_MODES:
        raise ChatUnavailable("Для чата выбери HADES_MODE=backend, auto или webchat.")
    backend = MODEL_BACKENDS[model]
    if mode in {"auto", "backend"} and backend:
        return "backend", backend.rstrip("/")
    if mode in {"auto", "webchat"} and HADES_WEB_CHAT_URL:
        return "webchat", HADES_WEB_CHAT_URL.rstrip("/")
    variable = "HADES_WEB_CHAT_URL" if mode == "webchat" else MODEL_ENDPOINT_NAMES[model]
    raise ChatUnavailable(f"Hades не настроен. Укажи {variable} в .env или окружении.")


def ask_hades_chat(
    question: str, history: list[Turn] | None = None, *, model: str = HADES_MODEL, mode: str = HADES_MODE,
) -> str:
    transport, url = _model_endpoint(model, mode)
    messages = [{"role": "system", "content": SYSTEM_MESSAGE}]
    for turn in (history or [])[-MAX_HISTORY:]:
        messages.extend([
            {"role": "user", "content": turn["question"][:MAX_QUESTION_LENGTH]},
            {"role": "assistant", "content": turn["reply"][:MAX_REPLY_LENGTH]},
        ])
    messages.append({"role": "user", "content": question})
    try:
        if transport == "backend":
            response = requests.post(
                url + "/v1/chat/completions",
                json={"model": model, "messages": messages, "max_tokens": 1200, "temperature": 0.3, "stream": False},
                timeout=(5, 180),
            )
            response.raise_for_status()
            reply = response.json()["choices"][0]["message"]["content"]
        else:
            labels = {"system": "Настройки помощника", "user": "Пользователь", "assistant": "Помощник"}
            transcript = "\n\n".join(f"{labels[message['role']]}: {message['content']}" for message in messages)
            response = requests.post(
                url + "/api/chat", json={"message": transcript, "use_search": False, "history": []},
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


def run_chat(question: str | None = None, *, model: str = HADES_MODEL, mode: str = HADES_MODE):
    _model_endpoint(model, mode)
    if question is not None:
        print(ask_hades_chat(question, model=model, mode=mode))
        return

    print(f"Чат с {model}. Введи exit для выхода.")
    history: list[Turn] = []
    while True:
        try:
            question = input("\nТы: ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if question.lower() in {"exit", "quit"}:
            return
        if not question:
            continue
        if len(question) > MAX_QUESTION_LENGTH:
            print(f"Вопрос должен быть не длиннее {MAX_QUESTION_LENGTH} символов.")
            continue
        try:
            reply = ask_hades_chat(question, history, model=model, mode=mode)
        except ChatUnavailable as error:
            print(error)
            continue
        print(f"\nБот: {reply}")
        history.append({"question": question, "reply": reply})
        history = history[-MAX_HISTORY:]


def main():
    parser = argparse.ArgumentParser(description="Чат с моделью Hades")
    parser.add_argument("-q", "--question")
    parser.add_argument("--model", default=HADES_MODEL)
    parser.add_argument("--mode", default=HADES_MODE, choices=CHAT_MODES)
    args = parser.parse_args()
    if args.question is not None and not 1 <= len(args.question.strip()) <= MAX_QUESTION_LENGTH:
        parser.error(f"Вопрос должен содержать от 1 до {MAX_QUESTION_LENGTH} символов.")
    try:
        run_chat(args.question, model=args.model, mode=args.mode)
    except ChatUnavailable as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
