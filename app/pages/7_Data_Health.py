import streamlit as st

from common import q, setup

setup("Data Health", "🩺")
st.subheader("Latest pipeline steps (etl_run_log)")
st.dataframe(q("SELECT run_id, pipeline_step, started_at, finished_at, status, rows_extracted, "
               "rows_loaded, watermark, error_message FROM etl_run_log ORDER BY run_id DESC LIMIT 40"),
             hide_index=True, use_container_width=True)

st.subheader("Data-quality results of the latest runs (dq_results)")
dq = q("""SELECT d.rule_name, d.table_name, d.severity, d.passed, d.failed_rows, d.checked_at
          FROM dq_results d
          WHERE d.run_id IN (SELECT MAX(run_id) FROM etl_run_log WHERE pipeline_step = 'dq_core'
                             UNION SELECT MAX(run_id) FROM etl_run_log WHERE pipeline_step = 'dq_marts')
          ORDER BY d.passed, d.severity, d.rule_name""")
c = st.columns(3)
c[0].metric("Rules checked", len(dq))
c[1].metric("Passed", int(dq.passed.sum()) if len(dq) else 0)
c[2].metric("Failed", int((~dq.passed).sum()) if len(dq) else 0)
st.dataframe(dq, hide_index=True, use_container_width=True)

st.subheader("Official table vs rebuilt table: exceptions (table_validation)")
exc = q("""SELECT tv.league_shortcut AS league, tv.season_start_year AS season, dt.team_name,
                  tv.official_points, tv.computed_points, tv.points_diff, tv.reason, tv.reason_documented
           FROM table_validation tv JOIN dim_team dt USING (team_id)
           WHERE tv.points_diff <> 0 ORDER BY 2, 1""")
total = q("SELECT COUNT(*) AS n FROM table_validation").n[0]
st.write(f"{len(exc)} exceptions out of {int(total)} team-seasons.")
st.dataframe(exc, hide_index=True, use_container_width=True)

st.subheader("Season completeness")
st.dataframe(q("""SELECT league_shortcut AS league, season_start_year AS season, COUNT(*) AS matches,
                         SUM(is_finished::int) AS finished,
                         (COUNT(*) = 306 AND BOOL_AND(is_finished)) AS complete
                  FROM fact_match GROUP BY 1, 2 ORDER BY 1, 2"""),
             hide_index=True, use_container_width=True)
