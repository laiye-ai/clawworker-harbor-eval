"""Compare runs without inventing values a harness did not report."""

import csv
import json

from examples.agents.clawworker_preview import compare


def write_summary(run, **summary):
    run.mkdir()
    (run / "summary.json").write_text(
        json.dumps(
            {
                "harness": "clawworker-preview",
                "model": "openai/worker",
                "template": {"template_id": "ap", "template_version": "1.5.37"},
                **summary,
            }
        )
    )
    return run


def simulated(case, persona, status, rate, seconds, tokens):
    return {
        "case": case,
        "persona": persona,
        "scored": True,
        "verification_status": status,
        "rewards": {"reward": float(status == "passed"), "task_pass_rate": rate},
        "exception": None,
        "turns": [{"worker_seconds": s} for s in seconds],
        "worker_totals": {"input_tokens": tokens, "output_tokens": tokens // 10},
    }


def fixed(case, status, seconds, usage):
    return {
        "case": case,
        "scored": True,
        "verification_status": status,
        "rewards": {"reward": float(status == "passed")},
        "exception": None,
        "agent_execution_seconds": seconds,
        "turns": [{"model_requests": requests} for requests in usage],
    }


def test_runs_are_grouped_by_case_and_persona_with_an_overall_row(tmp_path):
    sim = write_summary(
        tmp_path / "sim",
        mode="simulated_user",
        trials=[
            simulated("match", "beginner", "passed", 1.0, [10, 20], 1000),
            simulated("match", "expert", "failed", 0.5, [30], 3000),
        ],
    )
    native = write_summary(
        tmp_path / "codex",
        harness="codex",
        model="openai/gpt",
        trials=[fixed("match", "passed", 12.0, [None])],
    )

    rows = compare.compare([sim, native])
    by_key = {(r["run"], r["case"], r["persona"]): r for r in rows}

    overall = by_key[(str(sim), "*", "*")]
    assert overall["mode"] == "simulated_user"
    assert overall["template"] == "ap@1.5.37"
    assert (overall["trials"], overall["scored"], overall["passed"]) == (2, 2, 1)
    assert overall["pass_rate"] == 0.5
    assert overall["task_pass_rate"] == 0.75
    assert overall["worker_seconds"] == 30
    assert overall["worker_input_tokens"] == 2000
    assert by_key[(str(sim), "match", "expert")]["pass_rate"] == 0.0

    # A native CLI reports no per-request usage: unknown, not zero.
    codex = by_key[(str(native), "*", "*")]
    assert (codex["harness"], codex["mode"]) == ("codex", "fixed")
    assert codex["pass_rate"] == 1.0
    assert codex["task_pass_rate"] is None
    assert codex["worker_seconds"] == 12.0
    assert codex["worker_input_tokens"] is None


def test_fixed_turn_usage_is_summed_per_trial_and_unknown_if_any_is_missing(tmp_path):
    run = write_summary(
        tmp_path / "preview",
        trials=[
            fixed(
                "a",
                "passed",
                5.0,
                [
                    [{"usage": {"input_tokens": 100}}],
                    [{"usage": {"input_tokens": 50}}, {"usage": {"input_tokens": 10}}],
                ],
            ),
            fixed("b", "failed", 7.0, [[{"usage": None}]]),
        ],
    )
    by_case = {r["case"]: r for r in compare.compare([run])}
    assert by_case["a"]["worker_input_tokens"] == 160
    assert by_case["b"]["worker_input_tokens"] is None
    assert by_case["*"]["worker_input_tokens"] is None
    assert by_case["*"]["worker_seconds"] == 6.0


def test_cli_writes_spreadsheet_csv_and_prints_a_table(tmp_path, monkeypatch, capsys):
    run = write_summary(
        tmp_path / "run",
        trials=[fixed("发票匹配", "passed", 5.0, [[]])],
    )
    output = tmp_path / "compare.csv"
    monkeypatch.setattr("sys.argv", ["compare", str(run), "--output", str(output)])
    compare.main()

    assert output.read_bytes().startswith(b"\xef\xbb\xbf")
    with output.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [r["case"] for r in rows] == ["*", "发票匹配"]
    assert rows[0]["pass_rate"] == "1.0"
    assert rows[0]["task_pass_rate"] == ""
    printed = capsys.readouterr().out.splitlines()
    assert printed[0].startswith("| run | harness |")
    assert "| 发票匹配 |" in printed[3]
