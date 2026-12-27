# Bundesliga Match Intelligence

**Elo Ratings, Season Simulations and the Truth About Home Advantage with OpenLigaDB**

Labmentix Project 2 · Sports Analytics (German Football)

Author: Laxmikant Pendam · December 2026

Data: OpenLigaDB, 1. and 2. Bundesliga, seasons 2010/11 to 2025/26 (16 seasons, 2 leagues)

## 1. Executive summary

- **Platform built end to end:** 64 raw API files (32 match files and 32 official tables) are loaded into PostgreSQL, checked by 20 data-quality rules, scored by an Elo model, simulated with Monte Carlo and shown in a 7-page Streamlit app. One command runs everything: `python -m src.pipeline`.
- **Data is complete:** all 32 league-seasons have exactly 306 finished matches. In total 9,792 matches, 27,982 goals and 55 clubs.
- **Validation:** points rebuilt from matches equal the official table for 558 of 576 team-seasons. All 18 exceptions belong to 2. Bundesliga 2010/11, where the API's official table is empty. No points deduction was found.
- **Goal data quality:** 367 matches (3.75%) have a different number of goal rows than final-score goals. 72% of them are missing goal rows (volunteer data entry).
- **Home advantage did not disappear behind closed doors:** in the 1. Bundesliga the home win rate was 41.0% in 2020/21 (empty stadiums), against 40.2% before and 46.7% after.
- **Model:** on seasons it never saw (2019-2025) Elo beats the naive baseline: Brier score 0.6135 versus 0.6509 (5.7% better): 8.9% better in the 1. Bundesliga but only 2.6% better in the 2. Bundesliga. The Elo favourite wins 51.6% of 1. Bundesliga and 45.1% of 2. Bundesliga test matches.
- **Honest limits:** the model is much weaker in the 2. Bundesliga, says almost nothing about promoted teams (correlation 0.03), and the simulation is over-confident because ratings are frozen during a simulation. Attendance data in the API is often missing.

## 2. Workflow and architecture

| Step | What it does | Result on real data |
| --- | --- | --- |
| Extract | 64 API calls, 1 second apart, 3 retries; every response saved as raw JSON in data/raw | 64 files, 0 failed calls |
| Transform | Flatten nested JSON; half-time and final score picked by resultTypeID (1 and 2); missing values kept as NULL | 9,792 matches parsed |
| Load | INSERT ... ON CONFLICT upserts; goals of a match replaced as a set inside one transaction | 9,792 matches, 27,982 goals |
| Validate | Rebuild points from matches and compare with getbltable | 576 team-seasons, 18 exceptions |
| Data quality | 15 core rules and 5 mart rules; an ERROR rule stops the mart refresh | 0 ERROR failures, 2 WARN failures |
| Elo and predictions | Parameters fitted on 2010-2018; rating and probabilities for every match | 19,584 Elo rows, 9,792 predictions |
| Simulation | 10,000 Poisson simulations per matchday, vectorised with numpy | 1,224 rows (latest season, both leagues) |
| App | Streamlit reads SQL only, results cached with @st.cache_data | 7 pages |

The whole pipeline from raw files to refreshed marts ran in about 66 seconds on a laptop with 4 GB RAM (steps logged from 05:18:03 to 05:19:09 in etl_run_log).

## 3. Schema design

The model is a small star schema: three dimensions, two fact tables, a validation table, model marts and two shared control tables.

| Table | Purpose and key constraints |
| --- | --- |
| dim_league, dim_team, dim_venue | One row per league, club and stadium. Primary keys come from the API (league shortcut, teamId, locationID). |
| fact_match | One row per match (9,792). Foreign keys to league, both teams and venue. CHECK home_team_id <> away_team_id, scores >= 0, matchday between 1 and 34. UNIQUE (league, season, home team, away team). |
| fact_goal | One row per goal (27,982). Foreign key to fact_match. Replaced as a set per match. |
| table_validation | Official points versus computed points per team-season, with the reason for every exception. |
| elo_rating, model_params, model_predictions | Elo rating before and after every match (two rows per match), fitted parameters, and model plus baseline probabilities with an is_test flag. |
| sim_results | Title, top-4 and relegation probabilities per team and matchday. |
| etl_run_log, dq_results | Every pipeline step and every data-quality check with pass or fail. |
| v_team_match, mv_team_match | View and materialized view with two rows per match; base for tables, streaks and form. |

