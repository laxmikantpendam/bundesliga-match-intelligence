import plotly.express as px
import streamlit as st

from common import league_picker, q, season_picker, setup

setup("Title and Relegation Race", "🏆")
league = league_picker()
season = season_picker(league, sql="SELECT DISTINCT season_start_year FROM sim_results "
                                   "WHERE league_shortcut = :l ORDER BY 1 DESC")
sim = q("""SELECT s.as_of_matchday AS matchday, dt.team_name, s.expected_points::float AS expected_points,
                  s.p_title::float AS p_title, s.p_top4::float AS p_top4,
                  s.p_relegation::float AS p_relegation, s.n_sims
           FROM sim_results s JOIN dim_team dt USING (team_id)
           WHERE s.league_shortcut = :l AND s.season_start_year = :s ORDER BY 1""",
        {"l": league, "s": int(season)})
if sim.empty:
    st.info("No simulations for this selection.")
    st.stop()
last_md = int(sim.matchday.max())
metric = st.radio("Probability", ["p_title", "p_top4", "p_relegation"], horizontal=True,
                  format_func={"p_title": "Title", "p_top4": "Top 4",
                               "p_relegation": "Relegation"}.get)
latest = sim[sim.matchday == last_md].sort_values(metric, ascending=False)
default = latest.team_name.head(5).tolist()
chosen = st.multiselect("Teams", sorted(sim.team_name.unique()), default=default)
fig = px.line(sim[sim.team_name.isin(chosen)], x="matchday", y=metric, color="team_name", markers=True,
              labels={"matchday": "Simulated after matchday", metric: "Probability"})
fig.update_yaxes(tickformat=".0%", range=[0, 1])
st.plotly_chart(fig, use_container_width=True)
md = st.slider("Table of probabilities as of matchday", 1, last_md, last_md)
snap = sim[sim.matchday == md].sort_values("p_title", ascending=False)
st.dataframe(snap[["team_name", "expected_points", "p_title", "p_top4", "p_relegation"]].rename(
    columns={"team_name": "Team", "expected_points": "Exp. points", "p_title": "Title",
             "p_top4": "Top 4", "p_relegation": "Relegation"}),
    hide_index=True, use_container_width=True,
    column_config={c: st.column_config.NumberColumn(c, format="%.3f")
                   for c in ["Title", "Top 4", "Relegation"]})
st.caption(f"{int(sim.n_sims.iloc[0]):,} Monte Carlo simulations per matchday; Poisson goals from the "
           "Elo model; Elo ratings are held fixed during a simulation.")
