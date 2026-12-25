-- =====================================================================
-- 03_analysis_queries.sql  |  all 18 SQL tasks  |  PostgreSQL 16
-- Base objects: v_team_match (2 rows per match), fact_match, fact_goal,
--               table_validation, elo_rating, model_params, model_predictions
-- =====================================================================

-- ---------------------------------------------------------------------
-- Q1. Final table of every season rebuilt from fact_match only
--     (3 pts win, 1 pt draw; rank by points, goal difference, goals scored)
-- ---------------------------------------------------------------------
-- Q1a. Full tables
WITH t AS (
    SELECT league_shortcut, season_start_year, team_id,
           COUNT(*) AS played, SUM(points) AS pts, SUM(gf) AS gf, SUM(ga) AS ga, SUM(gf - ga) AS gd
    FROM v_team_match WHERE is_finished GROUP BY 1, 2, 3)
SELECT league_shortcut, season_start_year,
       RANK() OVER (PARTITION BY league_shortcut, season_start_year
                    ORDER BY pts DESC, gd DESC, gf DESC) AS pos,
       dt.team_name, played, pts, gf, ga, gd
FROM t JOIN dim_team dt USING (team_id)
ORDER BY league_shortcut, season_start_year, pos;

-- Q1b. Champions only
WITH t AS (
    SELECT league_shortcut, season_start_year, team_id,
           SUM(points) AS pts, SUM(gf - ga) AS gd, SUM(gf) AS gf
    FROM v_team_match WHERE is_finished GROUP BY 1, 2, 3),
r AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY league_shortcut, season_start_year
                                 ORDER BY pts DESC, gd DESC, gf DESC) AS pos FROM t)
SELECT league_shortcut, season_start_year, dt.team_name AS champion, pts, gd, gf
FROM r JOIN dim_team dt USING (team_id) WHERE pos = 1
ORDER BY league_shortcut, season_start_year;

-- ---------------------------------------------------------------------
-- Q2. Home win %, draw % and away win % per season (+ lowest home win rate)
-- ---------------------------------------------------------------------
SELECT league_shortcut, season_start_year, COUNT(*) AS matches,
       ROUND(100.0 * AVG((home_goals_ft > away_goals_ft)::int), 1) AS home_win_pct,
       ROUND(100.0 * AVG((home_goals_ft = away_goals_ft)::int), 1) AS draw_pct,
       ROUND(100.0 * AVG((home_goals_ft < away_goals_ft)::int), 1) AS away_win_pct
FROM fact_match WHERE is_finished
GROUP BY 1, 2 ORDER BY 1, 2;

-- Q2b. Season with the lowest home win rate (per league)
SELECT DISTINCT ON (league_shortcut) league_shortcut, season_start_year, home_win_pct
FROM (SELECT league_shortcut, season_start_year,
             ROUND(100.0 * AVG((home_goals_ft > away_goals_ft)::int), 1) AS home_win_pct
      FROM fact_match WHERE is_finished GROUP BY 1, 2) s
ORDER BY league_shortcut, home_win_pct ASC;

-- ---------------------------------------------------------------------
-- Q3. Home win rate 2020/21 (empty stadiums) vs seasons before and after
--     Matches "behind closed doors" = attendance 0 or NULL in season 2020.
--     NOTE: in autumn 2020 / spring 2021 some stadiums admitted a few fans; check
--     the attendance column before you trust the label.
-- ---------------------------------------------------------------------
SELECT league_shortcut, season_start_year,
       CASE WHEN season_start_year = 2020 AND COALESCE(attendance, 0) = 0 THEN 'no fans (2020/21)'
            WHEN season_start_year = 2020 THEN 'some fans (2020/21)'
            WHEN season_start_year = 2019 THEN 'before (2019/20)'
            WHEN season_start_year = 2021 THEN 'after (2021/22)' END AS group_label,
       COUNT(*) AS matches,
       ROUND(100.0 * AVG((home_goals_ft > away_goals_ft)::int), 1) AS home_win_pct,
       ROUND(AVG(home_goals_ft - away_goals_ft), 2) AS avg_home_goal_margin
FROM fact_match
WHERE is_finished AND season_start_year BETWEEN 2019 AND 2021
GROUP BY 1, 2, 3 ORDER BY 1, 2, 3;

-- ---------------------------------------------------------------------
-- Q4. Goals per match per season; goals by 15-minute bucket
-- ---------------------------------------------------------------------
SELECT league_shortcut, season_start_year, COUNT(*) AS matches,
       SUM(home_goals_ft + away_goals_ft) AS goals,
       ROUND(AVG(home_goals_ft + away_goals_ft), 2) AS goals_per_match
