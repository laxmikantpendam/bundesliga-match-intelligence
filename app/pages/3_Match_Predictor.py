import numpy as np
import plotly.graph_objects as go
import streamlit as st
from math import factorial

from common import q, setup
from src.model.elo import outcome_probs
from src.model.simulate import goal_means

setup("Match Predictor", "🔮")
params = q("SELECT param_name, param_value FROM model_params").set_index("param_name").param_value
if "goal_beta" not in params:
    st.warning("Model parameters are missing. Run the pipeline first.")
    st.stop()

# latest rating of every team (rating after its last match)
ratings = q("""SELECT DISTINCT ON (e.team_id) e.team_id, dt.team_name, e.rating_after AS rating,
                      m.kickoff_utc
               FROM elo_rating e JOIN fact_match m USING (match_id) JOIN dim_team dt USING (team_id)
               ORDER BY e.team_id, m.kickoff_utc DESC""")
ratings["rating"] = ratings["rating"].astype(float)
ratings = ratings.sort_values("rating", ascending=False)
names = ratings.team_name.tolist()
c1, c2 = st.columns(2)
home = c1.selectbox("Home team", names, index=0)
away = c2.selectbox("Away team", names, index=min(1, len(names) - 1))
if home == away:
    st.warning("Pick two different teams.")
    st.stop()
r_h = float(ratings.loc[ratings.team_name == home, "rating"].iloc[0])
r_a = float(ratings.loc[ratings.team_name == away, "rating"].iloc[0])
ph, pdw, pa = (float(x) for x in outcome_probs(r_h - r_a + params["home_bonus"], params["draw_theta"]))

m = st.columns(3)
m[0].metric(f"{home} win", f"{ph:.1%}")
m[1].metric("Draw", f"{pdw:.1%}")
m[2].metric(f"{away} win", f"{pa:.1%}")
st.caption(f"Elo: {home} {r_h:.0f} vs {away} {r_a:.0f} (home bonus {params['home_bonus']:.0f})")

lam_h, lam_a = (float(v) for v in goal_means(r_h, r_a, params.to_dict()))
g = np.arange(0, 7)
pois = lambda lam: np.array([np.exp(-lam) * lam ** k / factorial(int(k)) for k in g])
grid = np.outer(pois(lam_h), pois(lam_a))
fig = go.Figure(go.Heatmap(z=grid, x=g, y=g, colorscale="Blues", text=np.round(grid * 100, 1),
                           texttemplate="%{text}%", hovertemplate="%{y}:%{x}  %{z:.2%}<extra></extra>"))
fig.update_layout(xaxis_title=f"{away} goals", yaxis_title=f"{home} goals", height=520)
st.subheader("Scoreline probabilities")
st.plotly_chart(fig, use_container_width=True)
top = sorted(((grid[i, j], i, j) for i in g for j in g), reverse=True)[:5]
st.write("**Most likely scorelines:** " + " · ".join(f"{i}:{j} ({p:.1%})" for p, i, j in top))
st.caption(f"Expected goals: {home} {lam_h:.2f} – {away} {lam_a:.2f}. "
           "The goal model is separate from the win/draw/loss conversion, so the two can differ slightly.")
