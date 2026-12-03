#!/usr/bin/env python3
"""SessionStart hook: inject concise status when a Poganka run is active."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (
    budget_remaining,
    detect_runtime,
    get_active_run_dir,
    has_dual_consensus,
    is_standard_hook_runtime,
    load_state,
    make_system_message_step,
    parse_runtime_arg,
    read_stdin_json,
    resolve_workspace_root,
    write_stdout_json,
)


def main() -> None:
    payload = read_stdin_json()
    runtime = detect_runtime(payload, parse_runtime_arg())
    workspace = resolve_workspace_root(payload)
    run_dir = get_active_run_dir(workspace, runtime=runtime)
    if run_dir is None:
        write_stdout_json({})
        return

    state = load_state(run_dir)
    consensus, accepted = has_dual_consensus(state)
    msg = (
        f"[Poganka Active Run] id={state['run_id']} | mode={state.get('mode', 'informal')} | "
        f"phase={state['phase']} | "
        f"round={state['round']}/{state['budget']['max_rounds']} | "
        f"calls={state['budget']['used_calls']}/{state['budget']['max_calls']} "
        f"(rem={budget_remaining(state)}) | consensus={consensus} {accepted}\n"
        f"State: {run_dir / 'state.json'} | Ledger: {run_dir / 'ledger.md'} | "
        f"Advisor rules: {run_dir / 'advisor_rules.md'}\n"
        "Orchestrator rule: pass file paths (not full text) to subagents; "
        "hold NO mathematical opinions."
    )
    if is_standard_hook_runtime(runtime):
        write_stdout_json(
            {
                "hookSpecificOutput": {
                    "hookEventName": "SessionStart",
                    "additionalContext": msg,
                }
            }
        )
        return
    write_stdout_json({"injectSteps": [make_system_message_step(msg)]})


if __name__ == "__main__":
    main()
