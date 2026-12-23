"""Render the unsupervised baselines (LOF, Isolation Forest) as markdown. Generated; never edited."""

import numpy as np

from .cases import parse_case_id
from .metrics import KS, ac_at_k, group_of, paired_difference_ci
from .rootrank_report import BASELINES, LABELS, UNSUPERVISED, baseline_row, rootrank_row

COMPARISONS = (
    ("rootrank", "lof_cv"), ("rootrank", "iforest"), ("lof_cv", "first_error"),
    ("iforest", "first_error"), ("iforest", "chronolog_h"), ("iforest", "lof_cv"),
)  # fmt: skip


def _label(method: str) -> str:
    return LABELS[method].replace("*", "")


def _hits(ranks_by_seed: dict[str, list[int | None]], k: int) -> np.ndarray:
    return np.mean([[r is not None and r <= k for r in v] for v in ranks_by_seed.values()], axis=0)


def _method_hits(
    method: str, result: dict, rootrank: dict, cases: list[dict], k: int
) -> np.ndarray:
    if method == "rootrank":
        return _hits(rootrank["service"]["ranks_by_seed"], k)
    if method in UNSUPERVISED:
        return _hits(result[method]["service"]["ranks_by_seed"], k)
    return _hits({"0": [c["methods"][method]["rank"] for c in cases]}, k)


def _table(rows: dict[str, dict[str, str]]) -> str:
    out = ["| Method | AC@1 | AC@3 | AC@5 |", "|---|---|---|---|"]
    out += [f"| {_label(m)} | {r['AC@1']} | {r['AC@3']} | {r['AC@5']} |" for m, r in rows.items()]
    return "\n".join(out)


def _all_rows(result: dict, rootrank: dict, cases: list[dict], keep: list[int]) -> str:
    """Every method on the case positions in ``keep`` (positions in the sorted case list)."""
    sub = [cases[i] for i in keep]
    groups = [group_of(c["case_id"]) for c in sub]
    rows = {m: baseline_row(sub, m) for m in BASELINES}

    def pick(ranks_by_seed: dict) -> dict:
        return {s: [v[i] for i in keep] for s, v in ranks_by_seed.items()}

    rows["rootrank"] = rootrank_row(pick(rootrank["service"]["ranks_by_seed"]), groups)
    for m in UNSUPERVISED:
        rows[m] = rootrank_row(pick(result[m]["service"]["ranks_by_seed"]), groups)
    return _table(rows)


def _differences(result: dict, rootrank: dict, cases: list[dict]) -> str:
    groups = [group_of(c["case_id"]) for c in cases]
    out = ["| A minus B | AC@1 difference (95% interval) | AC@3 difference (95% interval) |"]
    out.append("|---|---|---|")
    for a, b in COMPARISONS:
        cells = []
        for k in (1, 3):
            ha = _method_hits(a, result, rootrank, cases, k)
            hb = _method_hits(b, result, rootrank, cases, k)
            low, high = paired_difference_ci(ha, hb, groups)
            cells.append(
                f"{100 * (ha.mean() - hb.mean()):+.1f} pts ({100 * low:+.1f} to {100 * high:+.1f})"
            )
        out.append(f"| {_label(a)} minus {_label(b)} | {cells[0]} | {cells[1]} |")
    return "\n".join(out)


def _sweep(result: dict) -> str:
    out = ["| n_neighbors | AC@1 | AC@3 | AC@5 |", "|---|---|---|---|"]
    for k, ranks in sorted(result["lof_sweep"]["ranks_by_k"].items(), key=lambda kv: int(kv[0])):
        cells = " | ".join(f"{100 * ac_at_k(ranks, n):.1f}%" for n in KS)
        out.append(f"| {k} | {cells} |")
    return "\n".join(out)


def _chosen_k(result: dict) -> str:
    chosen = result["lof_cv"]["service"]["chosen_k_by_seed"]
    values = sorted({k for ks in chosen.values() for k in ks})
    counts = {k: sum(ks.count(k) for ks in chosen.values()) for k in values}
    return ", ".join(f"k = {k} in {n} of 25 folds" for k, n in counts.items())


def _fault_kind(case_id: str) -> str:
    return (
        "code fault (f1-f5)" if parse_case_id(case_id).fault.startswith("f") else "resource fault"
    )


_SYSTEMS = {"ob": "Online Boutique", "ss": "Sock Shop", "tt": "Train Ticket"}


def _slices(case_id: str) -> tuple[str, str]:
    return _fault_kind(case_id), _SYSTEMS[parse_case_id(case_id).system]


def _breakdown(result: dict, rootrank: dict, cases: list[dict]) -> str:
    names = ["code fault (f1-f5)", "resource fault", *_SYSTEMS.values()]
    methods = ("rootrank", "lof_cv", "iforest", "first_error")
    hits = {m: _method_hits(m, result, rootrank, cases, 3) for m in methods}
    head = "| Slice | Cases | " + " | ".join(_label(m) for m in methods) + " |"
    out = [head, "|---|---|" + "---|" * len(methods)]
    for name in names:
        idx = [i for i, c in enumerate(cases) if name in _slices(c["case_id"])]
        cells = " | ".join(f"{100 * hits[m][idx].mean():.1f}%" for m in methods)
        out.append(f"| {name} | {len(idx)} | {cells} |")
    return "\n".join(out)


