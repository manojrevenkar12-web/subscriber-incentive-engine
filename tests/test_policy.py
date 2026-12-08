import numpy as np
import pandas as pd

from sie.features.schema import FEATURES
from sie.policy.guard import allowed_actions


def _X(n, optout=0.0):
    X = pd.DataFrame(np.zeros((n, len(FEATURES))), columns=FEATURES)
    X["marketing_optout"] = optout
    return X


def test_consent_guard_blocks_silent_winback(A, P):
    lapsed = np.ones(5, bool)
    ok = allowed_actions(_X(5), lapsed, A, P["guard"], None, None)
    assert not ok["winback_silent"].any()
    assert ok["winback_optin"].all()
    off = allowed_actions(_X(5), lapsed, A, P["guard"], None, None, enforce_consent=False)
    assert off["winback_silent"].all()


def test_risk_guards_block_discounts_but_not_pause(A, P):
    lapsed = np.zeros(3, bool)
    p_abuse = np.array([0.9, 0.1, 0.1])
    p_pay = np.array([0.1, 0.9, 0.1])
    ok = allowed_actions(_X(3), lapsed, A, P["guard"], p_abuse, p_pay)
    assert ok["disc30x2"].tolist() == [False, False, True]
    assert ok["pause"].all()  # no discount in a pause: risk does not block it
    assert ok["none"].all()


def test_optout_gets_nothing_but_none(A, P):
    ok = allowed_actions(_X(2, optout=1.0), np.array([False, True]), A, P["guard"], None, None)
    assert ok["none"].all()
    for a in ("disc15x3", "disc30x2", "pause", "winback_optin"):
        assert not ok[a].any()


class _FakeModels:
    """Value = a fixed table; no risk models."""

    features = FEATURES
    abuse = payment = None

    def __init__(self, table):
        self.value = {a: None for a in table}
        self.table = table

    def predict_value(self, X, a):
        return np.full(len(X), self.table[a], float)

    def p(self, which, X):
        return np.zeros(len(X))


def test_engine_needs_minimum_gain_and_explores(A, P):
    from sie.policy.engine import engine

    X = _X(4)
    lapsed = np.zeros(4, bool)
    small = _FakeModels({"none": 100.0, "disc15x3": 100.5, "disc30x2": 99.0, "pause": 100.2})
    d = engine(X, lapsed, A, small, P, explore=False)
    assert (d.chosen == "none").all()  # +€0.50 is below the €1 minimum gain
    big = _FakeModels({"none": 100.0, "disc15x3": 103.0, "disc30x2": 99.0, "pause": 101.0})
    d = engine(X, lapsed, A, big, P)
    assert (d.chosen == "disc15x3").all()
    assert np.allclose(d.probs.sum(axis=1), 1)
    eps = P["exploration"]
    j = d.names.index("disc15x3")
    assert np.allclose(d.probs[:, j], 1 - eps + eps / 4)
