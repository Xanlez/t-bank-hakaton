"""Каталог вузов и их специальностей поверх схемы ``vuznavigator``."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import text

from ..db.session import DatabaseSession
from ..services import ege_lookup

router = APIRouter(prefix="/api/universities", tags=["universities"])

SORT_COLUMNS = {
    "name": "coalesce(o.short_title, o.name)",
    "city": "o.city",
    "programs": "coalesce(a.programs, 0)",
    "specialties": "coalesce(a.specialties, 0)",
    "places": "coalesce(a.places, 0)",
    "min_cost": "a.min_cost",
    "max_cost": "a.max_cost",
}

PROGRAM_GROUP_FIELDS = (
    "specialty_code",
    "specialty",
    "level",
    "education_form",
    "place_type",
    "cost_of_study",
    "cost_of_study_foreigner",
    "stage_admission_id",
    "directions",
    "program_names",
    "attaching_portfolio",
    "medical_examination",
    "for_foreigners",
    "only_for_vo",
    "only_for_spo",
    "data_science",
    "top_data_science",
)


def _group_programs(programs: list[dict]) -> list[dict]:
    grouped: dict[tuple, dict] = {}
    for item in programs:
        key = tuple(item.get(field) for field in PROGRAM_GROUP_FIELDS)
        group = grouped.get(key)
        if group is None:
            grouped[key] = {**item, "source_count": 1}
        else:
            group["number_places"] = (group.get("number_places") or 0) + (item.get("number_places") or 0)
            group["source_count"] += 1
    return list(grouped.values())

AGGREGATE_SQL = """
    select p.organization_id,
           count(*) as programs,
           count(distinct p.specialty_id) as specialties,
           coalesce(sum(p.number_places), 0) as places,
           min(p.cost_of_study) filter (where p.cost_of_study > 0) as min_cost,
           max(p.cost_of_study) filter (where p.cost_of_study > 0) as max_cost
      from vuznavigator.programs p
     group by p.organization_id
"""

# Импортированные вузы и организации, добавленные вручную администратором.
ORGANIZATIONS_SQL = """
    select 'vuz:' || o.id::text as org_key,
           o.id as org_id,
           o.name,
           o.short_title,
           o.full_title,
           o.is_branch,
           o.is_state,
           o.hostel,
           o.military_department,
           c.name as city,
           r.name as region,
           false as manual
      from vuznavigator.organizations o
      left join vuznavigator.cities c on c.id = o.city_id
      left join vuznavigator.regions r on r.id = c.region_id
    union all
    select 'manual:' || m.id::text,
           null::bigint,
           m.name,
           m.name,
           m.name,
           false,
           null::boolean,
           null::boolean,
           null::boolean,
           m.city,
           m.region,
           true
      from manual_organizations m
     where m.kind = 'vuz'
