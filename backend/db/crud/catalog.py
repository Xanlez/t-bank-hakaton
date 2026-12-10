"""Read and update the admin catalog using the application and imported models."""

from sqlalchemy import String, cast, func, inspect, literal, null, select, union_all
from sqlalchemy.orm import Session

from ...schemas.admin import CatalogKind, CatalogSource, OrganizationInput
from ..models.catalog import ManualOrganization
from ..models.gosuslugi import spo, vuz


PAGE_SIZE = 25


def _imported_organizations(kind: CatalogKind):
    if kind == "vuz":
        return (
            select(
                (literal("gosuslugi:") + cast(vuz.Organization.id, String)).label("id"),
                func.coalesce(func.nullif(vuz.Organization.full_title, ""), vuz.Organization.name).label("name"),
                vuz.City.name.label("city"),
                vuz.Region.name.label("region"),
                vuz.Website.url.label("website"),
                literal("gosuslugi").label("source"),
            )
            .select_from(vuz.Organization)
            .outerjoin(vuz.Organization.city)
            .outerjoin(vuz.City.region)
            .outerjoin(vuz.Organization.website)
        )
    return (
        select(
            (literal("gosuslugi:") + spo.Organization.okpo).label("id"),
            func.coalesce(func.nullif(spo.Organization.full_title, ""), spo.Organization.short_title).label("name"),
            spo.City.name.label("city"),
            spo.Region.name.label("region"),
            cast(null(), String).label("website"),
            literal("gosuslugi").label("source"),
        )
        .select_from(spo.Organization)
        .outerjoin(spo.Organization.city)
        .outerjoin(spo.Organization.region)
    )


def organizations(db: Session, kind: CatalogKind, search: str, city: str, region: str,
                  source: CatalogSource | None, page: int) -> dict:
    manual = select(
        (literal("manual:") + cast(ManualOrganization.id, String)).label("id"),
        ManualOrganization.name, ManualOrganization.city, ManualOrganization.region, ManualOrganization.website,
        literal("manual").label("source"),
    ).where(ManualOrganization.kind == kind)
    models = vuz if kind == "vuz" else spo
    table = models.Organization.__table__
    schema = inspect(db.connection())
    query = manual
    if source != "manual" and schema.has_table(table.name, schema=table.schema):
        imported = _imported_organizations(kind)
        query = imported if source == "gosuslugi" else union_all(manual, imported)
    catalog = query.subquery()
    statement = select(catalog).order_by(func.lower(catalog.c.name), catalog.c.id)
    if source:
        statement = statement.where(catalog.c.source == source)
    for column, value in ((catalog.c.name, search), (catalog.c.city, city), (catalog.c.region, region)):
        if value := value.strip():
            statement = statement.where(func.strpos(func.lower(func.coalesce(column, "")), func.lower(value)) > 0)

    results = db.execute(statement.limit(PAGE_SIZE + 1).offset((page - 1) * PAGE_SIZE)).mappings().all()
    year = None
    if kind == "vuz" and schema.has_table(vuz.Meta.__tablename__, schema=table.schema):
        year = db.scalar(select(vuz.Meta.value).where(vuz.Meta.key == "year"))
    return {
        "items": [dict(row) for row in results[:PAGE_SIZE]],
        "has_next": len(results) > PAGE_SIZE,
        "campaign_year": int(year) if year and year.isdecimal() else None,
    }


def create_organization(db: Session, kind: CatalogKind, fields: OrganizationInput) -> ManualOrganization:
    organization = ManualOrganization(kind=kind, **fields.model_dump(mode="json"))
    db.add(organization)
    return organization
