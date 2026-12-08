"""One quarter (seed) end to end, and the split runners.

Logging cohort: the history the models learn from (randomised offers, logged propensities, realised outcomes).
Eval cohort: the decision week the designs are judged on, scored on the exact truth. Held-out shocks (a price rise in
two markets, an abuse wave) hit only the eval cohort: they happen after training.
"""

from __future__ import annotations

import sys
import time

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from ..config import actions, lab, platform, world
from ..evals import drift, messages
from ..evals.ope import cross_fit_q, estimates, paired_bootstrap
from ..evals.score import bootstrap_mean, per_customer, wasted_spend
from ..features.bus import InMemoryBus
from ..features.schema import FEATURES, without
from ..features.spark_job import compute_pandas, session
from ..features.stream import OnlineFeatures, check_parity, publish
from ..models.logs import Logs, build_logs
from ..models.train import Models, fit
from ..policy import engine as pol
from ..world.customers import build, rng_for
from ..world.history import history
from ..world.truth import Outcomes, realised, truth

DESIGNS = ("no_offers", "rules", "churn_targeting", "engine", "engine_no_abuse", "engine_no_payment", "engine_myopic", "engine_no_guard")


def train_variants(logs: Logs, P: dict, seed: int) -> dict[str, Models]:
    return {
        "full": fit(logs, FEATURES, P, seed),
        "no_abuse": fit(logs, without("linkage"), P, seed, risk=("payment",)),
        "no_payment": fit(logs, without("payment"), P, seed, risk=("abuse",)),
        "myopic": fit(logs, FEATURES, P, seed, target="revenue_early"),
    }


def decide(design: str, X: pd.DataFrame, lapsed: np.ndarray, A: dict, P: dict, m: dict[str, Models]) -> pol.Decision:
    if design == "no_offers":
        return pol.no_offers(X, lapsed, A)
    if design == "rules":
        return pol.rules(X, lapsed, A, P["rules"])
    if design == "rules_compliant":
        return pol.rules(X, lapsed, A, P["rules"], compliant=True)
    if design == "churn_targeting":
        return pol.churn_targeting(X, lapsed, A, m["full"], P["churn_targeting"])
    if design == "engine":
        return pol.engine(X, lapsed, A, m["full"], P)
    if design == "engine_no_abuse":
        return pol.engine(X, lapsed, A, m["no_abuse"], P, use_abuse=False)
    if design == "engine_no_payment":
        return pol.engine(X, lapsed, A, m["no_payment"], P, use_payment=False)
    if design == "engine_myopic":
        return pol.engine(X, lapsed, A, m["myopic"], P)
    if design == "engine_no_guard":
        return pol.engine(X, lapsed, A, m["full"], P, enforce_consent=False)
    raise KeyError(design)


def _auc(y: np.ndarray, s: np.ndarray) -> float:
    return float(roc_auc_score(y, s)) if 0 < y.mean() < 1 else float("nan")


def score_designs(decs: dict[str, pol.Decision], T: Outcomes, lapsed: np.ndarray, abuser: np.ndarray, L: dict, seed: int) -> dict:
    base = per_customer(decs["no_offers"], T, "margin")
    rules_m = per_customer(decs["rules"], T, "margin")
    out = {}
    n = len(base)
    for d, dec in decs.items():
        m = per_customer(dec, T, "margin")
        spend = per_customer(dec, T, "spend")
        out[d] = {
            "margin_per_customer": float(m.mean()),
            "incremental_per_1000": bootstrap_mean(1000 * (m - base), L["bootstrap"], 0.10, seed),
            "vs_rules_per_1000": bootstrap_mean(1000 * (m - rules_m), L["bootstrap"], 0.10, seed + 1),
            "spend_per_1000": float(1000 * spend.mean()),
            "wasted_spend_per_1000": float(1000 * wasted_spend(dec, T).mean()),
            "abuser_spend_per_1000": float(1000 * (spend * abuser).sum() / n),
            "violations_per_1000_lapsed": float(1000 * per_customer(dec, T, "violations")[lapsed].mean()),
            "retained_26w": float(per_customer(dec, T, "retained")[~lapsed].mean()),
            "early_revenue_per_1000": float(1000 * per_customer(dec, T, "revenue_early").mean()),
            "offer_share": float(1 - dec.probs[:, dec.names.index("none")].mean()),
            "mix": {a: float(dec.probs[:, j].mean()) for j, a in enumerate(dec.names)},
        }
        out[d]["wasted_share"] = out[d]["wasted_spend_per_1000"] / max(out[d]["spend_per_1000"], 1e-9)
    return out


