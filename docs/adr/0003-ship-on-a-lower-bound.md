# 3. Ship on a lower bound against the incumbent

## Context
Off-policy estimates are noisy, and a candidate that looks better on average can be worse. A wrong ship hurts customers for weeks; a missed improvement costs one retrain cycle.

## Decision
Each candidate is evaluated with doubly robust off-policy evaluation (cross-fitted outcome model, weights clipped at 20) on a held-back half of the randomised log. It ships only if the 10% lower bound of its paired gain over the consent-compliant incumbent is above zero.

## Consequences
In the dev quarters the gate never shipped a worse candidate and held back several better ones. The lab scores every call against the truth, so the gate's power is visible, not hidden.
