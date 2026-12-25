"""Shared helpers for all Streamlit pages. The app reads SQL only - it never calls the API."""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import config  # noqa: E402


@st.cache_resource
def engine():
    return create_engine(config.DATABASE_URL, pool_pre_ping=True)


@st.cache_data(ttl=600, show_spinner=False)
def q(sql: str, params: dict | None = None) -> pd.DataFrame:
    """Run a SQL query and cache the result."""
    with engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})


def setup(title: str, icon: str = "⚽"):
    st.set_page_config(page_title=f"{title} | Bundesliga Match Intelligence", page_icon=icon,
                       layout="wide")
    st.title(f"{icon} {title}")
    try:
        q("SELECT 1")
    except Exception as exc:  # noqa: BLE001
        st.error(f"Database not reachable. Start it with `docker compose up -d` and run the "
                 f"pipeline.\n\n{exc}")
        st.stop()


def league_picker(key: str = "league"):
    names = q("SELECT league_shortcut, league_name FROM dim_league ORDER BY tier")
    if names.empty:
        st.warning("No data yet. Run `python -m src.pipeline`.")
        st.stop()
    label = {r.league_shortcut: f"{r.league_name} ({r.league_shortcut})" for r in names.itertuples()}
    return st.sidebar.selectbox("League", list(label), format_func=label.get, key=key)


def season_picker(league: str, key: str = "season", sql: str | None = None):
    sql = sql or ("SELECT DISTINCT season_start_year FROM fact_match WHERE league_shortcut = :l "
                  "ORDER BY 1 DESC")
    seasons = q(sql, {"l": league})["season_start_year"].tolist()
    if not seasons:
        st.warning("No seasons available for this selection.")
        st.stop()
    return st.sidebar.selectbox("Season", seasons, key=key,
                                format_func=lambda s: f"{s}/{str(s + 1)[2:]}")


def team_names() -> pd.DataFrame:
    return q("SELECT team_id, team_name FROM dim_team ORDER BY team_name")
