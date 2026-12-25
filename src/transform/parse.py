"""Transform layer: flatten OpenLigaDB JSON into tidy DataFrames.

Result types (always verify with scripts/inspect_match.py on real data):
    resultTypeID 1  = "Halbzeit"    (half-time)
    resultTypeID 2  = "Endergebnis" (final, after 90 minutes)
We look at resultTypeID first and at resultName second. We never guess.
"""
import re
from typing import Optional

import pandas as pd

HALFTIME_TYPE_ID = 1
FINAL_TYPE_ID = 2
HALFTIME_NAMES = ("halbzeit", "half")
FINAL_NAMES = ("endergebnis", "final", "full")

MATCH_COLS = ["match_id", "league_shortcut", "season_start_year", "matchday", "kickoff_utc",
              "home_team_id", "away_team_id", "home_goals_ht", "away_goals_ht",
              "home_goals_ft", "away_goals_ft", "is_finished", "attendance", "venue_id",
              "last_update_utc"]
GOAL_COLS = ["goal_id", "match_id", "minute", "scorer_id", "scorer_name", "score_home_after",
             "score_away_after", "is_penalty", "is_own_goal", "is_overtime"]
INT_MATCH_COLS = ["home_goals_ht", "away_goals_ht", "home_goals_ft", "away_goals_ft",
                  "attendance", "venue_id"]


def pick_result(results: Optional[list], type_id: int, names: tuple) -> Optional[tuple]:
    """Return (home, away) of one result type from matchResults, or None."""
    for res in results or []:
        name = str(res.get("resultName", "")).lower()
        if res.get("resultTypeID") == type_id or any(n in name for n in names):
            if res.get("pointsTeam1") is not None and res.get("pointsTeam2") is not None:
                return int(res["pointsTeam1"]), int(res["pointsTeam2"])
    return None


def clean_league_name(name: Optional[str]) -> Optional[str]:
    """'1. Fussball-Bundesliga 2024/2025' -> '1. Fussball-Bundesliga'."""
    if not name:
        return name
    return re.sub(r"\s*\d{4}\s*/\s*\d{2,4}\s*$", "", name).strip()


def parse_matches(raw: list, league: str, season: int) -> dict:
    """Flatten one season file into matches, goals, teams, venues DataFrames."""
    matches, goals, teams, venues = [], [], [], []
    league_name = None
    for m in raw or []:
        league_name = league_name or clean_league_name(m.get("leagueName"))
        kickoff = m.get("matchDateTimeUTC")
        if kickoff is None and m.get("matchDateTime"):
            kickoff = pd.Timestamp(m["matchDateTime"]).tz_localize(
                "Europe/Berlin", ambiguous=True).tz_convert("UTC").isoformat()
        finished = bool(m.get("matchIsFinished"))
        ht = pick_result(m.get("matchResults"), HALFTIME_TYPE_ID, HALFTIME_NAMES)
        ft = pick_result(m.get("matchResults"), FINAL_TYPE_ID, FINAL_NAMES) if finished else None
        loc = m.get("location") or {}
        venue_id = loc.get("locationID")
        for side in ("team1", "team2"):
            t = m.get(side) or {}
            if t.get("teamId") is not None:
                teams.append({"team_id": t["teamId"], "team_name": t.get("teamName"),
                              "short_name": t.get("shortName") or None,
                              "icon_url": t.get("teamIconUrl") or None,
                              "season_start_year": season})
        if venue_id is not None:
            venues.append({"venue_id": venue_id, "city": loc.get("locationCity"),
                           "stadium": loc.get("locationStadium")})
        matches.append({
            "match_id": m["matchID"], "league_shortcut": league, "season_start_year": season,
            "matchday": (m.get("group") or {}).get("groupOrderID"), "kickoff_utc": kickoff,
            "home_team_id": m["team1"]["teamId"], "away_team_id": m["team2"]["teamId"],
            "home_goals_ht": ht[0] if ht else None, "away_goals_ht": ht[1] if ht else None,
            "home_goals_ft": ft[0] if ft else None, "away_goals_ft": ft[1] if ft else None,
            "is_finished": finished, "attendance": m.get("numberOfViewers"),
            "venue_id": venue_id, "last_update_utc": m.get("lastUpdateDateTime"),
        })
        for g in m.get("goals") or []:
            goals.append({
                "goal_id": g["goalID"], "match_id": m["matchID"], "minute": g.get("matchMinute"),
                "scorer_id": g.get("goalGetterID"), "scorer_name": g.get("goalGetterName"),
                "score_home_after": g.get("scoreTeam1"), "score_away_after": g.get("scoreTeam2"),
                "is_penalty": bool(g.get("isPenalty")), "is_own_goal": bool(g.get("isOwnGoal")),
                "is_overtime": bool(g.get("isOvertime"))})

    df_m = pd.DataFrame(matches, columns=MATCH_COLS)
    if not df_m.empty:
        df_m["kickoff_utc"] = pd.to_datetime(df_m["kickoff_utc"], utc=True)
        df_m["last_update_utc"] = pd.to_datetime(df_m["last_update_utc"], utc=True, errors="coerce")
        for c in INT_MATCH_COLS + ["matchday"]:
            df_m[c] = pd.to_numeric(df_m[c], errors="coerce").astype("Int64")
        df_m = df_m.drop_duplicates("match_id", keep="last")
    df_g = pd.DataFrame(goals, columns=GOAL_COLS)
    if not df_g.empty:
        for c in ["minute", "scorer_id", "score_home_after", "score_away_after"]:
            df_g[c] = pd.to_numeric(df_g[c], errors="coerce").astype("Int64")
        df_g = df_g.dropna(subset=["score_home_after", "score_away_after"])
        df_g = df_g.drop_duplicates("goal_id", keep="last")
    df_t = pd.DataFrame(teams, columns=["team_id", "team_name", "short_name", "icon_url",
                                        "season_start_year"])
    df_v = pd.DataFrame(venues, columns=["venue_id", "city", "stadium"]).drop_duplicates(
        "venue_id", keep="last")
    return {"matches": df_m, "goals": df_g, "teams": df_t, "venues": df_v,
            "league_name": league_name}


def parse_table(raw: list, league: str, season: int) -> pd.DataFrame:
    """Flatten getbltable (official table = ground truth)."""
    rows = []
    for r in raw or []:
        team_id = r.get("teamInfoId", r.get("teamId"))
        if team_id is None:
            continue
        rows.append({"league_shortcut": league, "season_start_year": season,
                     "team_id": team_id, "official_points": r.get("points"),
                     "official_matches": r.get("matches"),
                     "official_goal_diff": r.get("goalDiff")})
    df = pd.DataFrame(rows, columns=["league_shortcut", "season_start_year", "team_id",
                                     "official_points", "official_matches", "official_goal_diff"])
    return df.dropna(subset=["official_points"])