def _examples(h2h: dict, features: list[str]) -> str:
    out = [
        "| Case | Services | LOF rank | RootRank rank | Root service's most extreme features (z in its case) |",
        "|---|---|---|---|---|",
    ]
    for ex in h2h["examples"]:
        # Not the JSON order, which is alphabetical: most extreme first, ties in feature order.
        extreme = sorted(ex["z"].items(), key=lambda kv: (-abs(kv[1]), features.index(kv[0])))
        z = ", ".join(f"`{n}` {v:+.1f}" for n, v in extreme)
        out.append(
            f"| `{ex['case_id']}` | {ex['services']} | {ex['lof_rank']:.1f} | "
            f"{ex['rootrank_rank']:.1f} | {z} |"
        )
    return "\n".join(out)


def _win_kinds(ids: list[str]) -> str:
    kinds = [_fault_kind(c) for c in ids]
    return ", ".join(f"{kinds.count(k)} {k}" for k in sorted(set(kinds))) or "none"


def render_unsupervised_report(result: dict, rootrank: dict, rcaeval: dict) -> str:
    by_id = {c["case_id"]: c for c in rcaeval["cases"]}
    ids = result["lof_cv"]["service"]["case_ids"]
    cases = [by_id[i] for i in ids]
    reachable = [i for i, c in enumerate(cases) if c["reachable"]]
    h2h = result["head_to_head"]
    parts = [
        "# ChronoBench: unsupervised baselines (LOF, Isolation Forest)\n",
        "How far do you get with no labels? Inside one incident, each service is scored by how much "
        "it stands out from the other services. Generated by `uv run bench unsupervised`; do not edit by hand.\n",
        "## How to read this\n",
        f"- **Data and protocol:** the same {len(ids)} RCAEval RE2/RE3 cases, the same "
        f"{len(result['features'])} log features as RootRank (`features.FEATURES`, cache "
        f"`{result['feature_version']}`), z-scored within each case. scikit-learn {result['sklearn']}.",
        "- **Nothing is fitted across cases.** LOF (`novelty=False`) and Isolation Forest are fitted on the "
        "services of one incident and score those same services. The only label use is LOF's `n_neighbors`, "
        "chosen per fold on the training folds by AC@3 from "
        f"{result['n_neighbors_choices']} (a grid fixed before the first run); the default k = "
        f"{result['n_neighbors_default']} is shown too. Isolation Forest runs at scikit-learn defaults.",
        "- **Same folds, seeds and intervals as RootRank:** 5-fold CV holding out whole (system, root service) "
        "groups, 5 seeds (fold partition; Isolation Forest's seed), 95% cluster-bootstrap intervals over "
        "(system, root service) groups. LOF at k = 20 is deterministic (± 0).",
        f"- **Duplicates:** {result['duplicate_cases']} of {len(ids)} cases contain services with identical "
        "feature vectors (typically services that log nothing in the window). LOF's density is ill-defined "
        "for exact duplicates; scikit-learn's standard handling is kept, not patched.\n",
        f"## All {len(ids)} cases, unseen root service (headline protocol)\n",
        _all_rows(result, rootrank, cases, list(range(len(cases)))) + "\n",
        f"## The {len(reachable)} cases whose root service writes logs\n",
        f"In {len(ids) - len(reachable)} cases the faulty service writes no logs, so no log-based method can "
        "name it; they count as misses above for every method. Without them:\n",
        _all_rows(result, rootrank, cases, reachable) + "\n",
        f"## Paired differences (all {len(ids)} cases; an interval that excludes 0 is a real difference)\n",
        _differences(result, rootrank, cases) + "\n",
        "## AC@3 by fault kind and system (headline protocol)\n",
        _breakdown(result, rootrank, cases) + "\n",
        "## LOF's n_neighbors\n",
        f"Chosen on training folds: {_chosen_k(result)}. Every k on all cases, for visibility only "
        "(this sweep was NOT used to choose k):\n",
        _sweep(result) + "\n",
        "## Where LOF beats RootRank (AC@3, share of seeds with a top-3 hit)\n",
        f"LOF (k chosen on training folds) is better on {len(h2h['lof_wins'])} cases "
        f"({_win_kinds(h2h['lof_wins'])}); RootRank is better on {len(h2h['rootrank_wins'])} "
        f"({_win_kinds(h2h['rootrank_wins'])}). The clearest LOF wins, with the root service's most "
        "extreme features (ranks are means over seeds; a missed root counts as services + 1):\n",
        _examples(h2h, result["features"]) + "\n",
    ]
    return "\n".join(parts) + "\n"
