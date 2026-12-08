"""Log the exported bundle to MLflow and register it as a model version, with the dev results as metrics.

Runs against a local file store by default (``mlruns/``); on Databricks pass ``--tracking-uri databricks`` and the
same code registers into Unity Catalog. The bundle is what the Go scorer loads; the registry is the audit trail of
which bundle was promoted on which evidence.
"""

from __future__ import annotations

import json

from ..paths import ROOT

MODEL = "subscriber_incentive_engine"


def register(tracking_uri: str | None = None) -> str:
    import mlflow
    from mlflow.tracking import MlflowClient

    mlflow.set_tracking_uri(tracking_uri or (ROOT / "mlruns").as_uri())
    mlflow.set_experiment("subscriber-incentive-engine")
    meta = json.loads((ROOT / "serving" / "model" / "meta.json").read_text())
    dev = json.loads((ROOT / "results" / "dev.json").read_text())["summary"]
    e = dev["designs"]["engine"]
    with mlflow.start_run(run_name=meta["version"]) as run:
        mlflow.log_params({"seed": meta["seed"], "features": meta["features"], "trees": meta["trees"]})
        mlflow.log_metrics(
            {
                "incremental_per_1000": e["incremental_per_1000"],
                "wasted_share": e["wasted_share"],
                "share_of_oracle": dev["engine_share_of_oracle"],
                "churn_auc": dev["quality"]["churn_auc"],
                "gate_wrong_ships": dev["gate"]["wrong_ships"],
            }
        )
        mlflow.log_artifact(str(ROOT / "serving" / "model" / "bundle.json.gz"), "bundle")
        mlflow.log_artifact(str(ROOT / "serving" / "model" / "meta.json"), "bundle")
        uri = f"runs:/{run.info.run_id}/bundle"
    mv = mlflow.register_model(uri, MODEL)
    MlflowClient().set_model_version_tag(MODEL, mv.version, "bundle_version", meta["version"])
    return f"{MODEL} v{mv.version} <- {meta['version']}"
