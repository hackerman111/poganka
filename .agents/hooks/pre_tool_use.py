#!/usr/bin/env python3
"""PreToolUse hook: enforce budget, pointer-only delegation, and ledger integrity."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (
    FILE_WRITE_TOOL_NAMES,
    SUBAGENT_TOOL_NAMES,
    TERMINAL_PHASES,
    detect_runtime,
    extract_subagent_fields,
    extract_tool_call,
    get_active_run_dir,
    is_standard_hook_runtime,
    load_state,
    parse_runtime_arg,
    read_stdin_json,
    resolve_workspace_root,
    write_stdout_json,
)

BRIEFING_PATTERN = re.compile(r"([^\s\"'`()<>]*briefing[^\s\"'`()<>]*\.md)")


def _deny(reason: str, runtime: str) -> None:
    if is_standard_hook_runtime(runtime):
        write_stdout_json(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                }
            }
        )
        return
    write_stdout_json({"decision": "deny", "reason": reason})


def _allow(runtime: str) -> None:
    if is_standard_hook_runtime(runtime):
        write_stdout_json({})
        return
    write_stdout_json({"decision": "allow"})


def _check_subagent(
    args: dict[str, Any],
    state: dict[str, Any],
    run_dir: Path,
    workspace: Path,
    runtime: str,
) -> None:
    budget = state.get("budget", {})
    used_calls = int(budget.get("used_calls", 0))
    max_calls = int(budget.get("max_calls", 120))
    reserve = int(budget.get("consolidate_reserve", 12))
    max_prompt_chars = int(budget.get("max_prompt_chars", 3500))
    phase = state.get("phase", "init")

    effective_limit = max_calls + reserve if phase == "consolidating" else max_calls
    if used_calls >= effective_limit:
        _deny(
            f"Poganka budget-guard: used_calls ({used_calls}) reached limit "
            f"({effective_limit}) in phase '{phase}'. Move to 'consolidating' "
            "(if dual consensus exists) or close the run.",
            runtime,
        )
        return

    role_raw, prompt, _ = extract_subagent_fields(args)
    if len(prompt) > max_prompt_chars:
        _deny(
            f"Poganka token-guard: subagent prompt is {len(prompt)} chars "
            f"(max {max_prompt_chars}). Write background context to a file "
            "(e.g., `rounds/rXX/briefing_p{i}.md`) and pass file paths "
            "(`path:line-range`) instead.",
            runtime,
        )
        return

    role = role_raw.lower()
    is_prover = "prover" in role and not any(
        other in role
        for other in ("summarizer", "verifier", "advisor", "auditor", "curator")
    )
    if is_prover:
        matches = BRIEFING_PATTERN.findall(prompt)
        found_existing = False
        for raw_path in matches:
            candidate = Path(raw_path)
            if not candidate.is_absolute():
                if (workspace / candidate).is_file() or (run_dir / candidate).is_file():
                    found_existing = True
                    break
            elif candidate.is_file():
                found_existing = True
                break
        if not found_existing:
            _deny(
                "Poganka prover-guard: Every Prover must reference an existing "
                "individual briefing file (`rounds/rXX/briefing_p{i}.md`) "
                "written by an independent Summarizer.",
                runtime,
            )
            return

    _allow(runtime)


def _check_ledger_write(
    tool_name: str,
    args: dict[str, Any],
    run_dir: Path,
    workspace: Path,
    runtime: str,
) -> None:
    ledger = (run_dir / "ledger.md").resolve()

    if tool_name == "apply_patch":
        patch_text = str(args.get("patch") or args.get("input") or "")
        if "ledger.md" in patch_text and run_dir.name in patch_text:
            _deny(
                "Poganka ledger-guard: Direct edits to `ledger.md` are blocked to "
                "preserve isolated re-verification. Use "
                "`.agents/scripts/poganka_cli.py promote-lemma` or `record-dead-end`.",
                runtime,
            )
            return
        _allow(runtime)
        return

    target_raw = args.get("Path") or args.get("file_path") or args.get("path")
    if not isinstance(target_raw, str) or not target_raw:
        _allow(runtime)
        return
    try:
        candidate = Path(target_raw)
        if not candidate.is_absolute():
            candidate = workspace / candidate
        target = candidate.resolve()
    except OSError:
        _allow(runtime)
        return

    if target == ledger:
        _deny(
            "Poganka ledger-guard: Direct edits to `ledger.md` are blocked to "
            "preserve isolated re-verification. Use "
            "`.agents/scripts/poganka_cli.py promote-lemma` (requires isolated "
            "PASS verification) or `record-dead-end`.",
            runtime,
        )
        return
    _allow(runtime)


def main() -> None:
    payload = read_stdin_json()
    runtime = detect_runtime(payload, parse_runtime_arg())
    workspace = resolve_workspace_root(payload)
    run_dir = get_active_run_dir(workspace, runtime=runtime)
    if run_dir is None:
        _allow(runtime)
        return

    state = load_state(run_dir)
    if state.get("phase") in TERMINAL_PHASES:
        _allow(runtime)
        return

    tool_name, args = extract_tool_call(payload)
    if tool_name in SUBAGENT_TOOL_NAMES:
        _check_subagent(args, state, run_dir, workspace, runtime)
    elif tool_name in FILE_WRITE_TOOL_NAMES:
        _check_ledger_write(tool_name, args, run_dir, workspace, runtime)
    else:
        _allow(runtime)


if __name__ == "__main__":
    main()
