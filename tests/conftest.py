import copy

import pytest

from sie.config import actions, platform, world
from sie.world.customers import build


@pytest.fixture(scope="session")
def W():
    w = copy.deepcopy(world())
    w["customers"] = {"active": 1500, "lapsed": 500}
    w["logging_customers"] = {"active": 3000, "lapsed": 1000}
    return w


@pytest.fixture(scope="session")
def A():
    return actions()


@pytest.fixture(scope="session")
def P():
    return platform()


@pytest.fixture(scope="session")
def pop(W):
    return build(W, "dev", 7, "eval")


@pytest.fixture(scope="session")
def spark():
    pytest.importorskip("pyspark")
    from sie.features.spark_job import session

    s = session()
    yield s
