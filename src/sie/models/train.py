"""Models the engine uses, all LightGBM on the batch features:

- churn: cancels within 8 weeks with no offer (what churn-score targeting uses);
- abuse: multi-account promo abuse, from investigation labels;
- payment: an unrecovered failed charge ahead;
- value: one regressor per action (a T-learner) for the outcome the policy optimises, 26-week margin by default.

``feature_set`` lets an ablation take feature groups away; ``target`` lets the myopic ablation optimise early revenue.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import lightgbm as lgb
import numpy as np
import pandas as pd

from .logs import Logs


@dataclass
class Models:
    features: list[str]
    target: str
    churn: lgb.LGBMClassifier | None = None
    abuse: lgb.LGBMClassifier | None = None
    payment: lgb.LGBMClassifier | None = None
    value: dict[str, lgb.LGBMRegressor] = field(default_factory=dict)

    def predict_value(self, X: pd.DataFrame, action: str) -> np.ndarray:
        return self.value[action].predict(X[self.features])

    def p(self, which: str, X: pd.DataFrame) -> np.ndarray:
        m = getattr(self, which)
        return m.predict_proba(X[self.features])[:, 1] if m is not None else np.zeros(len(X))


def _clf(params: dict, seed: int) -> lgb.LGBMClassifier:
    return lgb.LGBMClassifier(**params, random_state=seed, n_jobs=1, deterministic=True, force_row_wise=True)


def _reg(params: dict, seed: int) -> lgb.LGBMRegressor:
    return lgb.LGBMRegressor(**params, random_state=seed, n_jobs=1, deterministic=True, force_row_wise=True)


def fit(logs: Logs, features: list[str], P: dict, seed: int, target: str = "margin", risk: tuple[str, ...] = ("abuse", "payment")) -> Models:
    params = P["model"]["lgbm"]
    X = logs.X[features]
    m = Models(features, target)
    none = logs.action == "none"
    act_rows = ~logs.lapsed
    m.churn = _clf(params, seed).fit(X[none & act_rows], 1 - (logs.outcome["retained_8w"][none & act_rows] > 0.5))
    if "abuse" in risk:
        m.abuse = _clf(params, seed).fit(X[act_rows], logs.abuse_label[act_rows])
    if "payment" in risk:
        m.payment = _clf(params, seed).fit(X, logs.pay_label)
    for a in np.unique(logs.action):
        rows = logs.action == a
        m.value[a] = _reg(params, seed).fit(X[rows], logs.outcome[target][rows])
    return m
