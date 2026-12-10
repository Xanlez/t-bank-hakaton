"""Store a complete round of college data in one PostgreSQL transaction."""

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from ....db.models.gosuslugi.spo import City, Organization, Program, Qualification, Region, Specialty, Subject
from .spo_organizations import sync_organizations
from .spo_programs import sync_dictionaries, sync_links, sync_programs, write_meta


def persist_catalog(engine: Engine, orgs: list[dict], specs: list[dict], meta: dict) -> dict:
    with Session(engine) as session, session.begin():
        sync_dictionaries(session, specs)
        organizations = sync_organizations(session, orgs, specs)
        skipped, program_ids = sync_programs(session, specs)
        links = sync_links(session, specs, program_ids)
        write_meta(session, meta)

        stats = {
            "организаций": session.scalar(
                select(func.count()).select_from(Organization)
            ),
            "специальностей": session.scalar(
                select(func.count()).select_from(Specialty)
            ),
            "программ": session.scalar(select(func.count()).select_from(Program)),
            "мест": session.scalar(
                select(func.coalesce(func.sum(Program.number_places), 0))
            ),
            "предметов": session.scalar(select(func.count()).select_from(Subject)),
            "квалификаций": session.scalar(
                select(func.count()).select_from(Qualification)
            ),
            "регионов": session.scalar(select(func.count()).select_from(Region)),
            "городов": session.scalar(select(func.count()).select_from(City)),
        }
    stats["_organizations_upserted"] = organizations
    stats["_links"] = links
    stats["_skipped"] = skipped
    return stats
