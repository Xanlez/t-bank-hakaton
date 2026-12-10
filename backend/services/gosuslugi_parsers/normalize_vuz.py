import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from .config import LEVEL_ORDER


def clean_text(value) -> str | None:
    if value is None:
        return None
    value = re.sub(r"\s+", " ", str(value).replace("\xa0", " ")).strip()
    return value or None


def clean_city(value) -> str | None:
    value = clean_text(value)
    if not value:
        return None
    value = re.sub(r"^(?:г\.?\s*|город\s+)", "", value, flags=re.IGNORECASE).strip()
    return value or None


def clean_url(value) -> str | None:
    value = clean_text(value)
    if not value:
        return None
    if value.startswith(("http://", "https://")):
        return value
    if value.startswith("//"):
        return "https:" + value
    return "https://" + value.lstrip("/")


def clean_email(value) -> str | None:
    value = clean_text(value)
    return value.lower() if value else None


def clean_int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(re.sub(r"\s+", "", str(value)))
    except (TypeError, ValueError):
        return None


def to_bool(value) -> bool | None:
    if value is None:
        return None
    return bool(value)


def to_money(value) -> Decimal | None:
    if value is None or value == "":
        return None
    text = str(value).replace("\xa0", "").replace(" ", "").replace(",", ".")
    try:
        return Decimal(text).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def parse_datetime(value) -> datetime | None:
    text = clean_text(value)
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def level_sort(name: str) -> int:
    return LEVEL_ORDER.index(name) if name in LEVEL_ORDER else len(LEVEL_ORDER)
