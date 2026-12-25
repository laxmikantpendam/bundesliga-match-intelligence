-- =====================================================================
-- 01_schema.sql  |  Bundesliga Match Intelligence  |  PostgreSQL 16
-- Safe to run many times (IF NOT EXISTS everywhere).
-- =====================================================================

-- ---------- Dimensions ----------
CREATE TABLE IF NOT EXISTS dim_league (
    league_shortcut VARCHAR(10)  PRIMARY KEY,
    league_name     VARCHAR(100) NOT NULL,
    tier            SMALLINT     NOT NULL CHECK (tier IN (1, 2))
);

CREATE TABLE IF NOT EXISTS dim_team (
    team_id    INT          PRIMARY KEY,
    team_name  VARCHAR(100) NOT NULL,
    short_name VARCHAR(50),
    icon_url   VARCHAR(300)
);

CREATE TABLE IF NOT EXISTS dim_venue (
    venue_id INT          PRIMARY KEY,
    city     VARCHAR(100),
    stadium  VARCHAR(150)
);

-- ---------- Facts ----------
CREATE TABLE IF NOT EXISTS fact_match (
    match_id          INT         PRIMARY KEY,
    league_shortcut   VARCHAR(10) NOT NULL REFERENCES dim_league (league_shortcut),
    season_start_year SMALLINT    NOT NULL CHECK (season_start_year BETWEEN 1963 AND 2100),
    matchday          SMALLINT    NOT NULL CHECK (matchday BETWEEN 1 AND 34),
    kickoff_utc       TIMESTAMPTZ NOT NULL,
    home_team_id      INT         NOT NULL REFERENCES dim_team (team_id),
    away_team_id      INT         NOT NULL REFERENCES dim_team (team_id),
    home_goals_ht     SMALLINT    CHECK (home_goals_ht >= 0),
    away_goals_ht     SMALLINT    CHECK (away_goals_ht >= 0),
    home_goals_ft     SMALLINT    CHECK (home_goals_ft >= 0),
    away_goals_ft     SMALLINT    CHECK (away_goals_ft >= 0),
    is_finished       BOOLEAN     NOT NULL,
    attendance        INT         CHECK (attendance >= 0),
    venue_id          INT         REFERENCES dim_venue (venue_id),
    last_update_utc   TIMESTAMPTZ,
    CONSTRAINT ck_home_ne_away CHECK (home_team_id <> away_team_id),
    CONSTRAINT uq_fixture UNIQUE (league_shortcut, season_start_year, home_team_id, away_team_id)
);

CREATE TABLE IF NOT EXISTS fact_goal (
    goal_id          INT          PRIMARY KEY,
    match_id         INT          NOT NULL REFERENCES fact_match (match_id),
    minute           SMALLINT,
    scorer_id        INT,
    scorer_name      VARCHAR(100),
    score_home_after SMALLINT     NOT NULL CHECK (score_home_after >= 0),
    score_away_after SMALLINT     NOT NULL CHECK (score_away_after >= 0),
    is_penalty       BOOLEAN      NOT NULL,
    is_own_goal      BOOLEAN      NOT NULL,
    is_overtime      BOOLEAN      NOT NULL
);

-- ---------- Validation against the official table ----------
-- Brief columns first; the extra columns help to EXPLAIN every exception.
CREATE TABLE IF NOT EXISTS table_validation (
    league_shortcut      VARCHAR(10) NOT NULL REFERENCES dim_league (league_shortcut),
    season_start_year    SMALLINT    NOT NULL,
    team_id              INT         NOT NULL REFERENCES dim_team (team_id),
    official_points      INT         NOT NULL,
    computed_points      INT         NOT NULL,
    points_diff          INT         NOT NULL,
    official_matches     INT,
    computed_matches     INT,
    official_goal_diff   INT,
    computed_goal_diff   INT,
    reason               TEXT,                       -- why points_diff <> 0
    reason_documented    BOOLEAN     NOT NULL DEFAULT FALSE,  -- TRUE when written by a human
    PRIMARY KEY (league_shortcut, season_start_year, team_id)
);

-- ---------- Model marts ----------
CREATE TABLE IF NOT EXISTS elo_rating (
    team_id       INT           NOT NULL REFERENCES dim_team (team_id),
    match_id      INT           NOT NULL REFERENCES fact_match (match_id),
    rating_before NUMERIC(8, 2) NOT NULL,
    rating_after  NUMERIC(8, 2) NOT NULL,
    k_factor      NUMERIC(6, 2) NOT NULL,   -- effective K = K x goal-difference multiplier
    PRIMARY KEY (team_id, match_id)
);

