import re



def clean(value) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value).replace("\xa0", " ")).strip()
    return text or None


def clean_city(value) -> str | None:
    text = clean(value)
    if not text:
        return None
    text = re.sub(r"^(?:г\.?\s*|город\s+)", "", text, flags=re.IGNORECASE).strip()
    return text or None


def to_int(value) -> int | None:
    if value in (None, ""):
        return None
    digits = re.sub(r"[^\d]", "", str(value))
    return int(digits) if digits else None


def to_float(value) -> float | None:
    if value in (None, ""):
        return None
    try:
        normalized = str(value).replace("\xa0", "").replace(" ", "").replace(",", ".")
        return float(normalized)
    except ValueError:
        return None


def to_bool(value) -> bool | None:
    if value is None:
        return None
    return bool(value)


def split_list(value) -> list[str]:
    text = clean(value)
    if not text:
        return []
    return [part.strip() for part in text.split("|") if part.strip()]
