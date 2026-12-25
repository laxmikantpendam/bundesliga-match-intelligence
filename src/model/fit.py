"""Fit Elo parameters (K, home bonus, draw band) and the goal model on TRAIN seasons only."""
import itertools
import numpy as np
import pandas as pd

from src import config
from src.model.backtest import brier_score, outcome_onehot
from src.model.elo import EloParams, outcome_probs, run_elo

K_GRID = [8, 12, 16, 20, 25, 30, 35, 40, 50]
HOME_GRID = [30, 40, 50, 60, 70, 80, 90, 100, 110]
THETA_GRID = [round(t, 2) for t in np.arange(0.15, 0.71, 0.05)]
BETA_GRID = [round(b, 3) for b in np.arange(0.05, 1.21, 0.01)]


def fit_elo(train: pd.DataFrame, burn_in_seasons: int = 1) -> tuple:
    """Grid-search K and home bonus (and the draw band) minimising Brier on training seasons.

    The first `burn_in_seasons` seasons only warm up the ratings and are not scored.
    Returns (EloParams, results DataFrame).
    """
    train = train.sort_values(["kickoff_utc", "match_id"])
    first = train["season_start_year"].min()
    y_all = outcome_onehot(train["home_goals_ft"], train["away_goals_ft"])
    scored = (train["season_start_year"] >= first + burn_in_seasons).to_numpy()
    order_ids = train["match_id"].to_numpy()
    results = []
    for k, home in itertools.product(K_GRID, HOME_GRID):
        _, pred, _ = run_elo(train, EloParams(k=k, home_bonus=home))
        pred = pred.set_index("match_id").loc[order_ids]
        diff = pred["rating_home_before"].to_numpy() - pred["rating_away_before"].to_numpy() + home
        for theta in THETA_GRID:
            ph, pd_, pa = outcome_probs(diff, theta)
            score = brier_score(np.column_stack([ph, pd_, pa])[scored], y_all[scored])
            results.append({"k": k, "home_bonus": home, "draw_theta": theta, "brier_train": score})
    res = pd.DataFrame(results).sort_values("brier_train").reset_index(drop=True)
    best = res.iloc[0]
    return EloParams(k=float(best.k), home_bonus=float(best.home_bonus),
                     draw_theta=float(best.draw_theta)), res


def fit_goal_model(train_preds: pd.DataFrame, home_bonus: float) -> dict:
    """Poisson goal model:  lambda_home = exp(a_h + beta*x),  lambda_away = exp(a_a - beta*x)
    with x = (rating diff + home bonus)/400.  For a fixed beta the Poisson MLE of the two
    intercepts is closed-form, so only beta needs a 1-D grid search.

    train_preds needs: rating_home_before, rating_away_before, home_goals_ft, away_goals_ft.
    """
    x = (train_preds["rating_home_before"] - train_preds["rating_away_before"]
         + home_bonus).to_numpy() / 400.0
    gh = train_preds["home_goals_ft"].to_numpy(float)
    ga = train_preds["away_goals_ft"].to_numpy(float)
    best = None
    for beta in BETA_GRID:
        a_h = np.log(gh.sum() / np.exp(beta * x).sum())
        a_a = np.log(ga.sum() / np.exp(-beta * x).sum())
        lam_h, lam_a = np.exp(a_h + beta * x), np.exp(a_a - beta * x)
        ll = float(np.sum(gh * np.log(lam_h) - lam_h) + np.sum(ga * np.log(lam_a) - lam_a))
        if best is None or ll > best["loglik"]:
            best = {"goal_beta": beta, "goal_a_home": float(a_h), "goal_a_away": float(a_a),
                    "loglik": ll}
    return best


def split_train_test(matches: pd.DataFrame) -> tuple:
    train = matches[matches["season_start_year"] <= config.TRAIN_LAST_SEASON]
    test = matches[matches["season_start_year"] >= config.TEST_FIRST_SEASON]
    return train, test
