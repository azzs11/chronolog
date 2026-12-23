import math
import random

from chronobench.metrics import (
    ac_at_k,
    avg_at_k,
    bootstrap_ci,
    chance,
    hit_ranks,
    mrr,
    summarise,
)


def test_hit_ranks_are_one_based_and_none_when_missing():
    ranks = hit_ranks([["a", "b", "c"], ["x", "y"], ["q"]], ["b", "z", "q"])
    assert ranks == [2, None, 1]


def test_ac_at_k():
    ranks = [1, 2, 4, None]
    assert ac_at_k(ranks, 1) == 0.25
    assert ac_at_k(ranks, 3) == 0.5
    assert ac_at_k(ranks, 5) == 0.75


def test_avg_at_k_is_mean_of_ac_1_to_k():
    ranks = [1, 3]
    expected = (0.5 + 0.5 + 1.0 + 1.0 + 1.0) / 5
    assert math.isclose(avg_at_k(ranks, 5), expected)


def test_mrr_counts_missing_as_zero():
    assert math.isclose(mrr([1, 2, None]), (1 + 0.5 + 0) / 3)


def test_empty_input_is_nan_not_a_crash():
    assert math.isnan(ac_at_k([], 3))
    assert math.isnan(mrr([]))


def test_perfect_and_hopeless_methods():
    assert summarise([1, 1, 1])["ac@1"] == 1.0
    assert summarise([None, None])["ac@5"] == 0.0


def test_bootstrap_interval_contains_the_estimate_and_is_reproducible():
    ranks = [1, 1, 2, 3, None, 1, 5, 2, None, 1]
    low, high = bootstrap_ci(ranks, 3)
    assert low <= ac_at_k(ranks, 3) <= high
    assert (low, high) == bootstrap_ci(ranks, 3)
    assert bootstrap_ci([1, 1, 1, 1], 1) == (1.0, 1.0)


def test_cluster_bootstrap_is_wider_than_case_bootstrap_when_groups_are_alike():
    from chronobench.metrics import bootstrap_ci, group_of

    # 10 groups of 6 near-identical cases: a group is either all hits or all misses
    ranks = [1] * 30 + [None] * 30
    ids = [f"re2ob_svc{g}_cpu_{i}" for g in range(10) for i in range(6)]
    groups = [group_of(i) for i in ids]
    flat = bootstrap_ci(ranks, 3)
    clustered = bootstrap_ci(ranks, 3, groups=groups)
    assert (clustered[1] - clustered[0]) > (flat[1] - flat[0])
    assert clustered[0] <= 0.5 <= clustered[1]


def test_group_of_keys_on_system_and_service():
    from chronobench.metrics import group_of

    assert group_of("re2tt_ts-order-service_delay_2") == "tt/ts-order-service"
    assert group_of("re3ob_cartservice_f2_1") == "ob/cartservice"


def test_paired_difference_excludes_zero_for_a_consistently_better_method():
    import numpy as np

    from chronobench.metrics import paired_difference_ci

    groups = [f"g{i // 4}" for i in range(40)]
    a = np.ones(40)
    b = np.array([1.0, 0.0, 0.0, 0.0] * 10)  # a always hits, b hits one case in four
    low, high = paired_difference_ci(a, b, groups)
    assert 0 < low <= 0.75 <= high


def test_chance_is_what_shuffling_every_case_afresh_converges_to():
    cases = [{"candidates": n, "reachable": n != 4} for n in (2, 4, 10, 45)]
    rng = random.Random(7)
    ranks = [
        rng.randint(1, c["candidates"]) if c["reachable"] else None
        for _ in range(20_000)
        for c in cases
    ]
    simulated = summarise(ranks)
    for metric, exact in chance(cases).items():
        assert math.isclose(exact, simulated[metric], abs_tol=0.01), metric


def test_chance_by_hand():
    assert chance([{"candidates": 10, "reachable": True}])["ac@3"] == 0.3
    assert chance([{"candidates": 2, "reachable": True}])["ac@5"] == 1.0
    assert chance([{"candidates": 10, "reachable": False}])["mrr"] == 0.0
