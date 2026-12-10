from __future__ import annotations

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ....db.crud.bulk import chunked, upsert_rows
from ....db.models.gosuslugi.vuz import AdmissionEvent, OrganizationLink
from ..config import USEFUL_LINKS_SKIP
from ..normalize_vuz import clean_int, clean_text, clean_url, parse_datetime


def sync_admission_events(
    session: Session, events: list[dict], known_org_ids: set[int], caches: dict
) -> int:
    rows: list[dict] = []
    for event in events:
        event_id = clean_int(event.get("id"))
        org_id = clean_int(event.get("__org_id"))
        if event_id is None or org_id is None or org_id not in known_org_ids:
            continue
        level_code = clean_int(event.get("educationLevelId"))
        form_id = clean_int(event.get("educationForm"))
        place_id = clean_int(event.get("placeType"))
        rows.append({
            "id": event_id,
            "organization_id": org_id,
            "education_level_id": caches["level_by_code"].get(level_code),
            "education_form_id": form_id if form_id in caches["forms"] else None,
            "place_type_id": place_id if place_id in caches["places"] else None,
            "start_event": parse_datetime(event.get("startEventLocal") or event.get("startEvent")),
            "end_event": parse_datetime(event.get("endEventLocal") or event.get("endEvent")),
            "stage_admission_id": clean_int(event.get("idStagesAdmission")),
            "stage_admission_name": clean_text(event.get("stagesAdmissionName")),
        })
    return upsert_rows(session, AdmissionEvent, rows, ["id"])


def sync_useful_links(
    session: Session, links: dict[int, dict], known_org_ids: set[int]
) -> int:
    org_ids = [org_id for org_id in links if org_id in known_org_ids]
    if not org_ids:
        return 0
    for chunk in chunked(org_ids):
        session.execute(
            delete(OrganizationLink).where(OrganizationLink.organization_id.in_(chunk))
        )

    rows: list[dict] = []
    for org_id in org_ids:
        for key, value in links[org_id].items():
            if key in USEFUL_LINKS_SKIP or not isinstance(value, str):
                continue
            url = clean_url(value)
            if not url or url == "https://":
                continue
            rows.append({"organization_id": org_id, "key": key, "url": url})
    if rows:
        session.execute(pg_insert(OrganizationLink), rows)
    return len(rows)
