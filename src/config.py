"""Central configuration. Secrets come from .env (never hard-coded)."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "sql"
DOCS_DIR = ROOT / "docs"

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://analyst:change_me@localhost:5432/capstone",
)
RAW_DIR = Path(os.getenv("RAW_DIR", ROOT / "data" / "raw"))

BASE_URL = "https://api.openligadb.de"
API_PAUSE_SECONDS = 1          # be polite to a volunteer-run API
API_RETRIES = 3

LEAGUES = {"bl1": 1, "bl2": 2}            # shortcut -> tier
FIRST_SEASON = 2010
LAST_SEASON = 2025

MATCHES_PER_SEASON = 306                  # 18 teams x 17 x 2
MATCHES_PER_TEAM = 34
TEAMS_PER_LEAGUE = 18

TRAIN_LAST_SEASON = 2018                  # fit on 2010..2018
TEST_FIRST_SEASON = 2019                  # test on 2019..2025 (never tuned on)

N_SIMS = 10_000
