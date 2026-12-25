"""Scoring: multi-class Brier score, calibration table and the naive baseline."""
import numpy as np
import pandas as pd


def outcome_onehot(home_goals, away_goals) -> np.ndarray:
    """Columns: home win, draw, away win."""
    hg, ag = np.asarray(home_goals), np.asarray(away_goals)
    return np.column_stack([hg > ag, hg == ag, hg < ag]).astype(float)


def brier_score(probs: np.ndarray, onehot: np.ndarray) -> float:
    """Multi-class Brier: mean over matches of the summed squared error (0 best, 2 worst)."""
    probs, onehot = np.asarray(probs, float), np.asarray(onehot, float)
    return float(np.mean(np.sum((probs - onehot) ** 2, axis=1)))


def baseline_rates(train: pd.DataFrame) -> dict:
    """Historical home/draw/away rates per league from the training seasons."""
    out = {}
    for league, g in train.groupby("league_shortcut"):
        y = outcome_onehot(g["home_goals_ft"], g["away_goals_ft"]).mean(axis=0)
        out[league] = tuple(float(v) for v in y)
    return out


def calibration_table(probs: np.ndarray, onehot: np.ndarray, bins: int = 10) -> pd.DataFrame:
    """Predicted-probability buckets vs actual frequency (all three outcomes pooled)."""
    p, y = np.asarray(probs).ravel(), np.asarray(onehot).ravel()
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    rows = []
    for b in range(bins):
        mask = idx == b
        if mask.any():
            rows.append({"bucket": f"{edges[b]:.1f}-{edges[b + 1]:.1f}",
                         "mean_predicted": float(p[mask].mean()),
                         "actual_frequency": float(y[mask].mean()), "n": int(mask.sum())})
    return pd.DataFrame(rows)
