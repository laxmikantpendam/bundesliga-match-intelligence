"""Checkpoint 1-3 evidence: print one full raw match and its result types.

    python scripts/inspect_match.py bl1 2024
"""
import json
import sys

from src.extract.openligadb import load_raw, match_file

league, season = (sys.argv[1], int(sys.argv[2])) if len(sys.argv) > 2 else ("bl1", 2024)
matches = load_raw(match_file(league, season))
print(json.dumps(matches[0], indent=2, ensure_ascii=False))
print("\nResult types of the first 3 matches (check resultName and resultTypeID):")
for m in matches[:3]:
    for r in m["matchResults"]:
        print(m["matchID"], r.get("resultName"), r.get("resultTypeID"), r.get("resultOrderID"),
              r.get("pointsTeam1"), r.get("pointsTeam2"))
print("\nmatches:", len(matches), "| finished:", sum(1 for m in matches if m["matchIsFinished"]))
