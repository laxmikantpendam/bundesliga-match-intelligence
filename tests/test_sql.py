"""A SQL result checked against a value calculated by hand (SQLite = portable SQL)."""
import pandas as pd
from sqlalchemy import create_engine, text

from src.queries import STANDINGS_SQL


def test_standings_sql_matches_hand_calculation():
    """
    Season 2024, bl1, 4 teams (A=1, B=2, C=3, D=4):
      md1: A 2-0 B   C 1-1 D
      md2: A 0-1 C   B 3-3 D
    Hand-calculated table after matchday 2:
      A: 3 pts (W,L)  GF 2 GA 1 GD +1
      C: 4 pts (D,W)  GF 2 GA 1 GD +1
      D: 2 pts (D,D)  GF 4 GA 4 GD  0
      B: 1 pt  (L,D)  GF 3 GA 5 GD -2
    Ranking: C (4), A (3), D (2), B (1).  After matchday 1 only: A first with 3.
    """
    engine = create_engine("sqlite://")
    pd.DataFrame([
        (1, "bl1", 2024, 1, 1, 2, 2, 0, 1),
        (2, "bl1", 2024, 1, 3, 4, 1, 1, 1),
        (3, "bl1", 2024, 2, 1, 3, 0, 1, 1),
        (4, "bl1", 2024, 2, 2, 4, 3, 3, 1),
        (5, "bl1", 2024, 3, 1, 4, None, None, 0),          # not finished: must be ignored
    ], columns=["match_id", "league_shortcut", "season_start_year", "matchday", "home_team_id",
                "away_team_id", "home_goals_ft", "away_goals_ft", "is_finished"]
    ).to_sql("fact_match", engine, index=False)
    with engine.connect() as conn:
        t2 = pd.read_sql(text(STANDINGS_SQL), conn, params={"league": "bl1", "season": 2024, "md": 2})
        t1 = pd.read_sql(text(STANDINGS_SQL), conn, params={"league": "bl1", "season": 2024, "md": 1})
    assert t2.team_id.tolist() == [3, 1, 4, 2]
    assert t2.points.tolist() == [4, 3, 2, 1]
    assert t2.goal_diff.tolist() == [1, 1, 0, -2]
    assert t1.iloc[0].team_id == 1 and t1.iloc[0].points == 3
