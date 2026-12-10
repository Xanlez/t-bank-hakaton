"""SQL-представления для схем парсеров навигаторов Госуслуг."""

from __future__ import annotations

from sqlalchemy import Engine, func, inspect, select
from sqlalchemy.schema import CreateSchema

from ...db.models.gosuslugi import spo, vuz
from .config import ADVISORY_LOCK_KEY, DB_SCHEMA, SPO_ADVISORY_LOCK_KEY, SPO_DB_SCHEMA

VUZ_VIEWS = (
    f"""
CREATE OR REPLACE VIEW {DB_SCHEMA}.v_organizations AS
SELECT
    o.id,
    o.name,
    o.short_title,
    o.full_title,
    c.name  AS city,
    r.name  AS region,
    co.name AS country,
    w.url   AS site,
    o.email,
    o.phone,
    o.address,
    o.is_branch,
    o.is_state,
    o.hostel,
    o.hostel_capacity,
    o.military_department,
    o.internship,
    o.scientific_laboratory,
    o.special_scholarships,
    o.partner_projects,
    o.necessary_equipment,
    o.practice_employers,
    o.additional_qualifications,
    o.financial_social_support,
    o.club_association,
    (SELECT string_agg(el.name, ', ' ORDER BY el.sort_order)
       FROM {DB_SCHEMA}.organization_education_levels l
       JOIN {DB_SCHEMA}.education_levels el ON el.id = l.education_level_id
      WHERE l.organization_id = o.id) AS education_levels,
    o.parent_org_id,
    p.name AS parent_name,
    o.card_url,
    (SELECT count(*) FROM {DB_SCHEMA}.programs pr WHERE pr.organization_id = o.id) AS programs,
    (SELECT min(pr.cost_of_study) FROM {DB_SCHEMA}.programs pr
      WHERE pr.organization_id = o.id AND pr.cost_of_study > 0) AS min_cost,
    (SELECT count(DISTINCT pr.specialty_id) FROM {DB_SCHEMA}.programs pr
      WHERE pr.organization_id = o.id) AS specialties
FROM {DB_SCHEMA}.organizations o
LEFT JOIN {DB_SCHEMA}.cities      c  ON c.id  = o.city_id
LEFT JOIN {DB_SCHEMA}.regions     r  ON r.id  = c.region_id
LEFT JOIN {DB_SCHEMA}.countries   co ON co.id = r.country_id
LEFT JOIN {DB_SCHEMA}.websites    w  ON w.id  = o.website_id
LEFT JOIN {DB_SCHEMA}.organizations p ON p.id = o.parent_org_id
""",
    f"""
CREATE OR REPLACE VIEW {DB_SCHEMA}.v_count_by_region AS
SELECT
    r.name AS region,
    count(o.id) AS organizations,
    count(*) FILTER (WHERE o.is_branch) AS branches
FROM {DB_SCHEMA}.organizations o
JOIN {DB_SCHEMA}.cities  c ON c.id = o.city_id
JOIN {DB_SCHEMA}.regions r ON r.id = c.region_id
GROUP BY r.id, r.name
ORDER BY organizations DESC
""",
    f"""
CREATE OR REPLACE VIEW {DB_SCHEMA}.v_programs AS
SELECT
    p.id                                   AS program_id,
    o.id                                   AS organization_id,
    coalesce(o.short_title, o.name)        AS organization,
    o.full_title,
    c.name                                 AS city,
    r.name                                 AS region,
    s.code                                 AS specialty_code,
    s.name                                 AS specialty,
    el.name                                AS level,
    ef.name                                AS education_form,
    pt.name                                AS place_type,
    p.number_places,
    p.cost_of_study,
    p.cost_of_study_foreigner,
    p.stage_admission_id,
    p.attaching_portfolio,
    p.medical_examination,
    p.for_foreigners,
    p.only_for_vo,
    p.only_for_spo,
    p.second_education_arts,
    p.data_science,
    p.top_data_science,
    (SELECT string_agg(d.code || ' ' || d.name, '; ' ORDER BY d.code)
       FROM {DB_SCHEMA}.program_directions pd
       JOIN {DB_SCHEMA}.directions d ON d.id = pd.direction_id
      WHERE pd.program_id = p.id)          AS directions,
    (SELECT string_agg(v.name, '; ' ORDER BY v.name)
       FROM {DB_SCHEMA}.program_variants_link pv
       JOIN {DB_SCHEMA}.program_variants v ON v.id = pv.variant_id
      WHERE pv.program_id = p.id)          AS program_names,
    o.card_url
FROM {DB_SCHEMA}.programs p
JOIN {DB_SCHEMA}.organizations o ON o.id = p.organization_id
LEFT JOIN {DB_SCHEMA}.cities c ON c.id = o.city_id
LEFT JOIN {DB_SCHEMA}.regions r ON r.id = c.region_id
LEFT JOIN {DB_SCHEMA}.specialties s ON s.id = p.specialty_id
LEFT JOIN {DB_SCHEMA}.education_levels el ON el.id = p.education_level_id
LEFT JOIN {DB_SCHEMA}.education_forms ef ON ef.id = p.education_form_id
LEFT JOIN {DB_SCHEMA}.place_types pt ON pt.id = p.place_type_id
""",
    f"""
CREATE OR REPLACE VIEW {DB_SCHEMA}.v_organization_specialties AS
SELECT
    o.id                                                      AS organization_id,
    coalesce(o.short_title, o.name)                           AS organization,
    s.code                                                    AS specialty_code,
    s.name                                                    AS specialty,
    count(*)                                                  AS programs,
    coalesce(sum(p.number_places), 0)                         AS places,
    min(p.cost_of_study) FILTER (WHERE p.cost_of_study > 0)    AS min_cost,
    max(p.cost_of_study) FILTER (WHERE p.cost_of_study > 0)    AS max_cost,
    count(*) FILTER (WHERE p.cost_of_study > 0)               AS paid_programs,
    string_agg(DISTINCT el.name, ', ' ORDER BY el.name)        AS levels,
    string_agg(DISTINCT ef.name, ', ' ORDER BY ef.name)        AS education_forms
FROM {DB_SCHEMA}.programs p
JOIN {DB_SCHEMA}.organizations o ON o.id = p.organization_id
LEFT JOIN {DB_SCHEMA}.specialties s ON s.id = p.specialty_id
LEFT JOIN {DB_SCHEMA}.education_levels el ON el.id = p.education_level_id
LEFT JOIN {DB_SCHEMA}.education_forms ef ON ef.id = p.education_form_id
GROUP BY o.id, o.short_title, o.name, s.id, s.code, s.name
""",
    f"""
CREATE OR REPLACE VIEW {DB_SCHEMA}.v_specialty_prices AS
SELECT
    s.code                                                          AS specialty_code,
    s.name                                                          AS specialty,
    count(DISTINCT p.organization_id)                               AS organizations,
    count(*)                                                        AS programs,
    count(*) FILTER (WHERE p.cost_of_study > 0)                     AS paid_programs,
    min(p.cost_of_study) FILTER (WHERE p.cost_of_study > 0)         AS min_cost,
    round(avg(p.cost_of_study) FILTER (WHERE p.cost_of_study > 0), 2) AS avg_cost,
    max(p.cost_of_study) FILTER (WHERE p.cost_of_study > 0)         AS max_cost,
    coalesce(sum(p.number_places), 0)                               AS places
FROM {DB_SCHEMA}.programs p
JOIN {DB_SCHEMA}.specialties s ON s.id = p.specialty_id
GROUP BY s.id, s.code, s.name
""",
)


