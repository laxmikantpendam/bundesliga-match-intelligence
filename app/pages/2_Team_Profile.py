import plotly.express as px
import streamlit as st

from common import q, setup, team_names

setup("Team Profile", "🛡️")
teams = team_names()
name = st.sidebar.selectbox("Team", teams.team_name.tolist())
team_id = int(teams.loc[teams.team_name == name, "team_id"].iloc[0])

elo = q("""SELECT m.kickoff_utc, e.rating_after AS elo, m.league_shortcut
           FROM elo_rating e JOIN fact_match m USING (match_id)
           WHERE e.team_id = :t ORDER BY m.kickoff_utc""", {"t": team_id})
st.subheader("Elo rating over 16 years")
if elo.empty:
    st.info("No Elo rows for this team.")
else:
    elo["elo"] = elo["elo"].astype(float)
    fig = px.line(elo, x="kickoff_utc", y="elo", color="league_shortcut",
                  labels={"kickoff_utc": "Date", "elo": "Elo", "league_shortcut": "League"})
    st.plotly_chart(fig, use_container_width=True)

col1, col2 = st.columns(2)
ha = q("""SELECT season_start_year AS season, CASE WHEN is_home THEN 'Home' ELSE 'Away' END AS venue,
                 SUM(points) AS points
          FROM v_team_match WHERE team_id = :t AND is_finished GROUP BY 1, 2 ORDER BY 1""",
       {"t": team_id})
with col1:
    st.subheader("Home vs away points")
    if not ha.empty:
        st.plotly_chart(px.bar(ha, x="season", y="points", color="venue", barmode="group"),
                        use_container_width=True)
with col2:
    st.subheader("Last 10 results")
    last = q("""SELECT t.kickoff_utc::date AS date, t.league_shortcut AS league,
                       CASE WHEN t.is_home THEN 'H' ELSE 'A' END AS ha, o.team_name AS opponent,
                       t.gf || ':' || t.ga AS score, t.result
                FROM v_team_match t JOIN dim_team o ON o.team_id = t.opponent_id
                WHERE t.team_id = :t AND t.is_finished ORDER BY t.kickoff_utc DESC LIMIT 10""",
             {"t": team_id})
    st.dataframe(last, hide_index=True, use_container_width=True)
