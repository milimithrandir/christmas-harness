# christmas

A headless coding agent that uses Bash by default. It runs in a disposable Linux sandbox and records each step in an ATIF trace.

**Goal — Take sole #1 on the [Hugging Face Harness Leaderboard](https://huggingface.co/spaces/harness-hub/harness-leaderboard) by December 31, 2026.** Solve more tasks across models while keeping inference costs low.

[Download v0.3.0](https://github.com/milimithrandir/christmas-harness/releases/tag/v0.3.0) · [Run safely](docs/usage.md#run-in-a-disposable-sandbox) · [Evaluation manifest](community/christmas/manifest.json) · [MIT](LICENSE)

[![Unofficial DeepSWE ranks among 26 harnesses. Three shared tasks, 26th, 26th, 8th, 6th. Eight tasks, 6th, 8th, 8th, 15th.](docs/rank.svg)](docs/results.md)

These are **private experiments** against 25 published harnesses. The two panels use different task sets. [See the runs and scoring method →](docs/results.md)

**DeepSWE replication** · Three workers finished eight tasks in 67½ minutes for $0.56. Three passed. All five failures submitted patches before the turn limit.

**Next target** · 18/24 solves within $2.50 at reference prices. The eight-task baseline solved 12/24 for $2.05.

[![Project log with Astra token usage, elapsed hours, completed DeepSWE iterations and costs](docs/activity.svg)](docs/activity.md)

[Usage breakdown and experiment log →](docs/activity.md)

## Development build

| Flag | What the agent gets |
|---|---|
| `--callers` | Find likely client code and tests that call a named function |
| `--verify` | Reproduce a failure and request an exact rerun by ID |
| `--edit` | See ambiguous match lines or a numbered preview after an edit |
| `--services` | Start a requested service that outlives its launch command |

These switches are independent. The [sandbox requirements](docs/usage.md#development-version) apply to all four. The submitted v0.3.0 build is unchanged.

## Build

Python 3.10+ · Bash · Git

```sh
python3 -B -m unittest -q
python3 -B build.py
python3 -I dist/christmas.pyz --version
```

**The model can run arbitrary shell commands.** [Set up a disposable sandbox](docs/usage.md#run-in-a-disposable-sandbox) before running a task. The `--isolated` flag only acknowledges your setup.

[CLI and safety guide](docs/usage.md) · [Development changes](docs/usage.md#development-version) · [Hugging Face submission](https://huggingface.co/spaces/harness-hub/harness-leaderboard/discussions/95)