CREATE TABLE IF NOT EXISTS model_params (
    param_name  VARCHAR(50) PRIMARY KEY,
    param_value DOUBLE PRECISION NOT NULL,
    note        TEXT,
    fitted_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS model_predictions (
    match_id          INT PRIMARY KEY REFERENCES fact_match (match_id),
    league_shortcut   VARCHAR(10) NOT NULL,
    season_start_year SMALLINT    NOT NULL,
    is_test           BOOLEAN     NOT NULL,   -- TRUE = season never used for fitting
    p_home            DOUBLE PRECISION NOT NULL,
    p_draw            DOUBLE PRECISION NOT NULL,
    p_away            DOUBLE PRECISION NOT NULL,
    b_home            DOUBLE PRECISION NOT NULL,  -- naive baseline
    b_draw            DOUBLE PRECISION NOT NULL,
    b_away            DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS sim_results (
    league_shortcut   VARCHAR(10)   NOT NULL REFERENCES dim_league (league_shortcut),
    season_start_year SMALLINT      NOT NULL,
    as_of_matchday    SMALLINT      NOT NULL,
    team_id           INT           NOT NULL REFERENCES dim_team (team_id),
    expected_points   NUMERIC(5, 1) NOT NULL,
    p_title           NUMERIC(5, 4) NOT NULL,
    p_top4            NUMERIC(5, 4) NOT NULL,
    p_relegation      NUMERIC(5, 4) NOT NULL,
    n_sims            INT           NOT NULL,
    run_at            TIMESTAMPTZ   NOT NULL,
    PRIMARY KEY (league_shortcut, season_start_year, as_of_matchday, team_id)
);

-- ---------- Shared tables ----------
CREATE TABLE IF NOT EXISTS etl_run_log (
    run_id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pipeline_step  VARCHAR(100) NOT NULL,
    started_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    finished_at    TIMESTAMPTZ,
    status         VARCHAR(20)  NOT NULL CHECK (status IN ('RUNNING', 'SUCCESS', 'FAILED')),
    rows_extracted INT,
    rows_loaded    INT,
    watermark      TEXT,
    error_message  TEXT
);

CREATE TABLE IF NOT EXISTS dq_results (
    check_id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id      BIGINT REFERENCES etl_run_log (run_id),
    rule_name   VARCHAR(150) NOT NULL,
    table_name  VARCHAR(100) NOT NULL,
    severity    VARCHAR(10)  NOT NULL CHECK (severity IN ('ERROR', 'WARN')),
    passed      BOOLEAN      NOT NULL,
    failed_rows INT          NOT NULL DEFAULT 0,
    checked_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- ---------- Views ----------
-- Two rows per match (one per team). Base for tables, streaks and form.
CREATE OR REPLACE VIEW v_team_match AS
SELECT m.match_id, m.league_shortcut, m.season_start_year, m.matchday, m.kickoff_utc,
       m.home_team_id AS team_id, m.away_team_id AS opponent_id, TRUE AS is_home,
       m.home_goals_ft AS gf, m.away_goals_ft AS ga,
       m.home_goals_ht AS gf_ht, m.away_goals_ht AS ga_ht,
       m.is_finished, m.attendance,
       CASE WHEN m.home_goals_ft IS NULL OR m.away_goals_ft IS NULL THEN NULL
            WHEN m.home_goals_ft > m.away_goals_ft THEN 3
            WHEN m.home_goals_ft = m.away_goals_ft THEN 1 ELSE 0 END AS points,
       CASE WHEN m.home_goals_ft IS NULL OR m.away_goals_ft IS NULL THEN NULL
            WHEN m.home_goals_ft > m.away_goals_ft THEN 'W'
            WHEN m.home_goals_ft = m.away_goals_ft THEN 'D' ELSE 'L' END AS result
FROM fact_match m
UNION ALL
SELECT m.match_id, m.league_shortcut, m.season_start_year, m.matchday, m.kickoff_utc,
       m.away_team_id, m.home_team_id, FALSE,
       m.away_goals_ft, m.home_goals_ft,
       m.away_goals_ht, m.home_goals_ht,
       m.is_finished, m.attendance,
       CASE WHEN m.home_goals_ft IS NULL OR m.away_goals_ft IS NULL THEN NULL
            WHEN m.away_goals_ft > m.home_goals_ft THEN 3
            WHEN m.away_goals_ft = m.home_goals_ft THEN 1 ELSE 0 END,
       CASE WHEN m.home_goals_ft IS NULL OR m.away_goals_ft IS NULL THEN NULL
            WHEN m.away_goals_ft > m.home_goals_ft THEN 'W'
            WHEN m.away_goals_ft = m.home_goals_ft THEN 'D' ELSE 'L' END
FROM fact_match m;

-- Materialized copy of the view: used for the EXPLAIN ANALYZE proof (query 18)
-- and refreshed at the end of every pipeline run.
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_team_match AS
SELECT * FROM v_team_match;