"""


def _organization_filters(
    conditions: list[str],
    params: dict,
    *,
    q: str | None,
    region: str | None,
    specialty: str | None,
    level: str | None,
    form: str | None,
    place_type: str | None,
    only_paid: bool,
    min_price: int | None,
    max_price: int | None,
    exclude_branches: bool,
    with_programs_only: bool,
) -> None:
    if q:
        conditions.append(
            "(o.name ilike :q or o.short_title ilike :q or o.full_title ilike :q"
            " or o.city ilike :q)"
        )
        params["q"] = f"%{q.strip()}%"
    if region:
        conditions.append("o.region = :region")
        params["region"] = region
    if exclude_branches:
        conditions.append("o.is_branch is not true")
    if with_programs_only:
        conditions.append("(a.programs is not null or o.manual)")

    program_filters = []
    if specialty:
        program_filters.append(
            "exists (select 1 from vuznavigator.programs p"
            " join vuznavigator.specialties s on s.id = p.specialty_id"
            " where p.organization_id = o.org_id and s.code = :specialty)"
        )
        params["specialty"] = specialty
    if level:
        program_filters.append(
            "exists (select 1 from vuznavigator.programs p"
            " join vuznavigator.education_levels el on el.id = p.education_level_id"
            " where p.organization_id = o.org_id and el.name = :level)"
        )
        params["level"] = level
    if form:
        program_filters.append(
            "exists (select 1 from vuznavigator.programs p"
            " join vuznavigator.education_forms ef on ef.id = p.education_form_id"
            " where p.organization_id = o.org_id and ef.name = :form)"
        )
        params["form"] = form
    if place_type:
        program_filters.append(
            "exists (select 1 from vuznavigator.programs p"
            " join vuznavigator.place_types pt on pt.id = p.place_type_id"
            " where p.organization_id = o.org_id and pt.name = :place_type)"
        )
        params["place_type"] = place_type
    if only_paid:
        program_filters.append(
            "exists (select 1 from vuznavigator.programs p"
            " where p.organization_id = o.org_id and p.cost_of_study > 0)"
        )
    if min_price is not None:
        program_filters.append(
            "exists (select 1 from vuznavigator.programs p"
            " where p.organization_id = o.org_id and p.cost_of_study >= :min_price)"
        )
        params["min_price"] = min_price
    if max_price is not None:
        program_filters.append(
            "exists (select 1 from vuznavigator.programs p"
            " where p.organization_id = o.org_id and p.cost_of_study > 0"
            " and p.cost_of_study <= :max_price)"
        )
        params["max_price"] = max_price
    conditions.extend(program_filters)


@router.get("")
def list_universities(
    db: DatabaseSession,
    q: Annotated[str | None, Query(max_length=120)] = None,
    region: Annotated[str | None, Query(max_length=120)] = None,
    specialty: Annotated[str | None, Query(max_length=60)] = None,
    level: Annotated[str | None, Query(max_length=120)] = None,
    form: Annotated[str | None, Query(max_length=60)] = None,
    place_type: Annotated[str | None, Query(max_length=60)] = None,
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
    _organization_filters(
        conditions,
        params,
        q=q,
        region=region,
        specialty=specialty,
        level=level,
        form=form,
        place_type=place_type,
        only_paid=only_paid,
        min_price=min_price,
        max_price=max_price,
        exclude_branches=exclude_branches,
        with_programs_only=with_programs_only,
    )
    where = f"where {' and '.join(conditions)}" if conditions else ""
    direction = "asc" if order == "asc" else "desc"
    order_expression = SORT_COLUMNS[sort]
    nulls = "nulls last" if sort in {"min_cost", "max_cost"} else ""
    order_clause = (
        f"order by {order_expression} {direction} {nulls}, "
        "coalesce(o.short_title, o.name) asc"
    )

    sql = f"""
        with agg as ({AGGREGATE_SQL}),
             orgs as ({ORGANIZATIONS_SQL})
        select o.org_key,
               o.org_id as id,
               o.name,
               coalesce(o.short_title, o.name) as short_title,
               o.full_title,
               o.city,
               o.region,
               o.is_branch,
               o.is_state,
               o.hostel,
               o.military_department,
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
        "items": [_university_summary(row) for row in rows],
        "total": total,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size if total else 0,
        "facets": _facets(db),
    }


def _facets(db) -> dict:
    regions = db.execute(
        text(
            "select r.name, count(distinct o.id) as count"
            " from vuznavigator.organizations o"
            " join vuznavigator.cities c on c.id = o.city_id"
            " join vuznavigator.regions r on r.id = c.region_id"
            " group by r.name order by count desc, r.name asc"
        )
    ).mappings().all()
    specialties = db.execute(
        text(
            "select s.code, s.name, count(distinct p.organization_id) as count"
            " from vuznavigator.programs p"
            " join vuznavigator.specialties s on s.id = p.specialty_id"
            " group by s.code, s.name order by s.name asc"
        )
    ).mappings().all()
    levels = db.execute(
        text("select name from vuznavigator.education_levels order by sort_order, name")
    ).scalars().all()
    forms = db.execute(
        text("select name from vuznavigator.education_forms order by id")
    ).scalars().all()
    place_types = db.execute(
        text("select name from vuznavigator.place_types order by id")
    ).scalars().all()
    return {
        "regions": [{"name": row["name"], "count": row["count"]} for row in regions],
        "specialties": [
            {"code": row["code"], "name": row["name"], "count": row["count"]}
            for row in specialties
        ],
        "levels": list(levels),
        "forms": list(forms),
        "place_types": list(place_types),
    }


def _university_summary(row) -> dict:
    return {
        "id": row["id"],
        "key": row["org_key"],
        "manual": row["manual"],
        "name": row["name"] or row["short_title"],
        "short_title": row["short_title"],
        "full_title": row["full_title"],
        "city": row["city"],
        "region": row["region"],
        "is_branch": row["is_branch"],
        "is_state": row["is_state"],
        "hostel": row["hostel"],
        "military_department": row["military_department"],
        "programs": row["programs"],
        "specialties": row["specialties"],
        "places": row["places"],
        "min_cost": float(row["min_cost"]) if row["min_cost"] is not None else None,
        "max_cost": float(row["max_cost"]) if row["max_cost"] is not None else None,
    }


