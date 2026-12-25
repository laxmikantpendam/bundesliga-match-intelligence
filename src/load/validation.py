"""Rebuild every team's points from matches and compare with the official table."""
import logging

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src import config
from src.db import upsert

log = logging.getLogger(__name__)

COMPUTED_SQL = """
SELECT league_shortcut, season_start_year, team_id,
       SUM(points)        AS computed_points,
       COUNT(*)           AS computed_matches,
       SUM(gf - ga)       AS computed_goal_diff
FROM v_team_match
WHERE is_finished
GROUP BY league_shortcut, season_start_year, team_id
"""


def load_manual_reasons() -> pd.DataFrame:
    """docs/points_exceptions.csv: league_shortcut,season_start_year,team_id,reason"""
    path = config.DOCS_DIR / "points_exceptions.csv"
    if not path.exists():
        return pd.DataFrame(columns=["league_shortcut", "season_start_year", "team_id", "reason"])
    df = pd.read_csv(path, comment="#")
    return df.dropna(subset=["reason"]) if not df.empty else df


def auto_reason(row) -> str:
    """First-pass explanation; a human replaces it in docs/points_exceptions.csv."""
    if row.points_diff == 0:
        return None
    if row.computed_matches != row.official_matches:
        return (f"MISSING/EXTRA MATCHES: official table has {row.official_matches} matches, "
                f"we computed {row.computed_matches}")
    if row.computed_goal_diff != row.official_goal_diff:
        return "WRONG DATA: goal difference also differs (a result is wrong or missing)"
    return "POINTS DEDUCTION (same matches and goals, different points) - verify and document"


def build_validation(engine: Engine, official: pd.DataFrame) -> pd.DataFrame:
    with engine.connect() as conn:
        computed = pd.read_sql(text(COMPUTED_SQL), conn)
    df = official.merge(computed, on=["league_shortcut", "season_start_year", "team_id"],
                        how="left")
    for c in ["computed_points", "computed_matches", "computed_goal_diff"]:
        df[c] = df[c].fillna(0).astype(int)
    df["official_points"] = df["official_points"].astype(int)
    df["points_diff"] = df["computed_points"] - df["official_points"]
    df["reason"] = df.apply(auto_reason, axis=1)
    df["reason_documented"] = False
    manual = load_manual_reasons()
    if not manual.empty:
        key = ["league_shortcut", "season_start_year", "team_id"]
        df = df.merge(manual.rename(columns={"reason": "manual_reason"}), on=key, how="left")
        has = df["manual_reason"].notna()
        df.loc[has, "reason"] = df.loc[has, "manual_reason"]
        df.loc[has, "reason_documented"] = True
        df = df.drop(columns="manual_reason")
    for c in ["official_matches", "official_goal_diff"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("Int64")
    return df[["league_shortcut", "season_start_year", "team_id", "official_points",
               "computed_points", "points_diff", "official_matches", "computed_matches",
               "official_goal_diff", "computed_goal_diff", "reason", "reason_documented"]]


def load_validation(engine: Engine, official: pd.DataFrame) -> int:
    if official.empty:
        return 0
    df = build_validation(engine, official)
    return upsert(engine, df, "table_validation",
                  ["league_shortcut", "season_start_year", "team_id"])
