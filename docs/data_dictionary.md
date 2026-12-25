# Data dictionary

| Table | Grain | Key columns / notes |
|---|---|---|
| `dim_league` | one row per league | `bl1`, `bl2`; name taken from the API without the season suffix |
| `dim_team` | one row per club | latest name wins (`teamId` from the API) |
| `dim_venue` | one row per stadium | `locationID`; NULL city/stadium allowed |
| `fact_match` | one row per match | `home/away_goals_ft` are NULL until `is_finished`; `*_ht` may be NULL (volunteers); `attendance` NULL or 0 for empty stadiums |
| `fact_goal` | one row per goal | `score_*_after` = score after this goal; replaced as a set per match |
| `table_validation` | league-season-team | official points (API) vs points rebuilt from matches; `reason`, `reason_documented` explain exceptions |
| `elo_rating` | team-match (2 rows per finished match) | `rating_before` is what predicts the match; `k_factor` = K x goal-difference multiplier |
| `model_params` | one row per parameter | K, home bonus, draw band, Poisson slope and intercepts, fitted on 2010-2018 |
| `model_predictions` | one row per finished match | model and baseline probabilities, `is_test` = season >= 2019 |
| `sim_results` | league-season-matchday-team | Monte Carlo probabilities, `n_sims` = 10,000 |
| `etl_run_log` | one row per pipeline step run | status, rows, watermark, error |
| `dq_results` | one row per rule per run | severity ERROR stops the mart refresh |
| `v_team_match`, `mv_team_match` | two rows per match | base for tables, streaks, form |

**Result types** (verify with `scripts/inspect_match.py`): `resultTypeID` 1 = half-time, 2 = final.

**Elo**: expected = 1/(1+10^(-(Rh-Ra+H)/400)); update = K x mult(goal diff) x (S - expected);
mult = 1, 1.5, (11+gd)/8. Probabilities: ordered logit, P(home)=s(x-theta), P(away)=s(-x-theta).