@router.get("/{university_id}")
def get_university(university_id: int, db: DatabaseSession):
    university = db.execute(
        text(
            """
            select o.id, o.name, o.short_title, o.full_title,
                   c.name as city, r.name as region, co.name as country,
                   w.url as site, o.email, o.phone, o.address,
                   o.is_branch, o.is_state, o.hostel, o.hostel_capacity,
                   o.military_department, o.internship, o.scientific_laboratory,
                   o.special_scholarships, o.partner_projects, o.necessary_equipment,
                   o.practice_employers, o.additional_qualifications,
                   o.financial_social_support, o.club_association,
                   o.parent_org_id, o.card_url, p.name as parent_name
              from vuznavigator.organizations o
              left join vuznavigator.cities c on c.id = o.city_id
              left join vuznavigator.regions r on r.id = c.region_id
              left join vuznavigator.countries co on co.id = r.country_id
              left join vuznavigator.websites w on w.id = o.website_id
              left join vuznavigator.organizations p on p.id = o.parent_org_id
             where o.id = :id
            """
        ),
        {"id": university_id},
    ).mappings().first()
    if university is None:
        raise HTTPException(404, "Вуз не найден.")

    levels = db.execute(
        text(
            "select el.name from vuznavigator.organization_education_levels l"
            " join vuznavigator.education_levels el on el.id = l.education_level_id"
            " where l.organization_id = :id order by el.sort_order, el.name"
        ),
        {"id": university_id},
    ).scalars().all()

    programs = db.execute(
        text(
            """
            select p.program_id as id, p.specialty_code, p.specialty, p.level,
                   p.education_form, p.place_type,
                   p.number_places, p.cost_of_study, p.cost_of_study_foreigner,
                   p.stage_admission_id, p.directions, p.program_names,
                   p.attaching_portfolio, p.medical_examination, p.for_foreigners,
                   p.only_for_vo, p.only_for_spo, p.data_science, p.top_data_science
              from vuznavigator.v_programs p
             where p.organization_id = :id
             order by p.specialty, p.level, p.education_form, p.place_type, p.program_id
            """
        ),
        {"id": university_id},
    ).mappings().all()

    links = db.execute(
        text(
            "select key, url from vuznavigator.organization_links"
            " where organization_id = :id order by key"
        ),
        {"id": university_id},
    ).mappings().all()

    raw_programs = [_program_payload(row) for row in programs]
    programs_payload = _group_programs(raw_programs)
    pairs = {
        (item["specialty_code"], item["level"])
        for item in programs_payload
        if item.get("specialty_code") and item.get("level")
    }
    cached_subjects = ege_lookup.cached_entrance_subjects(db, pairs)
    for item in programs_payload:
        item["entrance_subjects"] = cached_subjects.get(
            (item.get("specialty_code"), item.get("level")), []
        )

    paid = [item["cost_of_study"] for item in programs_payload if item["cost_of_study"]]
    places = sum(item["number_places"] or 0 for item in programs_payload)
    specialties = {item["specialty_code"] for item in programs_payload if item["specialty_code"]}

    return {
        "university": {
            "id": university["id"],
            "name": university["name"] or university["short_title"],
            "short_title": university["short_title"],
            "full_title": university["full_title"],
            "city": university["city"],
            "region": university["region"],
            "country": university["country"],
            "site": university["site"],
            "email": university["email"],
            "phone": university["phone"],
            "address": university["address"],
            "is_branch": university["is_branch"],
            "is_state": university["is_state"],
            "hostel": university["hostel"],
            "hostel_capacity": university["hostel_capacity"],
            "military_department": university["military_department"],
            "internship": university["internship"],
            "scientific_laboratory": university["scientific_laboratory"],
            "special_scholarships": university["special_scholarships"],
            "partner_projects": university["partner_projects"],
            "necessary_equipment": university["necessary_equipment"],
            "practice_employers": university["practice_employers"],
            "additional_qualifications": university["additional_qualifications"],
            "financial_social_support": university["financial_social_support"],
            "club_association": university["club_association"],
            "parent_name": university["parent_name"],
            "card_url": university["card_url"],
            "education_levels": list(levels),
        },
        "stats": {
            "programs": len(raw_programs),
            "programs_grouped": len(programs_payload),
            "specialties": len(specialties),
            "places": places,
            "min_cost": min(paid) if paid else None,
            "max_cost": max(paid) if paid else None,
        },
        "links": [{"key": row["key"], "url": row["url"]} for row in links],
        "programs": programs_payload,
    }


def _program_payload(row) -> dict:
    return {
        "id": row["id"],
        "specialty_code": row["specialty_code"],
        "specialty": row["specialty"],
        "level": row["level"],
        "education_form": row["education_form"],
        "place_type": row["place_type"],
        "number_places": row["number_places"],
        "cost_of_study": float(row["cost_of_study"]) if row["cost_of_study"] is not None else None,
        "cost_of_study_foreigner": (
            float(row["cost_of_study_foreigner"])
            if row["cost_of_study_foreigner"] is not None
            else None
        ),
        "stage_admission_id": row["stage_admission_id"],
        "directions": row["directions"],
        "program_names": row["program_names"],
        "attaching_portfolio": row["attaching_portfolio"],
        "medical_examination": row["medical_examination"],
        "for_foreigners": row["for_foreigners"],
        "only_for_vo": row["only_for_vo"],
        "only_for_spo": row["only_for_spo"],
        "data_science": row["data_science"],
        "top_data_science": row["top_data_science"],
    }
