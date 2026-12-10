"""SQL-представления для схем парсеров навигаторов Госуслуг."""

from __future__ import annotations

from .config import DB_SCHEMA, SPO_DB_SCHEMA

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
    o.card_url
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
