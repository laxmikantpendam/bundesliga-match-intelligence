"""Extract layer: call OpenLigaDB and save every response as raw JSON.

Raw files:  data/raw/bl1_2024.json        (getmatchdata)
            data/raw/table_bl1_2024.json  (getbltable, the ground truth)
"""
import json
import logging
import time
from pathlib import Path
from typing import Optional

import requests

from src import config

log = logging.getLogger(__name__)


def match_file(league: str, season: int, raw_dir: Path = None) -> Path:
    return (raw_dir or config.RAW_DIR) / f"{league}_{season}.json"


def table_file(league: str, season: int, raw_dir: Path = None) -> Path:
    return (raw_dir or config.RAW_DIR) / f"table_{league}_{season}.json"


def get_data(path: str):
    """Call one endpoint. Retries with back-off; returns JSON or None on failure."""
    url = f"{config.BASE_URL}/{path}"
    for attempt in range(1, config.API_RETRIES + 1):
        try:
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            return response.json()
        except (requests.exceptions.RequestException, ValueError) as error:
            log.warning("Failed (%s/%s): %s -> %s", attempt, config.API_RETRIES, path, error)
            time.sleep(config.API_PAUSE_SECONDS * attempt * 2)
        finally:
            time.sleep(config.API_PAUSE_SECONDS)
    return None


def is_season_closed(matches: list) -> bool:
    """A season is closed (never needs a re-fetch) when it has 306 finished matches."""
    return (len(matches) == config.MATCHES_PER_SEASON
            and all(m.get("matchIsFinished") for m in matches))


def extract_all(leagues=None, seasons=None, mode: str = "full", refresh: bool = False,
                raw_dir: Path = None) -> dict:
    """Download raw files.

    full         : download only files that do not exist yet (or all if refresh=True)
    incremental  : skip closed historical seasons, re-download open/changed ones
    Returns counters for the run log.
    """
    leagues = leagues or list(config.LEAGUES)
    seasons = seasons or range(config.FIRST_SEASON, config.LAST_SEASON + 1)
    raw_dir = raw_dir or config.RAW_DIR
    raw_dir.mkdir(parents=True, exist_ok=True)
    stats = {"calls": 0, "downloaded": 0, "skipped": 0, "failed": 0, "failed_paths": []}

    for league in leagues:
        for season in seasons:
            mf, tf = match_file(league, season, raw_dir), table_file(league, season, raw_dir)
            closed = mf.exists() and is_season_closed(json.loads(mf.read_text(encoding="utf-8")))
            reopen = mode == "incremental" and not closed     # open season: look for changes
            need = {mf: refresh or not mf.exists() or reopen,
                    tf: refresh or not tf.exists() or reopen}
            if not any(need.values()):
                stats["skipped"] += 1
                continue
            for path, target in ((f"getmatchdata/{league}/{season}", mf),
                                 (f"getbltable/{league}/{season}", tf)):
                if not need[target]:
                    continue
                stats["calls"] += 1
                data = get_data(path)
                if data:
                    target.write_text(json.dumps(data), encoding="utf-8")
                    stats["downloaded"] += 1
                    print(path, len(data), "rows")
                else:
                    stats["failed"] += 1
                    stats["failed_paths"].append(path)
    return stats


def load_raw(path: Path) -> Optional[list]:
    """Read one raw file (None if missing)."""
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
