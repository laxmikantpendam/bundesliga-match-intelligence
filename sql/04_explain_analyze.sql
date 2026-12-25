-- =====================================================================
-- 04_explain_analyze.sql  |  Q18: rolling-form query, before and after
-- Run in psql (\timing on). Paste both "Execution Time" values in the report.
-- =====================================================================

-- ---------- BEFORE: no helper indexes, query runs on the plain view ----------
DROP INDEX IF EXISTS idx_fm_home_kickoff;
DROP INDEX IF EXISTS idx_fm_away_kickoff;
DROP INDEX IF EXISTS idx_mvtm_team_kickoff;
DROP INDEX IF EXISTS idx_mvtm_league_season;
ANALYZE fact_match;

EXPLAIN (ANALYZE, BUFFERS)
SELECT t.team_id, t.kickoff_utc, t.points,
       SUM(t.points) OVER (PARTITION BY t.team_id ORDER BY t.kickoff_utc
                           ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) AS form_last_5
FROM v_team_match t
WHERE t.is_finished AND t.team_id = 118
ORDER BY t.kickoff_utc;

-- ---------- AFTER: materialized view + composite index (team_id, kickoff_utc) ----------
REFRESH MATERIALIZED VIEW mv_team_match;
CREATE INDEX idx_mvtm_team_kickoff ON mv_team_match (team_id, kickoff_utc);
CREATE INDEX idx_fm_home_kickoff   ON fact_match (home_team_id, kickoff_utc);
CREATE INDEX idx_fm_away_kickoff   ON fact_match (away_team_id, kickoff_utc);
CREATE INDEX idx_mvtm_league_season ON mv_team_match (league_shortcut, season_start_year);
ANALYZE mv_team_match;

EXPLAIN (ANALYZE, BUFFERS)
SELECT t.team_id, t.kickoff_utc, t.points,
       SUM(t.points) OVER (PARTITION BY t.team_id ORDER BY t.kickoff_utc
                           ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) AS form_last_5
FROM mv_team_match t
WHERE t.is_finished AND t.team_id = 118
ORDER BY t.kickoff_utc;
