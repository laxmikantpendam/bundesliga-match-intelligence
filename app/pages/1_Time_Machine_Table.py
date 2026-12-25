import streamlit as st

from common import league_picker, q, season_picker, setup
from src.queries import STANDINGS_SQL

setup("Time Machine Table", "⏳")
league = league_picker()
season = season_picker(league)
max_md = int(q("SELECT COALESCE(MAX(matchday), 1) AS m FROM fact_match WHERE league_shortcut = :l "
               "AND season_start_year = :s AND is_finished", {"l": league, "s": int(season)}).m[0])
md = st.slider("Table as of matchday", 1, max(max_md, 2), max_md)

table = q(STANDINGS_SQL, {"league": league, "season": int(season), "md": int(md)})
teams = q("SELECT team_id, team_name FROM dim_team")
table = table.merge(teams, on="team_id").rename(columns={
    "pos": "Pos", "team_name": "Team", "played": "P", "won": "W", "drawn": "D", "lost": "L",
    "goals_for": "GF", "goals_against": "GA", "goal_diff": "GD", "points": "Pts"})
st.subheader(f"{league.upper()} {season}/{str(int(season) + 1)[2:]} after matchday {md}")
st.dataframe(table[["Pos", "Team", "P", "W", "D", "L", "GF", "GA", "GD", "Pts"]],
             hide_index=True, use_container_width=True, height=680)
if md == max_md and not table.empty:
    st.success(f"Leader: **{table.iloc[0].Team}** with {int(table.iloc[0].Pts)} points")
