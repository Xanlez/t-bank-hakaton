"""Initialize both local catalogs from bundled snapshots without contacting employers."""

from ..internships.db import connect, prepare_database
from .sync import run_sync


def main():
    with connect() as conn:
        prepare_database(conn)
    if run_sync(skip_scrape=True, only_missing=True) != "success":
        raise SystemExit("Не удалось загрузить стартовые данные вузов.")


if __name__ == "__main__":
    main()
