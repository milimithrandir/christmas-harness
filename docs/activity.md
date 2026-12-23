# Project log

[Back to Christmas](../README.md) · [Ranking method](results.md)

**Dec 23, 2026 · 08:53 UTC** · Snapshot of completed work since December 22, 2026 at 06:18 UTC.

![Cumulative tokens, completed experiment batches and project costs](activity.svg)

## GPT-6.3 Astra development usage

| Recorded usage | Tokens |
| --- | ---: |
| Cached input | 612,320,861 |
| Uncached input | 11,437,147 |
| Output, including reasoning | 2,232,460 |
| **Total** | **625,990,468** |

The coordinator used 435,135,106 tokens and delegated workers used 190,855,362. This covers 325 completed provider turns across 98 project threads. The line accumulates usage at turn completion, sampled hourly. Cached tokens are already part of input. The counts include repeated context and exclude unrelated work. No separate per-token Astra bill was available, so no subscription cost is assigned.

**26h 34m** elapsed from the first project request to this snapshot. At least one recorded turn was open for **25h 02m** of that period, counting overlaps once. Turns can include waiting for tools. Neither figure measures human labor.

## Project spending

| Service | USD | What it covers |
| --- | ---: | --- |
| OpenRouter | $12.58 | Verified project inference, including $9.61 for the batches below |
| BitLaunch | $20.00 | Hosting credit purchased. Rental draws from this balance at $0.62/hour |
| Hugging Face | $0.00 | Official evaluation charges |

Hosting consumption is unverified. The conversion-inclusive upper bound for the prepaid purchase was $22.20. Up to $7.41 for unresolved inference and $0.00 reserved for work in progress are excluded from verified charges. The ranking chart uses standardized prices, so its cost figures differ from this ledger.

## Completed DeepSWE iterations

An iteration is one fully graded paid development batch. A fresh repeat counts once. Multiple variants in the same batch share one iteration. We exclude incomplete batches, empty controls, reviews of existing submissions, offline replays, and other benchmarks. The staircase advances when the first results for each batch were recorded in version control.

| Recorded (UTC) | Experiment | Attempts | Calls | Inference USD |
| --- | --- | ---: | ---: | ---: |
| Dec 22 09:33 | Adaptive vs recovery | 6 | 692 | $1.2650 |
| Dec 22 10:25 | Stable context | 6 | 617 | $0.7993 |
| Dec 22 11:16 | Submission guard | 6 | 773 | $0.5577 |
| Dec 22 11:42 | Full context pilot | 1 | 145 | $0.0970 |
| Dec 22 14:02 | Late self-correction | 3 | 366 | $0.2847 |
| Dec 22 14:30 | Ranking round 1 | 8 | 956 | $0.7171 |
| Dec 22 16:10 | Ranking round 2 | 8 | 1,082 | $0.8173 |
| Dec 22 17:29 | Ranking round 3 | 8 | 1,012 | $0.7726 |
| Dec 22 17:43 | Late reminder | 4 | 660 | $0.6023 |
| Dec 22 19:18 | Inkling context | 4 | 614 | $0.7982 |
| Dec 22 22:50 | Early checkpoint | 3 | 580 | $0.4025 |
| Dec 23 01:24 | Context reset | 8 | 1,110 | $0.8024 |
| Dec 23 04:33 | Early testing | 7 | 813 | $0.5892 |
| Dec 23 08:08 | Uninterrupted extension | 8 | 1,043 | $0.7652 |
| Dec 23 08:53 | Two parallel tasks | 2 | 457 | $0.3426 |
| | **15 iterations** | **82** | **10,920** | **$9.6131** |

Totals use unrounded charges. All figures are snapshots updated after review.
