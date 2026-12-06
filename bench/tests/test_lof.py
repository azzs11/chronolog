import numpy as np
import pandas as pd

from chronobench.lof import (
    choose_k,
    cross_validated_lof,
    iforest_scores,
    lof_scores,
    rank_cases,
    run_unsupervised,
    standardise,
)
from chronobench.rootrank import fold_of

FEATS = ["errors", "novel"]


def _incident(case_id: str, root: str, services: int = 10, seed: int = 0) -> pd.DataFrame:
    """A toy incident: every service logs like its peers except the root, which stands out."""
    rng = np.random.default_rng(seed)
    rows = []
    for s in range(services):
        name = f"svc{s}"
        errors, novel = rng.normal(0, 0.1, size=2)
        if name == root:
            errors, novel = errors + 5.0, novel + 5.0
        rows.append((case_id, name, int(name == root), errors, novel))
    return pd.DataFrame(rows, columns=["case_id", "service", "label", *FEATS])


def test_standardise_zeroes_constant_columns():
    x = np.array([[1.0, 3.0], [2.0, 3.0], [3.0, 3.0]])
    z = standardise(x)
    assert np.allclose(z[:, 1], 0.0)
    assert np.isclose(z[:, 0].mean(), 0.0) and np.isclose(z[:, 0].std(), 1.0)


def test_both_detectors_put_the_odd_service_first():
    table = _incident("re2ob_svc3_cpu_1", "svc3")
    for scorer in (lambda x: lof_scores(x, 5), lambda x: iforest_scores(x, 0)):
        assert rank_cases(table, scorer, FEATS)["re2ob_svc3_cpu_1"][0] == "svc3"


def test_k_is_capped_and_tiny_cases_do_not_crash():
    x = standardise(np.random.default_rng(1).normal(size=(4, 2)))
    assert np.isfinite(lof_scores(x, 20)).all()  # 20 neighbours on 4 services -> 3
    assert (lof_scores(x[:2], 20) == 0).all()


def test_ties_break_alphabetically():
    table = _incident("re2ob_svc0_cpu_1", "none")
    table[FEATS] = 0.0
    ranked = rank_cases(table, lambda x: np.zeros(len(x)), FEATS)["re2ob_svc0_cpu_1"]
    assert ranked == sorted(ranked)


def test_choose_k_uses_only_the_given_cases_and_prefers_the_smaller_k_on_ties():
    ranks = {5: {"a": 1, "b": 9}, 8: {"a": 9, "b": 1}, 10: {"a": 1, "b": 9}}
    assert choose_k(ranks, ["a"]) == 5
    assert choose_k(ranks, ["b"]) == 8


def test_cross_validation_never_picks_k_from_the_held_out_fold():
    ids = [f"re2ob_svc{s}_cpu_{i}" for s in range(10) for i in range(2)]
    held = {c for c in ids if fold_of(c, "service", 0) == 0}
    # k=2 is perfect on fold 0 only; k=8 is perfect everywhere else.
    ranks = {2: {c: 1 if c in held else 9 for c in ids}, 8: {c: 9 if c in held else 1 for c in ids}}
    out, chosen = cross_validated_lof(ranks, ids, "service", 0)
    assert chosen[0] == 8
    assert all(r == 9 for c, r in zip(sorted(ids), out, strict=True) if c in held)


def test_run_unsupervised_scores_every_case_and_misses_unreachable_roots():
    table = pd.concat(
        [_incident(f"re2ob_svc{c % 10}_cpu_{c}", f"svc{c % 10}", seed=c) for c in range(12)]
        + [_incident("re2ob_ghost_cpu_1", "ghost")],  # root writes no logs
        ignore_index=True,
    )
    result = run_unsupervised(table, FEATS)
    ids = result["lof_cv"]["service"]["case_ids"]
    reachable = [i for i, c in enumerate(ids) if "ghost" not in c]
    for method in ("lof_default", "lof_cv", "iforest"):
        for ranks in result[method]["service"]["ranks_by_seed"].values():
            assert len(ranks) == len(ids)
            assert ranks[ids.index("re2ob_ghost_cpu_1")] is None
            if method != "lof_default":
                assert all(ranks[i] == 1 for i in reachable)


def test_lof_with_every_other_service_as_neighbour_cannot_see_the_outlier():
    """k = 20 on 10 services is capped at 9 = all the others. Every k-distance then reaches the
    outlier, all reachability distances are about equal, and the outlier ends up LAST. This is why
    the default k collapses on Online Boutique and Sock Shop (10-12 services per case)."""
    x = standardise(_incident("re2ob_svc3_cpu_1", "svc3")[FEATS].to_numpy())
    assert np.argmax(lof_scores(x, 5)) == 3
    assert np.argmin(lof_scores(x, 20)) == 3
