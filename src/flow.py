"""Optional Prefect orchestration of the same steps (retries = 3).

    python -m src.flow --mode incremental
"""
import argparse

from prefect import flow, task

from src import config
from src import pipeline as p
from src.db import get_engine


@task(retries=3, retry_delay_seconds=5)
def setup(): p.step_setup(get_engine())


@task(retries=3, retry_delay_seconds=5)
def extract(mode, refresh): return p.step_extract.__wrapped__(get_engine(), mode, refresh)


@task
def transform(): return p.step_transform(get_engine())


@task(retries=3, retry_delay_seconds=5)
def load(parsed, official, mode): return p.step_load.__wrapped__(get_engine(), parsed, official, mode)


@task
def dq(stage): return p.step_dq(get_engine(), stage)


@task(retries=3, retry_delay_seconds=5)
def elo(refit): return p.step_elo.__wrapped__(get_engine(), refit)


@task(retries=3, retry_delay_seconds=5)
def sims(scope, n): return p.step_simulations.__wrapped__(get_engine(), scope, n)


@task
def views(): p.step_refresh_views(get_engine())


@flow(name="bundesliga-match-intelligence")
def bundesliga_flow(mode: str = "full", refresh: bool = False, sim_scope: str = "latest",
                    n_sims: int = config.N_SIMS):
    setup()
    extract(mode, refresh)
    parsed, official = transform()
    load(parsed, official, mode)
    dq("core")                      # raises on an ERROR rule -> marts are skipped
    elo(mode == "full")
    sims(sim_scope, n_sims)
    dq("marts")
    views()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="full", choices=["full", "incremental"])
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--sim-scope", default="latest")
    a = ap.parse_args()
    bundesliga_flow(a.mode, a.refresh, a.sim_scope)
