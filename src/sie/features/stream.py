"""Online features from the event stream: what the scoring service reads at the weekly cut-off.

The aggregator consumes ``subscription-events`` and ``accounts`` and keeps per-customer state, so a customer's features
are ready without a batch job. It must produce exactly what the Spark job produces from the same events; the skew check
in ``check_parity`` is part of the test suite and of every study run.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .bus import Bus
from .schema import FEATURES, MARKETS, REASONS

EVENTS, ACCOUNTS = "subscription-events", "accounts"


@dataclass
class _State:
    events: list[tuple[int, str, float]] = field(default_factory=list)
    account: dict = field(default_factory=dict)


class OnlineFeatures:
    def __init__(self, bus: Bus, group: str = "feature-aggregator") -> None:
        self.bus, self.group = bus, group
        self.state: dict[str, _State] = defaultdict(_State)
        self.by_hash: dict[str, dict[str, set[str]]] = {k: defaultdict(set) for k in ("address_hash", "card_hash", "device_hash")}
        self.seen: set[tuple[str, int, int]] = set()

    def consume(self) -> int:
        n = 0
        for topic in (ACCOUNTS, EVENTS):
            while True:
                batch = self.bus.poll(self.group, topic, 5000)
                if not batch:
                    break
                for m in batch:
                    key = (m.topic, m.partition, m.offset)
                    if key in self.seen:  # at-least-once delivery: a replay must not double count
                        continue
                    self.seen.add(key)
                    if topic == ACCOUNTS:
                        self._account(m.key, m.value)
                    else:
                        self.state[m.key].events.append((int(m.value["week"]), m.value["event"], float(m.value["value"])))
                    n += 1
                self.bus.commit(self.group, batch)
        return n

    def _account(self, cid: str, a: dict) -> None:
        self.state[cid].account = a
        for k in self.by_hash:
            self.by_hash[k][a[k]].add(cid)

    def features(self, cid: str) -> dict[str, float]:
        s = self.state[cid]
        a = s.account
        ev = s.events
        cancel = [(w, v) for w, e, v in ev if e == "cancelled"]
        end = cancel[0][0] if cancel else 0

        def count(event: str, within: int) -> int:
            return sum(1 for w, e, _ in ev if e == event and 1 <= end - w <= within)

        orders = [w for w, e, _ in ev if e == "ordered"]
        active_weeks = [w for w, e, _ in ev if e in ("ordered", "skipped")]
        disc = {w for w, e, _ in ev if e == "discount_offered"}
        ratings = [v for _, e, v in ev if e == "rated"]
        disc_n = count("discount_offered", 12)
        disc_orders = sum(1 for w in orders if w in disc)
        if orders:
            streak = end - 1 - max(orders)
        else:
            streak = end - (min(active_weeks) if active_weeks else end)
        f = {
            "lapsed": float(bool(a["lapsed"])),
            "tenure_weeks": float(end - a["signup_week"]),
            "weeks_since_cancel": float(-end) if cancel else 0.0,
            "orders_8w": count("ordered", 8),
            "skips_8w": count("skipped", 8),
            "skip_streak": float(streak),
            "orders_12w": count("ordered", 12),
            "discount_weeks_12w": disc_n,
            "discount_redemption_rate": disc_orders / disc_n if disc_n else 0.0,
            "support_contacts_8w": count("support_contact", 8),
            "avg_rating": float(np.mean(ratings)) if ratings else 0.0,
            "n_ratings": len(ratings),
            "marketing_optout": float(bool(a["marketing_optout"])),
            "price_rise_this_week": float(bool(a["price_rise_this_week"])),
            "box_price": float(a["box_price"]),
            "payment_failures_12w": count("payment_failed", 12),
            "card_expiry_weeks": float(a["card_expiry_weeks"]),
            "n_same_address": len(self.by_hash["address_hash"][a["address_hash"]]),
            "n_same_card": len(self.by_hash["card_hash"][a["card_hash"]]),
            "n_same_device": len(self.by_hash["device_hash"][a["device_hash"]]),
            "account_age_weeks": float(-a["signup_week"]),
        }
        for m in MARKETS:
            f[f"market_{m}"] = float(a["market"] == m)
        reason = int(cancel[0][1]) if cancel else -1
        for i, r in enumerate(REASONS):
            f[f"reason_{r}"] = float(reason == i)
        return {k: float(f[k]) for k in FEATURES}

    def frame(self, ids: list[str]) -> pd.DataFrame:
        return pd.DataFrame([self.features(c) for c in ids], index=pd.Index(ids, name="customer_id"))[FEATURES]


def publish(bus: Bus, events: pd.DataFrame, accounts: pd.DataFrame) -> None:
    for rec in accounts.to_dict("records"):
        bus.produce(ACCOUNTS, rec["customer_id"], {k: (v.item() if hasattr(v, "item") else v) for k, v in rec.items()})
    for rec in events.sort_values(["week"], kind="stable").to_dict("records"):
        bus.produce(EVENTS, rec["customer_id"], {"week": int(rec["week"]), "event": rec["event"], "value": float(rec["value"])})


def check_parity(batch: pd.DataFrame, online: pd.DataFrame, tol: float = 1e-9) -> dict:
    """Training-serving skew: every customer and feature compared. Returns counts and the worst offenders."""
    b = batch.loc[online.index, FEATURES].astype(float)
    diff = (b - online[FEATURES].astype(float)).abs()
    bad = diff > tol
    return {
        "customers": int(len(online)),
        "features": len(FEATURES),
        "mismatched_values": int(bad.values.sum()),
        "mismatched_features": sorted(diff.columns[bad.any()].tolist()),
    }


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - needs a broker
    """Replay one simulated week through real Kafka and check the online features against the Spark job."""
    import argparse

    from ..config import world
    from ..world.customers import build
    from ..world.history import history
    from .bus import KafkaBus
    from .spark_job import compute_pandas, session

    ap = argparse.ArgumentParser(prog="sie-stream")
    ap.add_argument("--kafka", default="localhost:19092")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    pop = build(world(), "dev", a.seed, "eval")
    events, accounts = history(pop)
    bus = KafkaBus(a.kafka)
    publish(bus, events, accounts)
    bus.producer.flush()
    online = OnlineFeatures(bus)
    for _ in range(200):
        if online.consume() == 0 and len(online.state) >= len(accounts):
            break
    report = check_parity(compute_pandas(session(), events, accounts), online.frame(list(accounts["customer_id"])))
    print(report)
    return 0 if report["mismatched_values"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
