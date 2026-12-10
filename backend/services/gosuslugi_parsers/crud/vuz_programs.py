from __future__ import annotations

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ....db.crud.bulk import chunked, ensure_id, upsert_rows
from ....db.models.gosuslugi.vuz import (
    Direction,
    EducationForm,
    EducationLevel,
    PlaceType,
    Program,
    ProgramVariant,
    Specialty,
    program_directions,
    program_variants_link,
)
from ..normalize_vuz import (
    clean_int,
    clean_text,
    level_sort,
    to_bool,
    to_money,
)


def new_caches(levels: dict[str, int] | None = None) -> dict:
    return {
        "levels": levels if levels is not None else {},
        "level_by_code": {},
        "specialties": {},
        "directions": {},
        "forms": set(),
        "places": set(),
    }


def sync_program_dictionaries(session: Session, programs: list[dict], caches: dict) -> None:
    """Справочники форм обучения и типов мест — коды вернутся в program/event."""
    forms: dict[int, str] = {}
    places: dict[int, str] = {}
    for program in programs:
        form_id = clean_int(program.get("educationFormId"))
        form_name = clean_text(program.get("educationFormName"))
        if form_id is not None and form_name:
            forms[form_id] = form_name
        place_id = clean_int(program.get("placeTypeId"))
        place_name = clean_text(program.get("placeTypeName"))
        if place_id is not None and place_name:
            places[place_id] = place_name

    if forms:
        upsert_rows(
            session,
            EducationForm,
            [{"id": key, "name": value} for key, value in sorted(forms.items())],
            ["id"],
            update_columns=["name"],
        )
        caches["forms"].update(forms)
    if places:
        upsert_rows(
            session,
            PlaceType,
            [{"id": key, "name": value} for key, value in sorted(places.items())],
            ["id"],
            update_columns=["name"],
        )
        caches["places"].update(places)


def _specialty_id(session: Session, caches: dict, program: dict) -> int | None:
    code = clean_text(program.get("oksoCode"))
    if not code:
        return None
    if code not in caches["specialties"]:
        caches["specialties"][code] = ensure_id(
            session,
            Specialty,
            {
                "code": code,
                "name": clean_text(program.get("oksoName")) or code,
                "okso_id": clean_int(program.get("oksoId")),
            },
            ["code"],
            refresh=["name", "okso_id"],
        )
    return caches["specialties"][code]


def _level_id(session: Session, caches: dict, program: dict) -> int | None:
    name = clean_text(program.get("educationLevelName"))
    code = clean_int(program.get("educationLevelId"))
    if not name:
        return None
    if name not in caches["levels"]:
        caches["levels"][name] = ensure_id(
            session,
            EducationLevel,
            {"name": name, "sort_order": level_sort(name)},
            ["name"],
            refresh=["sort_order"],
        )
    level_id = caches["levels"][name]
    if code is not None:
        caches["level_by_code"][code] = level_id
    return level_id


def _direction_id(session: Session, caches: dict, direction: dict, specialty_id: int | None) -> int | None:
    code = clean_text(direction.get("code"))
    if not code:
        return None
    if code not in caches["directions"]:
        caches["directions"][code] = ensure_id(
            session,
            Direction,
            {
                "code": code,
                "name": clean_text(direction.get("name")) or code,
                "gos_id": clean_int(direction.get("id")),
                "specialty_id": specialty_id,
            },
            ["code"],
            refresh=["name", "gos_id", "specialty_id"],
        )
    return caches["directions"][code]


def sync_programs(
    session: Session,
    programs: list[dict],
    known_org_ids: set[int],
    caches: dict,
) -> tuple[
    int,
    list[int],
    int,
    dict[int, dict],
    list[tuple[int, int]],
    list[tuple[int, int]],
]:
    """Пишет предложения вузов, направления и варианты программ.

    Возвращает (строк программ, id для перезаписи связей, пропущено,
    варианты, связи с направлениями, связи с вариантами).
    """
    rows: list[dict] = []
    direction_links: list[tuple[int, int]] = []
    variant_links: list[tuple[int, int]] = []
    variants: dict[int, dict] = {}
    skipped = 0

    for program in programs:
        program_id = clean_int(program.get("id"))
        org_id = clean_int(program.get("organizationId"))
        if program_id is None or org_id is None or org_id not in known_org_ids:
            skipped += 1
            continue

        specialty_id = _specialty_id(session, caches, program)
        level_id = _level_id(session, caches, program)
        form_id = clean_int(program.get("educationFormId"))
        place_id = clean_int(program.get("placeTypeId"))
        if form_id not in caches["forms"]:
            form_id = None
        if place_id not in caches["places"]:
            place_id = None

        for direction in program.get("directions") or []:
            direction_id = _direction_id(session, caches, direction, specialty_id)
            if direction_id is not None:
                direction_links.append((program_id, direction_id))

        for variant in program.get("programs") or []:
            variant_id = clean_int(variant.get("id"))
            variant_name = clean_text(variant.get("name"))
            if variant_id is None or not variant_name:
                continue
            variants[variant_id] = {
                "id": variant_id,
                "name": variant_name,
                "study_duration": clean_int(variant.get("studyDuration")),
            }
            variant_links.append((program_id, variant_id))

        rows.append({
            "id": program_id,
            "organization_id": org_id,
            "specialty_id": specialty_id,
            "education_level_id": level_id,
            "education_form_id": form_id,
            "place_type_id": place_id,
            "number_places": clean_int(program.get("numberPlaces")),
            "cost_of_study": to_money(program.get("costOfStudy")),
            "cost_of_study_foreigner": to_money(program.get("costOfStudyForeigner")),
            "stage_admission_id": clean_int(program.get("stageAdmissionId")),
            "attaching_portfolio": to_bool(program.get("attachingPortfolio")),
            "medical_examination": to_bool(program.get("medicalExamination")),
            "for_foreigners": to_bool(program.get("forForeigners")),
            "only_for_vo": to_bool(program.get("onlyForVo")),
            "only_for_spo": to_bool(program.get("onlyForSpo")),
            "second_education_arts": to_bool(program.get("secondEducationArts")),
            "approved_foiv": to_bool(program.get("approvedFoiv")),
            "data_science": to_bool(program.get("ds")),
            "top_data_science": to_bool(program.get("topDs")),
            "top_data_science_star": to_bool(program.get("topDsStar")),
        })

    upsert_rows(session, Program, rows, ["id"])
    if variants:
        upsert_rows(session, ProgramVariant, list(variants.values()), ["id"])

    return len(rows), [row["id"] for row in rows], skipped, variants, direction_links, variant_links


def sync_program_links(
    session: Session,
    program_ids: list[int],
    direction_links: list[tuple[int, int]],
    variant_links: list[tuple[int, int]],
) -> int:
    if not program_ids:
        return 0
    for chunk in chunked(program_ids):
        session.execute(
            delete(program_directions).where(program_directions.c.program_id.in_(chunk))
        )
        session.execute(
            delete(program_variants_link).where(program_variants_link.c.program_id.in_(chunk))
        )

    direction_rows = [
        {"program_id": program_id, "direction_id": direction_id}
        for program_id, direction_id in dict.fromkeys(direction_links)
    ]
    variant_rows = [
        {"program_id": program_id, "variant_id": variant_id}
        for program_id, variant_id in dict.fromkeys(variant_links)
    ]
    if direction_rows:
        session.execute(pg_insert(program_directions), direction_rows)
    if variant_rows:
        session.execute(pg_insert(program_variants_link), variant_rows)
    return len(direction_rows) + len(variant_rows)