Indexes cover the columns used in joins and filters: (league, season, matchday), (team, kickoff) for home and away, goals by match, Elo by match, and the materialized view by (team, kickoff).

![Entity-relationship diagram of the PostgreSQL database](screenshots/er_diagram.png)

*Figure 1: Entity-relationship diagram of the PostgreSQL database*

## 4. Data extraction and completeness

- **Source:** getmatchdata/{league}/{season} for bl1 and bl2, seasons 2010 to 2025, and getbltable for the official tables. 64 calls, no failures.
- **Result types checked, not guessed:** the first three matches of bl1 2024 show Halbzeitergebnis with resultTypeID 1 and Endergebnis with resultTypeID 2. The parser uses those IDs.
- **Missing values:** numberOfViewers can be null; half-time scores or locations can be missing. Such matches are kept with NULL values and never dropped.
- **Attendance is incomplete:** only 1,456 of 4,896 first-league matches and 1,090 of 4,896 second-league matches have a positive attendance value; the others are NULL or 0. Attendance results (Query 9) therefore describe only a part of the matches, and some big stadiums are likely under-represented.
- **Completeness rule:** a season is complete only with exactly 306 matches that are all finished. All 32 league-seasons passed; no incomplete season had to be reported.

## 5. Validation against the official table (Query 11)

Points were rebuilt from fact_match only (3 for a win, 1 for a draw) and compared with the official table of the API for 576 team-seasons.

| Finding | Detail |
| --- | --- |
| Team-seasons that match | 558 of 576 |
| Exceptions (points_diff <> 0) | 18, all in bl2, season 2010/11 |
| Official table in these 18 rows | 0 points and 0 matches for every team (empty table in the API) |
| Our rebuilt data for the same rows | 34 matches per team, for example 1. FC Union Berlin 42 points, Hertha BSC 74 points |
| Reason | Source data gap in getbltable/bl2/2010. Not a points deduction, not a missing match. |

The reason is documented for each row in docs/points_exceptions.csv, so the rule points_diff_zero_or_documented passes.

## 6. Goal data check (Query 12)

| Measure | Matches | Share |
| --- | --- | --- |
| Finished matches | 9,792 | 100% |
| Goal rows differ from home + away full-time goals | 367 | 3.75% |
| ...no goal rows at all although goals were scored | 152 | 1.55% |
| ...fewer goal rows than goals | 112 | 1.14% |
| ...more goal rows than goals | 103 | 1.05% |

**Main cause:** missing goal rows. 264 of the 367 mismatches (72%) have no or too few goal rows. OpenLigaDB is filled by volunteers, who sometimes forget to enter a goal. The rule last_goal_equals_final_score confirms this from the other side: it fails for 100 matches. The 103 matches with too many rows are only partly explained: in 62 of them (60%) one row is a blank placeholder without minute and scorer. Examples: match 24099 (final 0:0) has one empty goal row, and match 14346 (final 4:0) has a fifth row with minute and scorer missing that shows 5:0. Genuine duplicate entries are rare (2 of the first 10 examples checked). The cause for the other 41 matches is still open.

Both rules are WARN rules, so they are reported but do not stop the pipeline.

## 7. Insights from the SQL analysis

### 7.1 Champions (Query 1)

- Bayern Munich won the 1. Bundesliga in 12 of the 13 seasons from 2013/14 to 2025/26. The exception is Bayer 04 Leverkusen in 2023/24 with 90 points.
- Bayern's 2025/26 season stands out: 89 points, goal difference +86 and 122 goals scored.
- The 2. Bundesliga champions rebuilt from matches include Hertha BSC (2010/11, 74 points), Köln (2013/14, 2018/19 and 2024/25), Schalke 04 (2021/22 and 2025/26) and St. Pauli (2023/24).

### 7.2 Home advantage (Queries 2 and 3)

| 1. Bundesliga group | Matches | Home win % | Avg home goal margin | 2. Bundesliga home win % |
| --- | --- | --- | --- | --- |
| 2019/20 (before) | 306 | 40.2 | 0.11 | 41.8 |
| 2020/21, empty stadiums | 295 | 41.0 | 0.27 | 44.4 |
| 2020/21, some fans | 11 | 72.7 | 1.64 | 63.6 |
| 2021/22 (after) | 306 | 46.7 | 0.41 | 38.9 |

