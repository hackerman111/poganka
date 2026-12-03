"""Shared state, runtime detection, and I/O helpers for Poganka lifecycle hooks.

Supports three agent runtimes with a single codebase:
- Antigravity (camelCase payloads, `workspacePaths`, `toolCall`, `injectSteps`)
- OpenAI Codex CLI (snake_case payloads, `cwd`, `tool_name`, `hookSpecificOutput`)
- Claude Code (snake_case payloads, `cwd`, `tool_name`, `hookSpecificOutput`)
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ACTIVE_RUN_FILENAME = ".active_run"
RUNS_DIRNAME = "poganka_runs"

VALID_PHASES = (
    "init",
    "lit_review",
    "briefing",
    "proving",
    "verifying_individual",
    "verifying_cross",
    "curating",
    "advising",
    "consolidating",
    "done",
    "aborted",
)

VALID_MODES = ("informal", "lean", "hybrid", "lean_translate", "explore")

LEAN_REQUIRED_MODES = frozenset({"lean", "lean_translate"})
LEAN_FINAL_MODES = frozenset({"lean", "hybrid", "lean_translate"})

VALID_HYPOTHESIS_STATUSES = (
    "OPEN",
    "REFUTED",
    "SUPPORTED_NUMERICALLY",
    "SHARPENED",
    "PROMOTED",
)

TERMINAL_PHASES = frozenset({"done", "aborted"})

SAFE_STOP_REASONS = frozenset(
    {
        "USER_CANCELED",
        "ERROR",
        "MAX_INVOCATIONS",
        "MAX_FORCED_INVOCATIONS",
        "MAX_TOKEN_BUDGET_EXCEEDED",
        "TERMINAL_STEP_TYPE",
        "TERMINAL_CUSTOM_HOOK",
    }
)

SUBAGENT_TOOL_NAMES = frozenset(
    {
        "invoke_subagent",
        "Agent",
        "Task",
        "agent",
        "task",
        "spawn_agent",
    }
)

FILE_WRITE_TOOL_NAMES = frozenset(
    {
        "write_file",
        "edit_file",
        "Write",
        "Edit",
        "MultiEdit",
        "apply_patch",
    }
)


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def parse_runtime_arg(argv: list[str] | None = None) -> str | None:
    args = argv if argv is not None else sys.argv[1:]
    for idx, token in enumerate(args):
        if token == "--runtime" and idx + 1 < len(args):
            val = args[idx + 1].strip().lower()
            if val in ("antigravity", "codex", "claude"):
                return val
        if token.startswith("--runtime="):
            val = token.split("=", 1)[1].strip().lower()
            if val in ("antigravity", "codex", "claude"):
                return val
    return None


def detect_runtime(payload: dict[str, Any], explicit: str | None = None) -> str:
    if explicit in ("antigravity", "codex", "claude"):
        return explicit
    # Codex & Claude Code use snake_case payloads (`hook_event_name`, `cwd`).
    if any(
        k in payload
        for k in (
            "hook_event_name",
            "tool_name",
            "tool_input",
            "stop_hook_active",
            "cwd",
            "session_id",
        )
    ):
        return "claude"
    return "antigravity"


def is_standard_hook_runtime(runtime: str) -> bool:
    """Return True for runtimes using the Claude Code / Codex JSON hook contract."""
    return runtime in ("codex", "claude")


def read_stdin_json() -> dict[str, Any]:
    raw = sys.stdin.read().strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def write_stdout_json(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def resolve_workspace_root(payload: dict[str, Any] | None = None) -> Path:
    if payload:
        ws_paths = payload.get("workspacePaths")
        if isinstance(ws_paths, list):
            for entry in ws_paths:
                if isinstance(entry, str) and entry:
                    candidate = Path(entry)
                    if candidate.is_dir():
                        return candidate
        cwd = payload.get("cwd")
        if isinstance(cwd, str) and cwd:
            candidate = Path(cwd)
            if candidate.is_dir():
                return candidate
    env_root = os.environ.get("POGANKA_WORKSPACE_ROOT") or os.environ.get("COGENTIC_WORKSPACE_ROOT")
    if env_root:
        candidate = Path(env_root)
        if candidate.is_dir():
            return candidate
    # .agents/hooks/common.py -> parents[2] is workspace root
    return Path(__file__).resolve().parents[2]


def extract_tool_call(payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Normalize tool name and args across Antigravity, Codex, and Claude Code."""
    if "toolCall" in payload and isinstance(payload["toolCall"], dict):
        tc = payload["toolCall"]
        name = str(tc.get("name", ""))
        args = tc.get("args", {})
        return name, args if isinstance(args, dict) else {}
    name = str(payload.get("tool_name", ""))
    args = payload.get("tool_input", {})
    return name, args if isinstance(args, dict) else {}


