"""Import metadata and summary counts for the university catalog."""

from collections.abc import Iterable

from sqlalchemy import BigInteger, Engine, all_, delete, func, literal, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from ....db.crud.bulk import upsert_rows
from ....db.models.gosuslugi.vuz import (
    AdmissionEvent, City, Direction, EducationLevel, Meta, Organization, OrganizationLink,
    Program, ProgramVariant, Region, Specialty, Website, organization_education_levels, program_directions,
)
from ..config import ADVISORY_LOCK_KEY
from .vuz_admissions import sync_admission_events, sync_useful_links
from .vuz_organizations import link_parents, load_dimensions, sync_education_links, upsert_organizations
from .vuz_programs import new_caches, sync_program_dictionaries, sync_program_links, sync_programs


class CatalogNotPublished(RuntimeError):
    """Publishing this import would replace data with an incomplete snapshot."""


def _delete_missing(session: Session, model, ids: set[int]) -> None:
    session.execute(delete(model).where(model.id != all_(literal(list(ids), type_=ARRAY(BigInteger)))))


def publish_catalog(engine: Engine, items: list[dict], cards: dict[int, dict], meta: dict,
                    batches: Iterable[dict], *, full_snapshot: bool) -> dict:
    counters = dict.fromkeys((
        "programs", "programs_skipped", "program_links", "variants", "events", "useful_links", "orgs_with_programs",
    ), 0)
    with Session(engine) as session, session.begin():
        session.execute(select(func.pg_advisory_xact_lock(ADVISORY_LOCK_KEY)))
        previous_year = session.scalar(select(Meta.value).where(Meta.key == "year"))
        has_catalog = session.scalar(select(select(Organization.id).exists()))
        if not full_snapshot and has_catalog and previous_year != str(meta["year"]):
            raise CatalogNotPublished("Год можно сменить только полной выгрузкой.")

        loaded = load_dimensions(session, items, cards)
        upserted = upsert_organizations(session, loaded["org_rows"])
        org_ids = [row["id"] for row in loaded["org_rows"]]
        known_org_ids = set(org_ids)
        link_parents(session, loaded["pending_parents"], known_org_ids, include_existing=not full_snapshot)
        links = sync_education_links(session, loaded["level_links"], org_ids)
        caches = new_caches(loaded["levels"])
        seen_programs: set[int] = set()
        seen_events: set[int] = set()

        for batch in batches:
            programs = batch["programs"]
            if programs:
                sync_program_dictionaries(session, programs, caches)
                written, program_ids, skipped, variants, direction_links, variant_links = sync_programs(
                    session, programs, known_org_ids, caches,
                )
                if skipped:
                    raise CatalogNotPublished("Часть программ не привязана к вузам из выгрузки.")
                counters["programs"] += written
                counters["program_links"] += sync_program_links(session, program_ids, direction_links, variant_links)
                counters["variants"] += len(variants)
                seen_programs.update(program_ids)

            events = batch["events"]
            counters["events"] += sync_admission_events(session, events, known_org_ids, caches)
            seen_events.update(event["id"] for event in events)
            counters["useful_links"] += sync_useful_links(session, dict(batch["links"]), known_org_ids)
            counters["orgs_with_programs"] += batch["orgs_with_programs"]

        if full_snapshot:
            if not seen_programs:
                raise CatalogNotPublished("Источник вернул пустой каталог программ.")
            _delete_missing(session, Program, seen_programs)
            _delete_missing(session, AdmissionEvent, seen_events)
            _delete_missing(session, Organization, known_org_ids)
        write_meta(session, meta)
        stats = catalog_statistics(session)

    return {**stats, "_upserted": upserted, "_links": links, "_counters": counters}


def write_meta(session: Session, meta: dict) -> None:
    rows = [{"key": key, "value": str(value)} for key, value in meta.items()]
    upsert_rows(session, Meta, rows, ["key"], update_columns=["value"])


def catalog_statistics(session: Session) -> dict:
    return {
        "организаций": session.scalar(select(func.count()).select_from(Organization)),
        "вузов": session.scalar(
            select(func.count()).select_from(Organization).where(Organization.is_branch.is_(False))
        ),
        "филиалов": session.scalar(
            select(func.count()).select_from(Organization).where(Organization.is_branch.is_(True))
        ),
        "регионов": session.scalar(select(func.count()).select_from(Region)),
        "городов": session.scalar(select(func.count()).select_from(City)),
        "сайтов": session.scalar(select(func.count()).select_from(Website)),
        "уровней образования": session.scalar(select(func.count()).select_from(EducationLevel)),
        "связей вуз-уровень": session.scalar(
            select(func.count()).select_from(organization_education_levels)
        ),
        "специальностей": session.scalar(select(func.count()).select_from(Specialty)),
        "направлений": session.scalar(select(func.count()).select_from(Direction)),
        "программ": session.scalar(select(func.count()).select_from(Program)),
        "программ с ценой": session.scalar(
            select(func.count()).select_from(Program).where(Program.cost_of_study > 0)
        ),
        "вариантов программ": session.scalar(
            select(func.count()).select_from(ProgramVariant)
        ),
        "связей программа-направление": session.scalar(
            select(func.count()).select_from(program_directions)
        ),
        "этапов приёма": session.scalar(select(func.count()).select_from(AdmissionEvent)),
        "полезных ссылок": session.scalar(select(func.count()).select_from(OrganizationLink)),
        "мест всего": session.scalar(
            select(func.coalesce(func.sum(Program.number_places), 0))
        ),
        "средняя цена за год": session.scalar(
            select(func.round(func.avg(Program.cost_of_study), 0)).where(
                Program.cost_of_study > 0
            )
        ),
    }
