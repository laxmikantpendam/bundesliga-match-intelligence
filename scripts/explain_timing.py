"""Q18 helper: run the rolling-form query before and after the index/materialized view
and print both execution times. Paste them in the report.

    python scripts/explain_timing.py
"""
import re

from sqlalchemy import text

from src.db import get_engine

QUERY = """EXPLAIN (ANALYZE, BUFFERS)
SELECT t.team_id, t.kickoff_utc, t.points,
       SUM(t.points) OVER (PARTITION BY t.team_id ORDER BY t.kickoff_utc
                           ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) AS form_last_5
FROM {src} t WHERE t.is_finished AND t.team_id = :team ORDER BY t.kickoff_utc"""


def timing(conn, src, team, runs=5):
    best = None
    for _ in range(runs):
        plan = "\n".join(r[0] for r in conn.execute(text(QUERY.format(src=src)), {"team": team}))
        ms = float(re.search(r"Execution Time: ([\d.]+) ms", plan).group(1))
        best = ms if best is None else min(best, ms)
    return best, plan


engine = get_engine()
with engine.begin() as conn:
    team = conn.execute(text("SELECT team_id FROM dim_team ORDER BY team_id LIMIT 1")).scalar()
    for ix in ("idx_fm_home_kickoff", "idx_fm_away_kickoff", "idx_mvtm_team_kickoff"):
        conn.execute(text(f"DROP INDEX IF EXISTS {ix}"))
    conn.execute(text("ANALYZE fact_match"))
    before, plan_b = timing(conn, "v_team_match", team)
    conn.execute(text("REFRESH MATERIALIZED VIEW mv_team_match"))
    conn.execute(text("CREATE INDEX idx_mvtm_team_kickoff ON mv_team_match (team_id, kickoff_utc)"))
    conn.execute(text("CREATE INDEX idx_fm_home_kickoff ON fact_match (home_team_id, kickoff_utc)"))
    conn.execute(text("CREATE INDEX idx_fm_away_kickoff ON fact_match (away_team_id, kickoff_utc)"))
    conn.execute(text("ANALYZE mv_team_match"))
    after, plan_a = timing(conn, "mv_team_match", team)
print("BEFORE (view, no index):\n", plan_b, "\n\nAFTER (materialized view + index):\n", plan_a)
print(f"\nBest of 5 runs: before = {before:.3f} ms, after = {after:.3f} ms, "
      f"speed-up = {before / after:.1f}x")
