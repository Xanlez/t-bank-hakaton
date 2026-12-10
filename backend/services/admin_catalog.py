from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..db.admin_models import CatalogImport
from ..schemas.admin import CatalogKind, CatalogSource


IMPORTED_ORGANIZATIONS = {
    "vuz": ("vuznavigator.v_organizations", """
        SELECT 'gosuslugi:' || id AS id, coalesce(nullif(full_title, ''), name) AS name,
               city, region, site AS website, 'gosuslugi' AS source
        FROM vuznavigator.v_organizations
    """),
    "spo": ("sponavigator.v_organizations", """
        SELECT 'gosuslugi:' || okpo AS id, coalesce(nullif(full_title, ''), short_title) AS name,
               city, region, NULL::text AS website, 'gosuslugi' AS source
        FROM sponavigator.v_organizations
    """),
}


def organizations(db: Session, kind: CatalogKind, search: str, city: str, region: str,
                  source: CatalogSource | None, page: int) -> dict:
    query = """
        SELECT 'manual:' || id AS id, name, city, region, website, 'manual' AS source
        FROM manual_organizations WHERE kind = :kind
    """
    view, imported_query = IMPORTED_ORGANIZATIONS[kind]
    if source != "manual" and db.scalar(text("SELECT to_regclass(:view) IS NOT NULL"), {"view": view}):
        query += " UNION ALL " + imported_query

    results = db.execute(text(f"""
        WITH catalog AS ({query})
        SELECT id, name, city, region, website, source FROM catalog
        WHERE (:source = '' OR source = :source)
          AND (:search = '' OR strpos(lower(coalesce(name, '')), lower(:search)) > 0)
          AND (:city = '' OR strpos(lower(coalesce(city, '')), lower(:city)) > 0)
          AND (:region = '' OR strpos(lower(coalesce(region, '')), lower(:region)) > 0)
        ORDER BY lower(name), id
        LIMIT 26 OFFSET :offset
    """), {
        "kind": kind, "search": search.strip(), "city": city.strip(), "region": region.strip(),
        "source": source or "", "offset": (page - 1) * 25,
    }).mappings().all()
    return {"items": [dict(row) for row in results[:25]], "has_next": len(results) > 25}


def queue_import(db: Session, kind: CatalogKind, email: str):
    active = CatalogImport.status.in_(("queued", "running"))
    job = db.scalar(insert(CatalogImport).values(kind=kind, requested_by=email).on_conflict_do_update(
        index_elements=[CatalogImport.kind], index_where=text("status IN ('queued', 'running')"),
        set_={"kind": CatalogImport.kind}, where=active,
    ).returning(CatalogImport))
    db.commit()
    return job
