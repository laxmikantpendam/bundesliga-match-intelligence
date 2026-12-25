"""Elo rating model with goal-difference multiplier and a home-advantage bonus.

No data leakage: ratings are updated strictly in kickoff order and the rating used to
predict a match (`rating_before`) is stored BEFORE the match result is applied.
"""
import math
from dataclasses import dataclass, asdict
from typing import Optional

import numpy as np
import pandas as pd

SCALE = 400.0


@dataclass
class EloParams:
    k: float = 20.0               # base K factor
    home_bonus: float = 65.0      # rating points added to the home team
    draw_theta: float = 0.35      # draw band of the ordered-logit conversion
    start_rating: float = 1500.0

    def as_dict(self) -> dict:
        return asdict(self)


def expected_home(r_home: float, r_away: float, home_bonus: float) -> float:
    """Expected score of the home team (0..1) from the Elo formula."""
    return 1.0 / (1.0 + 10 ** (-(r_home - r_away + home_bonus) / SCALE))


def gd_multiplier(goal_diff: int) -> float:
    """World-football-Elo style goal-difference multiplier: 1, 1.5, (11+gd)/8."""
    gd = abs(int(goal_diff))
    if gd <= 1:
        return 1.0
    if gd == 2:
        return 1.5
    return (11 + gd) / 8.0


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


def outcome_probs(diff, draw_theta: float):
    """Ordered-logit conversion of an effective rating difference (home - away + bonus).

    P(home) = s(x - theta), P(away) = s(-x - theta), P(draw) = rest.   x = diff*ln10/400
    Works on floats and numpy arrays. Returns (p_home, p_draw, p_away).
    """
    x = np.asarray(diff, dtype=float) * math.log(10) / SCALE
    p_home = _sigmoid(x - draw_theta)
    p_away = _sigmoid(-x - draw_theta)
    return p_home, 1.0 - p_home - p_away, p_away


def run_elo(matches: pd.DataFrame, params: EloParams, initial: Optional[dict] = None):
    """Run Elo over finished matches in kickoff order.

    matches needs: match_id, league_shortcut, kickoff_utc, home_team_id, away_team_id,
                   home_goals_ft, away_goals_ft  (unfinished matches must be removed).
    A team seen for the first time starts at the average rating of its league
    (1500 when the league has no rated team yet).
    Returns (elo_rows, predictions, final_ratings).
    """
    ratings = dict(initial or {})
    league_of = {}
    df = matches.sort_values(["kickoff_utc", "match_id"])
    elo_rows, preds = [], []

    def start_rating(team, league):
        if team in ratings:
            return ratings[team]
        peers = [r for t, r in ratings.items() if league_of.get(t) == league]
        return float(np.mean(peers)) if peers else params.start_rating

    for row in df.itertuples(index=False):
        h, a, lg = int(row.home_team_id), int(row.away_team_id), row.league_shortcut
        r_h, r_a = start_rating(h, lg), start_rating(a, lg)
        ratings.setdefault(h, r_h)
        ratings.setdefault(a, r_a)
        league_of[h] = league_of[a] = lg

        diff = r_h - r_a + params.home_bonus
        p_h, p_d, p_a = outcome_probs(diff, params.draw_theta)
        preds.append((row.match_id, r_h, r_a, float(p_h), float(p_d), float(p_a)))

        gh, ga = int(row.home_goals_ft), int(row.away_goals_ft)
        score = 1.0 if gh > ga else 0.5 if gh == ga else 0.0
        e_h = expected_home(r_h, r_a, params.home_bonus)
        k_eff = params.k * gd_multiplier(gh - ga)
        delta = k_eff * (score - e_h)
        ratings[h], ratings[a] = r_h + delta, r_a - delta
        elo_rows.append((h, row.match_id, r_h, r_h + delta, k_eff))
        elo_rows.append((a, row.match_id, r_a, r_a - delta, k_eff))

    elo_df = pd.DataFrame(elo_rows, columns=["team_id", "match_id", "rating_before",
                                             "rating_after", "k_factor"])
    pred_df = pd.DataFrame(preds, columns=["match_id", "rating_home_before", "rating_away_before",
                                           "p_home", "p_draw", "p_away"])
    return elo_df, pred_df, ratings
