# 1. Decide on margin, not churn risk

## Context
The common first version of a retention programme sends the biggest discount to the highest churn scores. High churn risk mixes customers an offer can keep with customers who leave whatever happens, promo abusers on their second account, and customers whose card is about to fail.

## Decision
The engine predicts 26-week contribution margin for each allowed action (one LightGBM regressor per action, trained on randomised offers) and picks the best action only if it beats "no offer" by at least €1. Churn, abuse and payment models feed the guard and the features, not the objective.

## Consequences
In the dev quarters, churn-score targeting loses money while the engine adds margin; optimising 4-week revenue instead of 26-week margin loses about 40% of the value and would still win a 4-week readout. The engine needs a randomised log to learn from, so 5% exploration stays on in production.
