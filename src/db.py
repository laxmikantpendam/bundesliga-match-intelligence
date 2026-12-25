"""Database helpers: engine, upsert, run log, SQL file runner."""
from contextlib import contextmanager
from typing import Iterator, Optional

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from src import config


def get_engine() -> Engine:
    """Create a SQLAlchemy engine from DATABASE_URL (.env)."""
    return create_engine(config.DATABASE_URL, pool_pre_ping=True)


def run_sql_file(engine: Engine, path) -> None:
    """Execute a whole .sql file (several statements) in one transaction."""
    sql = path.read_text(encoding="utf-8")
    with engine.begin() as conn:
        conn.exec_driver_sql(sql)


def upsert(engine: Engine, df: pd.DataFrame, table: str, key_cols: list,
           conn: Optional[Connection] = None) -> int:
    """Load a DataFrame into `table` with INSERT ... ON CONFLICT (no duplicates).

    If `conn` is given the work happens inside the caller's transaction
    (used to replace the goals of a match atomically).
    """
    if df.empty:
        return 0
    df = df.drop_duplicates(subset=key_cols, keep="last")   # one row per key in one command
    stage = f"stg_{table}"
    cols = list(df.columns)
    update_cols = [c for c in cols if c not in key_cols]
    if update_cols:
        action = "DO UPDATE SET " + ", ".join(f"{c} = EXCLUDED.{c}" for c in update_cols)
    else:
        action = "DO NOTHING"
    sql = (f"INSERT INTO {table} ({', '.join(cols)}) "
           f"SELECT {', '.join(cols)} FROM {stage} "
           f"ON CONFLICT ({', '.join(key_cols)}) {action};")

    def _work(c: Connection) -> None:
        df.to_sql(stage, c, if_exists="replace", index=False, method="multi", chunksize=2000)
        c.execute(text(sql))
        c.execute(text(f"DROP TABLE {stage}"))

    if conn is not None:
        _work(conn)
    else:
        with engine.begin() as c:
            _work(c)
    return len(df)


@contextmanager
def log_step(engine: Engine, step_name: str) -> Iterator[dict]:
    """Write one row to etl_run_log: RUNNING -> SUCCESS / FAILED.

    Inside the `with` block set info["rows_extracted"], info["rows_loaded"],
    info["watermark"]. The run_id is available as info["run_id"].
    """
    with engine.begin() as conn:
        run_id = conn.execute(
            text("INSERT INTO etl_run_log (pipeline_step, status) "
                 "VALUES (:s, 'RUNNING') RETURNING run_id"), {"s": step_name}).scalar()
    info = {"run_id": run_id, "rows_extracted": None, "rows_loaded": None, "watermark": None}
    try:
        yield info
    except Exception as exc:  # noqa: BLE001 - logged and re-raised
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE etl_run_log SET finished_at = now(), status = 'FAILED', "
                     "error_message = :e WHERE run_id = :r"),
                {"e": f"{type(exc).__name__}: {exc}"[:2000], "r": run_id})
        raise
    else:
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE etl_run_log SET finished_at = now(), status = 'SUCCESS', "
                     "rows_extracted = :re, rows_loaded = :rl, watermark = :w WHERE run_id = :r"),
                {"re": info["rows_extracted"], "rl": info["rows_loaded"],
                 "w": info["watermark"], "r": run_id})
