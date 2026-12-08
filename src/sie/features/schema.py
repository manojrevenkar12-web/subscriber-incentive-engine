"""One feature contract for the batch job, the stream and the Go service. Order matters: it is the model's input order."""

from __future__ import annotations

MARKETS = ["DE", "GB", "NL", "AT", "BE"]
REASONS = ["price", "quality", "variety", "too_busy", "travel", "other"]

BASE = [
    "lapsed",
    "tenure_weeks",
    "weeks_since_cancel",
    "orders_8w",
    "skips_8w",
    "skip_streak",
    "orders_12w",
    "discount_weeks_12w",
    "discount_redemption_rate",
    "support_contacts_8w",
    "avg_rating",
    "n_ratings",
    "marketing_optout",
    "price_rise_this_week",
    "box_price",
]
PAYMENT = ["payment_failures_12w", "card_expiry_weeks"]
LINKAGE = ["n_same_address", "n_same_card", "n_same_device", "account_age_weeks"]
ONE_HOT = [f"market_{m}" for m in MARKETS] + [f"reason_{r}" for r in REASONS]
FEATURES = BASE + PAYMENT + LINKAGE + ONE_HOT

# Feature groups an ablation can take away.
GROUPS = {"payment": PAYMENT, "linkage": LINKAGE}


def without(*groups: str) -> list[str]:
    drop = {f for g in groups for f in GROUPS[g]}
    return [f for f in FEATURES if f not in drop]
