"""Create FAKE raw files in the exact OpenLigaDB shape, for offline testing and demos.

    RAW_DIR=data/raw_fake python scripts/make_fake_raw.py
    RAW_DIR=data/raw_fake python -m src.pipeline --skip-extract

Contains deliberate imperfections (missing half-time, missing goals, one points deduction,
empty stadiums in 2020) so that validation and data-quality code has something to find.
"""
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

RAW = Path(os.getenv("RAW_DIR", "data/raw_fake"))
RAW.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(7)
N_TEAMS_POOL = 40
NAMES = [f"Team {i:02d}" for i in range(N_TEAMS_POOL)]
strength = {i: rng.normal(0, 0.35) for i in range(N_TEAMS_POOL)}
bl1 = list(range(0, 18))
bl2 = list(range(18, 36))
goal_id = [1]
match_id = [1000]


def round_robin(teams):
    """Circle method: 17 rounds, then the same 17 with home/away swapped = 34 matchdays."""
    t = teams[:]
    n = len(t)
    first = []
    for r in range(n - 1):
        pairs = [(t[i], t[n - 1 - i]) if (i + r) % 2 == 0 else (t[n - 1 - i], t[i])
                 for i in range(n // 2)]
        first.append(pairs)
        t = [t[0]] + [t[-1]] + t[1:-1]
    second = [[(b, a) for a, b in rnd] for rnd in first]
    return first + second


def team_obj(i):
    return {"teamId": 100 + i, "teamName": NAMES[i], "shortName": f"T{i:02d}",
            "teamIconUrl": f"https://example.org/{i}.png", "shortName_": None}


def make_season(league, season, teams):
    matches, table = [], {t: [0, 0, 0, 0] for t in teams}  # pts, gf, ga, played
    rounds = round_robin([int(x) for x in rng.permutation(teams)])
    start = datetime(season, 8, 15, 15, 30)
    for md, pairs in enumerate(rounds, start=1):
        kick = start + timedelta(days=7 * (md - 1) + (0 if md < 18 else 21))
        for k, (h, a) in enumerate(pairs):
            lam_h = np.exp(0.30 + strength[h] - strength[a] * 0.8)
            lam_a = np.exp(0.05 + strength[a] - strength[h] * 0.8)
            gh, ga = int(rng.poisson(lam_h)), int(rng.poisson(lam_a))
            minutes = sorted(rng.integers(1, 91, size=gh + ga).tolist())
            owners = ["h"] * gh + ["a"] * ga
            rng.shuffle(owners)
            sh = sa = 0
            goals, ht_h, ht_a = [], 0, 0
            for m_, o in zip(minutes, owners):
                sh += o == "h"
                sa += o == "a"
                if m_ <= 45:
                    ht_h, ht_a = sh, sa
                goals.append({"goalID": goal_id[0], "scoreTeam1": sh, "scoreTeam2": sa,
                              "matchMinute": m_, "goalGetterID": 5000 + int(rng.integers(0, 400)),
                              "goalGetterName": f"Player {int(rng.integers(0, 400))}",
                              "isPenalty": bool(rng.random() < 0.09),
                              "isOwnGoal": bool(rng.random() < 0.03),
                              "isOvertime": bool(m_ == 90 and rng.random() < 0.4)})
                goal_id[0] += 1
            results = [{"resultName": "Halbzeit", "pointsTeam1": ht_h, "pointsTeam2": ht_a,
                        "resultOrderID": 1, "resultTypeID": 1},
                       {"resultName": "Endergebnis", "pointsTeam1": gh, "pointsTeam2": ga,
                        "resultOrderID": 2, "resultTypeID": 2}]
            if rng.random() < 0.01:                 # volunteers forgot half-time
                results = results[1:]
            if rng.random() < 0.01 and goals:       # volunteers forgot a goal
                goals = goals[:-1]
            crowd = 0 if season == 2020 else int(rng.integers(15000, 80000))
            matches.append({
                "matchID": match_id[0], "matchDateTime": kick.isoformat(),
                "matchDateTimeUTC": (kick - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "leagueId": 1, "leagueName": f"{'1' if league == 'bl1' else '2'}. Bundesliga "
                                             f"{season}/{season + 1}",
                "leagueSeason": season, "leagueShortcut": league,
                "group": {"groupName": f"{md}. Spieltag", "groupOrderID": md, "groupID": md},
                "team1": team_obj(h), "team2": team_obj(a),
                "lastUpdateDateTime": (kick + timedelta(hours=3)).isoformat(),
                "matchIsFinished": True, "matchResults": results, "goals": goals,
                "location": {"locationID": 200 + h, "locationCity": f"City {h}",
                             "locationStadium": f"Stadium {h}"},
                "numberOfViewers": None if rng.random() < 0.02 else crowd})
            match_id[0] += 1
            for t, f_, a_ in ((h, gh, ga), (a, ga, gh)):
                table[t][1] += f_; table[t][2] += a_; table[t][3] += 1
                table[t][0] += 3 if f_ > a_ else 1 if f_ == a_ else 0
    return matches, table


def official_table(table, deduct=None):
    rows = []
    for t, (pts, gf, ga, played) in table.items():
        rows.append({"teamInfoId": 100 + t, "teamName": NAMES[t], "shortName": f"T{t:02d}",
                     "teamIconUrl": "", "points": pts - (6 if t == deduct else 0),
                     "opponentGoals": ga, "goals": gf, "matches": played,
                     "won": 0, "lost": 0, "draw": 0, "goalDiff": gf - ga})
    return sorted(rows, key=lambda r: (-r["points"], -r["goalDiff"], -r["goals"]))


for season in range(2010, 2026):
    m1, t1 = make_season("bl1", season, bl1)
    m2, t2 = make_season("bl2", season, bl2)
    deduct = bl2[5] if season == 2016 else None
    for league, matches, table, d in (("bl1", m1, t1, None), ("bl2", m2, t2, deduct)):
        (RAW / f"{league}_{season}.json").write_text(json.dumps(matches))
        (RAW / f"table_{league}_{season}.json").write_text(json.dumps(official_table(table, d)))
    rank1 = sorted(t1, key=lambda t: (-t1[t][0], -(t1[t][1] - t1[t][2])))
    rank2 = sorted(t2, key=lambda t: (-t2[t][0], -(t2[t][1] - t2[t][2])))
    down, up = rank1[-3:], rank2[:3]                  # promotion / relegation
    bl1 = [t for t in bl1 if t not in down] + up
    bl2 = [t for t in bl2 if t not in up] + down
print("fake raw files written to", RAW)
