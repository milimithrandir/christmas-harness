"""Write christmas's local trajectory.json using Harbor's ATIF-v1.8 schema.

https://github.com/harbor-framework/harbor/blob/main/rfcs/0001-trajectory-format.md
https://docs.harborframework.com/agents/atif

Task text, assistant messages, tool arguments and outputs are recorded verbatim.
Keep credentials out of these inputs, especially for public benchmark runs.
"""

import json
from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4


def _metrics(usage: dict) -> dict:
    """Map OpenAI Chat usage without double-counting cached or reasoning tokens."""
    counts = {
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
    }
    metrics = {k: v for k, v in counts.items() if type(v) is int and v >= 0}
    reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    if type(reasoning) is int and reasoning >= 0:
        metrics["extra"] = {"reasoning_tokens": reasoning}
    return metrics


class Trace:
    """One user task followed by one step per completed assistant turn."""

    def __init__(self, model: str, task: str):
        self._session_id = str(uuid4())
        self._model = model
        self._steps = [{"step_id": 1, "source": "user", "message": task}]

    def step(self, text: str, calls: list[dict], usage: dict) -> None:
        """Record executed calls (id, name, arguments, output), or [] for a reply."""
        turn = {
            "step_id": len(self._steps) + 1,
            "source": "agent",
            "message": text,
            "llm_call_count": 1,
        }
        if calls:
            turn["tool_calls"] = [
                {
                    "tool_call_id": call["id"],
                    "function_name": call["name"],
                    "arguments": deepcopy(call["arguments"]),
                }
                for call in calls
            ]
            turn["observation"] = {
                "results": [
                    {"source_call_id": call["id"], "content": call["output"]}
                    for call in calls
                ]
            }
        if metrics := _metrics(usage):
            turn["metrics"] = metrics
        self._steps.append(turn)

    def _final_metrics(self) -> dict:
        totals = {"total_steps": len(self._steps)}
        turns = [step.get("metrics", {}) for step in self._steps[1:]]
        # A partial sum would understate usage when a provider omits a count.
        for key in ("prompt_tokens", "completion_tokens", "cached_tokens"):
            if turns and all(key in metrics for metrics in turns):
                totals["total_" + key] = sum(metrics[key] for metrics in turns)
        return totals

    def save(self, path: str | Path) -> None:
        """Atomically replace the supplied file, creating parent directories."""
        document = {
            "schema_version": "ATIF-v1.8",
            "session_id": self._session_id,
            "agent": {"name": "christmas", "version": "0.4.0.dev2", "model_name": self._model},
            "steps": self._steps,
            "final_metrics": self._final_metrics(),
        }
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False)
        try:
            with temp:
                json.dump(document, temp, ensure_ascii=False, allow_nan=False, indent=2)
                temp.write("\n")
            Path(temp.name).replace(path)
        finally:
            Path(temp.name).unlink(missing_ok=True)
