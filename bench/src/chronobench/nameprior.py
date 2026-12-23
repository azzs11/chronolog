"""A ranker that reads no logs: how much of a score is only knowing which services get broken?

RCAEval breaks a small, fixed set of services in each system (5 to 7 of the 9 to 49 that log). A
method trained and tested on the same services can learn that list instead of diagnosing anything.
This baseline does exactly that: it ranks services by how often each was the culprit in the
training cases and never looks at a log line. Ties are broken at random, because alphabetical order
would favour systems whose culprits happen to sort early. A protocol is only fair to a learned
method if this baseline is no better than chance under it.

Suggested by Buljic, "Does Graph Structure Earn Its Place in Microservice Root-Cause Analysis?"
(arXiv:2609.27069), which measures the same effect on RCAEval's metrics.
"""

import hashlib
from collections import Counter

import pandas as pd

from .cases import parse_case_id
from .rootrank import SEEDS, fold_of, n_folds, ranks_for


def _shuffle(seed: int, case_id: str, service: str) -> str:
    """A sort key that puts services in a repeatable random order, different for every case."""
    return hashlib.sha256(f"{seed}:{case_id}:{service}".encode()).hexdigest()


def rank_by_name(train: pd.DataFrame, held_out: pd.DataFrame, seed: int) -> dict[str, list[str]]:
    """Every held-out case's services, most frequent training culprit of that system first."""
    roots = train.loc[train["label"] == 1, ["case_id", "service"]].itertuples(index=False)
    count = Counter((parse_case_id(case_id).system, service) for case_id, service in roots)
    out = {}
    for case_id, rows in held_out.groupby("case_id", sort=False):
        system = parse_case_id(case_id).system
        order = {s: (-count[(system, s)], _shuffle(seed, case_id, s)) for s in rows["service"]}
        out[case_id] = sorted(order, key=order.__getitem__)
    return out


def run_name_prior(table: pd.DataFrame) -> dict:
    """Ranks under RootRank's three protocols, in the same shape as ``run_rootrank``."""
    ids = sorted(table["case_id"].unique())
    result: dict = {}
    for kind in ("service", "system"):
        by_seed = {}
        for seed in SEEDS:
            folds = table["case_id"].map(lambda c, seed=seed, kind=kind: fold_of(c, kind, seed))
            ranked: dict[str, list[str]] = {}
            for k in range(n_folds(kind)):
                ranked.update(rank_by_name(table[folds != k], table[folds == k], seed))
            by_seed[str(seed)] = ranks_for(ranked)
        result[kind] = {"case_ids": ids, "ranks_by_seed": by_seed}
    split = table["case_id"].map(lambda c: parse_case_id(c).split)
    result["frozen"] = {
        "case_ids": [c for c in ids if parse_case_id(c).split == "test"],
        "ranks_by_seed": {
            str(s): ranks_for(rank_by_name(table[split == "train"], table[split == "test"], s))
            for s in SEEDS
        },
    }
    return result
