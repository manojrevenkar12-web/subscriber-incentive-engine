# 2. Consent is a guard, not a feature

## Context
A win-back voucher that silently reactivates a cancelled subscription can look profitable in the short run. In 2025 New Zealand's Commerce Commission prosecuted a meal-kit company for exactly this; it pleaded guilty and was fined NZ$845,000.

## Decision
Silent reactivation is removed before any value model runs, in Python and in the Go scorer, and the release gate refuses any candidate with a violation, whatever its estimated gain. The cost of the guard is measured, not assumed: the `engine_no_guard` ablation.

## Consequences
The guard costs about 2% of margin in the dev quarters. That number is reported in the README so nobody has to guess what compliance costs.
