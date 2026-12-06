"""Unsupervised baselines: Local Outlier Factor and Isolation Forest over RootRank's features.

The question is how far you get with no labels at all: inside one incident, is the faulty service
simply the odd one out among its peers? For each case the services' RootRank feature vectors (the
same 23 columns, from ``features.FEATURES``) are z-scored within the case, and every service gets
an outlier score; services are ranked from most to least outlying, ties alphabetically, exactly
like RootRank's rankings.

Nothing is fitted across cases. LOF has one knob, ``n_neighbors``: it is reported at scikit-learn's
default (20) and, separately, chosen per fold on the training folds only by AC@3 (labels are used
for that one choice and nowhere else), with the same folds, seeds and splits as RootRank. Isolation
Forest runs at scikit-learn's defaults; its seed is the evaluation seed. A case has 9 to 49
services, so ``n_neighbors`` is capped at (services - 1), as scikit-learn does.
"""

import warnings
from collections.abc import Callable, Sequence

import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor

from .cases import parse_case_id
from .features import FEATURES
from .metrics import ac_at_k
from .rootrank import FEATURE_VERSION, SEEDS, SELECT_K, fold_of, n_folds, ranks_for

N_NEIGHBORS_DEFAULT = 20  # scikit-learn's default, reported so the CV choice can be compared
N_NEIGHBORS_CHOICES = (2, 3, 5, 8, 10, 15, 20, 30)  # fixed before the first run
IF_TREES = 100  # scikit-learn's default
KINDS = ("service", "system", "frozen")

Ranking = dict[str, list[str]]


def standardise(x: np.ndarray) -> np.ndarray:
    """Z-score each column within one case; constant columns become 0 (they carry no contrast)."""
    std = x.std(axis=0)
    return np.divide(x - x.mean(axis=0), std, out=np.zeros_like(x), where=std > 0)


def lof_scores(x: np.ndarray, n_neighbors: int) -> np.ndarray:
    """Local outlier factor of every row (higher = more outlying); fitted on this case only."""
    if len(x) < 3:
        return np.zeros(len(x))
    lof = LocalOutlierFactor(n_neighbors=min(n_neighbors, len(x) - 1), novelty=False)
    with warnings.catch_warnings():
        # Silent services share one feature vector; sklearn warns and still scores them (the
        # duplicates count is reported, see ``duplicate_cases``). Standard behaviour is kept.
        warnings.filterwarnings("ignore", message="Duplicate values", category=UserWarning)
        lof.fit(x)
    return -lof.negative_outlier_factor_


def iforest_scores(x: np.ndarray, seed: int) -> np.ndarray:
    """Isolation Forest anomaly score of every row (higher = easier to isolate)."""
    forest = IsolationForest(n_estimators=IF_TREES, random_state=seed)
    return -forest.fit(x).score_samples(x)


def rank_cases(
    table: pd.DataFrame, scorer: Callable[[np.ndarray], np.ndarray], features: Sequence[str]
) -> Ranking:
    """Per case, services from most to least outlying; score ties break alphabetically."""
    out: Ranking = {}
    for case_id, group in table.groupby("case_id", sort=True):
        x = standardise(group[list(features)].to_numpy(dtype=float))
        scored = pd.DataFrame({"service": group["service"].to_numpy(), "score": scorer(x)})
        ordered = scored.sort_values(["score", "service"], ascending=[False, True])
        out[str(case_id)] = ordered["service"].tolist()
    return out


def duplicate_cases(table: pd.DataFrame, features: Sequence[str]) -> int:
    """How many cases contain at least two services with identical standardised features."""
    count = 0
    for _, group in table.groupby("case_id", sort=True):
        x = standardise(group[list(features)].to_numpy(dtype=float))
        count += int(len(np.unique(x, axis=0)) < len(x))
    return count


def _ranks_of(ranked: Ranking, ids: Sequence[str]) -> list[int | None]:
    return ranks_for({c: ranked[c] for c in ids})


def choose_k(ranks_by_k: dict[int, dict[str, int | None]], train_ids: Sequence[str]) -> int:
    """The n_neighbors with the best AC@3 on the given (training) cases; ties -> smallest k."""
    score = {k: ac_at_k([ranks[c] for c in train_ids], SELECT_K) for k, ranks in ranks_by_k.items()}
    best = max(score.values())
    return min(k for k, v in score.items() if v == best)


def cross_validated_lof(
    ranks_by_k: dict[int, dict[str, int | None]], ids: Sequence[str], kind: str, seed: int
) -> tuple[list[int | None], list[int]]:
    """Out-of-fold ranks with k chosen on the other folds, and the k chosen for each fold."""
    folds = {c: fold_of(c, kind, seed) for c in ids}
    chosen, out = [], {}
    for fold in range(n_folds(kind)):
        held = [c for c in ids if folds[c] == fold]
        train = [c for c in ids if folds[c] != fold]
        # No training cases (only possible on toy data, e.g. one system): fall back to the default.
        k = choose_k(ranks_by_k, train) if train else N_NEIGHBORS_DEFAULT
        chosen.append(k)
        out.update({c: ranks_by_k[k][c] for c in held})
    return [out[c] for c in sorted(ids)], chosen