- Lowest home win rate: 1. Bundesliga 2024/25 with 38.6%, 2. Bundesliga 2021/22 with 38.9%.
- Behind closed doors the home win rate in the 1. Bundesliga was 5.7 points lower than in 2021/22 but 0.8 points higher than in 2019/20. In the 2. Bundesliga it was higher than before and after. With about 300 matches per group a difference of 5 to 6 points is only about 1.4 standard errors, so this is weak evidence.
- The label "empty stadiums" uses attendance 0 or NULL in 2020/21. Because attendance is also missing in other seasons, this label rests on the known closed-door rule of that season.
- Conclusion: home advantage did not collapse without spectators. Two cautions: the 11 matches with some fans are too few to say anything, and the last nine matchdays of 2019/20 were also played without fans, so the "before" group is not perfectly clean.

### 7.3 Half-time lead and comebacks (Query 5)

- A team leading at half-time won 75.5% of its matches in the 1. Bundesliga (2,266 of 3,002), drew 16.4% and lost 8.1%. In the 2. Bundesliga the win share is 71.7% (1,967 of 2,742).
- 464 matches were won by a team that was behind at half-time, for example Leverkusen's 6:3 win after trailing 2:3 at half-time (2025/26, matchday 28).

### 7.4 Streaks and Elo records (Queries 13 and 16)

- Longest unbeaten streak: Bayern Munich with 53 matches (3 Nov 2012 to 29 Mar 2014), then Leverkusen with 35 (19 Aug 2023 to 24 Aug 2024) and Dortmund with 31.
- Highest Elo rating ever reached: Bayern Munich 1979.94 on 25 April 2026. The ten highest ratings all belong to Bayern in 2025/26. All ratings stay inside the 1000-2200 quality rule.

### 7.5 Promoted teams (Query 15)

For the 32 teams promoted from the 2. Bundesliga, the correlation between their Elo before promotion and their points in the first 1. Bundesliga season is only **0.034**. Elo earned in the 2. Bundesliga says almost nothing about how a promoted team performs one level higher. The sample is small (32 teams), but the result matches the weak model results in the 2. Bundesliga.

### 7.6 Further query highlights (Queries 4, 6, 7, 8, 9, 10)

| Query | Result |
| --- | --- |
| Q4 Goals per match and by minute | 1. Bundesliga: most goals per match in 2025/26 (3.24), fewest in 2014/15 (2.75). By minute, the last 15 minutes (76-90) are the most productive with 2,776 goals (18.7% of 14,826), the first 15 minutes the least with 1,876 (12.7%). A further 490 goals were logged after minute 90 and 133 goals have no minute. |
| Q6 Biggest comeback | The largest deficit overcome is 3 goals. The three most recent cases: Bayern won 4:3 at Mainz (2025/26, matchday 31), Darmstadt won 5:3 at Schalke (2. Bundesliga 2024/25, matchday 6) and Werder Bremen won 4:3 at Hoffenheim (2024/25, matchday 5). Older matches with the same deficit may exist. |
| Q7 Late drama | 1,151 goals after minute 85 changed the match result (go-ahead goal, equaliser or lead lost): 635 in the 1. Bundesliga and 516 in the 2. Bundesliga. In the 1. Bundesliga that is one such goal every 7.7 matches. Busiest seasons: 1. Bundesliga 2025/26 (68 goals) and 2. Bundesliga 2022/23 (54). |
| Q8 Top scorers and penalties | Robert Lewandowski scored 41 goals in 2020/21 (7 penalties, 17.1%) and 36 in 2019/20. Harry Kane scored 36 in 2025/26, 10 of them penalties (27.8%). Overall 6.8% of 1. Bundesliga goals (own goals excluded) are penalties. |
| Q9 Attendance | Highest average among stadiums with at least 50 recorded matches: Veltins-Arena 61,076, Allianz Arena 54,897, Commerzbank-Arena 48,043. The correlation between attendance and home points is weak: 0.140 in the 1. Bundesliga (n = 1,456) and 0.064 in the 2. Bundesliga (n = 1,090). Attendance is often missing (section 4), so this is only a rough picture. |
| Q10 Matchday with most goals | 46 goals on matchday 32 of the 2. Bundesliga 2020/21 (9 matches), then 45 goals on matchday 10 of 2024/25. In the 1. Bundesliga the record is 42 goals (for example 2022/23, matchday 32). |

## 8. The Elo model

### 8.1 Method

