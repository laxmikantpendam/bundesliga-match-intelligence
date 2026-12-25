"""Monte Carlo season simulation (fully vectorised with numpy).

For one league-season and a matchday we simulate every remaining fixture n_sims times
with Poisson goals (means from the Elo model), build the final tables and count how often
each team finishes first, in the top 4 and in the bottom 3.
"""
from datetime import datetime, timezone

import numpy as np
import pandas as pd


def goal_means(r_home, r_away, params: dict) -> tuple:
    """Expected goals (home, away) from Elo ratings and the fitted goal model."""
    x = (np.asarray(r_home, float) - np.asarray(r_away, float) + params["home_bonus"]) / 400.0
    lam_h = np.exp(params["goal_a_home"] + params["goal_beta"] * x)
    lam_a = np.exp(params["goal_a_away"] - params["goal_beta"] * x)
    return lam_h, lam_a


def simulate_table(teams: list, played: pd.DataFrame, remaining: pd.DataFrame,
                   ratings: dict, params: dict, n_sims: int = 10_000, seed: int = 42) -> dict:
    """Return rank matrix and points for each simulation.

    played    : home_team_id, away_team_id, home_goals_ft, away_goals_ft
    remaining : home_team_id, away_team_id
    ratings   : team_id -> Elo rating as of the chosen matchday
    """
    rng = np.random.default_rng(seed)
    n_teams = len(teams)
    pos = {t: i for i, t in enumerate(teams)}
    pts0, gf0, ga0 = np.zeros(n_teams), np.zeros(n_teams), np.zeros(n_teams)
    for r in played.itertuples(index=False):
        h, a = pos[r.home_team_id], pos[r.away_team_id]
        gh, ga = r.home_goals_ft, r.away_goals_ft
        gf0[h] += gh; ga0[h] += ga; gf0[a] += ga; ga0[a] += gh
        if gh > ga:
            pts0[h] += 3
        elif gh == ga:
            pts0[h] += 1; pts0[a] += 1
        else:
            pts0[a] += 3

    points = np.tile(pts0, (n_sims, 1))
    gf = np.tile(gf0, (n_sims, 1))
    ga_ = np.tile(ga0, (n_sims, 1))
    if len(remaining):
        h_idx = remaining["home_team_id"].map(pos).to_numpy()
        a_idx = remaining["away_team_id"].map(pos).to_numpy()
        lam_h, lam_a = goal_means([ratings[t] for t in remaining["home_team_id"]],
                                  [ratings[t] for t in remaining["away_team_id"]], params)
        n_fix = len(remaining)
        goals_h = rng.poisson(lam_h, size=(n_sims, n_fix))       # one call, no Python loop
        goals_a = rng.poisson(lam_a, size=(n_sims, n_fix))
        pts_h = np.where(goals_h > goals_a, 3, np.where(goals_h == goals_a, 1, 0))
        pts_a = np.where(goals_a > goals_h, 3, np.where(goals_h == goals_a, 1, 0))
        home_oh = np.zeros((n_fix, n_teams)); home_oh[np.arange(n_fix), h_idx] = 1
        away_oh = np.zeros((n_fix, n_teams)); away_oh[np.arange(n_fix), a_idx] = 1
        points += pts_h @ home_oh + pts_a @ away_oh
        gf += goals_h @ home_oh + goals_a @ away_oh
        ga_ += goals_a @ home_oh + goals_h @ away_oh

    # Rank by points, goal difference, goals scored; a tiny random number breaks exact ties.
    key = points * 1e7 + (gf - ga_ + 1000) * 1e3 + gf + rng.random(points.shape) * 0.5
    order = np.argsort(-key, axis=1)
    rank = np.empty_like(order)
    rows = np.arange(n_sims)[:, None]
    rank[rows, order] = np.arange(n_teams)[None, :]
    return {"rank": rank, "points": points}


def summarise(teams: list, sim: dict, league: str, season: int, matchday: int,
              n_sims: int, relegation_slots: int = 3, top_slots: int = 4) -> pd.DataFrame:
    rank, points = sim["rank"], sim["points"]
    n_teams = len(teams)
    return pd.DataFrame({
        "league_shortcut": league, "season_start_year": season, "as_of_matchday": matchday,
        "team_id": teams,
        "expected_points": points.mean(axis=0).round(1),
        "p_title": (rank == 0).mean(axis=0).round(4),
        "p_top4": (rank < top_slots).mean(axis=0).round(4),
        "p_relegation": (rank >= n_teams - relegation_slots).mean(axis=0).round(4),
        "n_sims": n_sims, "run_at": datetime.now(timezone.utc)})


def simulate_matchday(matches: pd.DataFrame, elo: pd.DataFrame, params: dict, league: str,
                      season: int, matchday: int, n_sims: int = 10_000, seed: int = 42):
    """Simulate one league-season as of `matchday`.

    played    = finished matches with matchday <= as_of
    remaining = every other fixture of the season
    ratings   = rating_after of each team's last played match (before first match: 1500)
    """
    ms = matches[(matches["league_shortcut"] == league) & (matches["season_start_year"] == season)]
    teams = sorted(set(ms["home_team_id"]) | set(ms["away_team_id"]))
    played_mask = ms["is_finished"] & (ms["matchday"] <= matchday)
    played, remaining = ms[played_mask], ms[~played_mask]
    last = (elo.merge(played[["match_id", "kickoff_utc"]], on="match_id")
               .sort_values("kickoff_utc").groupby("team_id")["rating_after"].last())
    season_elo = elo.merge(ms[["match_id", "kickoff_utc"]], on="match_id").sort_values("kickoff_utc")
    first_before = season_elo.groupby("team_id")["rating_before"].first()   # before 1st match
    ratings = {t: float(last.get(t, first_before.get(t, params.get("start_rating", 1500.0))))
               for t in teams}
    sim = simulate_table(teams, played, remaining, ratings, params, n_sims, seed)
    return summarise(teams, sim, league, season, matchday, n_sims)
