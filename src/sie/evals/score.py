"""Score a policy against the answer key: the exact expected outcome of its action mix for every customer."""

from __future__ import annotations

import numpy as np

from ..policy.engine import Decision
from ..world.truth import Outcomes


def per_customer(dec: Decision, T: Outcomes, metric: str) -> np.ndarray:
    out = np.zeros(dec.probs.shape[0])
    for j, a in enumerate(dec.names):
        v = T.values[metric][a]
        w = dec.probs[:, j]
        out += np.where(w > 0, w * np.nan_to_num(v), 0.0)
    return out


def wasted_spend(dec: Decision, T: Outcomes) -> np.ndarray:
    """Discount spend on customers for whom the offer truly lost money against no offer."""
    out = np.zeros(dec.probs.shape[0])
    base = T.values["margin"]["none"]
    for j, a in enumerate(dec.names):
        if a == "none":
            continue
        loss = np.nan_to_num(T.values["margin"][a]) < base
        out += dec.probs[:, j] * np.where(loss, np.nan_to_num(T.values["spend"][a]), 0.0)
    return out


def bootstrap_mean(x: np.ndarray, n: int, alpha: float, seed: int) -> dict:
    r = np.random.default_rng(seed)
    idx = r.integers(0, len(x), (n, len(x)))
    means = x[idx].mean(axis=1)
    return {"mean": float(x.mean()), "lo": float(np.quantile(means, alpha / 2)), "hi": float(np.quantile(means, 1 - alpha / 2))}