FROM fact_match WHERE is_finished GROUP BY 1, 2 ORDER BY 1, 2;

SELECT m.league_shortcut,
       CASE WHEN g.minute IS NULL THEN 'unknown'
            WHEN g.minute <= 15 THEN '01-15' WHEN g.minute <= 30 THEN '16-30'
            WHEN g.minute <= 45 THEN '31-45' WHEN g.minute <= 60 THEN '46-60'
            WHEN g.minute <= 75 THEN '61-75' WHEN g.minute <= 90 THEN '76-90'
            ELSE '90+' END AS minute_bucket,
       COUNT(*) AS goals,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY m.league_shortcut), 1) AS pct
FROM fact_goal g JOIN fact_match m USING (match_id)
GROUP BY 1, 2 ORDER BY 1, 2;

-- ---------------------------------------------------------------------
-- Q5. Teams behind at half-time that won  +  P(win | leading at half-time)
-- ---------------------------------------------------------------------
-- Q5a. Behind at half-time, won the match
SELECT t.league_shortcut, t.season_start_year, t.matchday, dt.team_name AS comeback_team,
       t.gf_ht || ':' || t.ga_ht AS half_time, t.gf || ':' || t.ga AS full_time
FROM v_team_match t JOIN dim_team dt USING (team_id)
WHERE t.is_finished AND t.gf_ht < t.ga_ht AND t.gf > t.ga
ORDER BY t.season_start_year, t.matchday;

-- Q5b. Probability of winning when leading at half-time
SELECT league_shortcut, COUNT(*) AS led_at_ht,
       SUM((gf > ga)::int) AS won, SUM((gf = ga)::int) AS drew, SUM((gf < ga)::int) AS lost,
       ROUND(100.0 * AVG((gf > ga)::int), 1) AS p_win_when_leading_pct
FROM v_team_match
WHERE is_finished AND gf_ht > ga_ht AND gf IS NOT NULL
GROUP BY league_shortcut;

-- ---------------------------------------------------------------------
-- Q6. Biggest comebacks: the winner trailed by 2 or more goals at some point
-- ---------------------------------------------------------------------
WITH goal_state AS (
    SELECT g.match_id, g.score_home_after - g.score_away_after AS home_lead
    FROM fact_goal g)
SELECT m.league_shortcut, m.season_start_year, m.matchday, th.team_name AS home, ta.team_name AS away,
       m.home_goals_ft || ':' || m.away_goals_ft AS final,
       CASE WHEN m.home_goals_ft > m.away_goals_ft THEN th.team_name ELSE ta.team_name END AS comeback_team,
       CASE WHEN m.home_goals_ft > m.away_goals_ft THEN -MIN(gs.home_lead) ELSE MAX(gs.home_lead) END AS max_deficit
FROM fact_match m
JOIN goal_state gs USING (match_id)
JOIN dim_team th ON th.team_id = m.home_team_id
JOIN dim_team ta ON ta.team_id = m.away_team_id
WHERE m.is_finished AND m.home_goals_ft <> m.away_goals_ft
GROUP BY m.match_id, m.league_shortcut, m.season_start_year, m.matchday, th.team_name, ta.team_name,
         m.home_goals_ft, m.away_goals_ft
HAVING (m.home_goals_ft > m.away_goals_ft AND MIN(gs.home_lead) <= -2)
    OR (m.home_goals_ft < m.away_goals_ft AND MAX(gs.home_lead) >= 2)
ORDER BY max_deficit DESC, m.season_start_year DESC
LIMIT 25;

-- ---------------------------------------------------------------------
-- Q7. Late drama: goals after minute 85 that changed the match result
--     (result state = home lead / draw / away lead, taken from the score columns)
-- ---------------------------------------------------------------------
WITH ordered AS (
    SELECT g.*, LAG(score_home_after, 1, 0::smallint) OVER w AS prev_home,
                LAG(score_away_after, 1, 0::smallint) OVER w AS prev_away
    FROM fact_goal g
    WINDOW w AS (PARTITION BY match_id ORDER BY minute NULLS FIRST, goal_id))
SELECT m.league_shortcut, m.season_start_year, m.matchday, th.team_name AS home, ta.team_name AS away,
       o.minute, o.prev_home || ':' || o.prev_away AS before_goal,
       o.score_home_after || ':' || o.score_away_after AS after_goal,
       m.home_goals_ft || ':' || m.away_goals_ft AS final
