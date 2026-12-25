"""Needs the PostgreSQL database from docker-compose (skipped automatically if unreachable)."""
import pandas as pd
import pytest
from sqlalchemy import text

from src.db import get_engine, upsert


@pytest.fixture()
def engine():
    eng = get_engine()
    try:
        with eng.connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:
        pytest.skip("database not available")
    with eng.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS tmp_upsert_test"))
        c.execute(text("CREATE TABLE tmp_upsert_test (id INT PRIMARY KEY, val TEXT)"))
    yield eng
    with eng.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS tmp_upsert_test"))


def test_upsert_twice_creates_no_duplicates_and_updates_values(engine):
    df = pd.DataFrame({"id": [1, 2], "val": ["a", "b"]})
    upsert(engine, df, "tmp_upsert_test", ["id"])
    upsert(engine, df, "tmp_upsert_test", ["id"])
    upsert(engine, pd.DataFrame({"id": [2], "val": ["B2"]}), "tmp_upsert_test", ["id"])
    with engine.connect() as c:
        rows = c.execute(text("SELECT id, val FROM tmp_upsert_test ORDER BY id")).fetchall()
    assert rows == [(1, "a"), (2, "B2")]
