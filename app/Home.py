import streamlit as st

from common import q, setup

setup("Bundesliga Match Intelligence", "🏟️")
st.markdown("""
Elo ratings, season simulations and the truth about home advantage — built from the free
**OpenLigaDB** API (16 seasons of 1. and 2. Bundesliga). Use the pages in the sidebar.
""")
kpi = q("""SELECT (SELECT COUNT(*) FROM fact_match) AS matches,
                  (SELECT COUNT(*) FROM fact_goal) AS goals,
                  (SELECT COUNT(DISTINCT season_start_year) FROM fact_match) AS seasons,
                  (SELECT COUNT(*) FROM dim_team) AS teams""").iloc[0]
c = st.columns(4)
c[0].metric("Matches", f"{int(kpi.matches):,}")
c[1].metric("Goals", f"{int(kpi.goals):,}")
c[2].metric("Seasons", int(kpi.seasons))
c[3].metric("Teams", int(kpi.teams))
last = q("SELECT MAX(finished_at) AS t FROM etl_run_log WHERE status = 'SUCCESS'").iloc[0].t
st.caption(f"Last successful pipeline step: {last}")
st.info("Pages: Time Machine Table · Team Profile · Match Predictor · Title Race · "
        "Home Advantage Lab · Model Report Card · Data Health")
