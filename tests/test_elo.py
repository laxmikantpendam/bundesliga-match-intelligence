"""Elo maths, probabilities, backtest metrics and the NO-LEAKAGE proof."""
import numpy as np
import pandas as pd
import pytest

from src.model.backtest import brier_score, calibration_table, outcome_onehot
from src.model.elo import EloParams, expected_home, gd_multiplier, outcome_probs, run_elo


def synthetic_matches(n_rounds=30, seed=1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    teams = [1, 2, 3, 4, 5, 6]
    rows, mid = [], 1
    kick = pd.Timestamp("2015-08-01", tz="UTC")
    for r in range(n_rounds):
        order = rng.permutation(teams)
        for i in range(0, 6, 2):
            rows.append({"match_id": mid, "league_shortcut": "bl1", "season_start_year": 2015,
                         "kickoff_utc": kick + pd.Timedelta(days=7 * r, hours=i),
                         "home_team_id": int(order[i]), "away_team_id": int(order[i + 1]),
                         "home_goals_ft": int(rng.poisson(1.6)), "away_goals_ft": int(rng.poisson(1.2))})
            mid += 1
    return pd.DataFrame(rows)


def test_equal_teams_without_bonus_expect_half():
    assert expected_home(1500, 1500, 0) == pytest.approx(0.5)


def test_home_bonus_helps_home_team():
    assert expected_home(1500, 1500, 65) > 0.5


def test_goal_difference_multiplier():
    assert [gd_multiplier(g) for g in (0, 1, -2, 3, 5)] == [1.0, 1.0, 1.5, 14 / 8, 2.0]


def test_probabilities_sum_to_one_and_are_valid():
    diff = np.linspace(-600, 600, 25)
    ph, pdr, pa = outcome_probs(diff, 0.35)
    assert np.allclose(ph + pdr + pa, 1.0) and (pdr >= 0).all()
    assert (np.diff(ph) > 0).all()          # stronger home side -> higher win probability


def test_elo_is_zero_sum_within_a_league():
    elo, _, ratings = run_elo(synthetic_matches(), EloParams())
    assert sum(ratings.values()) == pytest.approx(6 * 1500)
    d = elo.assign(delta=elo.rating_after - elo.rating_before).groupby("match_id")["delta"].sum()
    assert np.allclose(d, 0)


def test_new_team_starts_at_league_average():
    m = synthetic_matches(5)
    _, _, ratings = run_elo(m, EloParams())
    late = pd.DataFrame([{"match_id": 9999, "league_shortcut": "bl1", "season_start_year": 2016,
                          "kickoff_utc": pd.Timestamp("2016-08-01", tz="UTC"), "home_team_id": 1,
                          "away_team_id": 77, "home_goals_ft": 1, "away_goals_ft": 1}])
    elo, _, _ = run_elo(pd.concat([m, late]), EloParams())
    row = elo[(elo.match_id == 9999) & (elo.team_id == 77)].iloc[0]
    assert row.rating_before == pytest.approx(np.mean(list(ratings.values())))


def test_no_leakage_future_results_do_not_change_rating_before():
    """rating_before of match i must not change when ANY result of match i or later changes."""
    m = synthetic_matches()
    base, _, _ = run_elo(m, EloParams())
    cut = 40                                      # change the result of match 40 and everything after
    m2 = m.copy()
    m2.loc[m2.match_id >= cut, ["home_goals_ft", "away_goals_ft"]] = [7, 0]
    alt, _, _ = run_elo(m2, EloParams())
    b = base.set_index(["match_id", "team_id"]).rating_before
    a = alt.set_index(["match_id", "team_id"]).rating_before
    assert np.allclose(b[b.index.get_level_values(0) <= cut], a[a.index.get_level_values(0) <= cut])
    assert not np.allclose(b, a)                  # the test would be meaningless if nothing changed


def test_no_leakage_rating_uses_only_matches_before_kickoff():
    """Running Elo on matches strictly before kickoff gives the same rating_before."""
    m = synthetic_matches()
    full, _, _ = run_elo(m, EloParams())
    for mid in (10, 25, 60):
        kick = m.loc[m.match_id == mid, "kickoff_utc"].iloc[0]
        past = m[m.kickoff_utc < kick]
        _, _, ratings_then = run_elo(past, EloParams())
        for team in full[full.match_id == mid].team_id:
            expected = ratings_then.get(team, 1500.0)
            actual = full[(full.match_id == mid) & (full.team_id == team)].rating_before.iloc[0]
            assert actual == pytest.approx(expected)


def test_brier_score_bounds():
    y = outcome_onehot([2, 1, 0], [0, 1, 3])
    assert brier_score(y, y) == 0.0
    assert brier_score(np.full((3, 3), 1 / 3), y) == pytest.approx(2 / 3)


def test_calibration_table_columns_and_counts():
    p = np.array([[0.1, 0.2, 0.7], [0.5, 0.3, 0.2]])
    y = np.array([[0, 0, 1], [1, 0, 0]], float)
    t = calibration_table(p, y, bins=5)
    assert {"bucket", "mean_predicted", "actual_frequency", "n"} <= set(t.columns)
    assert t.n.sum() == 6
