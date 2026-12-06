# ADR 0001: Unsupervised baselines (LOF and Isolation Forest) for root-cause ranking

- Status: accepted
- Date: 2026-12-06
- Numbers: [`bench/results/RESULTS-unsupervised.md`](../../bench/results/RESULTS-unsupervised.md), produced by `uv run bench unsupervised` (about 1-3 min; a second run gave a byte-identical `unsupervised.json`)

## Context

RootRank is a supervised learning-to-rank model. Its baselines so far were rules: random, first error, most frequent error and ChronoLog-H. None of them answers the obvious question: how much does a model gain from labels over simply asking "which service is the odd one out in this incident"?

## Decision

Add two unsupervised baselines in `bench/src/chronobench/lof.py`:

- **Features:** each service's feature vector is RootRank's own 23 log features (`features.FEATURES`, read from the same cache), z-scored within the case. No feature code is duplicated.
- **Local Outlier Factor** (scikit-learn, `novelty=False`) is fitted on the services of one incident and scores those same services. The only use of labels is choosing `n_neighbors`, by AC@3, on the training folds only. The grid (2, 3, 5, 8, 10, 15, 20, 30) was fixed before the first run. The scikit-learn default (k = 20) is reported next to it.
- **Isolation Forest** runs at scikit-learn defaults (100 trees). Its random seed is the evaluation seed.
- **Protocol:** exactly RootRank's. That means 5-fold CV holding out whole (system, root service) groups, 5 seeds, the system and frozen-split protocols too, and cluster-bootstrap intervals over (system, root service) groups. The 26 incidents whose root service writes no logs count as misses, and they are also reported separately.
- **Reporting:** the rows are added to `RESULTS-rootrank.md` by the existing report code, and the paired differences are in `RESULTS-unsupervised.md`. There is no figure script in the repo, so no figure was added.
- **Dependency:** scikit-learn is added to `bench/` only. It adds about 39 MB, because SciPy already comes with LightGBM, so it stays under the project's 50 MB rule. `apps/ml` already uses it.

## Results (headline protocol, 359 cases, AC@1 / AC@3 / AC@5)

| Method | AC@1 | AC@3 | AC@5 |
|---|---|---|---|
| RootRank | 37.2% | 52.6% | 67.7% |
| Isolation Forest (no labels) | 27.7% | 51.1% | 66.0% |
| LOF, k chosen on training folds (5 or 8) | 28.5% | 41.9% | 51.1% |
| LOF, k = 20 (default) | 5.6% | 24.5% | 37.6% |
| First error | 7.2% | 28.1% | 48.2% |

- **Isolation Forest ties RootRank at AC@3.** The paired difference is +1.6 points (−6.4 to +8.2). It also clearly beats first error (+23.0, +9.3 to +34.4) and ChronoLog-H. At AC@1 RootRank is ahead (+9.5 points), but the interval (−5.0 to +22.4) includes 0.
- **The supervised model's measurable gain is small.** Most of RootRank's AC@3 is "the root service is unusual within its incident", which needs no labels. Where labels clearly help is Train Ticket: there, 40-49 services make "unusual" ambiguous (RootRank 49.7% vs Isolation Forest 42.7% vs LOF 19.2% AC@3). On code faults Isolation Forest already reaches 98.4% (RootRank 100%).
- **LOF's default k fails by construction on small systems.** Online Boutique and Sock Shop have 10-12 services per case, so k = 20 is capped at (services − 1), which makes every other service a neighbour. Every k-distance then reaches the outlier, the reachability distances become about equal, and a blatant outlier gets the LOWEST score. A unit test pins this down (`test_lof_with_every_other_service_as_neighbour_cannot_see_the_outlier`). The sweep shows the cliff: k = 8 gives 44.3% AC@3, and k = 10 gives 25.9%.
- **Duplicate feature vectors:** 120 of 359 cases contain services with identical vectors (typically services that log nothing in the window). LOF's density is ill-defined for exact duplicates. scikit-learn's standard handling is kept and the count is disclosed.

## Where LOF beats RootRank, and why

LOF (k chosen on training folds) has the better AC@3 hit on 54 cases, all of them resource faults. RootRank is better on 99. The three clearest LOF wins:

1. **`re2ss_carts_socket_3` and `_2` (Sock Shop, 11 services): LOF rank 1 and 2, RootRank about 6.** The faulty `carts` service becomes unusually *quiet*. Its error ratio and log-rate ratio are 3 standard deviations *below* its peers (z −3.1 and −3.0). RootRank learned from the training folds that root causes log *more* errors and new templates, so it ranks a service that goes silent low. LOF has no notion of direction: an extreme in either direction is an outlier. Socket faults that stall a service are exactly this case.
2. **`re2tt_ts-order-service_mem_2` (Train Ticket, 45 services): LOF rank 1, RootRank about 11.** The root is the hub of the "who names whom" graph (in-degree and PageRank at z +4.6). That makes it a structural outlier in every window. RootRank gives the graph features little weight: the ablation shows they add nothing measurable. So the hub does not stand out to RootRank. This win is partly luck and not real incident evidence, because the hub would look odd even when nothing is broken.
3. **`re2tt_ts-travel-service_socket_1` (Train Ticket, 40 services): LOF rank 3, RootRank about 29.** The root's first log-volume spike comes earlier than its peers' (z −1.9 on its rank). That is a weak, single-feature signal. RootRank's trees split on novelty and error features first, and this case has neither.

The common thread is that LOF wins when the root service is unusual in a way RootRank's training data did not reward (silence, graph position, or an early spike alone). RootRank wins when the decisive signal is a specific direction (new templates, more errors), and on large systems where many services are unusual at once.

## Consequences

- From now on the Report card and the README must not present RootRank's AC@3 as evidence that supervision is necessary. Isolation Forest is a strong label-free comparison and is quoted next to it in the README.
- Ideas these results suggest (not done; train split only, if attempted): use direction-free deviation features (absolute z-scores) in RootRank, or add the Isolation Forest score as a RootRank feature.
- Isolation Forest is NOT shipped in the app. It ties RootRank and does not beat it, and the engine's model already has parity tests.
