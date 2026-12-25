import plotly.graph_objects as go
import streamlit as st

from common import q, setup

setup("Model Report Card", "📊")
st.write("Parameters were fitted on seasons **2010–2018** only. Everything below uses the "
         "**test seasons 2019–2025** that the model never saw.")
BRIER = """
SELECT f.season_start_year AS season, f.league_shortcut AS league, COUNT(*) AS matches,
  AVG(power(p.p_home - (f.home_goals_ft > f.away_goals_ft)::int, 2)
    + power(p.p_draw - (f.home_goals_ft = f.away_goals_ft)::int, 2)
    + power(p.p_away - (f.home_goals_ft < f.away_goals_ft)::int, 2))::float AS brier_elo,
  AVG(power(p.b_home - (f.home_goals_ft > f.away_goals_ft)::int, 2)
    + power(p.b_draw - (f.home_goals_ft = f.away_goals_ft)::int, 2)
    + power(p.b_away - (f.home_goals_ft < f.away_goals_ft)::int, 2))::float AS brier_baseline
FROM model_predictions p JOIN fact_match f USING (match_id)
WHERE p.is_test AND f.is_finished GROUP BY 1, 2 ORDER BY 2, 1"""
b = q(BRIER)
if b.empty:
    st.warning("No predictions yet.")
    st.stop()
b["skill_%"] = (1 - b.brier_elo / b.brier_baseline) * 100
tot = q("""SELECT AVG(power(p.p_home - (f.home_goals_ft > f.away_goals_ft)::int, 2)
                 + power(p.p_draw - (f.home_goals_ft = f.away_goals_ft)::int, 2)
                 + power(p.p_away - (f.home_goals_ft < f.away_goals_ft)::int, 2))::float AS elo,
                  AVG(power(p.b_home - (f.home_goals_ft > f.away_goals_ft)::int, 2)
                 + power(p.b_draw - (f.home_goals_ft = f.away_goals_ft)::int, 2)
                 + power(p.b_away - (f.home_goals_ft < f.away_goals_ft)::int, 2))::float AS base
           FROM model_predictions p JOIN fact_match f USING (match_id)
           WHERE p.is_test AND f.is_finished""").iloc[0]
c = st.columns(3)
c[0].metric("Brier score: Elo model", f"{tot.elo:.4f}")
c[1].metric("Brier score: naive baseline", f"{tot.base:.4f}")
c[2].metric("Improvement", f"{(1 - tot.elo / tot.base):.1%}", help="1 - Brier(Elo) / Brier(baseline)")
st.caption("Brier score: lower is better. A forecaster that always says 1/3-1/3-1/3 scores 0.667.")
st.dataframe(b.round(4), hide_index=True, use_container_width=True)

CAL = """
WITH u AS (
  SELECT p.p_home AS p, (f.home_goals_ft > f.away_goals_ft)::int AS y FROM model_predictions p JOIN fact_match f USING (match_id) WHERE p.is_test AND f.is_finished
  UNION ALL SELECT p.p_draw, (f.home_goals_ft = f.away_goals_ft)::int FROM model_predictions p JOIN fact_match f USING (match_id) WHERE p.is_test AND f.is_finished
  UNION ALL SELECT p.p_away, (f.home_goals_ft < f.away_goals_ft)::int FROM model_predictions p JOIN fact_match f USING (match_id) WHERE p.is_test AND f.is_finished)
SELECT LEAST(FLOOR(p * 10), 9) AS bucket, AVG(p)::float AS mean_predicted, AVG(y)::float AS actual_frequency,
       COUNT(*) AS n FROM u GROUP BY 1 ORDER BY 1"""
cal = q(CAL)
fig = go.Figure()
fig.add_trace(go.Scatter(x=[0, 1], y=[0, 1], mode="lines", name="perfect", line=dict(dash="dash")))
fig.add_trace(go.Scatter(x=cal.mean_predicted, y=cal.actual_frequency, mode="lines+markers",
                         name="Elo model", text=cal.n, hovertemplate="n=%{text}<extra></extra>"))
fig.update_layout(xaxis_title="Predicted probability", yaxis_title="Actual frequency",
                  title="Calibration (home win, draw and away win pooled)", height=480)
st.plotly_chart(fig, use_container_width=True)
st.dataframe(cal.rename(columns={"bucket": "bucket (x0.1)"}).round(3), hide_index=True,
             use_container_width=True)
params = q("SELECT param_name AS parameter, param_value AS value FROM model_params ORDER BY 1")
with st.expander("Fitted parameters"):
    st.dataframe(params, hide_index=True)
st.subheader("Where the model works - and where it does not")
st.markdown("""
- **Works:** ranks teams and beats the naive home/draw/away baseline on seasons it never saw.
- **Weak spots:** draws are hard to predict (the model never sees a draw as the single most likely
  outcome); early-season matches and promoted teams use ratings that are still uncertain;
  transfers, injuries and managers are invisible to Elo.
- **Simulation:** ratings are fixed during a simulation, so title and relegation probabilities are a
  little too confident.
""")
