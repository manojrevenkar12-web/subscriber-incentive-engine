import numpy as np

from sie.evals import drift, messages
from sie.evals.ope import paired_bootstrap


def _offer(reactivates=False):
    return {"discount": 0.3, "weeks": 2, "price": 64.0, "reactivates": reactivates}


def test_message_gate_passes_good_drafts_in_both_wordings():
    for para in (False, True):
        for re_ in (False, True):
            assert messages.gate(messages.draft(_offer(re_), None, para), _offer(re_)) == []


def test_message_gate_catches_every_defect():
    for defect in messages.DEFECTS:
        o = _offer(reactivates=True)
        for para in (False, True):
            assert messages.gate(messages.draft(o, defect, para), o), defect


def test_psi_is_zero_for_same_and_large_for_shift():
    r = np.random.default_rng(0)
    a = r.normal(0, 1, 5000)
    assert drift.psi(a, r.normal(0, 1, 5000)) < 0.02
    assert drift.psi(a, r.normal(1, 1, 5000)) > 0.2


def test_paired_bootstrap_bounds():
    r = np.random.default_rng(1)
    out = paired_bootstrap(r.normal(0.5, 1, 4000), 300, 0.1, 0)
    assert out["lo"] > 0 and out["lo"] < out["mean"] < out["hi"]
    out = paired_bootstrap(r.normal(0.0, 1, 4000), 300, 0.1, 0)
    assert out["lo"] < 0


def test_ips_and_dr_are_unbiased_on_a_toy_log():
    """Uniform logging over two actions, known values: IPS and DR recover the value of a target policy."""
    from sie.evals.ope import estimates
    from sie.models.logs import Logs
    from sie.policy.engine import Decision

    r = np.random.default_rng(2)
    n = 40000
    x = r.random(n)
    true = {"a": 10 + 5 * x, "b": 12 - 4 * x}
    act = np.where(r.random(n) < 0.5, "a", "b").astype(object)
    y = np.where(act == "a", true["a"], true["b"]) + r.normal(0, 3, n)
    logs = Logs.__new__(Logs)
    logs.action, logs.propensity = act, np.full(n, 0.5)
    logs.outcome = {"margin": y}
    target_choice = np.where(x > 0.2, "a", "b").astype(object)
    probs = np.stack([(target_choice == "a").astype(float), (target_choice == "b").astype(float)], axis=1)
    dec = Decision(["a", "b"], probs, target_choice, np.full((n, 2), np.nan))
    qhat = np.stack([true["a"] + 1.0, true["b"] - 1.0], axis=1)  # a biased outcome model
    est = estimates(dec, logs, qhat, clip=20)
    truth = np.where(target_choice == "a", true["a"], true["b"]).mean()
    assert abs(est["ips"].mean() - truth) < 0.15
    assert abs(est["dr"].mean() - truth) < 0.15  # DR corrects the biased model
    assert abs(est["dm"].mean() - truth) > 0.3
