from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ....db.crud.bulk import ensure_id, upsert_rows
from ....db.models.gosuslugi.spo import City, Organization, Region
from ..config import SPO_ORGANIZATION_UPDATE_COLUMNS
from ..normalize_spo import clean, clean_city, to_bool, to_int


def sync_organizations(session: Session, orgs: list[dict], specs: list[dict]) -> int:
    regions: dict[str, int] = {}
    cities: dict[tuple[str, int], int] = {}

    def region_for(name) -> int | None:
        name = clean(name)
        if not name:
            return None
        if name not in regions:
            regions[name] = ensure_id(session, Region, {"name": name}, ["name"])
        return regions[name]

    def city_for(name, region: int | None) -> int | None:
        name = clean_city(name)
        if not name or region is None:
            return None
        key = (name, region)
        if key not in cities:
            cities[key] = ensure_id(
                session,
                City,
                {"name": name, "region_id": region},
                ["name", "region_id"],
            )
        return cities[key]

    rows: dict[str, dict] = {}
    for org in orgs:
        okpo = str(org.get("okpo") or "").strip()
        if not okpo:
            continue
        region_id = region_for(org.get("regionTitle"))
        rows[okpo] = {
            "okpo": okpo,
            "gos_id": to_int(org.get("id")),
            "oktmo": clean(org.get("oktmo")),
            "ogrn": None,
            "short_title": clean(org.get("shortTitle"))
            or clean(org.get("fullTitle"))
            or okpo,
            "full_title": clean(org.get("fullTitle")),
            "city_id": city_for(org.get("city"), region_id),
            "region_id": region_id,
            "phone": clean(org.get("phone")),
            "address": clean(org.get("address")),
            "address_normalized": clean(org.get("addressNormalized")),
            "hostel_provided": to_bool(org.get("hostelProvided")),
            "hostel_capacity": None,
            "has_budget_places": to_bool(org.get("hasBudgetPlaces")),
            "filial": None,
            "visually_impaired": to_bool(org.get("visuallyImpaired")),
            "blind_accessible": to_bool(org.get("blindAccessible")),
            "hearing_accessible": to_bool(org.get("hearingAccessible")),
            "speech_accessible": to_bool(org.get("speechAccessible")),
            "mobility_accessible": to_bool(org.get("mobilityAccessible")),
        }

    existing = set(session.execute(select(Organization.okpo)).scalars())
    for spec in specs:
        okpo = str(spec.get("okpo") or "").strip()
        if not okpo or okpo in rows or okpo in existing:
            continue
        region_id = region_for(spec.get("eduRegionTitle"))
        rows[okpo] = {
            "okpo": okpo,
            "gos_id": None,
            "oktmo": clean(spec.get("eduOrgOktmo")),
            "ogrn": clean(spec.get("eduOrgOgrn")),
            "short_title": clean(spec.get("eduOrgShortTitle"))
            or clean(spec.get("eduOrgFullTitle"))
            or okpo,
            "full_title": clean(spec.get("eduOrgFullTitle")),
            "city_id": city_for(spec.get("eduOrgCity"), region_id),
            "region_id": region_id,
            "phone": clean(spec.get("eduOrgPhone")),
            "address": None,
            "address_normalized": None,
            "hostel_provided": to_bool(spec.get("eduOrgHostelProvided")),
            "hostel_capacity": to_int(spec.get("eduHostelCapacity")),
            "has_budget_places": None,
            "filial": to_bool(spec.get("eduOrgFilial")),
            "visually_impaired": None,
            "blind_accessible": None,
            "hearing_accessible": None,
            "speech_accessible": None,
            "mobility_accessible": None,
        }

    return upsert_rows(
        session,
        Organization,
        list(rows.values()),
        ["okpo"],
        update_columns=SPO_ORGANIZATION_UPDATE_COLUMNS,
    )
