"""Model marts: Elo ratings, predictions, parameters and season simulations in SQL."""
import logging
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src import config
from src.db import upsert
from src.model.backtest import baseline_rates
from src.model.elo import EloParams, run_elo
from src.model.fit import fit_elo, fit_goal_model, split_train_test
from src.model.simulate import simulate_matchday

log = logging.getLogger(__name__)

MATCH_SQL = """SELECT match_id, league_shortcut, season_start_year, matchday, kickoff_utc,
       home_team_id, away_team_id, home_goals_ft, away_goals_ft, is_finished
FROM fact_match"""


def read_matches(engine: Engine) -> pd.DataFrame:
    with engine.connect() as conn:
        df = pd.read_sql(text(MATCH_SQL), conn)
    for c in ["home_goals_ft", "away_goals_ft"]:
        df[c] = pd.to_numeric(df[c])
    df["kickoff_utc"] = pd.to_datetime(df["kickoff_utc"], utc=True)
    return df


def finished_with_score(matches: pd.DataFrame) -> pd.DataFrame:
    ok = matches["is_finished"] & matches["home_goals_ft"].notna() & matches["away_goals_ft"].notna()
    return matches[ok].copy()


def read_params(engine: Engine) -> dict:
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT param_name, param_value FROM model_params")).fetchall()
    return {r[0]: float(r[1]) for r in rows}


def save_params(engine: Engine, params: dict, notes: dict) -> None:
    rows = [{"param_name": k, "param_value": float(v), "note": notes.get(k),
             "fitted_at": datetime.now(timezone.utc)} for k, v in params.items()]
    upsert(engine, pd.DataFrame(rows), "model_params", ["param_name"])


def update_elo(engine: Engine, refit: bool = False) -> dict:
    """Fit parameters on 2010-2018 (only when asked or missing), then rebuild all ratings."""
    matches = finished_with_score(read_matches(engine))
    if matches.empty:
        return {"elo_rows": 0, "predictions": 0, "refit": False}
    params = read_params(engine)
    needs_fit = refit or not {"k", "home_bonus", "draw_theta", "goal_beta"} <= set(params)
    if needs_fit:
        train, _ = split_train_test(matches)
        best, grid = fit_elo(train)
        _, train_pred, _ = run_elo(train, best)
        train_pred = train_pred.merge(train[["match_id", "home_goals_ft", "away_goals_ft"]],
                                      on="match_id")
        goal = fit_goal_model(train_pred, best.home_bonus)
        params = {"k": best.k, "home_bonus": best.home_bonus, "draw_theta": best.draw_theta,
                  "goal_beta": goal["goal_beta"], "goal_a_home": goal["goal_a_home"],
                  "goal_a_away": goal["goal_a_away"], "start_rating": best.start_rating,
                  "train_last_season": config.TRAIN_LAST_SEASON,
                  "test_first_season": config.TEST_FIRST_SEASON,
                  "best_train_brier": float(grid.iloc[0]["brier_train"])}
        save_params(engine, params, {
            "k": "Elo K factor, fitted on train seasons only",
            "home_bonus": "Home advantage in rating points, fitted on train seasons only",
            "draw_theta": "Draw band of the ordered-logit conversion",
            "goal_beta": "Poisson goal model slope per 400 rating points"})
        grid.head(50).to_csv(config.DOCS_DIR / "elo_grid_search_top50.csv", index=False)

    ep = EloParams(k=params["k"], home_bonus=params["home_bonus"], draw_theta=params["draw_theta"])
    elo_df, pred_df, _ = run_elo(matches, ep)

    train, _ = split_train_test(matches)
    base = baseline_rates(train)
    pred = pred_df.merge(matches[["match_id", "league_shortcut", "season_start_year"]],
                         on="match_id")
    pred["is_test"] = pred["season_start_year"] >= config.TEST_FIRST_SEASON
    for i, col in enumerate(["b_home", "b_draw", "b_away"]):
        pred[col] = pred["league_shortcut"].map(lambda lg: base[lg][i])
    pred = pred[["match_id", "league_shortcut", "season_start_year", "is_test", "p_home",
                 "p_draw", "p_away", "b_home", "b_draw", "b_away"]]
    elo_out = elo_df.round({"rating_before": 2, "rating_after": 2, "k_factor": 2})
    n1 = upsert(engine, elo_out, "elo_rating", ["team_id", "match_id"])
    n2 = upsert(engine, pred, "model_predictions", ["match_id"])
    return {"elo_rows": n1, "predictions": n2, "refit": needs_fit}


def read_elo(engine: Engine) -> pd.DataFrame:
    with engine.connect() as conn:
        df = pd.read_sql(text("SELECT team_id, match_id, rating_before, rating_after "
                              "FROM elo_rating"), conn)
    return df.astype({"rating_before": float, "rating_after": float})


def run_simulations(engine: Engine, scope: str = "latest", n_sims: int = config.N_SIMS) -> int:
    """Simulate every matchday of the chosen seasons and store results in sim_results.

    scope: 'latest' (latest season of each league), 'all', or a season like '2024'.
    """
    matches = read_matches(engine)
    elo = read_elo(engine)
    params = read_params(engine)
    if matches.empty or elo.empty or "goal_beta" not in params:
        return 0
    total = 0
    for league in config.LEAGUES:
        ml = matches[matches["league_shortcut"] == league]
        seasons = sorted(ml["season_start_year"].unique())
        if scope == "latest":
            seasons = seasons[-1:]
        elif scope != "all":
            seasons = [s for s in seasons if s == int(scope)]
        for season in seasons:
            ms = ml[ml["season_start_year"] == season]
            done = ms[ms["is_finished"]]
            if done.empty:
                continue
            frames = [simulate_matchday(matches, elo, params, league, int(season), int(md),
                                        n_sims, seed=int(season) * 100 + int(md))
                      for md in range(1, int(done["matchday"].max()) + 1)]
            total += upsert(engine, pd.concat(frames, ignore_index=True), "sim_results",
                            ["league_shortcut", "season_start_year", "as_of_matchday", "team_id"])
    return total
