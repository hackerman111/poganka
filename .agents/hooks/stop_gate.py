#!/usr/bin/env python3
"""Stop hook: guard active Poganka runs until Dual Verification + Final Audit."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (
    SAFE_STOP_REASONS,
    TERMINAL_PHASES,
    budget_remaining,
    detect_runtime,
    get_active_run_dir,
    has_dual_consensus,
    has_final_audit_pass,
    is_standard_hook_runtime,
    load_state,
    parse_runtime_arg,
    read_stdin_json,
    resolve_workspace_root,
    write_stdout_json,
)

MAX_FORCED_CONTINUATIONS = 2


def _allow(runtime: str) -> None:
    if is_standard_hook_runtime(runtime):
        write_stdout_json({})
        return
    write_stdout_json({"decision": "allow"})


def _continue(reason: str, runtime: str) -> None:
    if is_standard_hook_runtime(runtime):
        write_stdout_json({"decision": "block", "reason": reason})
        return
    write_stdout_json({"decision": "continue", "reason": reason})


def main() -> None:
    payload = read_stdin_json()
    runtime = detect_runtime(payload, parse_runtime_arg())
    workspace = resolve_workspace_root(payload)
    run_dir = get_active_run_dir(workspace, runtime=runtime)
    if run_dir is None:
        _allow(runtime)
        return

    state = load_state(run_dir)

    if is_standard_hook_runtime(runtime):
        if bool(payload.get("stop_hook_active", False)):
            _allow(runtime)
            return
    else:
        termination_reason = str(payload.get("terminationReason", ""))
        if termination_reason in SAFE_STOP_REASONS:
            _allow(runtime)
            return
        execution_num = int(payload.get("executionNum", 1))
        if execution_num > MAX_FORCED_CONTINUATIONS:
            _allow(runtime)
            return

    phase = str(state.get("phase", "init"))
    if phase in TERMINAL_PHASES:
        _allow(runtime)
        return

    mode = str(state.get("mode", "informal"))
    consensus, accepted = has_dual_consensus(state)
    audit_ok = has_final_audit_pass(state)
    rem = budget_remaining(state)

    if mode == "explore":
        if not audit_ok:
            if rem <= 0:
                _allow(runtime)
                return
            _continue(
                f"Poganka Stop Gate (explore): Active run '{state['run_id']}' "
                f"(round {state['round']}, phase '{phase}') has no Final Audit PASS "
                f"and {rem} calls remaining. Continue hypothesis testing, consolidate "
                "into `final/research_report.md` and record audit via "
                "`poganka_cli.py record-audit`, or close with "
                "`python3 .agents/scripts/poganka_cli.py close --status aborted`.",
                runtime,
            )
            return
        _continue(
            "Poganka Stop Gate (explore): Final Audit PASSED for "
            f"'{state['run_id']}'. Run `python3 .agents/scripts/poganka_cli.py close "
            "--status done` to finalize the run and deactivate hooks.",
            runtime,
        )
        return

    if not consensus:
        if rem <= 0:
            _allow(runtime)
            return
        _continue(
            f"Poganka Stop Gate: Active run '{state['run_id']}' (round "
            f"{state['round']}, phase '{phase}') has not achieved Dual Verification "
            f"consensus (both individual and cross-draft PASS) and still has {rem} "
            "calls remaining. Continue the prove-verify loop or explicitly close "
            "the run via `python3 .agents/scripts/poganka_cli.py close "
            "--status aborted`.",
            runtime,
        )
        return

    if not audit_ok:
        _continue(
            f"Poganka Stop Gate: Dual Verification consensus reached "
            f"({', '.join(accepted)}), but Final Manuscript Audit "
            "(`final/audit.json` == PASS) has not been recorded. Run "
            "`poganka-consolidator`, record the audit via "
            "`poganka_cli.py record-audit`, and close the run.",
            runtime,
        )
        return

    _continue(
        "Poganka Stop Gate: Dual Verification consensus and Final Audit PASSED for "
        f"'{state['run_id']}'. Run `python3 .agents/scripts/poganka_cli.py close "
        "--status done` to finalize the run and deactivate hooks.",
        runtime,
    )


if __name__ == "__main__":
    main()
