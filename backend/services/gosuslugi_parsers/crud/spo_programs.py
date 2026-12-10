from __future__ import annotations

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ....db.crud.bulk import chunked, ensure_id, upsert_rows
from ....db.models.gosuslugi.spo import (
    AdmissionBase,
    BudgetLevel,
    EducationLevel,
    FormEducation,
    FormPayment,
    Meta,
    Program,
    Qualification,
    Specialty,
    Subject,
    program_qualifications,
    program_subjects,
)
from ..config import (
    SPO_ADMISSION_BASES,
    SPO_BUDGET_LEVELS,
    SPO_EDUCATION_LEVELS,
    SPO_FORMS_EDUCATION,
    SPO_FORMS_PAYMENT,
)
from ..normalize_spo import (
    clean,
    split_list,
    to_bool,
    to_float,
    to_int,
)


def _dictionary_rows(specs: list[dict]) -> dict[str, list[dict]]:
    used_levels = {to_int(spec.get("levelId")) for spec in specs} - {None}
    used_bases = {to_int(spec.get("educationLevelCode")) for spec in specs} - {None}
    used_edu = {to_int(spec.get("formEducationCode")) for spec in specs} - {None}
    used_pay = {to_int(spec.get("formPaymentCode")) for spec in specs} - {None}
    used_budget = {to_int(spec.get("levelBudgetCode")) for spec in specs} - {None}

    levels = dict(SPO_EDUCATION_LEVELS)
    levels.update(
        {code: f"уровень {code}" for code in used_levels - set(SPO_EDUCATION_LEVELS)}
    )
    bases = dict(SPO_ADMISSION_BASES)
    bases.update(
        {code: f"база приёма {code}" for code in used_bases - set(SPO_ADMISSION_BASES)}
    )
    edu = dict(SPO_FORMS_EDUCATION)
    edu.update(
        {code: f"форма обучения {code}" for code in used_edu - set(SPO_FORMS_EDUCATION)}
    )
    pay = dict(SPO_FORMS_PAYMENT)
    pay.update({code: f"оплата {code}" for code in used_pay - set(SPO_FORMS_PAYMENT)})
    budget = dict(SPO_BUDGET_LEVELS)
    budget.update(
        {
            code: f"уровень бюджета {code}"
            for code in used_budget - set(SPO_BUDGET_LEVELS)
        }
    )

    return {
        "levels": [{"id": code, "name": name} for code, name in sorted(levels.items())],
        "bases": [{"id": code, "name": name} for code, name in sorted(bases.items())],
        "edu": [
            {"id": code, "code": code, "name": name}
            for code, name in sorted(edu.items())
        ],
        "pay": [
            {"id": code, "code": code, "name": name}
            for code, name in sorted(pay.items())
        ],
        "budget": [
            {"id": code + 1, "code": code, "name": name}
            for code, name in sorted(budget.items())
        ],
    }


def sync_dictionaries(session: Session, specs: list[dict]) -> None:
    rows = _dictionary_rows(specs)
    upsert_rows(
        session, EducationLevel, rows["levels"], ["id"], update_columns=["name"]
    )
    upsert_rows(session, AdmissionBase, rows["bases"], ["id"], update_columns=["name"])
    upsert_rows(
        session, FormEducation, rows["edu"], ["id"], update_columns=["code", "name"]
    )
    upsert_rows(
        session, FormPayment, rows["pay"], ["id"], update_columns=["code", "name"]
    )
    upsert_rows(
        session, BudgetLevel, rows["budget"], ["id"], update_columns=["code", "name"]
    )


def sync_programs(session: Session, specs: list[dict]) -> tuple[int, list[str]]:
    specialties: dict[str, int] = {}
    rows: list[dict] = []
    skipped = 0

    for spec in specs:
        okpo = str(spec.get("okpo") or "").strip()
        program_id = str(spec.get("id") or "").strip()
        code = clean(spec.get("specialtyCode"))
        name = clean(spec.get("specialtyName"))
        if not okpo or not code or not name or not program_id:
            skipped += 1
            continue
        if code not in specialties:
            specialties[code] = ensure_id(
                session,
                Specialty,
                {"code": code, "name": name, "okso_id": to_int(spec.get("oksoId"))},
                ["code"],
            )

        budget_code = to_int(spec.get("levelBudgetCode"))
        rows.append(
            {
                "id": program_id,
                "organization_id": okpo,
                "specialty_id": specialties[code],
                "level_id": to_int(spec.get("levelId")),
                "admission_base_id": to_int(spec.get("educationLevelCode")),
                "form_education_id": to_int(spec.get("formEducationCode")),
                "form_payment_id": to_int(spec.get("formPaymentCode")),
                "budget_level_id": budget_code + 1 if budget_code is not None else None,
                "number_places": to_int(spec.get("numberPlaces")),
                "term_study": clean(spec.get("termStudy")),
                "passing_score": to_float(spec.get("passingScore")),
                "cost_of_study": to_float(spec.get("costOfStudy")),
                "entrance_test": to_bool(spec.get("entranceTest")),
                "medical_certificate": to_bool(spec.get("medicalCertificate")),
                "target_education": to_bool(spec.get("hasTargetEducation")),
                "professionalitet": to_bool(spec.get("professionalitet")),
                "in_demand": to_bool(spec.get("inDemand")),
                "accreditation": to_bool(spec.get("availabilityOfAccreditation")),
                "has_measure": to_bool(spec.get("hasMeasure")),
                "specialty_uuid": clean(spec.get("specialtyId")),
            }
        )

    upsert_rows(session, Program, rows, ["id"])
    return skipped, sorted({row["id"] for row in rows})


def sync_links(session: Session, specs: list[dict], program_ids: list[str]) -> int:
    if not program_ids:
        return 0
    for chunk in chunked(program_ids):
        session.execute(
            delete(program_subjects).where(program_subjects.c.program_id.in_(chunk))
        )
        session.execute(
            delete(program_qualifications).where(
                program_qualifications.c.program_id.in_(chunk)
            )
        )

    subjects: dict[str, int] = {}
    qualifications: dict[str, int] = {}
    known = set(program_ids)
    subject_links: dict[tuple[str, int], dict] = {}
    qualification_links: dict[tuple[str, int], dict] = {}

    for spec in specs:
        program_id = str(spec.get("id") or "")
        if program_id not in known:
            continue
        for name in split_list(spec.get("subjectNames")):
            if name not in subjects:
                subjects[name] = ensure_id(session, Subject, {"name": name}, ["name"])
            subject_links[(program_id, subjects[name])] = {
                "program_id": program_id,
                "subject_id": subjects[name],
            }
        for name in split_list(spec.get("qualificationNames")):
            if name not in qualifications:
                qualifications[name] = ensure_id(
                    session, Qualification, {"name": name}, ["name"]
                )
            qualification_links[(program_id, qualifications[name])] = {
                "program_id": program_id,
                "qualification_id": qualifications[name],
            }

    if subject_links:
        session.execute(pg_insert(program_subjects), list(subject_links.values()))
    if qualification_links:
        session.execute(
            pg_insert(program_qualifications), list(qualification_links.values())
        )
    return len(subject_links) + len(qualification_links)


def write_meta(session: Session, meta: dict) -> None:
    rows = [{"key": key, "value": str(value)} for key, value in meta.items()]
    upsert_rows(session, Meta, rows, ["key"], update_columns=["value"])