FROM ordered o
JOIN fact_match m USING (match_id)
JOIN dim_team th ON th.team_id = m.home_team_id
JOIN dim_team ta ON ta.team_id = m.away_team_id
WHERE o.minute > 85
  AND SIGN(o.prev_home - o.prev_away) <> SIGN(o.score_home_after - o.score_away_after)
ORDER BY m.season_start_year, m.matchday;

-- Q7b. Count per season
WITH ordered AS (
    SELECT g.*, LAG(score_home_after, 1, 0::smallint) OVER w AS prev_home,
                LAG(score_away_after, 1, 0::smallint) OVER w AS prev_away
    FROM fact_goal g
    WINDOW w AS (PARTITION BY match_id ORDER BY minute NULLS FIRST, goal_id))
SELECT m.league_shortcut, m.season_start_year, COUNT(*) AS late_result_changing_goals
FROM ordered o JOIN fact_match m USING (match_id)
WHERE o.minute > 85 AND SIGN(o.prev_home - o.prev_away) <> SIGN(o.score_home_after - o.score_away_after)
GROUP BY 1, 2 ORDER BY 1, 2;

-- ---------------------------------------------------------------------
-- Q8. Top 10 scorers per season; share of penalties (own goals are not credited)
-- ---------------------------------------------------------------------
WITH s AS (
    SELECT m.league_shortcut, m.season_start_year, g.scorer_id, MAX(g.scorer_name) AS scorer,
           COUNT(*) AS goals, SUM(g.is_penalty::int) AS penalties
    FROM fact_goal g JOIN fact_match m USING (match_id)
    WHERE NOT g.is_own_goal AND g.scorer_id IS NOT NULL
    GROUP BY 1, 2, 3),
r AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY league_shortcut, season_start_year
                                 ORDER BY goals DESC, penalties ASC, scorer) AS rank FROM s)
SELECT league_shortcut, season_start_year, rank, scorer, goals, penalties,
       ROUND(100.0 * penalties / goals, 1) AS penalty_share_pct
FROM r WHERE rank <= 10 ORDER BY league_shortcut, season_start_year, rank;

-- ---------------------------------------------------------------------
-- Q9. Average attendance per stadium; correlation attendance vs home points
-- ---------------------------------------------------------------------
SELECT v.stadium, v.city, COUNT(*) AS matches, ROUND(AVG(m.attendance)) AS avg_attendance
FROM fact_match m JOIN dim_venue v USING (venue_id)
WHERE m.attendance > 0 GROUP BY 1, 2 ORDER BY avg_attendance DESC;

SELECT league_shortcut, COUNT(*) AS matches,
       ROUND(CORR(attendance, points)::numeric, 3) AS corr_attendance_home_points
FROM v_team_match
WHERE is_home AND is_finished AND attendance > 0
GROUP BY league_shortcut;

-- ---------------------------------------------------------------------
-- Q10. Matchday with the most goals in history
-- ---------------------------------------------------------------------
SELECT league_shortcut, season_start_year, matchday, COUNT(*) AS matches,
       SUM(home_goals_ft + away_goals_ft) AS goals
FROM fact_match WHERE is_finished
GROUP BY 1, 2, 3 ORDER BY goals DESC, season_start_year LIMIT 10;

-- ---------------------------------------------------------------------
-- Q11. Every team-season where points_diff <> 0 (reason is filled automatically,
--      then replaced by a human explanation from docs/points_exceptions.csv)
-- ---------------------------------------------------------------------
SELECT tv.league_shortcut, tv.season_start_year, dt.team_name, tv.official_points,
       tv.computed_points, tv.points_diff, tv.official_matches, tv.computed_matches,
       tv.official_goal_diff, tv.computed_goal_diff, tv.reason, tv.reason_documented
FROM table_validation tv JOIN dim_team dt USING (team_id)
WHERE tv.points_diff <> 0
ORDER BY tv.season_start_year, tv.league_shortcut;

-- ---------------------------------------------------------------------
-- Q12. fact_goal rows per match vs home_goals_ft + away_goals_ft
-- ---------------------------------------------------------------------
WITH g AS (SELECT match_id, COUNT(*) AS goal_rows FROM fact_goal GROUP BY match_id),
c AS (
    SELECT m.match_id, m.home_goals_ft + m.away_goals_ft AS ft_goals, COALESCE(g.goal_rows, 0) AS goal_rows
    FROM fact_match m LEFT JOIN g USING (match_id) WHERE m.is_finished)
