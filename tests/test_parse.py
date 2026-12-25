"""Parser and cleaning-function tests (no database needed)."""
import pandas as pd

from src.transform.parse import (clean_league_name, parse_matches, parse_table, pick_result)


def make_match(**over):
    base = {
        "matchID": 1, "matchDateTimeUTC": "2024-08-23T18:30:00Z", "leagueName": "1. Bundesliga 2024/2025",
        "group": {"groupOrderID": 1},
        "team1": {"teamId": 10, "teamName": "A", "shortName": "A", "teamIconUrl": "u"},
        "team2": {"teamId": 20, "teamName": "B", "shortName": "B", "teamIconUrl": "u"},
        "lastUpdateDateTime": "2024-08-23T20:30:00", "matchIsFinished": True,
        "matchResults": [
            {"resultName": "Halbzeit", "pointsTeam1": 1, "pointsTeam2": 0, "resultTypeID": 1},
            {"resultName": "Endergebnis", "pointsTeam1": 2, "pointsTeam2": 1, "resultTypeID": 2}],
        "goals": [{"goalID": 7, "scoreTeam1": 1, "scoreTeam2": 0, "matchMinute": 12,
                   "goalGetterID": 99, "goalGetterName": "X", "isPenalty": True,
                   "isOwnGoal": False, "isOvertime": False}],
        "location": {"locationID": 5, "locationCity": "C", "locationStadium": "S"},
        "numberOfViewers": 50000}
    base.update(over)
    return base


def test_pick_result_by_type_id():
    res = make_match()["matchResults"]
    assert pick_result(res, 2, ("endergebnis",)) == (2, 1)
    assert pick_result(res, 1, ("halbzeit",)) == (1, 0)


def test_pick_result_returns_none_when_missing():
    assert pick_result([], 1, ("halbzeit",)) is None
    assert pick_result(None, 2, ("endergebnis",)) is None


def test_parse_match_basic_fields():
    out = parse_matches([make_match()], "bl1", 2024)
    m = out["matches"].iloc[0]
    assert (m.home_goals_ft, m.away_goals_ft, m.home_goals_ht, m.away_goals_ht) == (2, 1, 1, 0)
    assert m.matchday == 1 and m.venue_id == 5 and m.attendance == 50000
    assert str(out["matches"]["kickoff_utc"].dt.tz) == "UTC"


def test_missing_halftime_does_not_drop_match():
    m = make_match(matchResults=[{"resultName": "Endergebnis", "pointsTeam1": 0,
                                  "pointsTeam2": 0, "resultTypeID": 2}])
    out = parse_matches([m], "bl1", 2024)["matches"]
    assert len(out) == 1 and pd.isna(out.iloc[0].home_goals_ht) and out.iloc[0].home_goals_ft == 0


def test_unfinished_match_has_no_full_time_score():
    m = make_match(matchIsFinished=False)
    row = parse_matches([m], "bl1", 2024)["matches"].iloc[0]
    assert not row.is_finished and pd.isna(row.home_goals_ft)


def test_missing_location_and_attendance_become_null():
    m = make_match(location=None, numberOfViewers=None)
    out = parse_matches([m], "bl1", 2024)
    row = out["matches"].iloc[0]
    assert pd.isna(row.venue_id) and pd.isna(row.attendance) and out["venues"].empty


def test_parse_goals_flags_and_scores():
    g = parse_matches([make_match()], "bl1", 2024)["goals"].iloc[0]
    assert g.goal_id == 7 and g.minute == 12 and bool(g.is_penalty) and not g.is_own_goal
    assert (g.score_home_after, g.score_away_after) == (1, 0)


def test_clean_league_name_strips_season():
    assert clean_league_name("1. Bundesliga 2024/2025") == "1. Bundesliga"
    assert clean_league_name("2. Bundesliga 2010/11") == "2. Bundesliga"


def test_parse_table_reads_official_points():
    raw = [{"teamInfoId": 10, "points": 71, "matches": 34, "goalDiff": 30},
           {"teamInfoId": 20, "points": None}]
    df = parse_table(raw, "bl1", 2024)
    assert len(df) == 1 and df.iloc[0].official_points == 71 and df.iloc[0].team_id == 10
