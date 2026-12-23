# How Christmas ranks in development

[Back to the project](../README.md) · [Public comparison data](https://huggingface.co/buckets/harness-hub/harness-leaderboard/tree/releases/v0.1.20/20261221T145718Z)

We compared private Christmas configurations with 25 published harnesses on DeepSWE using DeepSeek V4.1 Flash at low reasoning effort. These rankings apply only to the tasks below. The official Overall leaderboard covers more models and benchmarks. Neither a release nor the Hugging Face submission has earned a rank from these runs.

## December 22, 2026 · Three shared tasks

We reconstructed the early rankings on the same three tasks throughout. Each row includes every attempt from the indicated comparison, including failures.

| Configuration | Passed | Reference cost per attempt | Points | Rank / 26 |
| --- | ---: | ---: | ---: | ---: |
| Adaptive | 0/3 | $0.19259 | 11.90 | 26 |
| Recovery | 1/3 | $0.20603 | 41.13 | 26 |
| Stable context | 3/6 | $0.08419 | 72.23 | 8 |
| Full context | 5/9 | $0.07707 | 79.75 | 6 |

Recovery gave the model a chance to change course after a failure. Stable context kept earlier messages intact for longer, so the provider could reuse cached input. The full-context configuration used a larger window. Both later configurations solved more tasks at lower average cost than the first two. Different repeat counts and settings limit what we can attribute to any single change.

The tasks were Happy DOM abort handling, ArkType JSON Schema references and dependencies, and dateutil timezone interoperability. Stable context pools the two runs without the submission guard. Full context uses the three matching tasks from each of the three larger rounds below. Those nine attempts count in both views.

## December 22–23, 2026 · Eight tasks

The larger comparison added Bandit incremental caching, Happy DOM intersection observation, two Koota tasks covering composite traits and relation tracking, and Scriggo method declarations.

| Configuration | Passed | Reference cost per attempt | Points | Rank / 26 |
| --- | ---: | ---: | ---: | ---: |
| Full context, 180 turns | 12/24 | $0.08534 | 86.00 | 6 |
| Reset before continuing | 4/8 | $0.08997 | 86.00 | 8 |
| Continue uninterrupted | 4/8 | $0.09808 | 83.70 | 8 |
| Same policy, three workers | 3/8 | $0.07621 | 72.00 | 15 |

Full context solved 4/8 in each of three rounds. Nine of the twelve failures submitted incorrect patches. Three ended without a committed change. The private configuration required commits. The [v0.3.0 manifest](../community/christmas/manifest.json) leaves that reminder off.

In two separate experiments we allowed unfinished work to continue for up to 320 turns. Resetting context rescued zero tasks, holding at 4/8. Keeping context rescued one, moving its own run from 3/8 to 4/8. Only one task qualified for extra time in each experiment. Neither variant beat the repeated baseline on solve rate.

The three-worker repeat finished in 67.54 minutes, compared with 171.34 minutes for the serial run. All three workers were busy together for 50.35 minutes. Different call counts and response times also affect the comparison. In the repeat, all eight tasks submitted changes by turn 177. None needed extra turns. Five submitted changes failed verification.

Across both uninterrupted runs, Christmas solved 7/16 at a reference cost of $1.3943 and ranked 10th on this sample. The matched 180-turn checkpoints solved 6/16. One Scriggo submission accounts for the entire gain. These pooled figures reuse the last two rows.

## Scoring and limits

For each row, we recomputed the order with Christmas included. We used the 25 public entries from the frozen v0.1.20 release, three scored attempts per public harness per task. We excluded infrastructure failures and included scored failures in costs. Ranks count entries with strictly more points, plus one.

```text
points = 70 × (solve rate / highest solve rate)
       + 30 × (lowest mean cost / mean cost)
```

Reference rates per million tokens were $0.13 for fresh input, $0.002 for cached input and $0.59 for output. These normalize provider prices. Actual charges can differ. The lowest mean cost changes when a different Christmas configuration enters the comparison, so identical points can give different ranks.

These small samples are for choosing experiments. Providers, budgets and task limits can vary. The next development target is 18/24 within $2.50 in total reference cost. A clear lead needs independent testing across models and both benchmark suites, followed by official evaluation.
