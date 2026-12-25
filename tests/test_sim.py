"""Monte Carlo simulation tests."""
import numpy as np
import pandas as pd
import pytest

from src.model.simulate import goal_means, simulate_table, summarise

PARAMS = {"home_bonus": 60.0, "goal_beta": 0.5, "goal_a_home": 0.25, "goal_a_away": 0.05}


def fixtures(teams):
    return pd.DataFrame([{"home_team_id": h, "away_team_id": a}
                         for h in teams for a in teams if h != a])


def test_probabilities_sum_to_expected_totals():
    teams = list(range(1, 19))
    ratings = {t: 1500 + (t - 9) * 25 for t in teams}
    played = pd.DataFrame(columns=["home_team_id", "away_team_id", "home_goals_ft", "away_goals_ft"])
    sim = simulate_table(teams, played, fixtures(teams), ratings, PARAMS, n_sims=2000, seed=1)
    out = summarise(teams, sim, "bl1", 2024, 0, 2000)
    assert out.p_title.sum() == pytest.approx(1.0, abs=0.001)
    assert out.p_top4.sum() == pytest.approx(4.0, abs=0.004)
    assert out.p_relegation.sum() == pytest.approx(3.0, abs=0.003)
    assert out.loc[out.team_id == 18, "p_title"].iloc[0] > out.loc[out.team_id == 1, "p_title"].iloc[0]


def test_finished_season_gives_deterministic_table():
    teams = [1, 2, 3, 4]
    played = pd.DataFrame({"home_team_id": [1, 2], "away_team_id": [3, 4],
                           "home_goals_ft": [3, 1], "away_goals_ft": [0, 1]})
    ratings = {t: 1500.0 for t in teams}
    sim = simulate_table(teams, played, pd.DataFrame(columns=["home_team_id", "away_team_id"]),
                         ratings, PARAMS, n_sims=100, seed=3)
    out = summarise(teams, sim, "bl1", 2024, 1, 100, relegation_slots=1, top_slots=1)
    assert out.set_index("team_id").p_title.to_dict() == {1: 1.0, 2: 0.0, 3: 0.0, 4: 0.0}
    assert out.set_index("team_id").expected_points.to_dict() == {1: 3.0, 2: 1.0, 3: 0.0, 4: 1.0}


def test_stronger_team_gets_more_goals():
    lam_h, lam_a = goal_means([1700, 1500], [1500, 1700], PARAMS)
    assert lam_h[0] > lam_a[0] and lam_h[1] < lam_h[0]


def test_simulation_is_vectorised_and_fast():
    import time
    teams = list(range(1, 19))
    ratings = {t: 1500.0 for t in teams}
    t0 = time.time()
    simulate_table(teams, pd.DataFrame(columns=["home_team_id", "away_team_id", "home_goals_ft",
                                                "away_goals_ft"]),
                   fixtures(teams), ratings, PARAMS, n_sims=10_000)
    assert time.time() - t0 < 5
