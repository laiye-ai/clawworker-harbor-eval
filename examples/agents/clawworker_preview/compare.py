"""Compare experiment runs by harness, model and template.

Each run directory is one ``experiment`` output containing ``summary.json``.
Rows are per run and case (and persona for simulated users), plus one ``*``
row per run over all of its trials. Unknown values stay empty, never zero.
"""

import argparse
import csv
import json
from pathlib import Path
from typing import Any

COLUMNS = [
    "run",
    "harness",
    "model",
    "template",
    "mode",
    "case",
    "persona",
    "trials",
    "errors",
    "scored",
    "passed",
    "pass_rate",
    "task_pass_rate",
    "worker_seconds",
    "worker_input_tokens",
    "worker_output_tokens",
]

Number = float | int


def known(values: list[Number | None]) -> list[Number] | None:
    """Return the values only when every one of them is known."""
    numbers = [value for value in values if value is not None]
    return numbers if len(numbers) == len(values) else None


def mean(values: list[Number | None]) -> float | None:
    numbers = known(values)
    if numbers is None or len(numbers) == 0:
        return None
    return sum(numbers) / len(numbers)


def total(values: list[Number | None]) -> Number | None:
    numbers = known(values)
    return None if numbers is None else sum(numbers)


def worker_seconds(trial: dict[str, Any]) -> Number | None:
    if "worker_totals" in trial:
        return total([turn.get("worker_seconds") for turn in trial["turns"]])
    return trial["agent_execution_seconds"]


def worker_tokens(trial: dict[str, Any], key: str) -> Number | None:
    if "worker_totals" in trial:
        return trial["worker_totals"][key]
    groups = [turn["model_requests"] for turn in trial["turns"]]
    if any(group is None for group in groups):
        return None
    return total(
        [(request.get("usage") or {}).get(key) for group in groups for request in group]
    )


def aggregate(trials: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [trial for trial in trials if trial["scored"]]
    passed = sum(trial["verification_status"] == "passed" for trial in scored)
    rates = [(trial.get("rewards") or {}).get("task_pass_rate") for trial in scored]
    return {
        "trials": len(trials),
        "errors": sum(trial["exception"] is not None for trial in trials),
        "scored": len(scored),
        "passed": passed,
        "pass_rate": passed / len(scored) if scored else None,
        "task_pass_rate": mean(rates),
        "worker_seconds": mean([worker_seconds(trial) for trial in trials]),
        "worker_input_tokens": mean(
            [worker_tokens(trial, "input_tokens") for trial in trials]
        ),
        "worker_output_tokens": mean(
            [worker_tokens(trial, "output_tokens") for trial in trials]
        ),
    }


def compare(runs: list[Path]) -> list[dict[str, Any]]:
    rows = []
    for run in runs:
        summary = json.loads((run / "summary.json").read_text())
        template = summary["template"]
        base = {
            "run": str(run),
            "harness": summary["harness"],
            "model": summary["model"],
            "template": f"{template['template_id']}@{template['template_version']}",
            "mode": summary.get("mode", "fixed"),
        }
        trials = summary["trials"]
        rows.append({**base, "case": "*", "persona": "*", **aggregate(trials)})
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for trial in trials:
            groups.setdefault((trial["case"], trial.get("persona", "")), []).append(
                trial
            )
        for (case, persona), members in sorted(groups.items()):
            rows.append(
                {**base, "case": case, "persona": persona, **aggregate(members)}
            )
    return rows


def cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.3f}" if value < 10 else f"{value:.0f}"
    return str(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "runs", nargs="+", type=Path, help="Experiment output directories"
    )
    parser.add_argument("--output", type=Path, help="Write the table as CSV")
    args = parser.parse_args()
    rows = compare(args.runs)
    if args.output:
        # utf-8-sig lets spreadsheet software detect UTF-8 case and template names.
        with args.output.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
    print("| " + " | ".join(COLUMNS) + " |")
    print("|" + "---|" * len(COLUMNS))
    for row in rows:
        print("| " + " | ".join(cell(row[column]) for column in COLUMNS) + " |")


if __name__ == "__main__":
    main()