- Every club starts at 1500; a club seen for the first time later starts at the average rating of its league. Both leagues share one rating pool, so promoted and relegated clubs keep their rating.
- After a match the rating changes by K x goal-difference multiplier x (result - expected result). The multiplier is 1 for a one-goal win, 1.5 for two goals and (11 + goal difference) / 8 for three or more. The home team gets a fixed bonus in rating points.
- Win, draw and loss probabilities come from an ordered-logit conversion of the rating difference.
- **No leakage:** a rating used to predict a match only uses matches before its kickoff. Two pytest tests prove it: changing the result of a later match never changes an earlier rating_before, and re-running Elo on only the earlier matches gives the same rating_before.
- **Honest split:** K, home bonus and draw band were fitted on seasons 2010 to 2018 only (grid search on the Brier score, first season used as burn-in). Seasons 2019 to 2025 were never used for tuning.

### 8.2 Fitted parameters

| Parameter | Value | Meaning |
| --- | --- | --- |
| K | 16 | How fast a rating moves after a match |
| Home bonus | 60 | Home advantage in rating points. Two equal teams: home 43.7%, draw 28.3%, away 28.0% |
| Draw band | 0.60 | Width of the draw zone in the ordered-logit conversion |
| Goal slope (Poisson) | 0.75 | Effect of the rating difference on expected goals, used by the simulation |
| Training Brier | 0.623 | Score on the training seasons (test seasons: 0.6135, so no sign of overfitting) |

### 8.3 Backtest on unseen seasons

The Brier score is the multi-class squared error of the three probabilities (lower is better; always saying 1/3-1/3-1/3 scores 0.667). The baseline always predicts the historical home, draw and away rates of the training seasons.

| Season | League | Brier (Elo) | Brier (baseline) | Improvement |
| --- | --- | --- | --- | --- |
| 2019 | bl1 | 0.5931 | 0.6572 | 9.8% |
| 2020 | bl1 | 0.6015 | 0.6558 | 8.3% |
| 2021 | bl1 | 0.5947 | 0.6383 | 6.8% |
| 2022 | bl1 | 0.5967 | 0.6370 | 6.3% |
| 2023 | bl1 | 0.5831 | 0.6507 | 10.4% |
| 2024 | bl1 | 0.6110 | 0.6657 | 8.2% |
| 2025 | bl1 | 0.5692 | 0.6484 | 12.2% |
| 2019 | bl2 | 0.6493 | 0.6560 | 1.0% |
| 2020 | bl2 | 0.6295 | 0.6467 | 2.7% |
| 2021 | bl2 | 0.6489 | 0.6651 | 2.4% |
| 2022 | bl2 | 0.6144 | 0.6427 | 4.4% |
| 2023 | bl2 | 0.6109 | 0.6447 | 5.3% |
| 2024 | bl2 | 0.6496 | 0.6601 | 1.6% |
| 2025 | bl2 | 0.6368 | 0.6437 | 1.1% |
| **bl1 average** | bl1 | 0.5928 | 0.6504 | 8.9% |
| **bl2 average** | bl2 | 0.6342 | 0.6513 | 2.6% |
| **All test seasons** | both | **0.6135** | **0.6509** | **5.7%** |

The calibration chart (Model Report Card page) shows that predicted probabilities follow the actual frequencies closely up to about 75%. In the highest bucket the model is over-confident: it predicts about 91% but the matches are won about 75% of the time (values read from the chart).

![Calibration of the Elo model on the test seasons 2019-2025 (Model Report Card page)](screenshots/calibration_chart.png)

*Figure 2: Calibration of the Elo model on the test seasons 2019-2025 (Model Report Card page)*

**Elo favourite (Query 17, test seasons):** favourite = the side with the higher rating including the home bonus.

| League | Matches | Favourite won | Draw | Underdog won |
| --- | --- | --- | --- | --- |
| 1. Bundesliga | 2,142 | 51.6% | 24.7% | 23.7% |
| 2. Bundesliga | 2,142 | 45.1% | 26.1% | 28.8% |

### 8.4 Where the model works and where it does not

- **Works:** it beats the naive baseline in every 1. Bundesliga test season, by 6.3% to 12.2% (8.9% on average), and the favourite wins twice as often as the underdog (51.6% against 23.7%).
- **Weak in the 2. Bundesliga:** the improvement over the baseline is only 1.0% to 5.3% per season (2.6% on average), and favourite and underdog win almost equally often (45.1% against 28.8%). Teams are closer together and upsets are more common.
- **Promoted teams:** Elo from the 2. Bundesliga hardly predicts their first season one level up (correlation 0.03).
- **Draws:** about a quarter of matches are drawn and the model rarely sees a draw as the most likely outcome, which is normal for rating models.
- **Not modelled:** injuries, transfers, managers, schedule congestion. Ratings need several matches to settle after a season starts.

