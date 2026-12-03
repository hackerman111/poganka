#!/usr/bin/env python3
"""PreInvocation / UserPromptSubmit hook: compact phase & neutrality reminder."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (
    TERMINAL_PHASES,
    budget_remaining,
    detect_runtime,
    get_active_run_dir,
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
    if state.get("phase") in TERMINAL_PHASES:
        write_stdout_json({})
        return

    # On Antigravity PreInvocation, inject only every 4 invocations to avoid noise.
    if not is_standard_hook_runtime(runtime):
        invocation_num = int(payload.get("invocationNum", 1))
        if invocation_num > 1 and (invocation_num - 1) % 4 != 0:
            write_stdout_json({})
            return

    msg = (
        f"[Poganka] run={state['run_id']} mode={state.get('mode', 'informal')} "
        f"phase={state['phase']} "
        f"round={state['round']} rem_calls={budget_remaining(state)}. "
        "Delegate via pointer-only prompts (`briefing_*.md`, `path:line-range`); "
        "tier models (lightweight for Summarizer/Curator/Advisor, "
        "strong for Prover/Verifier); "
        "Orchestrator performs no math derivations."
    )
    if is_standard_hook_runtime(runtime):
        event_name = str(payload.get("hook_event_name") or "UserPromptSubmit")
        write_stdout_json(
            {
                "hookSpecificOutput": {
                    "hookEventName": event_name,
                    "additionalContext": msg,
                }
            }
        )
        return
    write_stdout_json({"injectSteps": [make_system_message_step(msg)]})


if __name__ == "__main__":
    main()