SELECT COUNT(*) AS finished_matches,
       SUM((goal_rows <> ft_goals)::int) AS mismatching_matches,
       ROUND(100.0 * AVG((goal_rows <> ft_goals)::int), 2) AS mismatch_pct,
       SUM((goal_rows = 0 AND ft_goals > 0)::int)      AS no_goal_rows_at_all,
       SUM((goal_rows > 0 AND goal_rows < ft_goals)::int) AS fewer_goal_rows,
       SUM((goal_rows > ft_goals)::int)               AS more_goal_rows
FROM c;
-- Main cause: volunteers enter goals live; a missing goal row (fewer_goal_rows /
-- no_goal_rows_at_all) is the typical error. Read the split above to confirm on real data.

-- ---------------------------------------------------------------------
-- Q13. Longest unbeaten streak per team across seasons (gaps and islands)
-- ---------------------------------------------------------------------
WITH x AS (
    SELECT team_id, kickoff_utc, (result <> 'L') AS unbeaten,
           ROW_NUMBER() OVER (PARTITION BY team_id ORDER BY kickoff_utc) AS rn_all,
           ROW_NUMBER() OVER (PARTITION BY team_id, (result <> 'L') ORDER BY kickoff_utc) AS rn_state
    FROM v_team_match WHERE is_finished),
islands AS (
    SELECT team_id, rn_all - rn_state AS island, COUNT(*) AS streak,
           MIN(kickoff_utc)::date AS from_date, MAX(kickoff_utc)::date AS to_date
    FROM x WHERE unbeaten GROUP BY team_id, rn_all - rn_state),
best AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY team_id ORDER BY streak DESC, from_date) AS rk FROM islands)
SELECT dt.team_name, streak AS longest_unbeaten, from_date, to_date
FROM best JOIN dim_team dt USING (team_id) WHERE rk = 1 ORDER BY streak DESC LIMIT 20;

-- ---------------------------------------------------------------------
-- Q14. Rolling form: points in the last 5 matches per team (window frame)
-- ---------------------------------------------------------------------
SELECT dt.team_name, t.season_start_year, t.matchday, t.kickoff_utc::date AS match_date, t.points,
       SUM(t.points) OVER (PARTITION BY t.team_id ORDER BY t.kickoff_utc
                           ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) AS form_last_5
FROM v_team_match t JOIN dim_team dt USING (team_id)
WHERE t.is_finished AND t.team_id = (SELECT team_id FROM dim_team ORDER BY team_id LIMIT 1)
ORDER BY t.kickoff_utc;