## 9. Season simulation

- For a chosen season and matchday all remaining fixtures are simulated 10,000 times. Expected goals come from the Elo difference through a Poisson goal model (fitted on training seasons). Everything is vectorised with numpy matrices; there is no Python loop over simulations.
- Results (expected points, title, top-4 and relegation probability) are stored per matchday in sim_results: 1,224 rows for the latest season of both leagues. For every simulation the title probabilities add up to 1 (data-quality rule, tolerance 0.001).
- **Example (1. Bundesliga 2025/26):** after matchday 1 the simulation gave Bayern a title probability of about 84% and Leverkusen about 11%; Bayern's probability rises to 100% by the end of the season.
- **Limitation:** ratings are frozen during a simulation, so early-season probabilities such as 84% are probably too confident. Updating ratings inside each simulated season would reduce this.

## 10. Pipeline engineering

| Requirement | How it is met | Evidence |
| --- | --- | --- |
| 1 Raw layer | Every response saved in data/raw; --skip-extract rebuilds the database without the API | 64 raw files |
| 2 Idempotent loads | INSERT ... ON CONFLICT on every table; goals deleted and inserted in one transaction | Counts unchanged after a second full run (9,792 matches, 27,982 goals) |
| 3 Incremental mode | --mode incremental downloads only open seasons and loads only matches whose lastUpdateDateTime or finished flag changed | A real incremental run loaded 0 rows (skipped_unchanged = 9,792); Elo parameters were not refitted; all steps SUCCESS (Appendix C) |
| 4 Run log | Every step writes start, end, status, rows and error to etl_run_log | Data Health page |
| 5 Data-quality checks | 20 rules; results in dq_results; an ERROR in the core stage stops the mart refresh | See table below |
| 6 One command | python -m src.pipeline; own retry decorator with 3 retries (a Prefect flow with retries = 3 is provided in src/flow.py) | Pipeline finished OK |
| 7 Tests | 25 pytest tests: parsers, cleaning, Elo maths, no-leakage proof, simulation, SQL result against a hand-calculated table, upsert | 25 passed in 4.4 s |
| 8 Config and secrets | DATABASE_URL in .env; .env.example committed; .env in .gitignore | Repository |
| 9 Index with proof | Materialized view plus composite index on (team_id, kickoff_utc) | Section 11 |
| 10 Streamlit reads SQL only | No API call in the app; @st.cache_data on every query | app/common.py |

### Data-quality rules and results

| Rule | Severity | Result |
| --- | --- | --- |
| finished_season_has_306_matches | ERROR | Pass |
| complete_season_has_18_teams | ERROR | Pass |
| every_team_plays_34_matches_in_complete_season | ERROR | Pass |
| home_team_differs_from_away_team | ERROR | Pass |
| no_negative_scores | ERROR | Pass |
| kickoff_inside_season_window | ERROR | Pass |
| matchday_between_1_and_34 | ERROR | Pass |
| finished_match_has_full_time_score | ERROR | Pass |
| no_duplicate_fixtures | ERROR | Pass |
| attendance_not_negative | ERROR | Pass |
| goal_match_id_exists_in_fact_match | ERROR | Pass |
| points_diff_zero_or_documented | WARN | Pass (18 exceptions documented) |
| goal_rows_equal_full_time_goals | WARN | Fail: 367 matches (see section 6) |
| last_goal_equals_final_score | WARN | Fail: 100 matches (see section 6) |
| old_matches_are_finished | WARN | Pass |
| elo_not_null_and_between_1000_and_2200 | ERROR | Pass |
| elo_has_two_rows_per_finished_match | ERROR | Pass |
| sim_p_title_sums_to_one | ERROR | Pass |
| sim_p_top4_sums_to_four | WARN | Pass |
| sim_p_relegation_sums_to_three | WARN | Pass |

## 11. Query performance (Query 18)

Query 14 (rolling form: points in the last five matches per team) was analysed with EXPLAIN ANALYZE.

| Version | Best of 5 runs | Speed-up |
| --- | --- | --- |
| Before: plain view v_team_match, no helper indexes | 6.218 ms | - |
| After: materialized view mv_team_match with index on (team_id, kickoff_utc) | 1.006 ms | 6.2x |

The data set is small (about 9,800 matches), so times are in milliseconds and vary a little between runs (an earlier run gave 5.474 ms and 1.108 ms, 4.9x). The full plans are in explain_output.txt. **[TO FILL: Insert a screenshot of both plans from explain_output.txt (before and after).]**

