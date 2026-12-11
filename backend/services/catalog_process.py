"""Run the catalog parsers and translate their output into import status."""

import os
import re
import subprocess
import sys
from collections import deque
from collections.abc import Callable
from datetime import date
from tempfile import TemporaryFile
from time import monotonic

from ..config import IMPORT_NOT_PUBLISHED_EXIT_CODE
from ..schemas.admin import CatalogKind, ImportStatus


COMMANDS = {
    "vuz": ("backend.services.gosuslugi_parsers.build_vuznavigator", "--no-json"),
    "spo": ("backend.services.gosuslugi_parsers.build_sponavigator",),
}
SUMMARY = re.compile(
    r"(?:Вузов в списке|Организаций|Записей программ|"
    r"(?:записано организаций|организаций записано|записано программ|этапов приёма) за прогон|"
    r"пропущено (?:записей|программ без организации)): \d+"
)
DOWNLOAD_COUNTS = re.compile(
    r"(?:карточки|программы|календарь приёма|полезные ссылки): \d+/\d+ "
    r"\(получено \d+, пусто \d+, частично (\d+), ошибок (\d+)\)"
)
FAILURE_DETAILS = {
    "Не удалось подключиться к PostgreSQL:": "Не удалось подключиться к PostgreSQL.",
    "Ошибка записи в PostgreSQL:": "Ошибка записи в PostgreSQL.",
    "Не удалось получить ": "Источник Госуслуг не ответил или вернул ошибку.",
    "Список пуст.": "Источник вернул пустой список вузов.",
}
PROGRESS = re.compile(r"Обработано вузов: (\d+)/(\d+)")
PHASE = re.compile(
    r"Запрашиваю список вузов за \d+ год\.\.\.|Запрашиваю карточки \(\d+ потоков\)\.\.\.|"
    r"список, страница \d+: \+\d+ \(всего \d+\)|"
    r"Публикую каталог в PostgreSQL\."
)


def run_import(kind: CatalogKind, heartbeat: Callable[[int | None, str | None], None],
               *, campaign_year: int | None = None) -> tuple[ImportStatus, str]:
    # The catalog endpoint reads the site's database, so this worker writes there too.
    environment = {**os.environ, "PARSER_DATABASE_URL": os.environ["DATABASE_URL"]}
    command = [sys.executable, "-u", "-m", *COMMANDS[kind]]
    if kind == "vuz":
        command.extend(("--year", str(campaign_year or date.today().year)))
    recent_log: deque[str] = deque(maxlen=50)
    with TemporaryFile(mode="w+b") as output:
        with subprocess.Popen(
                command,
                env=environment, stdout=output, stderr=subprocess.STDOUT,
        ) as process:
            deadline = monotonic() + 7200
            offset = 0
            pending = b""
            previous = 0
            next_heartbeat = monotonic() + 10

            def read_progress(*, final: bool = False) -> tuple[int, str | None]:
                nonlocal offset, pending
                percent = previous
                changed = False
                while True:
                    chunk = os.pread(output.fileno(), 65536, offset)
                    offset += len(chunk)
                    pending += chunk
                    if final and not chunk:
                        lines, pending = pending, b""
                    elif b"\n" in pending:
                        lines, _, pending = pending.rpartition(b"\n")
                    else:
                        lines = b""
                    for line in lines.splitlines():
                        message = line.decode("utf-8", errors="replace").strip()
                        progress = PROGRESS.fullmatch(message)
                        if progress:
                            done, total = map(int, progress.groups())
                            if total:
                                percent = max(percent, min(99, done * 100 // total))
                        if progress or PHASE.fullmatch(message) or DOWNLOAD_COUNTS.fullmatch(message):
                            recent_log.append(message)
                            print(message, flush=True)
                            changed = True
                    if not final or not chunk:
                        break
                return percent, "\n".join(recent_log) if changed else None

            try:
                while process.poll() is None:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        return "interrupted", "\n".join([
                            "Превышено время импорта (2 часа). Часть данных могла сохраниться.", *recent_log,
                        ])
                    try:
                        process.wait(timeout=min(2, remaining))
                    except subprocess.TimeoutExpired:
                        percent, log = read_progress() if kind == "vuz" else (previous, None)
                        now = monotonic()
                        if percent > previous or log is not None or now >= next_heartbeat:
                            heartbeat(percent if percent > previous else None, log)
                            previous = percent
                            next_heartbeat = now + 10
                if kind == "vuz":
                    percent, log = read_progress(final=True)
                    if percent > previous or log is not None:
                        heartbeat(percent if percent > previous else None, log)
            finally:
                if process.poll() is None:
                    process.kill()
            returncode = process.returncode

        output.seek(0)
        summaries = {}
        download_problem = ""
        hint = None
        incomplete = False
        for line in output:
            message = line.decode("utf-8", errors="replace").strip()
            if SUMMARY.fullmatch(message):
                summaries[message.partition(":")[0]] = message
                if message.startswith("пропущено") and not message.endswith(": 0"):
                    incomplete = True
            counts = DOWNLOAD_COUNTS.fullmatch(message)
            if counts and any(int(value) for value in counts.groups()):
                download_problem = message
            if message in {
                "Год можно сменить только полной выгрузкой.",
                "Источник вернул пустой каталог программ.",
                "Часть программ не привязана к вузам из выгрузки.",
            }:
                hint = message
            for prefix, description in FAILURE_DETAILS.items():
                if message.startswith(prefix):
                    hint = description

    if kind == "vuz" and returncode == IMPORT_NOT_PUBLISHED_EXIT_CODE:
        status = "warning"
        outcome = "Не удалось опубликовать новый каталог. Предыдущий каталог сохранён."
        if hint or download_problem:
            outcome += f" {hint or download_problem}"
    elif returncode:
        status = "failed"
        outcome = f"Парсер завершился с кодом {returncode}. Часть данных могла сохраниться."
        if hint:
            outcome = f"{hint} {outcome}"
    elif incomplete:
        status = "warning"
        outcome = "Импорт завершён. Некоторые записи не удалось получить или сохранить."
    else:
        status = "succeeded"
        outcome = "Импорт завершён."
    return status, "\n".join([outcome, *summaries.values(), *recent_log])