def extract_subagent_fields(args: dict[str, Any]) -> tuple[str, str, str]:
    """Return (role, prompt, model) from Antigravity/Codex/Claude tool args."""
    role = str(
        args.get("Role")
        or args.get("subagent_type")
        or args.get("agent_type")
        or args.get("description")
        or ""
    )
    prompt = str(args.get("Prompt") or args.get("prompt") or args.get("message") or "")
    model = str(args.get("Model") or args.get("model") or "inherit")
    return role, prompt, model


def get_runs_root(workspace_root: Path) -> Path:
    return workspace_root / RUNS_DIRNAME


def get_active_run_marker(workspace_root: Path, runtime: str | None = None) -> Path:
    runs_root = get_runs_root(workspace_root)
    if runtime in ("antigravity", "codex", "claude"):
        return runs_root / f"{ACTIVE_RUN_FILENAME}.{runtime}"
    return runs_root / ACTIVE_RUN_FILENAME


def infer_run_runtime(run_dir: Path, state: dict[str, Any] | None = None) -> str | None:
    if state:
        owner = state.get("owner_runtime")
        if isinstance(owner, str) and owner:
            return owner
    metrics_path = run_dir / "metrics.jsonl"
    if not metrics_path.is_file():
        return None
    try:
        for line in metrics_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            rt = rec.get("runtime")
            if isinstance(rt, str) and rt:
                return rt
    except (OSError, ValueError):
        return None
    return None


def _read_marker_run_dir(workspace_root: Path, marker: Path) -> Path | None:
    if not marker.is_file():
        return None
    run_id = marker.read_text(encoding="utf-8").strip()
    if not run_id:
        return None
    run_dir = get_runs_root(workspace_root) / run_id
    if not (run_dir / "state.json").is_file():
        return None
    return run_dir


def get_active_run_dir(workspace_root: Path, runtime: str | None = None) -> Path | None:
    if runtime in ("antigravity", "codex", "claude"):
        scoped = _read_marker_run_dir(
            workspace_root, get_active_run_marker(workspace_root, runtime)
        )
        if scoped is not None:
            return scoped

    legacy = _read_marker_run_dir(
        workspace_root, get_active_run_marker(workspace_root, None)
    )
    if legacy is None:
        return None

    if runtime in ("antigravity", "codex", "claude"):
        try:
            owner = infer_run_runtime(legacy, load_state(legacy))
        except (OSError, ValueError):
            owner = None
        if owner and owner != runtime:
            return None
    return legacy


def load_state(run_dir: Path) -> dict[str, Any]:
    return json.loads((run_dir / "state.json").read_text(encoding="utf-8"))


def save_state(run_dir: Path, state: dict[str, Any]) -> None:
    state["updated_at"] = utc_now_iso()
    target = run_dir / "state.json"
    fd, tmp_path = tempfile.mkstemp(prefix=".state_", suffix=".tmp", dir=str(run_dir))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        Path(tmp_path).replace(target)
    except Exception:
        tmp_file = Path(tmp_path)
        if tmp_file.exists():
            tmp_file.unlink()
        raise


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def budget_remaining(state: dict[str, Any]) -> int:
    budget = state.get("budget", {})
    max_calls = int(budget.get("max_calls", 120))
    used_calls = int(budget.get("used_calls", 0))
    return max(0, max_calls - used_calls)


def has_dual_consensus(state: dict[str, Any]) -> tuple[bool, list[str]]:
    """Return (True, [round:prover, ...]) when individual & cross verifiers PASS."""
    accepted: list[str] = []
    rounds = state.get("rounds", {})
    for round_key, rdata in sorted(rounds.items()):
        verdicts = rdata.get("verdicts", {})
        individual = verdicts.get("individual", {})
        cross = verdicts.get("cross", {})
        for prover_id, ind_rec in individual.items():
            if ind_rec.get("verdict") != "PASS":
                continue
            cross_rec = cross.get(prover_id)
            if isinstance(cross_rec, dict) and cross_rec.get("verdict") == "PASS":
                accepted.append(f"{round_key}:{prover_id}")
    return (len(accepted) > 0, accepted)


def has_final_audit_pass(state: dict[str, Any]) -> bool:
    final_audit = state.get("final_audit")
    return isinstance(final_audit, dict) and final_audit.get("verdict") == "PASS"


def make_system_message_step(text: str) -> dict[str, Any]:
    return {"systemMessage": {"systemMessage": text}}
