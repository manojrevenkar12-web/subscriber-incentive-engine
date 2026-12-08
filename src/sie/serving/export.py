"""Export the trained models, the guard and the action catalogue for the Go scorer, plus a parity fixture.

Trees are flattened from LightGBM's own dump (full float64 thresholds), so the Go scorer reproduces Python's
predictions exactly; ``serving/scorer/parity_test.go`` checks that against the fixture written here.
"""

from __future__ import annotations

import gzip
import hashlib
import json

import lightgbm as lgb
import numpy as np

from ..config import actions, platform, world
from ..features.schema import FEATURES
from ..features.spark_job import session
from ..lab.study import features as build_features
from ..models.logs import build_logs
from ..models.train import Models, fit
from ..paths import ROOT
from ..policy import engine as pol
from ..world.customers import build
from ..world.truth import realised

OUT = ROOT / "serving" / "model"
FIXTURE_ROWS = 300


def flatten(booster: lgb.Booster) -> list[dict]:
    """Each tree as parallel arrays. Children >= 0 are node indices; < 0 are ~leaf index."""
    trees = []
    for t in booster.dump_model()["tree_info"]:
        feat, thr, left, right, dleft, miss, leaves = [], [], [], [], [], [], []

        def walk(node: dict) -> int:
            if "leaf_value" in node:
                leaves.append(float(node["leaf_value"]))
                return ~(len(leaves) - 1)
            i = len(feat)
            feat.append(int(node["split_feature"]))
            thr.append(float(node["threshold"]))
            dleft.append(bool(node["default_left"]))
            miss.append({"None": 0, "Zero": 1, "NaN": 2}[node["missing_type"]])
            left.append(0)
            right.append(0)
            left[i] = walk(node["left_child"])
            right[i] = walk(node["right_child"])
            return i

        root = walk(t["tree_structure"])
        trees.append({"root": root, "feature": feat, "threshold": thr, "left": left, "right": right, "default_left": dleft, "missing": miss, "leaf": leaves})
    return trees


def _model(m, kind: str) -> dict:
    return {"kind": kind, "trees": flatten(m.booster_)}


def train(seed: int) -> tuple[Models, dict]:
    W, A, P = world(), actions(), platform()
    spark = session()
    pop_log = build(W, "dev", seed, "logging")
    X_log, _ = build_features(spark, pop_log)
    logs = build_logs(pop_log, X_log, realised(pop_log, A, P["myopic_weeks"]), A)
    models = fit(logs, FEATURES, P, seed)
    pop = build(W, "dev", seed, "eval", W["shocks"]["dev"])
    X, _ = build_features(spark, pop)
    return models, {"X": X, "lapsed": pop.lapsed, "ids": pop.ids}


def export(seed: int = 1) -> str:
    A, P = actions(), platform()
    models, ev = train(seed)
    names = list(dict.fromkeys(list(A["active"]) + list(A["lapsed"])))
    spec = {**A["active"], **A["lapsed"]}
    bundle = {
        "features": FEATURES,
        "actions": [
            {
                "name": a,
                "for_active": a in A["active"],
                "for_lapsed": a in A["lapsed"],
                "discount": bool(spec[a].get("discount")),
                "silent_reactivation": spec[a].get("reactivation") == "silent",
            }
            for a in names
        ],
        "guard": {
            "abuse_threshold": P["guard"]["abuse_threshold"],
            "payment_threshold": P["guard"]["payment_threshold"],
            "min_gain_eur": P["guard"]["min_gain_eur"],
            "enforce_consent": True,
        },
        "exploration": P["exploration"],
        "models": {
            "churn": _model(models.churn, "binary"),
            "abuse": _model(models.abuse, "binary"),
            "payment": _model(models.payment, "binary"),
            **{f"value_{a}": _model(models.value[a], "regression") for a in sorted(models.value)},
        },
    }
    raw = json.dumps(bundle, separators=(",", ":")).encode()
    version = f"sie-dev{seed}-{hashlib.sha256(raw).hexdigest()[:12]}"
    bundle["version"] = version
    OUT.mkdir(parents=True, exist_ok=True)
    with gzip.GzipFile(OUT / "bundle.json.gz", "wb", mtime=0) as f:
        f.write(json.dumps(bundle, separators=(",", ":")).encode())

    act, lap = np.flatnonzero(~ev["lapsed"]), np.flatnonzero(ev["lapsed"])
    pick = np.concatenate([act[: FIXTURE_ROWS * 2 // 3], lap[: FIXTURE_ROWS // 3]])  # both segments, so consent is exercised
    X, lapsed, ids = ev["X"].iloc[pick], ev["lapsed"][pick], np.asarray(ev["ids"], dtype=object)[pick]
    dec = pol.engine(X, lapsed, A, models, P, explore=False)
    rows = []
    for i in range(len(X)):
        pred = dec.predicted[i]
        rows.append(
            {
                "customer_id": str(ids[i]),
                "lapsed": bool(lapsed[i]),
                "features": [float(v) if np.isfinite(v) else None for v in X.iloc[i].to_numpy(dtype=float)],
                "p_churn": float(models.p("churn", X.iloc[[i]])[0]),
                "p_abuse": float(models.p("abuse", X.iloc[[i]])[0]),
                "p_payment": float(models.p("payment", X.iloc[[i]])[0]),
                "predicted": {a: (None if np.isnan(pred[j]) else float(pred[j])) for j, a in enumerate(dec.names)},
                "action": str(dec.chosen[i]),
            }
        )
    (OUT / "fixture.json").write_text(json.dumps({"version": version, "rows": rows}, indent=0) + "\n")
    meta = {
        "version": version,
        "seed": seed,
        "features": len(FEATURES),
        "trees": sum(len(m["trees"]) for m in bundle["models"].values()),
        "fixture_rows": len(rows),
        "actions_in_fixture": {a: sum(r["action"] == a for r in rows) for a in names},
    }
    (OUT / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    return json.dumps(meta)
