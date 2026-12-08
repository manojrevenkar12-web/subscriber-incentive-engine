"""What the engine may offer a customer, decided before any value model is consulted.

- Consent: a win-back offer that reactivates a subscription on use, without an explicit opt-in, is never allowed.
  In 2025 New Zealand's Commerce Commission prosecuted a meal-kit company for win-back vouchers that reactivated
  cancelled subscriptions without clear consent; it pleaded guilty and was fined NZ$845,000 (October 2025).
- Abuse: no discount to an account that looks like a multi-account promo abuser.
- Payment: no discount where the next charge is likely to fail; the fix there is a card update, not a price cut.
- Contact: customers who opted out of marketing get no offer.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def allowed_actions(
    X: pd.DataFrame, lapsed: np.ndarray, A: dict, G: dict, p_abuse: np.ndarray | None, p_pay: np.ndarray | None, enforce_consent: bool = True
) -> dict[str, np.ndarray]:
    names = list(dict.fromkeys(list(A["active"]) + list(A["lapsed"])))
    ok = {a: np.where(lapsed, a in A["lapsed"], a in A["active"]) for a in names}
    spec = {**A["active"], **A["lapsed"]}
    optout = X["marketing_optout"].to_numpy() > 0.5
    for a in names:
        if a == "none":
            continue
        ok[a] = ok[a] & ~optout
        if enforce_consent and spec[a].get("reactivation") == "silent":
            ok[a] = np.zeros(len(X), bool)
        if spec[a].get("discount"):
            if p_abuse is not None:
                ok[a] &= ~((~lapsed) & (p_abuse > G["abuse_threshold"]))
            if p_pay is not None:
                ok[a] &= ~(p_pay > G["payment_threshold"])
    return ok


def reasons(X: pd.DataFrame, lapsed: np.ndarray, G: dict, p_abuse: np.ndarray | None, p_pay: np.ndarray | None) -> np.ndarray:
    out = np.full(len(X), "", dtype=object)
    if p_pay is not None:
        out[p_pay > G["payment_threshold"]] = "payment risk: card update, no discount"
    if p_abuse is not None:
        out[(~lapsed) & (p_abuse > G["abuse_threshold"])] = "abuse risk: no discount"
    out[X["marketing_optout"].to_numpy() > 0.5] = "opted out of marketing"
    return out
