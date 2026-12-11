"""Каталог организаций СПО поверх схемы ``sponavigator``."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import text

from ..db.session import DatabaseSession

router = APIRouter(prefix="/api/colleges", tags=["colleges"])

SORT_COLUMNS = {
    "name": "o.short_title",
    "city": "o.city",
    "programs": "coalesce(a.programs, 0)",
    "specialties": "coalesce(a.specialties, 0)",
    "places": "coalesce(a.places, 0)",
    "min_cost": "a.min_cost",
    "max_cost": "a.max_cost",
}

AGGREGATE_SQL = """
    select p.organization_id,
           count(*) as programs,
           count(distinct p.specialty_id) as specialties,
           coalesce(sum(p.number_places), 0) as places,
           min(p.cost_of_study) filter (where p.cost_of_study > 0) as min_cost,
           max(p.cost_of_study) filter (where p.cost_of_study > 0) as max_cost
      from sponavigator.programs p
     group by p.organization_id
"""

# Импортированные организации СПО и добавленные вручную администратором.
ORGANIZATIONS_SQL = """
    select 'spo:' || o.okpo as org_key,
           o.okpo::text as org_id,
           o.short_title,
           o.full_title,
           o.filial,
           o.hostel_provided,
           o.has_budget_places,
           c.name as city,
           r.name as region,
           false as manual
      from sponavigator.organizations o
      left join sponavigator.cities c on c.id = o.city_id
      left join sponavigator.regions r on r.id = o.region_id
    union all
    select 'manual:' || m.id::text,
           null::text,
           m.name,
           m.name,
           null::boolean,
           null::boolean,
           null::boolean,
           m.city,
           m.region,
           true
      from manual_organizations m
     where m.kind = 'spo'
"""


@router.get("")
def list_colleges(
    db: DatabaseSession,
    q: Annotated[str | None, Query(max_length=120)] = None,
    region: Annotated[str | None, Query(max_length=120)] = None,
    only_paid: bool = False,
    min_price: Annotated[int | None, Query(ge=0, le=100_000_000)] = None,
    max_price: Annotated[int | None, Query(ge=0, le=100_000_000)] = None,
    exclude_branches: bool = False,
    with_programs_only: bool = True,
    sort: Literal["name", "city", "programs", "specialties", "places", "min_cost", "max_cost"] = "programs",
    order: Literal["asc", "desc"] = "desc",
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
    size: Annotated[int, Query(ge=6, le=48)] = 24,
):
    conditions: list[str] = []
    params: dict = {"limit": size, "offset": (page - 1) * size}

    if q:
        conditions.append(
            "(o.short_title ilike :q or o.full_title ilike :q or o.city ilike :q)"
        )
        params["q"] = f"%{q.strip()}%"
    if region:
        conditions.append("o.region = :region")
        params["region"] = region
    if exclude_branches:
        conditions.append("o.filial is not true")
    if with_programs_only:
        conditions.append("(a.programs is not null or o.manual)")
    if only_paid:
        conditions.append(
            "exists (select 1 from sponavigator.programs p"
            " where p.organization_id = o.org_id and p.cost_of_study > 0)"
        )
    if min_price is not None:
        conditions.append(
            "exists (select 1 from sponavigator.programs p"
            " where p.organization_id = o.org_id and p.cost_of_study >= :min_price)"
        )
        params["min_price"] = min_price
    if max_price is not None:
        conditions.append(
            "exists (select 1 from sponavigator.programs p"
            " where p.organization_id = o.org_id and p.cost_of_study > 0"
            " and p.cost_of_study <= :max_price)"
        )
        params["max_price"] = max_price

    where = f"where {' and '.join(conditions)}" if conditions else ""
    direction = "asc" if order == "asc" else "desc"
    order_expression = SORT_COLUMNS[sort]
    nulls = "nulls last" if sort in {"min_cost", "max_cost"} else ""
    order_clause = f"order by {order_expression} {direction} {nulls}, o.short_title asc"

    sql = f"""
        with agg as ({AGGREGATE_SQL}),
             orgs as ({ORGANIZATIONS_SQL})
        select o.org_key,
               o.org_id as id,
               o.short_title,
               o.full_title,
               o.city,
               o.region,
               o.filial,
               o.hostel_provided,
               o.has_budget_places,
               coalesce(a.programs, 0) as programs,
               coalesce(a.specialties, 0) as specialties,
               coalesce(a.places, 0) as places,
               a.min_cost,
               a.max_cost,
               o.manual,
               count(*) over() as total
          from orgs o
          left join agg a on a.organization_id = o.org_id
          {where}
          {order_clause}
         limit :limit offset :offset
    """
    rows = db.execute(text(sql), params).mappings().all()
    total = rows[0]["total"] if rows else 0

    return {
        "items": [
            {
                "id": row["id"],
                "key": row["org_key"],
                "manual": row["manual"],
                "name": row["short_title"] or row["full_title"] or row["org_key"],
                "full_title": row["full_title"],
                "city": row["city"],
                "region": row["region"],
                "is_branch": row["filial"],
                "hostel": row["hostel_provided"],
                "has_budget_places": row["has_budget_places"],
                "programs": row["programs"],
                "specialties": row["specialties"],
                "places": row["places"],
                "min_cost": float(row["min_cost"]) if row["min_cost"] is not None else None,
                "max_cost": float(row["max_cost"]) if row["max_cost"] is not None else None,
            }
            for row in rows
        ],
        "total": total,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size if total else 0,
        "facets": _facets(db),
    }


def _facets(db) -> dict:
    regions = db.execute(
        text(
            "select r.name, count(distinct o.okpo) as count"
            " from sponavigator.organizations o"
            " join sponavigator.regions r on r.id = o.region_id"
            " group by r.name order by count desc, r.name asc"
        )
    ).mappings().all()
    return {"regions": [{"name": row["name"], "count": row["count"]} for row in regions]}