def ope_and_gate(logs: Logs, T_log: Outcomes, A: dict, P: dict, seed: int) -> dict:
    """Candidates trained on one half of the log are evaluated off-policy on the other half and gated against the
    compliant status quo; every estimate and every ship/block call is checked against the truth."""
    r = rng_for("ope-split", seed)
    half = r.random(len(logs.action)) < 0.5
    train, ev = logs.subset(half), logs.subset(~half)
    m = train_variants(train, P, seed)
    names = list(dict.fromkeys(list(A["active"]) + list(A["lapsed"])))
    q = cross_fit_q(ev, names, lambda lg: fit(lg, FEATURES, P, seed), P["model"]["cross_fit_folds"], seed)
    O = P["ope"]
    incumbent = P["gate"]["incumbent"]
    cands = ["engine", "engine_myopic", "engine_no_abuse", "churn_targeting", "rules", "engine_no_guard"]
    tv = {k: v[~half] for k, v in T_log.values["margin"].items()}
    Tsub = Outcomes(T_log.actions, {"margin": tv, "violations": {k: v[~half] for k, v in T_log.values["violations"].items()}})
    res = {}
    inc = decide(incumbent, ev.X, ev.lapsed, A, P, m)
    inc_est = estimates(inc, ev, q, O["clip"])
    inc_truth = per_customer(inc, Tsub, "margin")
    for c in cands:
        dec = decide(c, ev.X, ev.lapsed, A, P, m)
        est = estimates(dec, ev, q, O["clip"])
        truth_v = per_customer(dec, Tsub, "margin")
        compliant = bool(per_customer(dec, Tsub, "violations").sum() == 0)
        diff = paired_bootstrap(est["dr"] - inc_est["dr"], O["bootstrap"], O["alpha"], seed)
        ship = compliant and diff["lo"] > 0
        should = compliant and truth_v.mean() > inc_truth.mean()
        res[c] = {
            "truth": float(truth_v.mean()),
            **{k: float(v.mean()) for k, v in est.items()},
            "dr_vs_incumbent": diff,
            "truth_vs_incumbent": float(truth_v.mean() - inc_truth.mean()),
            "compliant": compliant,
            "ship": bool(ship),
            "should_ship": bool(should),
        }
    return {"incumbent": incumbent, "candidates": res, "rows": int((~half).sum())}


def ab_readout(pop, X: pd.DataFrame, decs: dict[str, pol.Decision], T: Outcomes, A: dict, P: dict, seed: int) -> dict:
    """A live test as the business would run it: realised outcomes, engine against the compliant rules, with a
    holdout. Also what a 4-week revenue readout would have concluded about the shortcuts."""
    early = P["myopic_weeks"]
    R = realised(pop, A, early)
    r = rng_for("ab", pop.split, pop.seed)
    u = r.random(pop.n)
    hold = u < P["ab"]["holdout"]
    arm = np.where(hold, "holdout", np.where(r.random(pop.n) < P["ab"]["share"], "engine", "rules_compliant"))
    pick = {}
    for d in ("engine", "rules_compliant", "engine_no_guard", "engine_myopic"):
        dec = decs[d]
        cum = np.cumsum(dec.probs, axis=1)
        j = (r.random(pop.n)[:, None] > cum).sum(axis=1)
        pick[d] = np.array(dec.names, dtype=object)[np.minimum(j, len(dec.names) - 1)]
    y = {d: R.of("margin", pick[d]) for d in pick}
    e, c = arm == "engine", arm == "rules_compliant"
    obs = float(y["engine"][e].mean() - y["rules_compliant"][c].mean())
    rb = np.random.default_rng(seed)
    boots = [
        y["engine"][e][rb.integers(0, e.sum(), e.sum())].mean() - y["rules_compliant"][c][rb.integers(0, c.sum(), c.sum())].mean()
        for _ in range(P["ope"]["bootstrap"])
    ]
    lo, hi = np.quantile(boots, [0.05, 0.95])
    truth_diff = float(per_customer(decs["engine"], T, "margin").mean() - per_customer(decs["rules_compliant"], T, "margin").mean())
    rev = {d: R.of("revenue_early", pick[d]) for d in pick}
    shortcut = {}
    for d in ("engine_no_guard", "engine_myopic"):
        shortcut[d] = {
            "early_revenue_vs_engine": float(rev[d].mean() - rev["engine"].mean()),
            "true_margin_vs_engine": float(per_customer(decs[d], T, "margin").mean() - per_customer(decs["engine"], T, "margin").mean()),
        }
    return {
        "observed": obs,
        "lo": float(lo),
        "hi": float(hi),
        "truth": truth_diff,
        "covers": bool(lo <= truth_diff <= hi),
        "arms": {k: int((arm == k).sum()) for k in ("engine", "rules_compliant", "holdout")},
        "shortcuts": shortcut,
    }


