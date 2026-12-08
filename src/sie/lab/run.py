"""Dev study and the locked held-out run. Results are written to results/; the README is generated from them."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date

import numpy as np

from ..config import lab
from ..features.spark_job import session
from ..paths import ROOT
from .study import run_world

RESULTS = ROOT / "results"
MAIN = ("no_offers", "rules", "rules_compliant", "churn_targeting", "engine")
DESIGN_KEYS = (
    "margin_per_customer",
    "spend_per_1000",
    "wasted_spend_per_1000",
    "abuser_spend_per_1000",
    "violations_per_1000_lapsed",
    "retained_26w",
    "early_revenue_per_1000",
    "offer_share",
    "wasted_share",
)


def _r(x, d=6):
    if isinstance(x, float):
        return round(x, d)
    if isinstance(x, dict):
        return {k: _r(v, d) for k, v in x.items()}
    if isinstance(x, list):
        return [_r(v, d) for v in x]
    return x


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:16]


def summarise(worlds: list[dict]) -> dict:
    """Averages over seeds. Each world is one quarter's decision week; the CI is the mean of per-seed bounds."""
    s: dict = {"designs": {}}
    for d in worlds[0]["designs"]:
        rows = [w["designs"][d] for w in worlds]
        out = {k: float(np.mean([r[k] for r in rows])) for k in DESIGN_KEYS}
        for k in ("incremental_per_1000", "vs_rules_per_1000"):
            out[k] = float(np.mean([r[k]["mean"] for r in rows]))
            out[k + "_lo"] = float(np.mean([r[k]["lo"] for r in rows]))
            out[k + "_hi"] = float(np.mean([r[k]["hi"] for r in rows]))
        out["mix"] = {a: float(np.mean([r["mix"].get(a, 0.0) for r in rows])) for a in rows[0]["mix"]}
        s["designs"][d] = out
    oracle = float(np.mean([w["quality"]["oracle_incremental_per_1000"] for w in worlds]))
    s["oracle_incremental_per_1000"] = oracle
    s["engine_share_of_oracle"] = s["designs"]["engine"]["incremental_per_1000"] / oracle
    s["quality"] = {k: float(np.mean([w["quality"][k] for w in worlds])) for k in ("churn_auc", "abuse_auc", "payment_auc")}

    cands = list(worlds[0]["ope"]["candidates"])
    calls = [(w["ope"]["candidates"][c]["ship"], w["ope"]["candidates"][c]["should_ship"]) for w in worlds for c in cands]
    s["gate"] = {
        "incumbent": worlds[0]["ope"]["incumbent"],
        "calls": len(calls),
        "correct": sum(a == b for a, b in calls),
        "wrong_ships": sum(a and not b for a, b in calls),
        "missed_ships": sum(b and not a for a, b in calls),
        "engine_shipped": sum(w["ope"]["candidates"]["engine"]["ship"] for w in worlds),
        "non_compliant_shipped": sum(w["ope"]["candidates"][c]["ship"] and not w["ope"]["candidates"][c]["compliant"] for w in worlds for c in cands),
        "per_candidate": {
            c: {
                "shipped": sum(w["ope"]["candidates"][c]["ship"] for w in worlds),
                "should": sum(w["ope"]["candidates"][c]["should_ship"] for w in worlds),
                "truth_vs_incumbent": float(np.mean([w["ope"]["candidates"][c]["truth_vs_incumbent"] for w in worlds])),
                "dr_vs_incumbent": float(np.mean([w["ope"]["candidates"][c]["dr_vs_incumbent"]["mean"] for w in worlds])),
            }
            for c in cands
        },
    }
    err = {
        k: float(np.mean([abs(w["ope"]["candidates"][c][k] - w["ope"]["candidates"][c]["truth"]) for w in worlds for c in cands]))
        for k in ("ips", "snips", "dr", "dm")
    }
    s["ope_abs_error"] = err
    s["ab"] = {
        "covers": sum(w["ab"]["covers"] for w in worlds),
        "worlds": len(worlds),
        "observed": float(np.mean([w["ab"]["observed"] for w in worlds])),
        "truth": float(np.mean([w["ab"]["truth"] for w in worlds])),
        "shortcuts": {
            d: {k: float(np.mean([w["ab"]["shortcuts"][d][k] for w in worlds])) for k in ("early_revenue_vs_engine", "true_margin_vs_engine")}
            for d in worlds[0]["ab"]["shortcuts"]
        },
    }
    s["drift"] = {
        "alarms": sum(w["drift"]["alarm"] for w in worlds),
        "score_psi": float(np.mean([w["drift"]["score_psi"] for w in worlds])),
        "features_alarmed": sorted({f for w in worlds for f in w["drift"]["features_alarmed"]}),
    }
    m = [w["messages"]["engine"] for w in worlds]
    s["messages"] = {k: float(np.mean([x[k] for x in m])) for k in m[0] if k != "by_defect"}
    s["parity_mismatches"] = int(sum(w["parity"][c]["mismatched_values"] for w in worlds for c in ("logging", "eval")))
    s["parity_values"] = int(sum(w["parity"][c]["customers"] * w["parity"][c]["features"] for w in worlds for c in ("logging", "eval")))
    return s


