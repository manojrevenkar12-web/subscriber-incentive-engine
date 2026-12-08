"""Off-policy evaluation: what a candidate policy would earn, estimated from the randomised log before it ships.

IPS and self-normalised IPS reweight logged outcomes; doubly robust adds a cross-fitted outcome model so that rows
where the candidate and the log disagree still contribute. Each is compared with the exact truth in the study.
"""

from __future__ import annotations

import numpy as np

from ..models.logs import Logs
from ..policy.engine import Decision


def estimates(dec: Decision, logs: Logs, qhat: np.ndarray, clip: float, metric: str = "margin") -> dict[str, np.ndarray]:
    """Per-row contributions for each estimator (their means are the estimates). ``qhat`` is (n, actions)."""
    y = logs.outcome[metric]
    w = np.minimum(dec.p(logs.action) / logs.propensity, clip)
    j = np.array([dec.names.index(a) for a in logs.action])
    q_logged = qhat[np.arange(len(y)), j]
    dm = np.nansum(dec.probs * np.nan_to_num(qhat), axis=1)
    return {"ips": w * y, "snips": w * y * len(y) / max(w.sum(), 1e-12), "dr": dm + w * (y - q_logged), "dm": dm}


def cross_fit_q(logs: Logs, names: list[str], fit_fn, folds: int, seed: int) -> np.ndarray:
    """Outcome model predictions for every row and action, each row predicted by a model that never saw it."""
    r = np.random.default_rng(seed)
    fold = r.integers(0, folds, len(logs.action))
    q = np.full((len(logs.action), len(names)), np.nan)
    for f in range(folds):
        train, test = fold != f, fold == f
        models = fit_fn(logs.subset(train))
        Xt = logs.X[test]
        for j, a in enumerate(names):
            if a in models.value:
                q[test, j] = models.predict_value(Xt, a)
    return q


def paired_bootstrap(diff: np.ndarray, n: int, alpha: float, seed: int) -> dict:
    r = np.random.default_rng(seed)
    idx = r.integers(0, len(diff), (n, len(diff)))
    m = diff[idx].mean(axis=1)
    return {"mean": float(diff.mean()), "lo": float(np.quantile(m, alpha)), "hi": float(np.quantile(m, 1 - alpha))}
