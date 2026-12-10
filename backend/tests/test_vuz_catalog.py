"""Regression cases for interrupted downloads and publication of admission campaigns."""

import os

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.db.crud.catalog import organizations
from backend.db.models.gosuslugi.vuz import Meta, Organization, Program
from backend.db.session import create_database_engine
from backend.services.gosuslugi_parsers import build_vuznavigator as importer


def test_second_page_failure_is_not_an_empty_or_complete_download(monkeypatch, capsys):
    def fetch(url, *_args, **_kwargs):
        if "page=0" in url:
            return [{"id": 42}]
        raise RuntimeError("timeout")

    monkeypatch.setattr(importer, "_get_json", fetch)
    with pytest.raises(importer.IncompleteDownload):
        importer.fetch_programs_many(2026, [1], 1, 1)
    assert "пусто 0, частично 1, ошибок 0" in capsys.readouterr().out

    monkeypatch.setattr(importer, "_get_json", lambda *_args, **_kwargs: [])
    assert importer.fetch_programs_many(2026, [1], 1, 1) == {}
    assert "пусто 1, частично 0, ошибок 0" in capsys.readouterr().out


@pytest.fixture
def engine():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL must point to an empty test database")
    engine = create_database_engine(url)
    try:
        yield engine
    finally:
        engine.dispose()


def test_only_complete_campaign_is_published_and_dependent_view_survives(engine, monkeypatch):
    programs = {}
    cards = {}
    monkeypatch.setattr(
        importer, "fetch_programs_many", lambda _year, ids, *_: {org_id: programs[org_id] for org_id in ids if org_id in programs}
    )
    monkeypatch.setattr(importer, "fetch_events_many", lambda *_: {})
    monkeypatch.setattr(importer, "fetch_links_many", lambda *_: {})

    def publish(year, org_ids, *, full_snapshot=True):
        return importer.build_database(
            engine, [{"organizationId": org_id, "humanReadableTitle": f"Вуз {org_id}"} for org_id in org_ids],
            cards, {}, year=year, workers=1, org_chunk=1, program_page_size=10, event_page_size=10,
            with_programs=True, with_events=True, with_links=True, full_snapshot=full_snapshot,
        )

    programs[1] = [{"id": 101, "organizationId": 1}]
    publish(2026, [1])
    with engine.begin() as conn:
        conn.execute(text("ALTER VIEW vuznavigator.v_programs RENAME COLUMN data_science TO in_demand"))
        conn.execute(text("CREATE VIEW vuznavigator.test_dependent AS SELECT program_id, in_demand FROM vuznavigator.v_programs"))

    with pytest.raises(importer.IncompleteDownload, match="только полной"):
        publish(2027, [1], full_snapshot=False)
    with pytest.raises(importer.IncompleteDownload, match="пустой каталог"):
        publish(2027, [2])

    def interrupt_second_batch(_year, ids, *_args):
        if ids == [2]:
            raise importer.IncompleteDownload("Источник вернул только часть страниц.")
        return {1: [{"id": 102, "organizationId": 1}]}

    with monkeypatch.context() as partial:
        partial.setattr(importer, "fetch_programs_many", interrupt_second_batch)
        with pytest.raises(importer.IncompleteDownload, match="часть страниц"):
            publish(2027, [1, 2])
    with Session(engine) as db:
        assert db.scalars(select(Program.id)).all() == [101]
        assert db.scalars(select(Organization.id)).all() == [1]
        assert db.get(Meta, "year").value == "2026"

    cards[2] = {"parentOrgId": 1}
    programs[2] = [{"id": 202, "organizationId": 2}]
    programs[3] = [{"id": 303, "organizationId": 3}]
    publish(2027, [2, 3])
    with Session(engine) as db:
        assert set(db.scalars(select(Program.id))) == {202, 303}
        assert set(db.scalars(select(Organization.id))) == {2, 3}
        assert db.get(Organization, 2).parent_org_id is None
        assert set(db.scalars(text("SELECT program_id FROM vuznavigator.test_dependent"))) == {202, 303}
        assert organizations(db, "vuz", "", "", "", None, 1)["campaign_year"] == 2027
