"""What an action truly does to a customer over the next 26 weeks.

``expected`` computes the exact expectation (the answer key) by a forward recursion over the states active, paused (two
weeks) and cancelled. ``sample`` draws one realised path with common random numbers: the same uniforms for every action,
so differences between actions are not luck. Both read the same weekly schedule, so they cannot disagree.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .customers import Population, rng_for

METRICS = ("margin", "spend", "revenue_early", "orders", "retained", "retained_8w", "failed", "violations", "claims")
CHURN_WEEKS = 8


@dataclass
class Schedule:
    d: np.ndarray  # (n, H) discount applied to boxes
    h: np.ndarray  # (n, H) weekly cancel probability
    q: np.ndarray  # (n, H) order probability while active
    rho: np.ndarray  # (n, H) chance a cancel becomes a pause
    a0: np.ndarray  # (n,) probability active at week 0
    p0: np.ndarray  # (n,) probability of a casual pause taken at week 0
    unaware: np.ndarray  # (n,) probability reactivated without meaning to (silent win-back)


def schedule(pop: Population, idx: np.ndarray, action: str, spec: dict) -> Schedule:
    W = pop.W
    H = W["horizon_weeks"]
    n = len(idx)
    d = np.zeros((n, H))
    hm = np.ones((n, H))
    rho = np.zeros((n, H))
    disc, weeks = spec.get("discount", 0.0), spec.get("weeks", 0)
    resp = pop.response[idx]
    if disc:
        d[:, :weeks] = disc
        hm[:, :weeks] *= np.exp(-resp * disc)[:, None]
        rw = W["discount_residual_weeks"]
        hm[:, weeks : weeks + rw] *= np.exp(-resp * disc / 2)[:, None]
    if spec.get("pause"):
        rho[:, :8] = pop.pause_save[idx][:, None]
    kind = pop.kind[idx]
    if action != "none":
        dog = kind == "sleeping_dog"
        hm[dog, :2] *= W["sleeping_dog_contact"]
    abuser = pop.abuser[idx]
    base = pop.hazard[idx][:, None] * hm
    h = np.where(abuser[:, None] & (d > 0), W["abuse"]["hazard_discounted"], base)
    h = np.clip(h, 0.0, 0.95)
    q = np.clip(pop.order[idx][:, None] + W["discount_order_boost"] * d, 0.0, 0.98)

    lapsed = pop.lapsed[idx]
    p0 = np.full(n, W["pause"]["casual_takeup"] if spec.get("pause") else 0.0)
    a0 = np.ones(n)
    unaware = np.zeros(n)
    if lapsed.any():
        org = W["lapsed"]["organic_return"]
        if action == "none":
            a = np.full(n, org)
        else:
            a = np.maximum(org, pop.react[idx] * spec.get("react_factor", 1.0))
        a0 = np.where(lapsed, a, 1.0)
        if spec.get("reactivation") == "silent":
            unaware = np.where(lapsed, (1 - a0) * W["lapsed"]["silent_unaware"], 0.0)
    return Schedule(d, h, q, rho, a0, p0, unaware)


def _box(pop: Population, idx: np.ndarray, d: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    price = pop.price[idx]
    claim = np.where(pop.abuser[idx], pop.W["abuse"]["claim_cost"], 0.0)
    return price * pop.margin[idx] - d * price - claim, price, claim


def expected(pop: Population, idx: np.ndarray, s: Schedule, early_weeks: int) -> dict[str, np.ndarray]:
    W = pop.W
    H = W["horizon_weeks"]
    pay = W["payment"]
    fu = pop.fail[idx] * (1 - pay["retry_recovery"])
    n = len(idx)
    out = {k: np.zeros(n) for k in METRICS}
    A, P1, P2 = s.a0 * (1 - s.p0), s.a0 * s.p0, np.zeros(n)
    resume = W["pause"]["resume"]
    for w in range(H):
        boxm, price, claim = _box(pop, idx, s.d[:, w])
        ordered = A * s.q[:, w]
        paid = ordered * (1 - fu)
        out["margin"] += paid * boxm
        out["spend"] += paid * s.d[:, w] * price
        out["orders"] += paid
        out["claims"] += paid * claim
        if w < early_weeks:
            out["revenue_early"] += paid * price * (1 - s.d[:, w])
        out["failed"] += ordered * fu
        inv = ordered * fu * pay["involuntary_churn"]
        Aa = A - inv
        cancel = Aa * s.h[:, w]
        to_pause = cancel * s.rho[:, w]
        A, P1, P2 = Aa - cancel + P2 * resume, to_pause, P1
        if w == CHURN_WEEKS - 1:
            out["retained_8w"] = A + P1 + P2
    out["retained"] = A + P1 + P2
    _unaware(pop, idx, s, fu, out, s.unaware)
    return out


def _unaware(pop: Population, idx: np.ndarray, s: Schedule, fu: np.ndarray, out: dict, weight: np.ndarray) -> None:
    """Customers reactivated by a silent voucher without meaning to: charged once, refunded, gone, and a violation."""
    if not np.any(weight):
        return
    price = pop.price[idx]
    charged = weight * (1 - fu)
    out["margin"] += charged * (-(price * (1 - pop.margin[idx])) - pop.W["lapsed"]["complaint_cost"])
    out["revenue_early"] += charged * price * (1 - s.d[:, 0])  # gross charge, before the refund lands
    out["violations"] += weight


def draws(pop: Population) -> dict[str, np.ndarray]:
    r = rng_for("outcomes", pop.split, pop.seed, pop.cohort)
    H, n = pop.W["horizon_weeks"], pop.n
    return {"week": r.random((n, H, 6)), "start": r.random((n, 2))}


def sample(pop: Population, idx: np.ndarray, s: Schedule, u: dict[str, np.ndarray], early_weeks: int) -> dict[str, np.ndarray]:
    W = pop.W
    H = W["horizon_weeks"]
    pay = W["payment"]
    fu = pop.fail[idx] * (1 - pay["retry_recovery"])
    n = len(idx)
    out = {k: np.zeros(n) for k in METRICS}
    uw, us = u["week"][idx], u["start"][idx]
    state = np.where(us[:, 0] < s.a0, 0, 3)  # 0 active, 1-2 paused, 3 cancelled
    state = np.where((state == 0) & (us[:, 1] < s.p0), 1, state)
    unaware = (state == 3) & (s.unaware > 0) & (us[:, 1] < s.unaware / np.maximum(1 - s.a0, 1e-12))
    resume = W["pause"]["resume"]
    for w in range(H):
        boxm, price, claim = _box(pop, idx, s.d[:, w])
        act = state == 0
        ordered = act & (uw[:, w, 0] < s.q[:, w])
        failed = ordered & (uw[:, w, 1] < fu)
        paid = ordered & ~failed
        out["margin"] += paid * boxm
        out["spend"] += paid * s.d[:, w] * price
        out["orders"] += paid
        out["claims"] += paid * claim
        if w < early_weeks:
            out["revenue_early"] += paid * price * (1 - s.d[:, w])
        out["failed"] += failed
        inv = failed & (uw[:, w, 2] < pay["involuntary_churn"])
        still = act & ~inv
        cancel = still & (uw[:, w, 3] < s.h[:, w])
        to_pause = cancel & (uw[:, w, 4] < s.rho[:, w])
        new = state.copy()
        new[inv] = 3
        new[cancel & ~to_pause] = 3
        new[to_pause] = 1
        new[state == 1] = 2
        p2 = state == 2
        back = uw[:, w, 5] < resume
        new[p2 & back] = 0
        new[p2 & ~back] = 3
        state = new
        if w == CHURN_WEEKS - 1:
            out["retained_8w"] = (state != 3).astype(float)
    out["retained"] = (state != 3).astype(float)
    charged = unaware & (uw[:, 0, 1] >= fu)
    price = pop.price[idx]
    out["margin"] += charged * (-(price * (1 - pop.margin[idx])) - W["lapsed"]["complaint_cost"])
    out["revenue_early"] += charged * price * (1 - s.d[:, 0])
    out["violations"] += unaware
    return out
