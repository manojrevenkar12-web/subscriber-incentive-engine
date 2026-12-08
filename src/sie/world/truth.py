"""The answer key for a cohort: exact expected outcomes of every allowed action for every customer."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .customers import Population
from .dynamics import METRICS, draws, expected, sample, schedule


@dataclass
class Outcomes:
    """``values[metric][action]`` is an array over customers; NaN where the action is not allowed for that customer."""

    actions: list[str]
    values: dict[str, dict[str, np.ndarray]]

    def of(self, metric: str, chosen: np.ndarray) -> np.ndarray:
        """Per-customer value of the chosen action (chosen is an array of action names)."""
        out = np.full(len(chosen), np.nan)
        for a in self.actions:
            m = chosen == a
            out[m] = self.values[metric][a][m]
        return out


def groups(pop: Population, A: dict) -> dict[str, tuple[np.ndarray, dict]]:
    return {"active": (np.flatnonzero(~pop.lapsed), A["active"]), "lapsed": (np.flatnonzero(pop.lapsed), A["lapsed"])}


def action_names(A: dict) -> list[str]:
    names: list[str] = []
    for g in ("active", "lapsed"):
        names += [a for a in A[g] if a not in names]
    return names


def allowed(pop: Population, A: dict) -> dict[str, np.ndarray]:
    """Boolean mask per action: active customers get active actions, lapsed customers lapsed ones."""
    return {a: np.where(pop.lapsed, a in A["lapsed"], a in A["active"]) for a in action_names(A)}


def _run(pop: Population, A: dict, early: int, fn) -> Outcomes:
    names = action_names(A)
    vals = {k: {a: np.full(pop.n, np.nan) for a in names} for k in METRICS}
    for _, (idx, specs) in groups(pop, A).items():
        for a, spec in specs.items():
            res = fn(idx, schedule(pop, idx, a, spec))
            for k in METRICS:
                vals[k][a][idx] = res[k]
    return Outcomes(names, vals)


def truth(pop: Population, A: dict, early: int) -> Outcomes:
    return _run(pop, A, early, lambda idx, s: expected(pop, idx, s, early))


def realised(pop: Population, A: dict, early: int) -> Outcomes:
    u = draws(pop)
    return _run(pop, A, early, lambda idx, s: sample(pop, idx, s, u, early))
