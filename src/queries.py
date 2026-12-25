"""SQL shared by the Streamlit app and the tests (portable: runs on PostgreSQL and SQLite)."""

# League table as of a matchday. Rank: points, goal difference, goals scored.
STANDINGS_SQL = """
WITH tm AS (
    SELECT home_team_id AS team_id, home_goals_ft AS gf, away_goals_ft AS ga
    FROM fact_match
    WHERE league_shortcut = :league AND season_start_year = :season
      AND matchday <= :md AND is_finished
    UNION ALL
    SELECT away_team_id, away_goals_ft, home_goals_ft
    FROM fact_match
    WHERE league_shortcut = :league AND season_start_year = :season
      AND matchday <= :md AND is_finished),
agg AS (
    SELECT team_id, COUNT(*) AS played,
           SUM(CASE WHEN gf > ga THEN 1 ELSE 0 END) AS won,
           SUM(CASE WHEN gf = ga THEN 1 ELSE 0 END) AS drawn,
           SUM(CASE WHEN gf < ga THEN 1 ELSE 0 END) AS lost,
           SUM(gf) AS goals_for, SUM(ga) AS goals_against, SUM(gf - ga) AS goal_diff,
           SUM(CASE WHEN gf > ga THEN 3 WHEN gf = ga THEN 1 ELSE 0 END) AS points
    FROM tm GROUP BY team_id)
SELECT RANK() OVER (ORDER BY points DESC, goal_diff DESC, goals_for DESC) AS pos, *
FROM agg ORDER BY pos
"""
