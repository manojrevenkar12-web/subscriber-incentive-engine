"""Decision policies. Each returns, per customer, a probability over actions (exploration included), so the same
object can be scored on the truth, deployed, or evaluated off-policy."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..models.train import Models
from .guard import allowed_actions


@dataclass
class Decision:
    names: list[str]
    probs: np.ndarray  # (n, len(names))
    chosen: np.ndarray  # greedy action per customer (names)
    predicted: np.ndarray  # (n, len(names)) predicted value, NaN where not allowed

    def p(self, action: np.ndarray) -> np.ndarray:
        idx = np.array([self.names.index(a) for a in action])
        return self.probs[np.arange(len(action)), idx]


def _names(A: dict) -> list[str]:
    return list(dict.fromkeys(list(A["active"]) + list(A["lapsed"])))


def _deterministic(names: list[str], chosen: np.ndarray, pred: np.ndarray | None = None) -> Decision:
    probs = np.zeros((len(chosen), len(names)))
    for j, a in enumerate(names):
        probs[chosen == a, j] = 1.0
    return Decision(names, probs, chosen, pred if pred is not None else np.full(probs.shape, np.nan))


def no_offers(X: pd.DataFrame, lapsed: np.ndarray, A: dict) -> Decision:
    return _deterministic(_names(A), np.full(len(X), "none", dtype=object))


def rules(X: pd.DataFrame, lapsed: np.ndarray, A: dict, R: dict, compliant: bool = False) -> Decision:
    """The status quo: a skip streak or a support contact earns a discount; lapsed customers get the legacy voucher."""
    trig = (X["skip_streak"].to_numpy() >= R["skip_streak"]) | (X["support_contacts_8w"].to_numpy() >= 1)
    chosen = np.where(lapsed, "winback_optin" if compliant else R["lapsed_action"], np.where(trig, R["active_action"], "none"))
    return _deterministic(_names(A), chosen.astype(object))


def churn_targeting(X: pd.DataFrame, lapsed: np.ndarray, A: dict, models: Models, C: dict) -> Decision:
    """The model alone: the highest churn scores get the big discount; every lapsed customer gets a compliant voucher."""
    risk = models.p("churn", X)
    act = ~lapsed
    cut = np.quantile(risk[act], 1 - C["top_share"]) if act.any() else np.inf
    chosen = np.where(lapsed, "winback_optin", np.where(risk >= cut, C["action"], "none"))
    return _deterministic(_names(A), chosen.astype(object))


def engine(
    X: pd.DataFrame,
    lapsed: np.ndarray,
    A: dict,
    models: Models,
    P: dict,
    *,
    use_abuse: bool = True,
    use_payment: bool = True,
    enforce_consent: bool = True,
    explore: bool = True,
) -> Decision:
    """Predicted value per allowed action; the best one if it beats no offer by the minimum gain; a little exploration."""
    G = P["guard"]
    names = _names(A)
    p_abuse = models.p("abuse", X) if use_abuse and models.abuse is not None else None
    p_pay = models.p("payment", X) if use_payment and models.payment is not None else None
    ok = allowed_actions(X, lapsed, A, G, p_abuse, p_pay, enforce_consent)
    pred = np.full((len(X), len(names)), np.nan)
    for j, a in enumerate(names):
        if a in models.value and ok[a].any():
            v = models.predict_value(X, a)
            pred[:, j] = np.where(ok[a], v, np.nan)
    none = names.index("none")
    gain = pred - pred[:, [none]]
    gain[:, none] = 0.0
    gain = np.where(np.isnan(gain), -np.inf, gain)
    best = np.argmax(gain, axis=1)
    best = np.where(gain[np.arange(len(X)), best] >= G["min_gain_eur"], best, none)
    chosen = np.array(names, dtype=object)[best]
    allowed = np.isfinite(gain)
    eps = P["exploration"] if explore else 0.0
    probs = allowed / allowed.sum(axis=1, keepdims=True) * eps
    probs[np.arange(len(X)), best] += 1 - eps
    return Decision(names, probs, chosen, pred)
