"""Data-quality rules. Every rule is one SQL query that returns the number of FAILING rows.

stage 'core'  : checked after loading raw data; an ERROR failure stops the mart refresh.
stage 'marts' : checked after Elo and simulations were written.
"""
from dataclasses import dataclass

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

COMPLETE = """(SELECT league_shortcut, season_start_year FROM fact_match
               GROUP BY 1, 2 HAVING BOOL_AND(is_finished) AND COUNT(*) = 306)"""


@dataclass(frozen=True)
class Rule:
    name: str
    table: str
    severity: str   # ERROR or WARN
    sql: str
    stage: str = "core"


RULES = [
    Rule("finished_season_has_306_matches", "fact_match", "ERROR",
         """SELECT COUNT(*) FROM (SELECT 1 FROM fact_match GROUP BY league_shortcut, season_start_year
            HAVING BOOL_AND(is_finished) AND COUNT(*) <> 306) x"""),
    Rule("complete_season_has_18_teams", "fact_match", "ERROR",
         f"""SELECT COUNT(*) FROM (SELECT t.league_shortcut, t.season_start_year FROM v_team_match t
             JOIN {COMPLETE} c USING (league_shortcut, season_start_year)
             GROUP BY 1, 2 HAVING COUNT(DISTINCT t.team_id) <> 18) x"""),
    Rule("every_team_plays_34_matches_in_complete_season", "fact_match", "ERROR",
         f"""SELECT COUNT(*) FROM (SELECT 1 FROM v_team_match t
             JOIN {COMPLETE} c USING (league_shortcut, season_start_year)
             GROUP BY t.league_shortcut, t.season_start_year, t.team_id HAVING COUNT(*) <> 34) x"""),
    Rule("home_team_differs_from_away_team", "fact_match", "ERROR",
         "SELECT COUNT(*) FROM fact_match WHERE home_team_id = away_team_id"),
    Rule("no_negative_scores", "fact_match", "ERROR",
         """SELECT COUNT(*) FROM fact_match WHERE home_goals_ft < 0 OR away_goals_ft < 0
            OR home_goals_ht < 0 OR away_goals_ht < 0"""),
    Rule("kickoff_inside_season_window", "fact_match", "ERROR",
         """SELECT COUNT(*) FROM fact_match WHERE kickoff_utc < make_date(season_start_year, 7, 1)::timestamptz
            OR kickoff_utc >= make_date(season_start_year + 1, 9, 1)::timestamptz"""),
    Rule("matchday_between_1_and_34", "fact_match", "ERROR",
         "SELECT COUNT(*) FROM fact_match WHERE matchday NOT BETWEEN 1 AND 34"),
    Rule("finished_match_has_full_time_score", "fact_match", "ERROR",
         """SELECT COUNT(*) FROM fact_match WHERE is_finished
            AND (home_goals_ft IS NULL OR away_goals_ft IS NULL)"""),
    Rule("no_duplicate_fixtures", "fact_match", "ERROR",
         """SELECT COUNT(*) FROM (SELECT 1 FROM fact_match GROUP BY league_shortcut,
            season_start_year, home_team_id, away_team_id HAVING COUNT(*) > 1) x"""),
    Rule("attendance_not_negative", "fact_match", "ERROR",
         "SELECT COUNT(*) FROM fact_match WHERE attendance < 0"),
    Rule("goal_match_id_exists_in_fact_match", "fact_goal", "ERROR",
         """SELECT COUNT(*) FROM fact_goal g LEFT JOIN fact_match m USING (match_id)
            WHERE m.match_id IS NULL"""),
    Rule("points_diff_zero_or_documented", "table_validation", "WARN",
         "SELECT COUNT(*) FROM table_validation WHERE points_diff <> 0 AND NOT reason_documented"),
    Rule("goal_rows_equal_full_time_goals", "fact_goal", "WARN",
         """SELECT COUNT(*) FROM fact_match m LEFT JOIN (SELECT match_id, COUNT(*) AS n
            FROM fact_goal GROUP BY match_id) g USING (match_id)
            WHERE m.is_finished AND COALESCE(g.n, 0) <> m.home_goals_ft + m.away_goals_ft"""),
    Rule("last_goal_equals_final_score", "fact_goal", "WARN",
         """SELECT COUNT(*) FROM fact_match m JOIN LATERAL (SELECT score_home_after, score_away_after
            FROM fact_goal g WHERE g.match_id = m.match_id ORDER BY minute DESC NULLS LAST, goal_id DESC
            LIMIT 1) lg ON TRUE WHERE m.is_finished AND (lg.score_home_after <> m.home_goals_ft
            OR lg.score_away_after <> m.away_goals_ft)"""),
    Rule("old_matches_are_finished", "fact_match", "WARN",
         "SELECT COUNT(*) FROM fact_match WHERE kickoff_utc < now() - INTERVAL '3 days' AND NOT is_finished"),
    # ---- marts ----
    Rule("elo_not_null_and_between_1000_and_2200", "elo_rating", "ERROR",
         """SELECT COUNT(*) FROM elo_rating WHERE rating_before IS NULL OR rating_after IS NULL
            OR rating_before NOT BETWEEN 1000 AND 2200 OR rating_after NOT BETWEEN 1000 AND 2200""",
         "marts"),
    Rule("elo_has_two_rows_per_finished_match", "elo_rating", "ERROR",
         """SELECT COUNT(*) FROM fact_match m LEFT JOIN (SELECT match_id, COUNT(*) AS n FROM elo_rating
            GROUP BY match_id) e USING (match_id) WHERE m.is_finished AND COALESCE(e.n, 0) <> 2""",
         "marts"),
    Rule("sim_p_title_sums_to_one", "sim_results", "ERROR",
         """SELECT COUNT(*) FROM (SELECT 1 FROM sim_results GROUP BY league_shortcut,
            season_start_year, as_of_matchday HAVING ABS(SUM(p_title) - 1) > 0.001) x""", "marts"),
    Rule("sim_p_top4_sums_to_four", "sim_results", "WARN",
         """SELECT COUNT(*) FROM (SELECT 1 FROM sim_results GROUP BY league_shortcut,
            season_start_year, as_of_matchday HAVING ABS(SUM(p_top4) - 4) > 0.004) x""", "marts"),
    Rule("sim_p_relegation_sums_to_three", "sim_results", "WARN",
         """SELECT COUNT(*) FROM (SELECT 1 FROM sim_results GROUP BY league_shortcut,
            season_start_year, as_of_matchday HAVING ABS(SUM(p_relegation) - 3) > 0.003) x""", "marts"),
]


def run_rules(engine: Engine, run_id: int, stage: str) -> pd.DataFrame:
    """Run all rules of one stage, store pass/fail in dq_results, return the results."""
    out = []
    for rule in (r for r in RULES if r.stage == stage):
        try:
            with engine.connect() as conn:
                failed = int(conn.execute(text(rule.sql)).scalar() or 0)
        except Exception as exc:  # a broken rule must be visible, not silent
            failed = -1
            print(f"DQ rule crashed: {rule.name}: {exc}")
        out.append({"run_id": run_id, "rule_name": rule.name, "table_name": rule.table,
                    "severity": rule.severity, "passed": failed == 0,
                    "failed_rows": max(failed, 0)})
    df = pd.DataFrame(out)
    if not df.empty:
        with engine.begin() as conn:
            conn.execute(text("""INSERT INTO dq_results (run_id, rule_name, table_name, severity,
                                 passed, failed_rows) VALUES (:run_id, :rule_name, :table_name,
                                 :severity, :passed, :failed_rows)"""), out)
    return df


def has_blocking_failure(results: pd.DataFrame) -> bool:
    """True when at least one ERROR rule failed."""
    return bool(len(results) and ((results["severity"] == "ERROR") & (~results["passed"])).any())
