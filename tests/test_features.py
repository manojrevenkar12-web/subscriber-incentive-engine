import numpy as np
import pytest

from sie.features.bus import InMemoryBus
from sie.features.schema import FEATURES
from sie.features.stream import OnlineFeatures, check_parity, publish
from sie.world.history import history


@pytest.fixture(scope="module")
def hist(pop):
    return history(pop)


def test_history_is_point_in_time(hist):
    events, accounts = hist
    assert events["week"].max() <= 0  # nothing after the decision week
    assert set(events["customer_id"]) <= set(accounts["customer_id"])


def test_stream_ignores_redelivered_messages(hist):
    events, accounts = hist
    bus = InMemoryBus()
    publish(bus, events, accounts)
    once = OnlineFeatures(bus)
    once.consume()
    twice = OnlineFeatures(bus, group="restarted-aggregator")
    twice.consume()
    for key in list(bus.committed):  # a commit was lost: the broker redelivers from offset 0
        if key[0] == twice.group:
            bus.committed[key] = 0
            bus.rewind(twice.group, key[1])
    assert twice.consume() == 0  # every redelivered message is recognised and skipped
    ids = list(accounts["customer_id"])[:300]
    assert np.allclose(once.frame(ids).to_numpy(), twice.frame(ids).to_numpy())


@pytest.mark.spark
def test_spark_and_stream_agree_on_every_value(hist, spark):
    from sie.features.spark_job import compute_pandas

    events, accounts = hist
    batch = compute_pandas(spark, events, accounts)
    bus = InMemoryBus()
    publish(bus, events, accounts)
    online = OnlineFeatures(bus)
    online.consume()
    rep = check_parity(batch[FEATURES], online.frame(list(accounts["customer_id"])))
    assert rep["mismatched_values"] == 0, rep


@pytest.mark.spark
def test_linkage_features_count_shared_identities(hist, spark):
    from sie.features.spark_job import compute_pandas

    events, accounts = hist
    X = compute_pandas(spark, events, accounts)
    shared = accounts.groupby("address_hash")["customer_id"].transform("count").to_numpy()
    assert (X["n_same_address"].to_numpy() == shared).all()