SPO_VIEWS = (
    f"""
CREATE OR REPLACE VIEW {SPO_DB_SCHEMA}.v_programs AS
SELECT
    p.id                AS program_id,
    o.okpo,
    o.short_title       AS organization,
    o.full_title,
    c.name              AS city,
    r.name              AS region,
    s.code              AS specialty_code,
    s.name              AS specialty,
    el.name             AS level,
    ab.name             AS admission_base,
    fe.name             AS form_education,
    fp.name             AS form_payment,
    bl.name             AS budget_level,
    p.number_places,
    p.term_study,
    p.passing_score,
    p.cost_of_study,
    p.entrance_test,
    p.medical_certificate,
    p.target_education,
    p.professionalitet,
    p.in_demand,
    p.accreditation,
    (SELECT string_agg(sub.name, '; ')
       FROM {SPO_DB_SCHEMA}.program_subjects ps
       JOIN {SPO_DB_SCHEMA}.subjects sub ON sub.id = ps.subject_id
      WHERE ps.program_id = p.id) AS subjects,
    (SELECT string_agg(q.name, '; ')
       FROM {SPO_DB_SCHEMA}.program_qualifications pq
       JOIN {SPO_DB_SCHEMA}.qualifications q ON q.id = pq.qualification_id
      WHERE pq.program_id = p.id) AS qualifications,
    o.phone,
    o.hostel_provided
FROM {SPO_DB_SCHEMA}.programs p
JOIN {SPO_DB_SCHEMA}.organizations o ON o.okpo = p.organization_id
JOIN {SPO_DB_SCHEMA}.specialties s ON s.id = p.specialty_id
LEFT JOIN {SPO_DB_SCHEMA}.cities c ON c.id = o.city_id
LEFT JOIN {SPO_DB_SCHEMA}.regions r ON r.id = o.region_id
LEFT JOIN {SPO_DB_SCHEMA}.education_levels el ON el.id = p.level_id
LEFT JOIN {SPO_DB_SCHEMA}.admission_bases ab ON ab.id = p.admission_base_id
LEFT JOIN {SPO_DB_SCHEMA}.form_education fe ON fe.id = p.form_education_id
LEFT JOIN {SPO_DB_SCHEMA}.form_payment fp ON fp.id = p.form_payment_id
LEFT JOIN {SPO_DB_SCHEMA}.budget_levels bl ON bl.id = p.budget_level_id
""",
    f"""
CREATE OR REPLACE VIEW {SPO_DB_SCHEMA}.v_organizations AS
SELECT o.okpo, o.gos_id, o.short_title, o.full_title, c.name AS city, r.name AS region,
       o.phone, o.address, o.hostel_provided, o.hostel_capacity, o.has_budget_places, o.filial,
       (SELECT count(*) FROM {SPO_DB_SCHEMA}.programs p WHERE p.organization_id = o.okpo) AS programs,
       (SELECT coalesce(sum(p.number_places), 0)
          FROM {SPO_DB_SCHEMA}.programs p WHERE p.organization_id = o.okpo) AS places_total
FROM {SPO_DB_SCHEMA}.organizations o
LEFT JOIN {SPO_DB_SCHEMA}.cities c ON c.id = o.city_id
LEFT JOIN {SPO_DB_SCHEMA}.regions r ON r.id = o.region_id
""",
    f"""
CREATE OR REPLACE VIEW {SPO_DB_SCHEMA}.v_summary AS
SELECT level, count(*) AS programs, coalesce(sum(number_places), 0) AS places
FROM {SPO_DB_SCHEMA}.v_programs
GROUP BY level
ORDER BY places DESC
""",
)


