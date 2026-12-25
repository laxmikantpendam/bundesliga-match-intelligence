-- =====================================================================
-- 02_indexes.sql  |  indexes on the columns we join and filter on
-- =====================================================================
CREATE INDEX IF NOT EXISTS idx_fm_league_season_md ON fact_match (league_shortcut, season_start_year, matchday);
CREATE INDEX IF NOT EXISTS idx_fm_home_kickoff     ON fact_match (home_team_id, kickoff_utc);
CREATE INDEX IF NOT EXISTS idx_fm_away_kickoff     ON fact_match (away_team_id, kickoff_utc);
CREATE INDEX IF NOT EXISTS idx_fm_kickoff          ON fact_match (kickoff_utc);
CREATE INDEX IF NOT EXISTS idx_fg_match            ON fact_goal (match_id);
CREATE INDEX IF NOT EXISTS idx_elo_match           ON elo_rating (match_id);
CREATE INDEX IF NOT EXISTS idx_pred_season         ON model_predictions (season_start_year, is_test);
CREATE INDEX IF NOT EXISTS idx_mvtm_team_kickoff   ON mv_team_match (team_id, kickoff_utc);
CREATE INDEX IF NOT EXISTS idx_mvtm_league_season  ON mv_team_match (league_shortcut, season_start_year);
