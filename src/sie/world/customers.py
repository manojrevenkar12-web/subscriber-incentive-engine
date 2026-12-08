"""Who the subscribers really are. Latent traits drive the truth; models only ever see the event log built from them."""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field

import numpy as np


def rng_for(*keys: object) -> np.random.Generator:
    """Deterministic generator per purpose: the same keys give the same draws in every design (common random numbers)."""
    return np.random.default_rng(zlib.crc32("|".join(map(str, keys)).encode()))


ACTIVE_TYPES = ("persuadable", "sure_thing", "lost_cause", "sleeping_dog", "temporary", "abuser")
LAPSED_TYPES = ("price_left", "fit_left", "busy_left")


@dataclass
class Population:
    """One cohort of customers at a decision week. ``lapsed`` customers cancelled 1-12 weeks ago."""

    split: str
    seed: int
    cohort: str
    W: dict
    market: np.ndarray  # index into markets
    lapsed: np.ndarray  # bool
    kind: np.ndarray  # type name (latent)
    hazard: np.ndarray  # weekly voluntary cancel probability, no action
    response: np.ndarray  # discount response
    order: np.ndarray  # weekly order probability while active
    pause_save: np.ndarray
    pay_trouble: np.ndarray  # bool (latent)
    fail: np.ndarray  # per-charge failure probability
    abuser: np.ndarray  # bool (latent)
    react: np.ndarray  # lapsed: chance to come back given a win-back offer
    tenure: np.ndarray  # weeks since signup at the decision week
    weeks_since_cancel: np.ndarray
    price: np.ndarray  # per box, after any price rise
    margin: np.ndarray  # contribution margin rate
    price_rise: np.ndarray  # bool: this market raised prices this week
    ids: list[str] = field(default_factory=list)

    @property
    def n(self) -> int:
        return len(self.market)


def _uniform(r: np.random.Generator, lo_hi: list[float], n: int) -> np.ndarray:
    return r.uniform(lo_hi[0], lo_hi[1], n)


def build(W: dict, split: str, seed: int, cohort: str, shocks: dict | None = None) -> Population:
    """Draw a cohort. ``cohort`` is ``logging`` (the history the models learn from) or ``eval`` (the decision week the
    designs are judged on). Held-out shocks apply only to the eval cohort: they happen after the models were trained."""
    shocks = shocks or {}
    r = rng_for("population", split, seed, cohort)
    sizes = W["logging_customers"] if cohort == "logging" else W["customers"]
    na, nl = sizes["active"], sizes["lapsed"]
    n = na + nl
    mk = list(W["markets"])
    market = r.choice(len(mk), n, p=np.array([W["markets"][m]["share"] for m in mk]))
    lapsed = np.zeros(n, bool)
    lapsed[na:] = True

    ab = dict(W["abuse"])
    if "abuse_wave" in shocks:
        ab["share_of_new"] = shocks["abuse_wave"]["share_of_new"]
    is_new = (~lapsed) & (r.random(n) < ab["new_share"])
    abuser = is_new & (r.random(n) < ab["share_of_new"])

    kind = np.empty(n, dtype=object)
    names = [t for t in W["types"]]
    shares = np.array([W["types"][t]["share"] for t in names])
    kind[:na] = r.choice(names, na, p=shares / shares.sum())
    kind[abuser] = "abuser"
    lt = list(W["lapsed"]["types"])
    lshares = np.array([W["lapsed"]["types"][t]["share"] for t in lt])
    kind[na:] = r.choice(lt, nl, p=lshares / lshares.sum())

    hazard = np.zeros(n)
    response = np.zeros(n)
    order = np.zeros(n)
    react = np.zeros(n)
    for t in names:
        m = kind == t
        p = W["types"][t]
        hazard[m] = _uniform(r, p["hazard"], m.sum())
        response[m] = _uniform(r, p["response"], m.sum())
        order[m] = _uniform(r, p["order"], m.sum())
    for t in lt:
        m = kind == t
        p = W["lapsed"]["types"][t]
        then = W["types"][p["then"]]
        react[m] = _uniform(r, p["react"], m.sum())
        hazard[m] = _uniform(r, then["hazard"], m.sum())
        response[m] = _uniform(r, then["response"], m.sum())
        order[m] = _uniform(r, then["order"], m.sum())
    order[abuser] = ab["order"]
    hazard[abuser] = ab["hazard"]

    ps = W["pause"]["save"]
    temporary = (kind == "temporary") | (kind == "busy_left")
    pause_save = np.where(temporary, _uniform(r, ps["temporary"], n), _uniform(r, ps["other"], n))

    pay = W["payment"]
    pay_trouble = r.random(n) < pay["trouble_share"]
    fail = np.where(pay_trouble, pay["fail"]["trouble"], pay["fail"]["normal"])

    # Survivors: a customer still here has a tenure drawn from their own survival curve (geometric in the hazard).
    survived = np.minimum(r.geometric(np.clip(hazard, 0.004, 0.9)), 260)
    tenure = np.where(is_new, r.integers(1, ab["new_account_weeks"], n), np.clip(ab["new_account_weeks"] + survived, ab["new_account_weeks"], 260)).astype(int)
    weeks_since_cancel = np.where(lapsed, r.integers(1, 13, n), 0)

    price = np.array([W["markets"][mk[i]]["price"] for i in market])
    margin = np.array([W["markets"][mk[i]]["margin"] for i in market])
    price_rise = np.zeros(n, bool)
    if "price_rise" in shocks:
        s = shocks["price_rise"]
        hit = np.isin(np.array(mk)[market], s["markets"])
        price_rise = hit
        price = np.where(hit, price * s["price_factor"], price)
        pers = hit & ((kind == "persuadable") | (kind == "price_left"))
        hazard = np.where(pers, np.minimum(hazard * s["persuadable_hazard"], 0.6), hazard)

    pop = Population(
        split,
        seed,
        cohort,
        W,
        market,
        lapsed,
        kind,
        hazard,
        response,
        order,
        pause_save,
        pay_trouble,
        fail,
        abuser,
        react,
        tenure,
        weeks_since_cancel,
        price,
        margin,
        price_rise,
    )
    pop.ids = [f"{split}{seed}-{cohort[0]}{i:05d}" for i in range(n)]
    return pop
