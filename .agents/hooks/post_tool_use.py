#!/usr/bin/env python3
"""PostToolUse hook: track subagent call budget and log prompt/model metrics."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (
    SUBAGENT_TOOL_NAMES,
    TERMINAL_PHASES,
    append_jsonl,
    detect_runtime,
    extract_subagent_fields,
    extract_tool_call,
    get_active_run_dir,
    load_state,
    parse_runtime_arg,
    read_stdin_json,
    resolve_workspace_root,
    save_state,
    utc_now_iso,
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

    tool_name, args = extract_tool_call(payload)
    if tool_name not in SUBAGENT_TOOL_NAMES:
        write_stdout_json({})
        return

    error = payload.get("error")
    if not error:
        budget = state.setdefault("budget", {})
        budget["used_calls"] = int(budget.get("used_calls", 0)) + 1
        save_state(run_dir, state)

    role, prompt, model = extract_subagent_fields(args)
    append_jsonl(
        run_dir / "metrics.jsonl",
        {
            "ts": utc_now_iso(),
            "runtime": runtime,
            "stepIdx": payload.get("stepIdx"),
            "round": state.get("round"),
            "phase": state.get("phase"),
            "tool": tool_name,
            "role": role,
            "model": model,
            "promptChars": len(prompt),
            "error": error or "",
        },
    )
    write_stdout_json({})


if __name__ == "__main__":
    main()
