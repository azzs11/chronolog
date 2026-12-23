# Which service broke first? Ranking root causes from logs alone

Akchhya Singh · December 2026 · [code](https://github.com/azzs11/chronolog) · [live demo](https://chronolog.akchhya.xyz/)

## Summary

When a system of many services fails, most of them complain at once. ChronoLog reads the logs and ranks the services by
how likely each is to be the one that broke first. On 359 injected faults, and on services it never saw in training, the
true service is in its top three 52.6% of the time. Guessing gets 19.8% and the usual rule, "whoever logged an error
first", gets 28.1%.

The more useful result is what that number does not show. An outlier detector that never sees a label gets 51.1%, so
learning from past incidents buys little here. And the same model looks much better under an easier test that a ranker
reading no logs at all can also pass.

## Data

[RCAEval](https://arxiv.org/abs/2412.17015) runs three open-source microservice systems (Online Boutique, Sock Shop and
Train Ticket), breaks one service on purpose and records what happens. I use the logs of its RE2 and RE3 suites: 359
cases, 9 to 49 candidate services each. The logs come from running systems, but nobody was paged: these are not
production outages.

- 269 cases are resource faults: CPU, memory, disk, network delay, packet loss and sockets.
- 90 cases are code faults, all in Train Ticket.
- In 26 cases the broken service writes no logs, so nothing that reads only logs can name it. They count as misses.

## Method

1. **Templates.** [Drain](https://github.com/logpai/Drain3) groups lines that differ only in values such as ids.
2. **Features.** Each service gets 23 numbers: messages it never logged before, errors, changes in volume, how often other
   services name it, when each of these started, and its rank on them within the incident.
3. **Ranking.** RootRank is a small LightGBM model trained with a ranking objective (lambdarank).

Every method is told when the fault began. The score is AC@k: how often the true service is in the top k. Intervals are 95%
bootstrap intervals that resample whole groups of cases sharing a system and a broken service, because repeats of one fault
are near-copies. There are only 18 such groups, which is why the intervals are wide.

## The test matters more than the model

RCAEval repeats each fault several times on the same few services. A random split puts copies of a case on both sides. On
the training split that gave an AC@3 of 0.70, against 0.48 once whole services were held out. The gap is the model
recognising services, not diagnosing faults.

To size the problem on all the data I added a ranker that reads no logs. It lists services by how often each was the
culprit in training, and breaks ties at random.

| Test | RootRank AC@3 | Ranker that reads no logs |
|---|---|---|
| Split by case: same services in training | 62.9% | 61.4% |
| Whole services held out (headline) | 52.6% | 0.6% |
| Whole systems held out | 53.5% | 18.7% |

Under the first test, knowing the usual suspects is as good as reading the logs. Under the other two it is no better than
guessing, so those are the ones worth quoting. [Buljić (2026)](https://arxiv.org/abs/2609.27069) reports the same weakness
for RCAEval's metrics.

## Results

| Method | AC@1 | AC@3 | 95% interval (AC@3) |
|---|---|---|---|
| Guessing (exact) | 6.6% | 19.8% | |
| First service to log an error | 7.2% | 28.1% | 16 to 41 |
| ChronoLog-H, my earlier hand-written rules | 7.8% | 26.5% | 14 to 40 |
| Isolation Forest, no training | 27.7% | 51.1% | 39 to 63 |
| RootRank | 37.2% | 52.6% | 43 to 61 |

RootRank beats the first-error rule by 24.5 points at AC@3 (paired interval +10.6 to +36.6). Against Isolation Forest the
gap is 1.6 points (-6.4 to +8.2), which is a tie. Its lead at AC@1 is 9.5 points, but that interval (-5.0 to +22.4) also
includes zero.

**The average hides two different problems.** RootRank finds 100.0% of code faults. They were injected by restarting the
service, and in 81 of the 90 cases it logs startup or shutdown lines it had not logged before. On resource faults it gets
36.8%, Isolation Forest 35.2%, the first-error rule 20.8% and guessing 19.4%. That is the number to remember.

**One signal does most of the work.** New message templates alone score 54.1%, as good as all 23 features. Without them the
model drops to 40.8%.

## What did not work

- **More features.** Two extra families, distribution shift and who-deviates-first, gave 51.5% and 51.6%.
- **Keeping my old rules as a feature.** That lowered the score to 49.1%.
- **Local Outlier Factor at its default setting.** It gets 24.5%, because its default neighbourhood is larger than most of
  these systems. Tuning it on the training folds gives 41.9%.
- **Turning clues into alerts.** On Loghub's BGL log my best detector scores an F1 of 26.7% and loses to flagging every error
  line, which scores 30.8%. The app therefore shows unusual messages as clues and never as alerts.

## Outside the benchmark

A live system does not know when a fault began. On randomly cropped windows, estimating the start lowers AC@3 from 53.2% to
45.0%. The estimator also cannot tell a calm window from a broken one, so someone, or an alert, has to say that something is
wrong. Lost data matters less: dropping 40% of all lines gives 51.3%.

## Limits

- Three systems and 18 groups are few. Differences of several points are within the noise.
- The number of boosting rounds (25) was chosen on the training split, which is part of the 359 headline cases. It is one
  setting with a nearly flat curve, but it is not fully independent.
- The ablation ran on the same 359 cases, so it explains the model and does not validate it.
- I use logs only. Metrics and traces would probably help most on resource faults, where logs say least.
- An earlier version of this benchmark understated guessing as 10.7% at AC@3, because it reused one shuffled order for every
  case of a system. Guessing is now computed exactly. No other score changed.

## Reproduce it

`cd bench`, then follow the commands in the [README](../README.md#reproduce-every-number). A test checks every percentage in
this report against the results files: [rankings](../bench/results/RESULTS-rootrank.md),
[ablation](../bench/results/RESULTS-ablation.md), [unsupervised baselines](../bench/results/RESULTS-unsupervised.md),
[estimated start](../bench/results/RESULTS-autostart.md), [lost logs](../bench/results/RESULTS-robustness.md) and
[anomaly detection](../bench/results/RESULTS-anomaly-v2.md).

## References

- L. Pham, H. Zhang, H. Ha, F. Salim, X. Zhang. [RCAEval: A Benchmark for Root Cause Analysis of Microservice Systems with
  Telemetry Data](https://arxiv.org/abs/2412.17015). WWW 2025.
- I. Buljić. [Does Graph Structure Earn Its Place in Microservice Root-Cause
  Analysis?](https://arxiv.org/abs/2609.27069) 2026.
- P. He, J. Zhu, Z. Zheng, M. R. Lyu. Drain: An Online Log Parsing Approach with Fixed Depth Tree. ICWS 2017.
- J. Zhu, S. He, P. He, J. Liu, M. R. Lyu. [Loghub: A Large Collection of System Log Datasets for AI-driven Log
  Analytics](https://arxiv.org/abs/2008.06448). ISSRE 2023.
