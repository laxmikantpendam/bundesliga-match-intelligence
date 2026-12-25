import plotly.express as px
import streamlit as st

from common import q, setup

setup("Home Advantage Lab", "🏠")
leagues = st.sidebar.multiselect("Leagues", ["bl1", "bl2"], default=["bl1", "bl2"])
if not leagues:
    st.stop()
df = q("""SELECT league_shortcut AS league, season_start_year AS season, COUNT(*) AS matches,
                 100.0 * AVG((home_goals_ft > away_goals_ft)::int) AS home_win_pct,
                 100.0 * AVG((home_goals_ft = away_goals_ft)::int) AS draw_pct,
                 100.0 * AVG((home_goals_ft < away_goals_ft)::int) AS away_win_pct,
                 AVG(home_goals_ft - away_goals_ft)::float AS avg_margin
          FROM fact_match WHERE is_finished GROUP BY 1, 2 ORDER BY 2""")
df = df[df.league.isin(leagues)].copy()
for c in ["home_win_pct", "draw_pct", "away_win_pct"]:
    df[c] = df[c].astype(float)
fig = px.line(df, x="season", y="home_win_pct", color="league", markers=True,
              labels={"home_win_pct": "Home win %"})
fig.add_vrect(x0=2019.5, x1=2020.5, fillcolor="red", opacity=0.12, line_width=0,
              annotation_text="2020/21 empty stadiums")
st.plotly_chart(fig, use_container_width=True)
low = df.loc[df.groupby("league").home_win_pct.idxmin()]
for r in low.itertuples():
    st.write(f"Lowest home win rate in **{r.league}**: {r.season}/{str(r.season + 1)[2:]} "
             f"({r.home_win_pct:.1f}%)")

st.subheader("2020/21: matches with and without fans")
ghost = q("""SELECT league_shortcut AS league,
                    CASE WHEN COALESCE(attendance, 0) = 0 THEN 'no fans (attendance 0/NULL)'
                         ELSE 'some fans' END AS crowd,
                    COUNT(*) AS matches,
                    100.0 * AVG((home_goals_ft > away_goals_ft)::int) AS home_win_pct,
                    AVG(home_goals_ft - away_goals_ft)::float AS avg_margin
             FROM fact_match WHERE is_finished AND season_start_year = 2020 GROUP BY 1, 2 ORDER BY 1, 2""")
st.dataframe(ghost[ghost.league.isin(leagues)], hide_index=True, use_container_width=True)
ref = df[df.season.isin([2019, 2021])].groupby("league").home_win_pct.mean().round(1)
st.caption("Average home win % of the seasons before and after (2019/20, 2021/22): "
           + ", ".join(f"{k}: {v}%" for k, v in ref.items()))
bonus = q("SELECT param_value FROM model_params WHERE param_name = 'home_bonus'")
if not bonus.empty:
    st.metric("Home advantage fitted by the Elo model (rating points)", f"{bonus.iloc[0, 0]:.0f}")
