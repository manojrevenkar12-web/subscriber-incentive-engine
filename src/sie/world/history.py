"""What the business can see: twelve weeks of subscription events and the account table, generated from the latent
customers. Feature pipelines read only these tables, never the ``Population`` itself."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .customers import Population, rng_for

EVENT_COLUMNS = ["customer_id", "week", "event", "value"]
CANCEL_REASONS = {
    "price_left": ("price", ["quality", "variety", "too_busy"]),
    "fit_left": ("quality", ["variety", "price", "other"]),
    "busy_left": ("too_busy", ["travel", "price", "other"]),
}


def history(pop: Population) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns ``(events, accounts)``. Weeks run from -history_weeks to -1; the decision is taken at week 0."""
    W = pop.W
    r = rng_for("history", pop.split, pop.seed, pop.cohort)
    Hh = W["history_weeks"]
    kind = pop.kind
    n = pop.n
    rows: list[tuple] = []
    promo_weeks = r.random((n, Hh)) < W["history_promo_share"]
    for i in range(n):
        cid = pop.ids[i]
        end = -pop.weeks_since_cancel[i] if pop.lapsed[i] else 0  # last active week is end-1
        start = max(-Hh, end - int(pop.tenure[i]))
        for w in range(start, end):
            k = kind[i]
            q = pop.order[i]
            to_end = end - w  # 1 = last active week
            if k in ("lost_cause", "fit_left") and to_end <= 4:
                q *= 0.55
            if k in ("temporary", "busy_left") and to_end <= 3:
                q *= 0.35
            welcome = start > -Hh and w - start < 2  # every new account gets the welcome discount
            promo = bool(promo_weeks[i, w + Hh]) or welcome
            if promo:
                rows.append((cid, w, "discount_offered", 1.0))
                boost = 0.30 if k in ("persuadable", "price_left", "abuser") else 0.05
                q = min(0.98, q + boost)
            if r.random() < q:
                failed = r.random() < pop.fail[i]
                rows.append((cid, w, "ordered", float(pop.price[i])))
                if failed:
                    rows.append((cid, w, "payment_failed", 1.0))
                mu = {"lost_cause": 2.6, "fit_left": 2.7, "abuser": 3.7}.get(k, 4.1)
                if r.random() < 0.5:
                    rows.append((cid, w, "rated", float(np.clip(np.round(r.normal(mu, 0.7)), 1, 5))))
            else:
                rows.append((cid, w, "skipped", 1.0))
            sc = {"lost_cause": 0.12, "fit_left": 0.10, "temporary": 0.06, "busy_left": 0.06, "abuser": 0.08}.get(k, 0.03)
            if r.random() < sc:
                rows.append((cid, w, "support_contact", 1.0))
        if pop.lapsed[i]:
            main, others = CANCEL_REASONS[kind[i]]
            reason = main if r.random() < 0.6 else others[r.integers(len(others))]
            rows.append((cid, end, "cancelled", float(["price", "quality", "variety", "too_busy", "travel", "other"].index(reason))))
    events = pd.DataFrame(rows, columns=EVENT_COLUMNS)
    return events, accounts(pop, r)


def accounts(pop: Population, r: np.random.Generator) -> pd.DataFrame:
    W = pop.W
    n = pop.n
    address = np.array([f"a{i}" for i in range(n)], dtype=object)
    card = np.array([f"c{i}" for i in range(n)], dtype=object)
    device = np.array([f"d{i}" for i in range(n)], dtype=object)
    legit = np.flatnonzero(~pop.abuser)
    pairs = r.permutation(legit)[: int(len(legit) * W["legit_shared_address"]) // 2 * 2].reshape(-1, 2)
    for a, b in pairs:
        address[b] = address[a]
    # Legitimate new accounts from an existing household (a partner or flatmate signs up): same address and
    # often the same device - the pattern an abuse ring also leaves, so linkage alone cannot separate them.
    new_ab = W["abuse"]["new_account_weeks"]
    new_legit = legit[pop.tenure[legit] < new_ab]
    old_legit = legit[pop.tenure[legit] >= new_ab]
    joiners = new_legit[r.random(len(new_legit)) < W["legit_new_household"]]
    for m in joiners:
        host = int(r.choice(old_legit))
        address[m] = address[host]
        if r.random() < 0.6:
            device[m] = device[host]
    ab = np.flatnonzero(pop.abuser)
    r.shuffle(ab)
    lo, hi = W["abuse"]["ring_size"]
    i = 0
    while i < len(ab):
        size = int(r.integers(lo, hi + 1))
        ring = ab[i : i + size]
        anchor = int(r.choice(legit))  # the original, legitimate account
        links = W["abuse_links"]
        for m in ring:
            if r.random() < links["address"]:
                address[m] = address[anchor]
            if r.random() < links["card"]:
                card[m] = card[anchor]
            if r.random() < links["device"]:
                device[m] = device[anchor]
        i += size
    expiry = np.where(pop.pay_trouble, r.integers(0, 8, n), r.integers(0, 52, n))
    optout = r.random(n) < np.where(pop.kind == "sleeping_dog", 0.6, 0.1)
    mk = list(W["markets"])
    return pd.DataFrame(
        {
            "customer_id": pop.ids,
            "market": [mk[m] for m in pop.market],
            "lapsed": pop.lapsed,
            "signup_week": -pop.tenure - pop.weeks_since_cancel,
            "address_hash": address,
            "card_hash": card,
            "device_hash": device,
            "card_expiry_weeks": expiry,
            "marketing_optout": optout,
            "price_rise_this_week": pop.price_rise,
            "box_price": pop.price,
        }
    )
