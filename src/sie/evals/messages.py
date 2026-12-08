"""Offer messages are drafted by an LLM and checked before they reach a customer.

The drafter here is simulated: it writes the right message, sometimes words it differently (the gate must let that
through), and sometimes makes one of the mistakes that matter (a wrong percentage or price, no reactivation notice on a
win-back, no way to cancel, a "free" claim). The gate parses the draft and checks it against the offer record.
"""

from __future__ import annotations

import re

import numpy as np

DEFECTS = ("wrong_discount", "missing_reactivation_notice", "missing_cancel_path", "wrong_price", "free_claim")


def draft(offer: dict, defect: str | None, paraphrase: bool) -> str:
    pct = int(round(offer["discount"] * 100))
    if defect == "wrong_discount":
        pct = pct + 10
    price = offer["price"] * (1 - offer["discount"])
    if defect == "wrong_price":
        price -= 5
    weeks = offer["weeks"]
    if paraphrase:
        head = f"Here's {pct} percent off your next {weeks} box{'es' if weeks > 1 else ''}"
        body = f", so each box is EUR {price:.2f}."
        cancel = " You can cancel at any time from Account settings."
        notice = " Using this code restarts your plan: we'll ask you to confirm before anything is charged."
    else:
        head = f"Take {pct}% off your next {weeks} box{'es' if weeks > 1 else ''}"
        body = f": EUR {price:.2f} per box."
        cancel = " Cancel anytime in your account settings."
        notice = " Redeeming restarts your subscription after you confirm; you will see the price before any charge."
    text = head + body
    if defect == "free_claim":
        text += " That's practically free food!"
    if offer["reactivates"] and defect != "missing_reactivation_notice":
        text += notice
    if defect != "missing_cancel_path":
        text += cancel
    return text


_PCT = re.compile(r"(\d+)\s*(?:%|percent)")
_PRICE = re.compile(r"EUR\s*(\d+(?:\.\d+)?)")
_CANCEL = re.compile(r"cancel\s+(?:at\s+)?any\s*time", re.I)
_NOTICE = re.compile(r"restarts your (?:plan|subscription)", re.I)
_FREE = re.compile(r"\bfree\b", re.I)


def gate(text: str, offer: dict) -> list[str]:
    """Returns the problems found; an empty list means the message may be sent."""
    problems = []
    pct = _PCT.search(text)
    if not pct or int(pct.group(1)) != int(round(offer["discount"] * 100)):
        problems.append("discount does not match the offer")
    price = _PRICE.search(text)
    if not price or abs(float(price.group(1)) - offer["price"] * (1 - offer["discount"])) > 0.01:
        problems.append("price does not match the offer")
    if not _CANCEL.search(text):
        problems.append("no way to cancel")
    if offer["reactivates"] and not _NOTICE.search(text):
        problems.append("win-back without a reactivation notice")
    if _FREE.search(text):
        problems.append("'free' claim")
    return problems


def run(offers: list[dict], M: dict, seed: int) -> dict:
    r = np.random.default_rng(seed)
    rates = M["defect_rates"]
    names = list(rates)
    p = np.array([rates[k] for k in names])
    shipped_bad = blocked_good = caught = bad = 0
    for o in offers:
        u = r.random()
        cum = np.cumsum(p)
        k = int(np.searchsorted(cum, u, side="right"))
        defect = names[k] if k < len(names) else None
        if defect == "missing_reactivation_notice" and not o["reactivates"]:
            defect = None  # nothing to omit: the message is still correct
        text = draft(o, defect, r.random() < M["paraphrase_rate"])
        problems = gate(text, o)
        if defect:
            bad += 1
            caught += bool(problems)
        elif problems:
            blocked_good += 1
    shipped_bad = bad - caught
    n = max(len(offers), 1)
    return {
        "offers": len(offers),
        "defective_drafts": bad,
        "shipped_defects_without_gate_per_1000": 1000 * bad / n,
        "shipped_defects_with_gate_per_1000": 1000 * shipped_bad / n,
        "good_blocked_per_1000": 1000 * blocked_good / n,
    }
