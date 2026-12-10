CREATE SCHEMA IF NOT EXISTS quiz;

CREATE TABLE IF NOT EXISTS quiz.users (
    account_id text PRIMARY KEY CHECK (length(btrim(account_id)) > 0),
    created_at timestamptz NOT NULL DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS quiz.plans (
    account_id text PRIMARY KEY REFERENCES quiz.users(account_id) ON DELETE CASCADE,
    education_type text NOT NULL,
    education_year smallint NOT NULL,
    city text NOT NULL CHECK (city = btrim(city) AND char_length(city) BETWEEN 2 AND 80),
    accepts_online boolean NOT NULL,
    can_relocate boolean NOT NULL,
    weekly_hours text NOT NULL CHECK (weekly_hours IN ('1_2', '3_5', '6_plus')),
    monthly_budget_rub integer NOT NULL CHECK (monthly_budget_rub BETWEEN 0 AND 10000000),
    goals text[] NOT NULL,
    explore_interests boolean NOT NULL,
    it_experience text NOT NULL CHECK (it_experience IN ('beginner', 'practiced', 'experienced')),
    target_date date,
    creation_interest text CHECK (creation_interest IN ('application', 'interface')),
    task_interest text CHECK (task_interest IN ('data', 'algorithm')),
    work_interest text CHECK (work_interest IN ('team', 'solo')),
    age_group text NOT NULL CHECK (age_group IN ('under_18', 'adult')),
    consent boolean NOT NULL CHECK (consent),
    parent_consent boolean NOT NULL DEFAULT false,
    consent_recorded_at timestamptz NOT NULL DEFAULT current_timestamp,
    routes jsonb NOT NULL,
    selected_strategy_ids text[] NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT current_timestamp,

    CHECK (
        (education_type = 'school' AND education_year BETWEEN 5 AND 11)
        OR (education_type = 'vocational' AND education_year BETWEEN 1 AND 5)
    ),
    CHECK (age_group <> 'under_18' OR parent_consent),
    CHECK (
        goals <@ ARRAY['college_or_university', 'olympiad', 'portfolio', 'internship', 'first_job']
        AND array_position(goals, NULL) IS NULL
    ),
    CHECK (
        (explore_interests AND cardinality(goals) = 0 AND target_date IS NULL
            AND creation_interest IS NOT NULL AND task_interest IS NOT NULL AND work_interest IS NOT NULL)
        OR (NOT explore_interests AND cardinality(goals) BETWEEN 1 AND 4
            AND creation_interest IS NULL AND task_interest IS NULL AND work_interest IS NULL)
    ),
    CHECK (jsonb_typeof(routes) = 'object' AND jsonb_array_length(jsonb_path_query_array(routes, '$.*')) = 4),
    CHECK (
        cardinality(selected_strategy_ids) BETWEEN 1 AND 4
        AND array_position(selected_strategy_ids, NULL) IS NULL
        AND routes ?& selected_strategy_ids
    )
);
