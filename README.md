# Bundesliga Match Intelligence

Elo ratings, Monte Carlo season simulations and the truth about home advantage, built from the free
[OpenLigaDB](https://api.openligadb.de/) API (1. and 2. Bundesliga, 2010/11 - 2025/26).

## Quick start (clean clone)
```bash
git clone <your-repo> && cd bundesliga-match-intelligence
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                     # Windows: copy .env.example .env
docker compose up -d                                     # or use a local PostgreSQL + same DATABASE_URL

python -m src.pipeline --mode full                       # extract -> load -> DQ -> Elo -> simulations
streamlit run app/Home.py
```
First run downloads 64 files (32 match files + 32 official tables), 1 second apart (~2 minutes).
Raw files are cached in `data/raw/`; the database can be rebuilt without the API:
`python -m src.pipeline --mode full --skip-extract`.

## Commands
| Command | What it does |
|---|---|
| `python -m src.pipeline --mode full` | rebuild everything, re-fit the Elo parameters |
| `python -m src.pipeline --mode incremental` | only open seasons / matches whose `lastUpdateDateTime` changed |
| `python -m src.pipeline --sim-scope all` | simulate every matchday of every season (default: latest season) |
| `python -m src.flow --mode incremental` | same steps orchestrated with Prefect (`retries=3`) |
| `python scripts/inspect_match.py bl1 2024` | print one full match + result types (checkpoint 1) |
| `python scripts/explain_timing.py` | Q18 before/after timings |
| `pytest` | 25 tests (parsers, Elo, no-leakage proof, simulation, SQL hand-check, upsert) |

Offline demo without the API: `RAW_DIR=data/raw_fake python scripts/make_fake_raw.py` then
`RAW_DIR=data/raw_fake python -m src.pipeline --skip-extract` (fake data, only for testing).

## Pipeline rules (all ten implemented)
1 raw layer `data/raw` · 2 upserts (`ON CONFLICT`), goals replaced as a set in one transaction ·
3 `--mode full|incremental` · 4 `etl_run_log` · 5 20 DQ rules in `dq_results`, an ERROR in the core
stage stops the mart refresh · 6 one command, retries = 3 · 7 pytest · 8 `.env` / `.env.example` /
`.gitignore` · 9 EXPLAIN ANALYZE proof · 10 Streamlit reads SQL only, `@st.cache_data`.

## Model summary
* Elo for both leagues in one rating pool, goal-difference multiplier, home bonus.
* K, home bonus and draw band fitted on **2010-2018**; tested on **2019-2025** (never tuned on).
* Win/draw/loss: ordered logit on the rating difference. Baseline: historical rates.
* Simulation: Poisson goals from Elo, 10,000 runs, numpy matrix operations (no Python loop).

## Folder layout
```
src/{extract,transform,load,quality,model}  pipeline.py  flow.py  queries.py
sql/01_schema.sql 02_indexes.sql 03_analysis_queries.sql 04_explain_analyze.sql
app/ (Streamlit, 7 pages)   tests/   scripts/   docs/   data/raw/ (git-ignored)
```

## Documenting points exceptions (Q11)
After the first real run, open Data Health -> exceptions. For each team-season, research the cause
and add a line to `docs/points_exceptions.csv`, then re-run the pipeline.

## 10-minute demo script
1 problem + data (1 min) · 2 schema + ER (1) · 3 one-command run + run log (1) · 4 validation and
exceptions (1.5) · 5 Time Machine + Team Profile (1.5) · 6 Home Advantage Lab (1) · 7 model report card
and calibration (1.5) · 8 Title Race + Match Predictor (1) · 9 where the model fails (0.5).
