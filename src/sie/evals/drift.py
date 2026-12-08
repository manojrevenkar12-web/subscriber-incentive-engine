"""Drift: population stability index of every feature and of the churn score, decision week against training."""

from __future__ import annotations

import numpy as np
import pandas as pd


def psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    expected, actual = np.asarray(expected, float), np.asarray(actual, float)
    qs = np.unique(np.quantile(expected, np.linspace(0, 1, bins + 1)))
    if len(qs) < 3:  # (near-)constant feature: compare category shares
        vals = np.unique(np.concatenate([expected, actual]))
        e = np.array([(expected == v).mean() for v in vals])
        a = np.array([(actual == v).mean() for v in vals])
    else:
        qs[0], qs[-1] = -np.inf, np.inf
        e = np.histogram(expected, qs)[0] / len(expected)
        a = np.histogram(actual, qs)[0] / len(actual)
    e, a = np.clip(e, 1e-4, None), np.clip(a, 1e-4, None)
    return float(np.sum((a - e) * np.log(a / e)))


def report(train: pd.DataFrame, live: pd.DataFrame, score_train: np.ndarray, score_live: np.ndarray, D: dict) -> dict:
    feats = {c: psi(train[c].to_numpy(), live[c].to_numpy()) for c in train.columns}
    top = sorted(feats.items(), key=lambda kv: -kv[1])[:5]
    s = psi(score_train, score_live)
    alarmed = [c for c, v in feats.items() if v > D["psi_alarm"]]
    return {"score_psi": s, "alarm": bool(alarmed) or s > D["score_psi_alarm"], "features_alarmed": alarmed, "top": [{"feature": c, "psi": v} for c, v in top]}