def _run(split: str) -> tuple[list[int], list[dict]]:
    seeds = lab()["seeds"][split]
    spark = session()
    worlds = []
    for s in seeds:
        w = run_world(split, s, spark)
        w.pop("seconds", None)
        worlds.append(w)
    return seeds, worlds


def run_dev() -> dict:
    seeds, worlds = _run("dev")
    out = _r({"split": "dev", "seeds": seeds, "summary": summarise(worlds), "worlds": worlds})
    out["hash"] = _hash(out["summary"])
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "dev.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    return out


def metric(summary: dict, ref: str) -> float:
    """``engine.incremental_per_1000`` reads a design; ``gate.wrong_ships`` reads the top level."""
    parts = ref.split(".")
    cur = summary["designs"] if parts[0] in summary["designs"] else summary
    for p in parts:
        cur = cur[p]
    return float(cur)


def check(summary: dict, claim: dict) -> tuple[bool, float]:
    a = metric(summary, claim["metric"])
    if "ratio_to" in claim:
        b = metric(summary, claim["ratio_to"])
        value = a / b if b else float("inf")
    elif "minus" in claim:
        value = a - metric(summary, claim["minus"])
    else:
        value = a
    ok = (value >= claim["min"] if "min" in claim else True) and (value <= claim["max"] if "max" in claim else True)
    return bool(ok), float(value)


def run_heldout(force: str | None = None) -> dict:
    lock = RESULTS / "heldout.lock"
    if lock.exists() and not force:
        print("Held-out already ran. Pass --force with a reason; it is logged.", file=sys.stderr)
        raise SystemExit(2)
    claims = json.loads((ROOT / "configs" / "claims.json").read_text())
    seeds, worlds = _run("heldout")
    summary = _r(summarise(worlds))
    checked = []
    for c in claims["claims"]:
        ok, value = check(summary, c)
        checked.append({**c, "held": ok, "value": round(value, 6)})
    out = _r({"split": "heldout", "seeds": seeds, "summary": summary, "claims": checked, "worlds": worlds, "claims_hash": _hash(claims)})
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "heldout.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    lock.write_text(f"{date.today().isoformat()} claims {out['claims_hash']}\n")
    held = sum(c["held"] for c in checked)
    log = ROOT / "docs" / "HELDOUT_LOG.md"
    note = f"\n- {date.today().isoformat()}: held-out run, claims {out['claims_hash']}, {held}/{len(checked)} held" + (f" (forced: {force})" if force else "")
    log.write_text(
        (log.read_text() if log.exists() else "# Held-out log\n\nEvery run of the held-out seeds, newest last. A second run needs `--force` and a reason.\n")
        + note
        + "\n"
    )
    return out
