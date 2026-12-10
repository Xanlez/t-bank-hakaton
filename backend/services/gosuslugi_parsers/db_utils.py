"""Настройки подключения навигаторов Госуслуг и сообщения об ошибках."""

from __future__ import annotations

import importlib.util
import os

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

POSTGRES_DRIVERS = {"postgres", "postgresql", "postgresql+psycopg"}


def resolve_database_url(explicit: str | None = None) -> str:
    """Возвращает строку подключения или завершает работу с понятным сообщением."""
    url = (explicit or os.getenv("PARSER_DATABASE_URL") or os.getenv("DATABASE_URL") or "").strip()
    if not url:
        raise SystemExit(
            "DATABASE_URL не задан.\n"
            "Создайте .env в корне проекта (см. .env.example) и укажите DATABASE_URL,\n"
            "либо передайте --database-url.\n"
            "Пример: postgresql://marshrut:marshrut-local@127.0.0.1:5432/marshrut"
        )
    try:
        parsed = make_url(url)
    except ArgumentError:
        raise SystemExit("DATABASE_URL имеет некорректный формат.") from None
    if not parsed.drivername.startswith("postgres"):
        raise SystemExit(
            "Парсеры работают только с PostgreSQL (схемы vuznavigator / sponavigator).\n"
            f"Указан драйвер: {parsed.drivername}."
        )
    if parsed.drivername in POSTGRES_DRIVERS and importlib.util.find_spec("psycopg") is None:
        raise SystemExit(
            "Не установлен драйвер psycopg для PostgreSQL.\n"
            "Установите зависимости: python -m pip install -r backend/requirements.txt\n"
            "или запускайте из окружения проекта: .venv\\Scripts\\python -m ..."
        )
    return url


def database_error_message(error: Exception) -> str:
    original = getattr(error, "orig", None) or error
    lines = str(original).strip().splitlines()
    return lines[0] if lines else type(original).__name__
