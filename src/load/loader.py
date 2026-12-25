"""Load layer: dimensions, matches (upsert) and goals (replace-as-a-set)."""
import logging
from typing import Optional

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src import config
from src.db import upsert
from src.transform.parse import MATCH_COLS, parse_matches

log = logging.getLogger(__name__)


def load_dim_league(engine: Engine, league_names: dict) -> int:
    rows = [{"league_shortcut": k, "league_name": league_names.get(k) or k.upper(), "tier": t}
            for k, t in config.LEAGUES.items()]
    return upsert(engine, pd.DataFrame(rows), "dim_league", ["league_shortcut"])


def load_dimensions(engine: Engine, teams: pd.DataFrame, venues: pd.DataFrame) -> int:
    """Teams keep their latest name: input is sorted by season, last row wins."""
    teams = teams.sort_values("season_start_year").drop_duplicates("team_id", keep="last")
    n = upsert(engine, teams.drop(columns="season_start_year"), "dim_team", ["team_id"])
    n += upsert(engine, venues, "dim_venue", ["venue_id"])
    return n


def changed_match_ids(engine: Engine, matches: pd.DataFrame, mode: str) -> pd.DataFrame:
    """Incremental mode: keep only new matches or matches whose lastUpdate/finished changed."""
    if mode == "full" or matches.empty:
        return matches
    with engine.connect() as conn:
        existing = pd.read_sql(text("SELECT match_id, last_update_utc, is_finished FROM fact_match"),
                               conn)
    merged = matches.merge(existing, on="match_id", how="left", suffixes=("", "_db"))
    new = merged["last_update_utc_db"].isna() & merged["is_finished_db"].isna()
    both_null = merged["last_update_utc"].isna() & merged["last_update_utc_db"].isna()
    upd = merged["last_update_utc"].ne(merged["last_update_utc_db"]) & ~both_null
    fin = merged["is_finished"].ne(merged["is_finished_db"])
    return matches[(new | upd | fin).to_numpy()]


def load_matches_and_goals(engine: Engine, matches: pd.DataFrame, goals: pd.DataFrame) -> dict:
    """Upsert matches; replace the goals of every touched match inside ONE transaction."""
    if matches.empty:
        return {"matches": 0, "goals": 0}
    n_matches = upsert(engine, matches[MATCH_COLS], "fact_match", ["match_id"])
    ids = [int(i) for i in matches["match_id"]]
    goals = goals[goals["match_id"].isin(ids)]
    with engine.begin() as conn:                     # delete + insert = atomic
        conn.execute(text("DELETE FROM fact_goal WHERE match_id = ANY(:ids)"), {"ids": ids})
        n_goals = upsert(engine, goals, "fact_goal", ["goal_id"], conn=conn)
    return {"matches": n_matches, "goals": n_goals}


def load_all(engine: Engine, parsed: list, mode: str = "full") -> dict:
    """`parsed` = list of dicts returned by parse_matches (one per league-season)."""
    teams = pd.concat([p["teams"] for p in parsed], ignore_index=True)
    venues = pd.concat([p["venues"] for p in parsed], ignore_index=True)
    names = {}
    for p, lg in ((p, p["matches"]["league_shortcut"].iloc[0]) for p in parsed
                  if not p["matches"].empty):
        names[lg] = p["league_name"] or names.get(lg)
    load_dim_league(engine, names)
    load_dimensions(engine, teams, venues)
    total = {"matches": 0, "goals": 0, "skipped_unchanged": 0}
    for p in parsed:
        m = changed_match_ids(engine, p["matches"], mode)
        total["skipped_unchanged"] += len(p["matches"]) - len(m)
        out = load_matches_and_goals(engine, m, p["goals"])
        total["matches"] += out["matches"]
        total["goals"] += out["goals"]
    return total
