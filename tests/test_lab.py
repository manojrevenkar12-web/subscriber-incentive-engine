import json

import pytest

from sie.lab import run as lab_run
from sie.paths import ROOT


def _summary():
    return json.loads((ROOT / "results" / "dev.json").read_text())["summary"]


def test_claims_read_designs_and_top_level_metrics():
    s = _summary()
    assert lab_run.metric(s, "engine.incremental_per_1000") == s["designs"]["engine"]["incremental_per_1000"]
    assert lab_run.metric(s, "gate.wrong_ships") == s["gate"]["wrong_ships"]
    ok, v = lab_run.check(s, {"metric": "engine.incremental_per_1000", "ratio_to": "engine.incremental_per_1000", "min": 1, "max": 1})
    assert ok and v == 1


def test_every_claim_resolves_on_dev():
    s = _summary()
    for c in json.loads((ROOT / "configs" / "claims.json").read_text())["claims"]:
        lab_run.check(s, c)


def test_heldout_refuses_a_second_run(tmp_path, monkeypatch):
    monkeypatch.setattr(lab_run, "RESULTS", tmp_path)
    (tmp_path / "heldout.lock").write_text("ran\n")
    with pytest.raises(SystemExit):
        lab_run.run_heldout()


def test_dev_results_never_show_a_wrong_ship_or_a_silent_reactivation():
    s = _summary()
    assert s["gate"]["wrong_ships"] == 0
    assert s["designs"]["engine"]["violations_per_1000_lapsed"] == 0
    assert s["parity_mismatches"] == 0


def test_bundle_fixture_matches_meta():
    meta = json.loads((ROOT / "serving" / "model" / "meta.json").read_text())
    fx = json.loads((ROOT / "serving" / "model" / "fixture.json").read_text())
    assert fx["version"] == meta["version"]
    assert any(r["lapsed"] for r in fx["rows"]) and any(not r["lapsed"] for r in fx["rows"])
    assert not any(r["action"] == "winback_silent" for r in fx["rows"])
