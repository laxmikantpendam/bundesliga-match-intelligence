"""One-command pipeline:  python -m src.pipeline --mode full|incremental

extract -> transform -> load -> validate table -> DQ(core) -> Elo -> simulations
        -> DQ(marts) -> refresh materialized views

Every step is written to etl_run_log and retried up to 3 times. If an ERROR data-quality
rule fails, the mart tables (Elo, simulations) are NOT refreshed.
"""
import argparse
import logging
import sys
import time
from functools import wraps

import pandas as pd

from src import config
from src.db import get_engine, log_step, run_sql_file
from src.extract.openligadb import extract_all, load_raw, match_file, table_file
from src.load.loader import load_all
from src.load.validation import load_validation
from src.model.mart import run_simulations, update_elo
from src.quality.rules import has_blocking_failure, run_rules
from src.transform.parse import parse_matches, parse_table

log = logging.getLogger("pipeline")


class DataQualityError(RuntimeError):
    """Raised when an ERROR rule fails: stops the mart refresh."""


def with_retries(retries: int = 3, delay: float = 2.0):
    """Own retry decorator (a Prefect @task(retries=3) does the same job, see src/flow.py)."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            for attempt in range(1, retries + 1):
                try:
                    return fn(*args, **kwargs)
                except DataQualityError:
                    raise                                   # retrying cannot fix bad data
                except Exception as exc:  # noqa: BLE001
                    log.warning("%s failed (attempt %s/%s): %s", fn.__name__, attempt, retries, exc)
                    if attempt == retries:
                        raise
                    time.sleep(delay * attempt)
        return wrapper
    return deco


# ----------------------------------------------------------------- steps
def step_setup(engine) -> None:
    run_sql_file(engine, config.SQL_DIR / "01_schema.sql")
    run_sql_file(engine, config.SQL_DIR / "02_indexes.sql")


@with_retries(3)
def step_extract(engine, mode: str, refresh: bool) -> dict:
    with log_step(engine, "extract") as info:
        stats = extract_all(mode=mode, refresh=refresh)
        info["rows_extracted"] = stats["downloaded"]
        info["watermark"] = f"calls={stats['calls']} skipped={stats['skipped']} failed={stats['failed']}"
        if stats["failed"]:
            log.warning("Failed downloads (reported, not hidden): %s", stats["failed_paths"])
    return stats


def step_transform(engine) -> tuple:
    """Raw files -> DataFrames. Works without any API call."""
    with log_step(engine, "transform") as info:
        parsed, tables = [], []
        for league in config.LEAGUES:
            for season in range(config.FIRST_SEASON, config.LAST_SEASON + 1):
                raw = load_raw(match_file(league, season))
                if raw is None:
                    log.warning("Missing raw file: %s %s", league, season)
                    continue
                parsed.append(parse_matches(raw, league, season))
                tbl = load_raw(table_file(league, season))
                if tbl:
                    tables.append(parse_table(tbl, league, season))
        official = pd.concat(tables, ignore_index=True) if tables else pd.DataFrame()
        info["rows_extracted"] = int(sum(len(p["matches"]) for p in parsed))
    return parsed, official


@with_retries(3)
def step_load(engine, parsed: list, official: pd.DataFrame, mode: str) -> dict:
    with log_step(engine, "load_core") as info:
        out = load_all(engine, parsed, mode)
        info["rows_loaded"] = out["matches"] + out["goals"]
        info["watermark"] = f"skipped_unchanged={out['skipped_unchanged']}"
    with log_step(engine, "load_table_validation") as info:
        info["rows_loaded"] = load_validation(engine, official)
    return out


def step_dq(engine, stage: str) -> pd.DataFrame:
    with log_step(engine, f"dq_{stage}") as info:
        results = run_rules(engine, info["run_id"], stage)
        info["rows_loaded"] = len(results)
        failed = results[~results["passed"]]
        info["watermark"] = f"failed_rules={len(failed)}"
    for r in failed.itertuples():
        log.warning("DQ %s %s: %s (%s rows)", r.severity, r.rule_name, "FAILED", r.failed_rows)
    if has_blocking_failure(results):
        raise DataQualityError("ERROR data-quality rule failed; mart refresh stopped")
    return results


@with_retries(3)
def step_elo(engine, refit: bool) -> dict:
    with log_step(engine, "update_elo") as info:
        out = update_elo(engine, refit=refit)
        info["rows_loaded"] = out["elo_rows"]
        info["watermark"] = f"refit={out['refit']}"
    return out


@with_retries(3)
def step_simulations(engine, scope: str, n_sims: int) -> int:
    with log_step(engine, "simulations") as info:
        n = run_simulations(engine, scope=scope, n_sims=n_sims)
        info["rows_loaded"] = n
    return n


def step_refresh_views(engine) -> None:
    with log_step(engine, "refresh_materialized_views"):
        with engine.begin() as conn:
            conn.exec_driver_sql("REFRESH MATERIALIZED VIEW mv_team_match")


# ----------------------------------------------------------------- main
def run(mode: str = "full", refresh: bool = False, skip_extract: bool = False,
        sim_scope: str = "latest", n_sims: int = config.N_SIMS) -> None:
    engine = get_engine()
    step_setup(engine)
    if not skip_extract:
        step_extract(engine, mode, refresh)
    parsed, official = step_transform(engine)
    if not parsed:
        raise SystemExit("No raw files found in data/raw. Run without --skip-extract first.")
    step_load(engine, parsed, official, mode)
    step_dq(engine, "core")                         # raises -> marts are not refreshed
    step_elo(engine, refit=(mode == "full"))
    step_simulations(engine, sim_scope, n_sims)
    step_dq(engine, "marts")
    step_refresh_views(engine)
    log.info("Pipeline finished OK (mode=%s)", mode)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Bundesliga Match Intelligence pipeline")
    parser.add_argument("--mode", choices=["full", "incremental"], default="full",
                        help="full = rebuild everything from raw files; "
                             "incremental = only open seasons / changed matches")
    parser.add_argument("--refresh", action="store_true", help="re-download all raw files")
    parser.add_argument("--skip-extract", action="store_true",
                        help="rebuild the database from data/raw only (no API call)")
    parser.add_argument("--sim-scope", default="latest",
                        help="'latest', 'all' or a season such as 2024")
    parser.add_argument("--n-sims", type=int, default=config.N_SIMS)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        run(args.mode, args.refresh, args.skip_extract, args.sim_scope, args.n_sims)
    except DataQualityError as exc:
        log.error(str(exc))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