-- ---------------------------------------------------------------------
-- Q15. Promoted teams: first bl1 season points vs Elo before promotion
--      (Elo = rating after the team's last bl2 match of the previous season)
-- ---------------------------------------------------------------------
WITH seasons AS (SELECT DISTINCT league_shortcut, season_start_year, team_id FROM v_team_match),
promoted AS (
    SELECT b1.season_start_year, b1.team_id FROM seasons b1
    WHERE b1.league_shortcut = 'bl1'
      AND EXISTS (SELECT 1 FROM seasons b2 WHERE b2.team_id = b1.team_id AND b2.league_shortcut = 'bl2'
                  AND b2.season_start_year = b1.season_start_year - 1)
      AND NOT EXISTS (SELECT 1 FROM seasons x WHERE x.team_id = b1.team_id AND x.league_shortcut = 'bl1'
                      AND x.season_start_year = b1.season_start_year - 1)),
pts AS (
    SELECT season_start_year, team_id, SUM(points) AS bl1_points
    FROM v_team_match WHERE league_shortcut = 'bl1' AND is_finished GROUP BY 1, 2),
elo_prev AS (
    SELECT DISTINCT ON (p.season_start_year, p.team_id) p.season_start_year, p.team_id,
           e.rating_after AS elo_before_promotion
    FROM promoted p
    JOIN v_team_match t ON t.team_id = p.team_id AND t.season_start_year = p.season_start_year - 1
                       AND t.league_shortcut = 'bl2'
    JOIN elo_rating e ON e.team_id = t.team_id AND e.match_id = t.match_id
    ORDER BY p.season_start_year, p.team_id, t.kickoff_utc DESC)
SELECT pr.season_start_year, dt.team_name, ep.elo_before_promotion, pts.bl1_points
FROM promoted pr JOIN dim_team dt USING (team_id)
LEFT JOIN elo_prev ep USING (season_start_year, team_id)
LEFT JOIN pts USING (season_start_year, team_id)
ORDER BY pr.season_start_year, pts.bl1_points DESC;

-- Q15b. Correlation of the two columns above
WITH seasons AS (SELECT DISTINCT league_shortcut, season_start_year, team_id FROM v_team_match),
promoted AS (
    SELECT b1.season_start_year, b1.team_id FROM seasons b1
    WHERE b1.league_shortcut = 'bl1'
      AND EXISTS (SELECT 1 FROM seasons b2 WHERE b2.team_id = b1.team_id AND b2.league_shortcut = 'bl2'
                  AND b2.season_start_year = b1.season_start_year - 1)
      AND NOT EXISTS (SELECT 1 FROM seasons x WHERE x.team_id = b1.team_id AND x.league_shortcut = 'bl1'
                      AND x.season_start_year = b1.season_start_year - 1)),
pts AS (
    SELECT season_start_year, team_id, SUM(points) AS bl1_points
    FROM v_team_match WHERE league_shortcut = 'bl1' AND is_finished GROUP BY 1, 2),
elo_prev AS (
    SELECT DISTINCT ON (p.season_start_year, p.team_id) p.season_start_year, p.team_id,
           e.rating_after AS elo_before_promotion
    FROM promoted p
    JOIN v_team_match t ON t.team_id = p.team_id AND t.season_start_year = p.season_start_year - 1
                       AND t.league_shortcut = 'bl2'
    JOIN elo_rating e ON e.team_id = t.team_id AND e.match_id = t.match_id
    ORDER BY p.season_start_year, p.team_id, t.kickoff_utc DESC)
SELECT COUNT(*) AS promoted_teams,
       ROUND(CORR(ep.elo_before_promotion, pts.bl1_points)::numeric, 3) AS corr_elo_vs_points
FROM promoted pr LEFT JOIN elo_prev ep USING (season_start_year, team_id)
LEFT JOIN pts USING (season_start_year, team_id);

-- ---------------------------------------------------------------------
-- Q16. Top 10 highest Elo ratings ever reached, with date
-- ---------------------------------------------------------------------
SELECT dt.team_name, e.rating_after AS elo, m.kickoff_utc::date AS reached_on, m.league_shortcut,
       m.season_start_year, m.matchday
FROM elo_rating e JOIN fact_match m USING (match_id) JOIN dim_team dt USING (team_id)
ORDER BY e.rating_after DESC LIMIT 10;

-- ---------------------------------------------------------------------
-- Q17. Test seasons: share of matches where the Elo favourite won
--      favourite = side with the higher rating (home side gets the fitted home bonus)
-- ---------------------------------------------------------------------
WITH hb AS (SELECT param_value AS home_bonus FROM model_params WHERE param_name = 'home_bonus'),
tp AS (SELECT param_value AS first_test FROM model_params WHERE param_name = 'test_first_season'),
x AS (
    SELECT m.league_shortcut, m.season_start_year, m.home_goals_ft, m.away_goals_ft,
           (eh.rating_before + hb.home_bonus >= ea.rating_before) AS home_is_favourite
    FROM fact_match m
    JOIN elo_rating eh ON eh.match_id = m.match_id AND eh.team_id = m.home_team_id
    JOIN elo_rating ea ON ea.match_id = m.match_id AND ea.team_id = m.away_team_id
    CROSS JOIN hb CROSS JOIN tp
    WHERE m.is_finished AND m.season_start_year >= tp.first_test)
SELECT league_shortcut, COUNT(*) AS matches,
       ROUND(100.0 * AVG(((home_is_favourite AND home_goals_ft > away_goals_ft)
                        OR (NOT home_is_favourite AND away_goals_ft > home_goals_ft))::int), 1) AS favourite_won_pct,
       ROUND(100.0 * AVG((home_goals_ft = away_goals_ft)::int), 1) AS draw_pct,
       ROUND(100.0 * AVG(((home_is_favourite AND home_goals_ft < away_goals_ft)
                        OR (NOT home_is_favourite AND away_goals_ft < home_goals_ft))::int), 1) AS underdog_won_pct
FROM x GROUP BY league_shortcut ORDER BY league_shortcut;

-- ---------------------------------------------------------------------
-- Q18. EXPLAIN ANALYZE on query 14 (before/after) -> see 04_explain_analyze.sql
--      and `python scripts/explain_timing.py`
-- ---------------------------------------------------------------------