def _lof_cv(table: pd.DataFrame, ranks_by_k: dict[int, dict[str, int | None]]) -> dict:
    ids = sorted(table["case_id"].unique())
    test = [c for c in ids if parse_case_id(c).split == "test"]
    result: dict = {}
    for kind in ("service", "system"):
        runs = {str(s): cross_validated_lof(ranks_by_k, ids, kind, s) for s in SEEDS}
        result[kind] = {
            "case_ids": ids,
            "ranks_by_seed": {s: ranks for s, (ranks, _) in runs.items()},
            "chosen_k_by_seed": {s: ks for s, (_, ks) in runs.items()},
        }
    k = choose_k(ranks_by_k, [c for c in ids if parse_case_id(c).split == "train"])
    result["frozen"] = {
        "case_ids": test,
        "ranks_by_seed": {"0": [ranks_by_k[k][c] for c in test]},
        "chosen_k_by_seed": {"0": [k]},
    }
    return result


def _per_kind(ids: list[str], test: list[str], ranks_by_seed: dict[str, list[int | None]]) -> dict:
    """Same ranks under every protocol: nothing is fitted, so only the case list differs."""
    at = {c: i for i, c in enumerate(ids)}
    frozen = {s: [r[at[c]] for c in test] for s, r in ranks_by_seed.items()}
    whole = {"case_ids": ids, "ranks_by_seed": ranks_by_seed}
    held = {"case_ids": test, "ranks_by_seed": frozen}
    return {"service": whole, "system": whole, "frozen": held}


def run_unsupervised(table: pd.DataFrame, features: Sequence[str] | None = None) -> dict:
    """LOF at the default k, LOF with k chosen on training folds, and Isolation Forest."""
    features = list(features or FEATURES)
    ids = sorted(table["case_id"].unique())
    test = [c for c in ids if parse_case_id(c).split == "test"]
    ranks_by_k = {}
    for k in sorted({*N_NEIGHBORS_CHOICES, N_NEIGHBORS_DEFAULT}):
        ranked = rank_cases(table, lambda x, k=k: lof_scores(x, k), features)
        ranks_by_k[k] = dict(zip(ids, _ranks_of(ranked, ids), strict=True))
    default = [ranks_by_k[N_NEIGHBORS_DEFAULT][c] for c in ids]
    forest = {
        str(s): _ranks_of(rank_cases(table, lambda x, s=s: iforest_scores(x, s), features), ids)
        for s in SEEDS
    }
    sweep = {str(k): [r[c] for c in ids] for k, r in ranks_by_k.items()}
    return {
        "features": features,
        "feature_version": FEATURE_VERSION,
        "sklearn": sklearn.__version__,
        "n_neighbors_default": N_NEIGHBORS_DEFAULT,
        "n_neighbors_choices": list(N_NEIGHBORS_CHOICES),
        "lof_default": _per_kind(ids, test, {"0": default}),
        "lof_cv": _lof_cv(table, ranks_by_k),
        "iforest": _per_kind(ids, test, forest),
        "lof_sweep": {"case_ids": ids, "ranks_by_k": sweep},
        "duplicate_cases": duplicate_cases(table, features),
    }


def _mean_hit(ranks_by_seed: dict[str, list[int | None]], k: int) -> np.ndarray:
    return np.mean([[r is not None and r <= k for r in v] for v in ranks_by_seed.values()], axis=0)


def _mean_rank(ranks_by_seed: dict[str, list[int | None]], worst: np.ndarray) -> np.ndarray:
    runs = ranks_by_seed.values()
    filled = [[worst[i] if r is None else r for i, r in enumerate(v)] for v in runs]
    return np.mean(filled, axis=0)


def root_profile(table: pd.DataFrame, case_id: str, features: Sequence[str], top: int = 3) -> dict:
    """The root service's most extreme standardised features in its case (why it stands out)."""
    group = table[table["case_id"] == case_id]
    x = standardise(group[list(features)].to_numpy(dtype=float))
    root = parse_case_id(case_id).root_service
    row = int(np.flatnonzero(group["service"].to_numpy() == root)[0])
    order = np.argsort(-np.abs(x[row]), kind="stable")[:top]
    return {
        "services": len(group),
        "z": {features[i]: round(float(x[row, i]), 2) for i in order},
        "raw": {features[i]: round(float(group.iloc[row][features[i]]), 3) for i in order},
    }


def head_to_head(result: dict, rootrank: dict, table: pd.DataFrame) -> dict:
    """Headline protocol, AC@3: where LOF (k chosen on training folds) beats RootRank and the
    reverse, by the share of seeds with a top-3 hit; the clearest LOF wins with the root's
    profile."""
    ids = result["lof_cv"]["service"]["case_ids"]
    assert ids == rootrank["service"]["case_ids"], "LOF and RootRank must score the same cases"
    lof, rr = result["lof_cv"]["service"]["ranks_by_seed"], rootrank["service"]["ranks_by_seed"]
    worst = table.groupby("case_id").size().reindex(ids).to_numpy() + 1
    lof_hit, rr_hit = _mean_hit(lof, SELECT_K), _mean_hit(rr, SELECT_K)
    lof_rank, rr_rank = _mean_rank(lof, worst), _mean_rank(rr, worst)
    wins = [i for i in range(len(ids)) if lof_hit[i] > rr_hit[i]]
    wins.sort(key=lambda i: (-(lof_hit[i] - rr_hit[i]), -(rr_rank[i] - lof_rank[i]), ids[i]))
    features = result["features"]
    examples = [
        {"case_id": ids[i], "lof_rank": float(lof_rank[i]), "rootrank_rank": float(rr_rank[i]),
         **root_profile(table, ids[i], features)}
        for i in wins[:5]
    ]  # fmt: skip
    return {
        "lof_wins": [ids[i] for i in wins],
        "rootrank_wins": [c for i, c in enumerate(ids) if rr_hit[i] > lof_hit[i]],
        "examples": examples,
    }