def offers_for(dec: pol.Decision, X: pd.DataFrame, lapsed: np.ndarray, A: dict) -> list[dict]:
    spec = {**A["active"], **A["lapsed"]}
    out = []
    for i, a in enumerate(dec.chosen):
        s = spec[a]
        if a == "none" or not s.get("discount"):
            continue
        out.append({"discount": s["discount"], "weeks": s["weeks"], "price": float(X["box_price"].iloc[i]), "reactivates": bool(lapsed[i])})
    return out


def features(spark, pop) -> tuple[pd.DataFrame, dict]:
    ev, acc = history(pop)
    X = compute_pandas(spark, ev, acc)
    bus = InMemoryBus()
    publish(bus, ev, acc)
    online = OnlineFeatures(bus)
    online.consume()
    parity = check_parity(X, online.frame(list(acc["customer_id"])))
    return X[FEATURES], parity


def run_world(split: str, seed: int, spark=None) -> dict:
    t0 = time.time()
    W, A, P, L = world(), actions(), platform(), lab()
    early = P["myopic_weeks"]
    spark = spark or session()
    pop_log = build(W, split, seed, "logging")
    X_log, parity_log = features(spark, pop_log)
    T_log = truth(pop_log, A, early)
    logs = build_logs(pop_log, X_log, realised(pop_log, A, early), A)
    models = train_variants(logs, P, seed)

    pop = build(W, split, seed, "eval", W["shocks"][split])
    X, parity = features(spark, pop)
    T = truth(pop, A, early)
    decs = {d: decide(d, X, pop.lapsed, A, P, models) for d in (*DESIGNS, "rules_compliant")}
    designs = score_designs(decs, T, pop.lapsed, pop.abuser, L, seed)

    R_none = realised(pop, A, early)
    act = ~pop.lapsed
    churned = 1 - (R_none.values["retained_8w"]["none"] > 0.5)
    quality = {
        "churn_auc": _auc(churned[act], models["full"].p("churn", X)[act]),
        "abuse_auc": _auc(pop.abuser[act].astype(int), models["full"].p("abuse", X)[act]),
        "payment_auc": _auc((R_none.values["failed"]["none"] > 0).astype(int), models["full"].p("payment", X)),
    }
    oracle = np.nanmax(np.vstack([np.where(np.isnan(T.values["margin"][a]), -np.inf, T.values["margin"][a]) for a in T.actions]), axis=0)
    quality["oracle_incremental_per_1000"] = float(1000 * (oracle - T.values["margin"]["none"]).mean())
    out = {
        "split": split,
        "seed": seed,
        "customers": int(pop.n),
        "designs": designs,
        "ope": ope_and_gate(logs, T_log, A, P, seed),
        "ab": ab_readout(pop, X, decs, T, A, P, seed),
        "drift": drift.report(X_log, X, models["full"].p("churn", X_log), models["full"].p("churn", X), P["drift"]),
        "messages": {"engine": messages.run(offers_for(decs["engine"], X, pop.lapsed, A), P["messages"], seed)},
        "parity": {"logging": parity_log, "eval": parity},
        "quality": quality,
        "seconds": time.time() - t0,
    }
    e = designs["engine"]
    print(
        f"[{split} {seed}] engine +{e['incremental_per_1000']['mean']:.0f}/1000 (rules {designs['rules']['incremental_per_1000']['mean']:.0f},"
        f" churn {designs['churn_targeting']['incremental_per_1000']['mean']:.0f}, oracle {quality['oracle_incremental_per_1000']:.0f})"
        f" wasted {e['wasted_share']:.0%} vs {designs['rules']['wasted_share']:.0%}; {out['seconds']:.0f}s",
        file=sys.stderr,
    )
    return out


def run_split(split: str) -> list[dict]:
    spark = session()
    return [run_world(split, s, spark) for s in lab()["seeds"][split]]
