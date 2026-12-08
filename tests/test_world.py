import numpy as np

from sie.world.customers import build
from sie.world.truth import realised, truth


def test_sampler_matches_the_exact_expectation(pop, A, P):
    """The realised outcomes average to the answer key, so scoring on the truth and on samples agree."""
    T = truth(pop, A, P["myopic_weeks"])
    means = {a: [] for a in ("none", "disc30x2", "pause")}
    for s in range(6):
        p = build(pop.W, "dev", 7, "eval")
        p.seed = 1000 + s  # fresh luck, same customers
        R = realised(p, A, P["myopic_weeks"])
        for a in means:
            means[a].append(np.nanmean(R.values["margin"][a]))
    for a, m in means.items():
        exact = np.nanmean(T.values["margin"][a])
        assert abs(np.mean(m) - exact) / abs(exact) < 0.03, (a, np.mean(m), exact)


def test_types_respond_as_designed(pop, A, P):
    T = truth(pop, A, P["myopic_weeks"])
    gain = {a: T.values["margin"][a] - T.values["margin"]["none"] for a in ("disc30x2", "pause")}
    act = ~pop.lapsed
    k = pop.kind
    assert np.nanmean(gain["disc30x2"][act & (k == "persuadable")]) > 0  # persuadables are worth a discount
    assert np.nanmean(gain["disc30x2"][act & (k == "sure_thing")]) < 0  # sure things are not
    assert np.nanmean(gain["disc30x2"][act & (k == "sleeping_dog")]) < np.nanmean(gain["disc30x2"][act & (k == "sure_thing")])
    assert np.nanmean(gain["pause"][act & (k == "temporary")]) > 0  # a pause saves the temporarily busy


def test_silent_winback_creates_violations_and_optin_does_not(pop, A, P):
    T = truth(pop, A, P["myopic_weeks"])
    lap = pop.lapsed
    assert np.nanmean(T.values["violations"]["winback_silent"][lap]) > 0
    assert np.nansum(T.values["violations"]["winback_optin"][lap]) == 0


def test_abusers_cost_money_when_discounted(pop, A, P):
    T = truth(pop, A, P["myopic_weeks"])
    ab = pop.abuser & ~pop.lapsed
    assert ab.sum() > 0
    assert np.nanmean(T.values["margin"]["disc30x2"][ab] - T.values["margin"]["none"][ab]) < 0


def test_build_is_deterministic(W):
    a, b = build(W, "dev", 3, "eval"), build(W, "dev", 3, "eval")
    assert a.ids == b.ids and np.allclose(a.hazard, b.hazard)
