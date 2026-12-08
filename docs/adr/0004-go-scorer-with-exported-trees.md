# 4. A Go scorer that evaluates exported trees

## Context
Decisions are requested by CRM orchestration at send time, with a latency budget and no tolerance for a Python dependency stack in the serving path.

## Decision
`sie export` flattens the LightGBM trees (full float64 thresholds and missing-value rules), the guard and the action catalogue into one versioned bundle. The Go service evaluates the trees, applies the guard, explores with exact propensities, and falls back to "no offer" when features are missing or no bundle is loaded. A parity fixture from Python is part of `go test`.

## Consequences
Python and Go agree to 1e-9 on probabilities and to the action on every fixture row; p99 decision latency is well under 2 ms on one core. Any model or guard change must be re-exported, which the parity test enforces.