## 12. Challenges and how they were solved

- **Volunteer-entered data:** missing goals, half-time scores and attendance. Solved with nullable columns, WARN rules and a documented analysis instead of dropping matches.
- **Empty official table for 2. Bundesliga 2010/11:** found by the validation step, explained and documented instead of being hidden.
- **German result names:** the final score is picked by resultTypeID after inspecting real matches.
- **Leakage-free Elo:** ratings are stored before each match is applied and proven by tests.
- **Fast simulation:** Poisson draws for all fixtures and all simulations in one matrix, with one-hot matrices to build the tables.
- **Low-spec Windows laptop (4 GB RAM) without Docker:** local PostgreSQL 14 and a virtual environment were used instead; the project still runs from a clean setup with the README steps.
- **Duplicate folder after unzipping:** pytest found two conftest files; solved with a pytest.ini that points to the tests folder.

## 13. Limitations and next steps

- Update Elo ratings inside each simulated season to reduce over-confidence.
- Compare the Elo model with a Poisson goal model on the test seasons.
- Add an expected-points table (lucky and unlucky teams).
- Add the 3. Liga or the DFB-Pokal and test whether Elo travels across competitions.
- Complete or replace the attendance data from another source to study crowd effects properly.
- Host the Streamlit app and the database online (currently runs locally).

## Appendix A: how to run

```
pip install -r requirements.txt
copy .env.example .env
python -m src.pipeline --mode full
python -m src.pipeline --mode incremental
python -m pytest -q
python -m streamlit run app/Home.py
```

Repository layout: src (extract, transform, load, quality, model), sql (schema, indexes, 18 analysis queries, EXPLAIN script), app (Streamlit), tests, scripts, docs (ER diagram, data dictionary, this report).

## Appendix B: Streamlit application (7 pages)

The app reads SQL only and caches every query. Screenshots below were taken on the real data.

![Page 1: Time Machine Table, 1. Bundesliga 2025/26 after matchday 34](screenshots/time_machine.png)

*Figure 3: Page 1: Time Machine Table, 1. Bundesliga 2025/26 after matchday 34*

![Page 2: Team Profile, Elo rating of 1. FC Heidenheim 1846 over 16 years (2. Bundesliga and 1. Bundesliga)](screenshots/team_profile.png)

*Figure 4: Page 2: Team Profile, Elo rating of 1. FC Heidenheim 1846 over 16 years (2. Bundesliga and 1. Bundesliga)*

![Page 3: Match Predictor, Bayern Munich against Borussia Dortmund with scoreline heatmap](screenshots/match_predictor.png)

*Figure 5: Page 3: Match Predictor, Bayern Munich against Borussia Dortmund with scoreline heatmap*

![Page 4: Title and Relegation Race, title probability per matchday (1. Bundesliga 2025/26)](screenshots/title_race.png)

*Figure 6: Page 4: Title and Relegation Race, title probability per matchday (1. Bundesliga 2025/26)*

![Page 5: Home Advantage Lab, home win rate per season with 2020/21 highlighted](screenshots/home_advantage_lab.png)

*Figure 7: Page 5: Home Advantage Lab, home win rate per season with 2020/21 highlighted*

![Page 6: Model Report Card, Brier score of the Elo model against the naive baseline](screenshots/model_report_card.png)

*Figure 8: Page 6: Model Report Card, Brier score of the Elo model against the naive baseline*

![Page 7: Data Health, latest pipeline steps from etl_run_log (including the incremental run)](screenshots/data_health_run_log.png)

*Figure 9: Page 7: Data Health, latest pipeline steps from etl_run_log (including the incremental run)*

## Appendix C: Pipeline evidence

![Incremental run: python -m src.pipeline --mode incremental. load_core loaded 0 rows (skipped_unchanged=9792), update_elo ran with refit=False, all steps SUCCESS](screenshots/incremental_run.png)

*Figure 10: Incremental run: python -m src.pipeline --mode incremental. load_core loaded 0 rows (skipped_unchanged=9792), update_elo ran with refit=False, all steps SUCCESS*

![pytest: 25 tests passed in 4.39 seconds](screenshots/pytest_25_passed.png)

*Figure 11: pytest: 25 tests passed in 4.39 seconds*

**[TO FILL: Insert a screenshot of the dq_results table (Data Health page, scroll down to the data-quality results).]**
