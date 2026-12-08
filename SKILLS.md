# SKILLS.md

Repeatable tasks in this repository.

## Add an offer
1. Add it to `configs/actions.yml` (segment, discount, weeks, reactivation) and give it a logging-policy probability.
2. If it needs new dynamics, extend `world/dynamics.py` `schedule()` and check `tests/test_world.py` still passes.
3. Add its colour and label to `web/src/ui/format.ts` and validate the palette.
4. `sie dev`, `sie readme`, `sie export`, `go test ./...`.

## Add a design or an ablation
1. Add a branch in `lab/study.py` `decide()` and the name to `DESIGNS`.
2. Add a label in `lab/report.py`.
3. `sie dev` and `sie readme`. Do not touch claims after the held-out run.

## Change a guard threshold
1. Edit `configs/platform.yml` `guard`.
2. `sie dev`, `sie export`, `go test ./...` (the Go guard reads the exported bundle).

## Run the held-out quarters
1. Check `configs/claims.json` is final and committed.
2. `cd src && python -m sie.cli heldout`, then `python -m sie.cli readme`.
3. Commit `results/heldout.json`, `results/heldout.lock`, `docs/HELDOUT_LOG.md`, README and console data together.

## Replay through real Kafka
1. `docker compose -f streaming/docker-compose.yml up -d`
2. `pip install -e ".[kafka]"` and `sie-stream --kafka localhost:19092`: exits 0 when stream and Spark features match.