def _rename_legacy_program_columns(conn) -> None:
    """Переименовывает рабочие имена флагов в прежних выгрузках схемы."""
    legacy = {
        "in_demand": "data_science",
        "top_in_demand": "top_data_science",
        "top_in_demand_star": "top_data_science_star",
    }
    schema = inspect(conn)
    existing = {column["name"] for column in schema.get_columns("programs", schema=DB_SCHEMA)}
    view_columns = (
        {column["name"] for column in schema.get_columns("v_programs", schema=DB_SCHEMA)}
        if "v_programs" in schema.get_view_names(schema=DB_SCHEMA) else set()
    )
    for old, new in legacy.items():
        if old in existing and new not in existing:
            conn.exec_driver_sql(
                f"ALTER TABLE {DB_SCHEMA}.programs RENAME COLUMN {old} TO {new}"
            )
        if old in view_columns and new not in view_columns:
            conn.exec_driver_sql(f"ALTER VIEW {DB_SCHEMA}.v_programs RENAME COLUMN {old} TO {new}")


def prepare_vuz_schema(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(select(func.pg_advisory_xact_lock(ADVISORY_LOCK_KEY)))
        conn.execute(CreateSchema(DB_SCHEMA, if_not_exists=True))
        vuz.Base.metadata.create_all(conn)
        _rename_legacy_program_columns(conn)
        for view in VUZ_VIEWS:
            conn.exec_driver_sql(view)


def prepare_spo_schema(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(select(func.pg_advisory_xact_lock(SPO_ADVISORY_LOCK_KEY)))
        conn.execute(CreateSchema(SPO_DB_SCHEMA, if_not_exists=True))
        spo.Base.metadata.create_all(conn)
        for view in SPO_VIEWS:
            conn.exec_driver_sql(view)
