from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ....db.crud.bulk import chunked, ensure_id, upsert_rows
from ....db.models.gosuslugi.vuz import (
    City,
    Country,
    EducationLevel,
    Organization,
    Region,
    Website,
    organization_education_levels,
)
from ..config import CARD_URL, FLAGS
from ..normalize_vuz import (
    clean_city,
    clean_email,
    clean_int,
    clean_text,
    clean_url,
    level_sort,
)


def load_dimensions(session: Session, items: list[dict], cards: dict[int, dict]) -> dict:
    countries: dict[str, int] = {}
    regions: dict[str, int] = {}
    cities: dict[tuple[str, int], int] = {}
    websites: dict[str, int] = {}
    levels: dict[str, int] = {}

    org_rows: list[dict] = []
    level_links: list[dict] = []
    pending_parents: list[tuple[int, int]] = []

    for item in items:
        org_id = item["organizationId"]
        card = cards.get(org_id) or {}

        country_name = clean_text(item.get("countryName") or card.get("countryName"))
        region_name = clean_text(item.get("regionName") or card.get("regionName"))
        city_name = clean_city(card.get("city") or item.get("city"))

        country_id = None
        if country_name:
            if country_name not in countries:
                countries[country_name] = ensure_id(session, Country, {"name": country_name}, ["name"])
            country_id = countries[country_name]

        city_id = None
        if region_name and country_id:
            if region_name not in regions:
                regions[region_name] = ensure_id(
                    session,
                    Region,
                    {"name": region_name, "country_id": country_id},
                    ["name"],
                    refresh=["country_id"],
                )
            region_id = regions[region_name]
            if city_name:
                key = (city_name, region_id)
                if key not in cities:
                    cities[key] = ensure_id(
                        session,
                        City,
                        {"name": city_name, "region_id": region_id},
                        ["name", "region_id"],
                    )
                city_id = cities[key]

        site = clean_url(card.get("site"))
        website_id = None
        if site:
            if site not in websites:
                websites[site] = ensure_id(session, Website, {"url": site}, ["url"])
            website_id = websites[site]

        for level_name in card.get("educationLevelsList") or []:
            level_name = clean_text(level_name)
            if not level_name:
                continue
            if level_name not in levels:
                levels[level_name] = ensure_id(
                    session,
                    EducationLevel,
                    {"name": level_name, "sort_order": level_sort(level_name)},
                    ["name"],
                    refresh=["sort_order"],
                )
            level_links.append({"organization_id": org_id, "education_level_id": levels[level_name]})

        parent_id = card.get("parentOrgId") or 0
        if parent_id and parent_id != org_id:
            pending_parents.append((org_id, parent_id))

        flags = {flag: bool(item.get(flag)) for flag in FLAGS}
        org_rows.append({
            "id": org_id,
            "name": clean_text(item.get("humanReadableTitle"))
            or clean_text(item.get("shortTitle"))
            or f"Организация {org_id}",
            "short_title": clean_text(item.get("shortTitle")),
            "full_title": clean_text(item.get("fullTitle")),
            "city_id": city_id,
            "website_id": website_id,
            "email": clean_email(card.get("email")),
            "phone": clean_text(card.get("phone")),
            "address": clean_text(card.get("address")),
            "is_branch": bool(item.get("filial")),
            "is_state": None if item.get("state") is None else bool(item.get("state")),
            "parent_org_id": None,
            "hostel_capacity": clean_int(card.get("hostelCapacity")),
            "hostel": flags["hostel"],
            "military_department": flags["militaryDepartment"],
            "internship": flags["internship"],
            "scientific_laboratory": flags["scientificLaboratory"],
            "special_scholarships": flags["specialScholarships"],
            "partner_projects": flags["partnerProjects"],
            "necessary_equipment": flags["haveNecessaryEquipment"],
            "practice_employers": flags["havePracticEmpliyers"],
            "additional_qualifications": flags["haveAdditionalQualifications"],
            "financial_social_support": flags["haveFinancialSocialSupport"],
            "club_association": flags["haveClubAssociation"],
            "card_url": CARD_URL.format(org_id=org_id),
        })

    return {
        "org_rows": org_rows,
        "level_links": level_links,
        "pending_parents": pending_parents,
        "levels": levels,
    }


def upsert_organizations(session: Session, org_rows: list[dict]) -> int:
    return upsert_rows(session, Organization, org_rows, ["id"])


def link_parents(session: Session, pending_parents: list[tuple[int, int]], org_ids: set[int],
                 *, include_existing: bool = True) -> int:
    if not pending_parents:
        return 0
    known = org_ids | set(session.scalars(select(Organization.id))) if include_existing else org_ids
    linked = 0
    for org_id, parent_id in pending_parents:
        if parent_id in known:
            session.execute(
                update(Organization).where(Organization.id == org_id).values(parent_org_id=parent_id)
            )
            linked += 1
    return linked


def sync_education_links(session: Session, level_links: list[dict], org_ids: list[int]) -> int:
    if not org_ids:
        return 0
    for chunk in chunked(org_ids):
        session.execute(
            delete(organization_education_levels).where(
                organization_education_levels.c.organization_id.in_(chunk)
            )
        )
    unique_links = list({
        (link["organization_id"], link["education_level_id"]): link for link in level_links
    }.values())
    if unique_links:
        session.execute(pg_insert(organization_education_levels), unique_links)
    return len(unique_links)
