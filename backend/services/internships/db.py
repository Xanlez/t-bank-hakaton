import os
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from .snapshots import seed_snapshots


DEFAULT_SOURCES = (
    ("t-start", "Т-Старт", "https://education.tbank.ru/start/"),
    ("yandex", "Young&&Yandex", "https://yandex.ru/yaintern/internship"),
    ("vk", "VK", "https://internship.vk.company/internship"),
    ("ozon", "Ozon Tech", "https://ozon.tech/internship/"),
)


@contextmanager
def connect():
    dsn = os.getenv("INTERNSHIPS_DATABASE_URL")
    if not dsn:
        raise RuntimeError("Задайте INTERNSHIPS_DATABASE_URL для отдельной базы стажировок.")
    with psycopg.connect(dsn, connect_timeout=3, row_factory=dict_row) as conn:
        yield conn


def prepare_database(conn):
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(84730221)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS internship_sources (
                slug text PRIMARY KEY,
                name text NOT NULL,
                url text NOT NULL UNIQUE,
                enabled boolean NOT NULL DEFAULT true
            )
            """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS internship_pages (
                source_slug text REFERENCES internship_sources(slug) ON DELETE CASCADE,
                url text NOT NULL,
                title text NOT NULL,
                excerpt text NOT NULL,
                fetched_at timestamptz NOT NULL DEFAULT now(),
                search_document tsvector GENERATED ALWAYS AS (
                    setweight(to_tsvector('russian', title), 'A') ||
                    setweight(to_tsvector('russian', excerpt), 'B')
                ) STORED,
                PRIMARY KEY (source_slug, url)
            )
            """)
        conn.execute("""
            ALTER TABLE internship_pages
            ADD COLUMN IF NOT EXISTS facts jsonb NOT NULL DEFAULT '{}'::jsonb,
            ADD COLUMN IF NOT EXISTS is_snapshot boolean NOT NULL DEFAULT false
            """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS internship_pages_search
            ON internship_pages USING gin (search_document)
            """)
        with conn.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO internship_sources (slug, name, url) VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING
                """, DEFAULT_SOURCES)
        seed_snapshots(conn, DEFAULT_SOURCES)
