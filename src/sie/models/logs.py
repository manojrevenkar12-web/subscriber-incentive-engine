"""The historical decision log the engine learns from: features at decision time, the action the randomised logging
policy took, its propensity, and the outcome that followed. Labels are what the business could observe later."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..world.customers import Population, rng_for
from ..world.truth import Outcomes


@dataclass
class Logs:
    X: pd.DataFrame
    lapsed: np.ndarray
    action: np.ndarray
    propensity: np.ndarray
    outcome: dict[str, np.ndarray]  # realised outcome of the logged action, per metric
    abuse_label: np.ndarray  # from fraud investigations: most abusers found, a few false accusations
    pay_label: np.ndarray  # had an unrecovered failed charge in the horizon

    def subset(self, m: np.ndarray) -> Logs:
        return Logs(
            self.X[m], self.lapsed[m], self.action[m], self.propensity[m], {k: v[m] for k, v in self.outcome.items()}, self.abuse_label[m], self.pay_label[m]
        )


def logging_policy(pop: Population, A: dict) -> tuple[np.ndarray, np.ndarray]:
    r = rng_for("logging-policy", pop.split, pop.seed)
    act = np.empty(pop.n, dtype=object)
    prop = np.zeros(pop.n)
    for g, mask in (("active", ~pop.lapsed), ("lapsed", pop.lapsed)):
        names = list(A["logging"][g])
        p = np.array([A["logging"][g][a] for a in names])
        idx = np.flatnonzero(mask)
        pick = r.choice(len(names), len(idx), p=p / p.sum())
        act[idx] = np.array(names, dtype=object)[pick]
        prop[idx] = (p / p.sum())[pick]
    return act, prop


def build_logs(pop: Population, X: pd.DataFrame, realised: Outcomes, A: dict) -> Logs:
    act, prop = logging_policy(pop, A)
    out = {k: realised.of(k, act) for k in realised.values}
    r = rng_for("investigations", pop.split, pop.seed)
    u = r.random(pop.n)
    abuse = (pop.abuser & (u < 0.8)) | (~pop.abuser & (u < 0.005))
    return Logs(X, pop.lapsed.copy(), act, prop, out, abuse.astype(int), (out["failed"] > 0).astype(int))
