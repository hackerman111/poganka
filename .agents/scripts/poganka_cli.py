#!/usr/bin/env python3
"""Deterministic state-machine CLI for Poganka proof discovery & research runs.

Manages run directories under `<workspace>/poganka_runs/<run_id>/`,
enforces verified-ledger promotion discipline, Lean 4 formalization gates,
exploratory hypothesis tracking, and keeps `state.json` synchronized for
lifecycle hooks.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HOOKS_DIR = Path(__file__).resolve().parents[1] / "hooks"
if str(HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(HOOKS_DIR))

from common import (  # noqa: E402
    LEAN_FINAL_MODES,
    LEAN_REQUIRED_MODES,
    VALID_HYPOTHESIS_STATUSES,
    VALID_MODES,
    VALID_PHASES,
    append_jsonl,
    budget_remaining,
    get_active_run_dir,
    get_active_run_marker,
    get_runs_root,
    has_dual_consensus,
    has_final_audit_pass,
    load_state,
    resolve_workspace_root,
    save_state,
    utc_now_iso,
)

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lean_check import detect_lake_project, verify_lean_file  # noqa: E402


def _validate_lean_report(report_path_str: str) -> tuple[Path, dict[str, Any]]:
    report_path = Path(report_path_str).expanduser().resolve()
    if not report_path.is_file():
        raise SystemExit(f"ERROR: Lean verification report not found: {report_path}")
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"ERROR: Invalid Lean report JSON ({report_path}): {exc}") from exc
    if not isinstance(data, dict) or data.get("verdict") != "PASS":
        raise SystemExit(
            f"ERROR: Lean report {report_path} did not PASS "
            f"(verdict={data.get('verdict') if isinstance(data, dict) else 'invalid'})."
        )
    if int(data.get("sorry_count", 0)) != 0:
        raise SystemExit(
            f"ERROR: Lean report {report_path} contains sorry/admit "
            f"(sorry_count={data.get('sorry_count')})."
        )
    if data.get("static_violations"):
        raise SystemExit(
            f"ERROR: Lean report {report_path} has forbidden static violations."
        )
    return report_path, data


def _render_families_md(state: dict[str, Any]) -> str:
    lines = [
        "# Approach Families Registry",
        "",
        "Group approaches by their underlying mathematical mechanism, not superficial notation.",
        "Mark a family `BLOCKED` when it stalls at a theorem-strength missing lemma; "
        "reopen only with a materially new invariant, construction, estimate, or mechanism.",
        "",
    ]
    families = state.get("approach_families", {})
    if not families:
        lines.append("_No approach families registered yet._\n")
        return "\n".join(lines)

    for fam_id, rec in sorted(families.items()):
        status = rec.get("status", "active").upper()
        lines.append(f"## {fam_id} [{status}]")
        lines.append(f"- **Mechanism:** {rec.get('mechanism', '')}")
        if rec.get("missing_lemma"):
            lines.append(f"- **Blocking Missing Lemma:** {rec['missing_lemma']}")
        if rec.get("block_reason"):
            lines.append(f"- **Why Theorem-Strength / Blocked:** {rec['block_reason']}")
        if rec.get("reopen_mechanism"):
            lines.append(f"- **Reopened With:** {rec['reopen_mechanism']}")
        attempts = rec.get("attempts", [])
        if attempts:
            lines.append(f"- **Attempts:** {', '.join(attempts)}")
        lines.append("")
    return "\n".join(lines)


def _render_hypotheses_md(state: dict[str, Any]) -> str:
    lines = [
        "# Exploratory Hypotheses Ledger",
        "",
        "Track candidate conjectures, falsification attempts, and sharpened statements.",
        "Every claim MUST carry an honest status: `OPEN`, `REFUTED`, "
        "`SUPPORTED_NUMERICALLY`, `SHARPENED`, or `PROMOTED`.",
        "",
    ]
    hyps = state.get("hypotheses", {})
    if not hyps:
        lines.append("_No hypotheses recorded yet._\n")
        return "\n".join(lines)

    for hyp_id, rec in sorted(hyps.items()):
        status = str(rec.get("status", "OPEN")).upper()
        lines.append(f"## {hyp_id} [{status}]")
        lines.append(f"- **Statement:** {rec.get('statement', '')}")
        if rec.get("evidence"):
            lines.append(f"- **Evidence:** `{rec['evidence']}`")
        if rec.get("notes"):
            lines.append(f"- **Notes:** {rec['notes']}")
        if rec.get("promoted_to"):
            lines.append(f"- **Promoted To:** `{rec['promoted_to']}`")
        lines.append("")
    return "\n".join(lines)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", value.strip()).strip("-").lower()
    return slug[:48] or "run"


def _require_active_run(
    workspace: Path, runtime: str | None = None
) -> tuple[Path, dict[str, Any]]:
    run_dir = get_active_run_dir(workspace, runtime=runtime)
    if run_dir is None:
        raise SystemExit("ERROR: No active Poganka run. Run `init` first.")
    return run_dir, load_state(run_dir)


def cmd_init(args: argparse.Namespace, workspace: Path) -> None:
    mode = args.mode
    problem_src: Path | None = None
    if args.problem_file:
        problem_src = Path(args.problem_file).expanduser().resolve()
        if not problem_src.is_file():
            raise SystemExit(f"ERROR: Problem file not found: {problem_src}")

    proof_src: Path | None = None
    if args.proof_file:
        proof_src = Path(args.proof_file).expanduser().resolve()
        if not proof_src.is_file():
            raise SystemExit(f"ERROR: Proof file not found: {proof_src}")

    seed_src: Path | None = None
    if args.seed_file:
        seed_src = Path(args.seed_file).expanduser().resolve()
        if not seed_src.is_file():
            raise SystemExit(f"ERROR: Seed file not found: {seed_src}")

    if mode in ("informal", "lean", "hybrid") and problem_src is None:
        raise SystemExit(
            f"ERROR: `--problem-file` is required for mode '{mode}'."
        )
    if mode == "lean_translate" and proof_src is None:
        raise SystemExit(
            "ERROR: `--proof-file` is required for mode 'lean_translate'."
        )
    if mode == "explore" and not (problem_src or args.topic or seed_src):
        raise SystemExit(
            "ERROR: Mode 'explore' requires at least one of `--topic`, `--seed-file`, or `--problem-file`."
        )

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    run_id = _slugify(args.run_id) if args.run_id else f"pog-{stamp}"
    runs_root = get_runs_root(workspace)
    run_dir = runs_root / run_id
    if run_dir.exists():
        raise SystemExit(f"ERROR: Run directory already exists: {run_dir}")

    (run_dir / "rounds").mkdir(parents=True, exist_ok=True)
    (run_dir / "final").mkdir(parents=True, exist_ok=True)

    source_proof_dst: str | None = None
    if proof_src is not None:
        suffix = proof_src.suffix or ".md"
        dst = run_dir / f"source_proof{suffix}"
        shutil.copyfile(proof_src, dst)
        source_proof_dst = str(dst)

    seed_dst: str | None = None
    if seed_src is not None:
        suffix = seed_src.suffix or ".md"
        dst = run_dir / f"seed_context{suffix}"
        shutil.copyfile(seed_src, dst)
        seed_dst = str(dst)

    if problem_src is not None:
        shutil.copyfile(problem_src, run_dir / "problem.md")
    elif mode == "lean_translate":
        (run_dir / "problem.md").write_text(
            "# Lean 4 Proof Translation & Verification Task\n\n"
            f"- **Source Proof:** `{source_proof_dst}`\n"
            "- **Objective:** Faithfully formalize the exact theorem statement and proof "
            "from the source document into sorry-free Lean 4 (`final/Proof.lean`), "
            "verified by `poganka_cli.py verify-lean`.\n"
            "- **Fidelity Constraint:** Do NOT weaken hypotheses, drop edge cases, or "
            "add vacuous definitions. If a genuine mathematical gap is discovered in "
            "the source proof, report it explicitly as `GAP_FOUND_IN_SOURCE`.\n",
            encoding="utf-8",
        )
    else:
        topic_text = args.topic or "Open-ended mathematical / algorithmic exploration"
        seed_line = f"- **Seed Context:** `{seed_dst}`\n" if seed_dst else ""
        (run_dir / "problem.md").write_text(
            "# Exploratory Research Brief\n\n"
            f"- **Topic / Question:** {topic_text}\n"
            f"{seed_line}"
            "- **Mode:** `explore` (no fixed theorem statement upfront).\n"
            "- **Objective:** Formulate candidate hypotheses, falsify weak ones via "
            "counterexamples or numerical/symbolic probes, sharpen surviving claims, "
            "and optionally promote a precise statement to a formal proof run.\n",
            encoding="utf-8",
        )
        (run_dir / "exploration_brief.md").write_text(
            (run_dir / "problem.md").read_text(encoding="utf-8"),
            encoding="utf-8",
        )

    (run_dir / "literature.md").write_text(
        "# Literature & Workspace Context\n\n_Not yet populated._\n",
        encoding="utf-8",
    )
    (run_dir / "record.jsonl").write_text("", encoding="utf-8")
    (run_dir / "metrics.jsonl").write_text("", encoding="utf-8")
    (run_dir / "ledger.md").write_text(
        "# Verified Ledger\n\n"
        "Only isolated re-verified lemmas (`L#`) and verified dead ends (`D#`) "
        "belong here.\n"
        "Promote entries exclusively via `poganka_cli.py promote-lemma` or "
        "`record-dead-end`.\n\n"
        "## Verified Lemmas\n\n"
        "## Excluded Dead Ends & Counterexamples\n\n",
        encoding="utf-8",
    )
    (run_dir / "advisor_rules.md").write_text(
        "# Process Advisor Standing Rules\n\n"
        "- Provers: establish the EXACT stated claim (or in `explore` mode, tag every "
        "claim with its honest epistemic status); justify every inequality, "
        "quantifier, dimension, edge case, and citation; never call an unproved "
        "global statement 'routine'.\n"
        "- Verifiers: assume every step is wrong and every citation is incorrect "
        "until checked; actively hunt for counterexamples and finite-precision/degenerate "
        "failure modes; reject any claim inflation.\n"
        "- Orchestrator & Advisor: hold NO mathematical opinions; maintain diverse "
        "approach families; do not leak favored routes to independent provers early.\n",
        encoding="utf-8",
    )

    lean_project = (
        str(Path(args.lean_project).expanduser().resolve())
        if args.lean_project
        else None
    )
    theorem_file = None
    if args.theorem_file:
        thm_src = Path(args.theorem_file).expanduser().resolve()
        if not thm_src.is_file():
            raise SystemExit(f"ERROR: Theorem file not found: {thm_src}")
        thm_dst = run_dir / "target_theorem.lean"
        shutil.copyfile(thm_src, thm_dst)
        theorem_file = str(thm_dst)

    state: dict[str, Any] = {
        "run_id": run_id,
        "owner_runtime": args.runtime,
        "mode": mode,
        "lean": {
            "project_dir": lean_project,
            "theorem_file": theorem_file,
            "theorem_name": args.theorem_name,
        },
        "translation": {
            "source_proof_file": source_proof_dst,
        },
        "exploration": {
            "topic": args.topic,
            "seed_file": seed_dst,
        },
        "hypotheses": {},
        "created_at": utc_now_iso(),
        "updated_at": utc_now_iso(),
        "phase": "init",
        "round": 0,
        "budget": {
            "max_calls": args.max_calls,
            "used_calls": 0,
            "consolidate_reserve": args.consolidate_reserve,
            "max_rounds": args.max_rounds,
            "max_prompt_chars": args.max_prompt_chars,
        },
        "approach_families": {},
        "rounds": {},
        "verified_lemmas": [],
        "dead_ends": [],
        "final_audit": None,
    }
    (run_dir / "families.md").write_text(_render_families_md(state), encoding="utf-8")
    if mode == "explore":
        (run_dir / "hypotheses.md").write_text(
            _render_hypotheses_md(state), encoding="utf-8"
        )
    save_state(run_dir, state)
    get_active_run_marker(workspace, runtime=args.runtime).write_text(
        f"{run_id}\n", encoding="utf-8"
    )

    print(
        json.dumps(
            {
                "status": "initialized",
                "run_id": run_id,
                "owner_runtime": args.runtime,
                "mode": mode,
                "lean": state["lean"],
                "translation": state["translation"],
                "exploration": state["exploration"],
                "run_dir": str(run_dir),
                "max_calls": args.max_calls,
                "max_rounds": args.max_rounds,
            },
            indent=2,
        )
    )


def cmd_status(args: argparse.Namespace, workspace: Path) -> None:
    run_dir = get_active_run_dir(workspace, runtime=args.runtime)
    if run_dir is None:
        if args.json:
            print(json.dumps({"active": False}))
        else:
            print("No active Poganka run.")
        return

    state = load_state(run_dir)
    consensus, accepted = has_dual_consensus(state)
    families = state.get("approach_families", {})
    active_fams = sum(1 for f in families.values() if f.get("status") != "blocked")
    blocked_fams = sum(1 for f in families.values() if f.get("status") == "blocked")
    summary = {
        "active": True,
        "run_id": state["run_id"],
        "mode": state.get("mode", "informal"),
        "lean": state.get("lean", {}),
        "translation": state.get("translation", {}),
        "exploration": state.get("exploration", {}),
        "hypotheses_count": len(state.get("hypotheses", {})),
        "run_dir": str(run_dir),
        "phase": state["phase"],
        "round": state["round"],
        "used_calls": state["budget"]["used_calls"],
        "max_calls": state["budget"]["max_calls"],
        "remaining_calls": budget_remaining(state),
        "families_active": active_fams,
        "families_blocked": blocked_fams,
        "verified_lemmas": len(state.get("verified_lemmas", [])),
        "dead_ends": len(state.get("dead_ends", [])),
        "dual_consensus": consensus,
        "accepted_drafts": accepted,
        "final_audit_passed": has_final_audit_pass(state),
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"Run: {summary['run_id']} ({summary['mode']}) | Phase: {summary['phase']} | "
            f"Round: {summary['round']} | "
            f"Calls: {summary['used_calls']}/{summary['max_calls']} | "
            f"Families: {active_fams} active / {blocked_fams} blocked | "
            f"Lemmas: {summary['verified_lemmas']} | "
            f"DeadEnds: {summary['dead_ends']} | "
            f"Consensus: {summary['dual_consensus']} ({summary['accepted_drafts']}) | "
            f"FinalAudit: {summary['final_audit_passed']}"
        )


def cmd_set_phase(args: argparse.Namespace, workspace: Path) -> None:
    if args.phase not in VALID_PHASES:
        raise SystemExit(
            f"ERROR: Invalid phase '{args.phase}'. Valid: {', '.join(VALID_PHASES)}"
        )
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    state["phase"] = args.phase
    save_state(run_dir, state)
    print(json.dumps({"run_id": state["run_id"], "phase": state["phase"]}))


def cmd_start_round(args: argparse.Namespace, workspace: Path) -> None:
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    next_round = int(state.get("round", 0)) + 1
    max_rounds = int(state["budget"].get("max_rounds", 8))
    if next_round > max_rounds:
        raise SystemExit(
            f"ERROR: Round {next_round} exceeds max_rounds ({max_rounds})."
        )

    round_key = f"r{next_round:02d}"
    round_dir = run_dir / "rounds" / round_key
    (round_dir / "scripts").mkdir(parents=True, exist_ok=True)

    state["round"] = next_round
    state["phase"] = "briefing"
    state.setdefault("rounds", {})[round_key] = {
        "started_at": utc_now_iso(),
        "planned_provers": args.provers,
        "attempts": {},
        "verdicts": {"individual": {}, "cross": {}},
    }
    save_state(run_dir, state)
    print(
        json.dumps(
            {
                "run_id": state["run_id"],
                "round": next_round,
                "round_key": round_key,
                "round_dir": str(round_dir),
                "planned_provers": args.provers,
            },
            indent=2,
        )
    )


def cmd_record_attempt(args: argparse.Namespace, workspace: Path) -> None:
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    round_key = f"r{args.round:02d}"
    rdata = state.setdefault("rounds", {}).setdefault(
        round_key, {"attempts": {}, "verdicts": {"individual": {}, "cross": {}}}
    )
    entry = {
        "ts": utc_now_iso(),
        "round": args.round,
        "prover_id": args.prover,
        "direction": args.direction,
        "family": args.family,
        "method": args.method,
        "status": args.status,
        "objection_summary": args.objection,
        "draft_path": args.draft_path,
        "lean_path": args.lean_path,
        "lean_status": args.lean_status,
    }
    rdata.setdefault("attempts", {})[args.prover] = entry
    if args.family:
        fam = state.setdefault("approach_families", {}).setdefault(
            args.family,
            {
                "id": args.family,
                "mechanism": args.method,
                "status": "active",
                "attempts": [],
                "created_at": utc_now_iso(),
            },
        )
        tag = f"{round_key}:{args.prover}"
        if tag not in fam.setdefault("attempts", []):
            fam["attempts"].append(tag)
        (run_dir / "families.md").write_text(_render_families_md(state), encoding="utf-8")
    append_jsonl(run_dir / "record.jsonl", entry)
    save_state(run_dir, state)
    print(
        json.dumps(
            {
                "recorded": "attempt",
                "round": round_key,
                "prover": args.prover,
                "family": args.family,
            }
        )
    )


def cmd_record_verdict(args: argparse.Namespace, workspace: Path) -> None:
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    mode = state.get("mode", "informal")
    lean_report_path: Path | None = None
    if args.lean_report:
        lean_report_path, _ = _validate_lean_report(args.lean_report)
    elif args.verdict == "PASS" and mode in LEAN_REQUIRED_MODES:
        raise SystemExit(
            f"ERROR: In '{mode}' mode, recording a PASS verdict requires "
            "`--lean-report <path>` from `poganka_cli.py verify-lean` with PASS and zero sorry."
        )
    elif args.verdict == "PASS" and mode == "hybrid" and not args.allow_informal:
        raise SystemExit(
            "ERROR: In 'hybrid' mode, recording a PASS verdict requires "
            "`--lean-report <path>` (or pass `--allow-informal` for intermediate informal rounds)."
        )

    round_key = f"r{args.round:02d}"
    rdata = state.setdefault("rounds", {}).setdefault(
        round_key, {"attempts": {}, "verdicts": {"individual": {}, "cross": {}}}
    )
    verdict_bucket = rdata.setdefault("verdicts", {}).setdefault(args.kind, {})
    verdict_bucket[args.prover] = {
        "ts": utc_now_iso(),
        "verdict": args.verdict,
        "summary": args.summary,
        "file": args.file,
        "lean_report": str(lean_report_path) if lean_report_path else None,
    }
    save_state(run_dir, state)
    consensus, accepted = has_dual_consensus(state)
    print(
        json.dumps(
            {
                "recorded": "verdict",
                "round": round_key,
                "kind": args.kind,
                "prover": args.prover,
                "verdict": args.verdict,
                "lean_verified": lean_report_path is not None,
                "dual_consensus": consensus,
                "accepted_drafts": accepted,
            },
            indent=2,
        )
    )


def cmd_promote_lemma(args: argparse.Namespace, workspace: Path) -> None:
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    mode = state.get("mode", "informal")
    stmt_path = Path(args.statement_file).expanduser().resolve()
    verif_path = Path(args.verification_file).expanduser().resolve()
    if not stmt_path.is_file():
        raise SystemExit(f"ERROR: Statement file not found: {stmt_path}")
    if not verif_path.is_file():
        raise SystemExit(
            f"ERROR: Isolated verification evidence file not found: {verif_path}"
        )

    lean_report_path: Path | None = None
    if args.lean_report:
        lean_report_path, _ = _validate_lean_report(args.lean_report)
    elif mode in LEAN_REQUIRED_MODES:
        raise SystemExit(
            f"ERROR: In '{mode}' mode, `promote-lemma` requires `--lean-report <path>` "
            "confirming sorry-free Lean 4 compilation."
        )

    verif_text = verif_path.read_text(encoding="utf-8")
    if "PASS" not in verif_text:
        raise SystemExit(
            "ERROR: Verification file must explicitly contain PASS for "
            "isolated lemma promotion."
        )

    statement_text = stmt_path.read_text(encoding="utf-8").strip()
    ledger_path = run_dir / "ledger.md"
    ledger = ledger_path.read_text(encoding="utf-8")

    lean_line = (
        f"- **Lean Verification:** `{lean_report_path}`\n"
        if lean_report_path
        else ""
    )
    entry_md = (
        f"### {args.id}: {args.title}\n"
        f"- **Verified Evidence:** `{verif_path}`\n"
        f"{lean_line}"
        f"- **Promoted At:** {utc_now_iso()}\n\n"
        f"{statement_text}\n\n"
    )
    marker = "## Excluded Dead Ends & Counterexamples"
    if marker in ledger:
        ledger = ledger.replace(marker, entry_md + marker, 1)
    else:
        ledger = ledger + "\n" + entry_md
    ledger_path.write_text(ledger, encoding="utf-8")

    state.setdefault("verified_lemmas", []).append(
        {
            "id": args.id,
            "title": args.title,
            "statement_file": str(stmt_path),
            "verification_file": str(verif_path),
            "lean_report": str(lean_report_path) if lean_report_path else None,
            "promoted_at": utc_now_iso(),
        }
    )
    save_state(run_dir, state)
    print(json.dumps({"promoted": args.id, "title": args.title}))


def cmd_record_dead_end(args: argparse.Namespace, workspace: Path) -> None:
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    ev_path = Path(args.evidence_file).expanduser().resolve()
    if not ev_path.is_file():
        raise SystemExit(f"ERROR: Evidence file not found: {ev_path}")

    ledger_path = run_dir / "ledger.md"
    with ledger_path.open("a", encoding="utf-8") as handle:
        handle.write(
            f"### {args.id}: {args.title}\n"
            f"- **Summary:** {args.summary}\n"
            f"- **Evidence:** `{ev_path}`\n"
            f"- **Recorded At:** {utc_now_iso()}\n\n"
        )

    state.setdefault("dead_ends", []).append(
        {
            "id": args.id,
            "title": args.title,
            "summary": args.summary,
            "evidence_file": str(ev_path),
            "recorded_at": utc_now_iso(),
        }
    )
    save_state(run_dir, state)
    print(json.dumps({"recorded_dead_end": args.id, "title": args.title}))


def cmd_verify_lean(args: argparse.Namespace, workspace: Path) -> None:
    run_dir = get_active_run_dir(workspace, runtime=args.runtime)
    state = load_state(run_dir) if run_dir is not None else {}
    lean_cfg = state.get("lean", {}) if isinstance(state, dict) else {}

    lean_file = Path(args.file).expanduser().resolve()
    explicit_proj = args.project or lean_cfg.get("project_dir")
    project_dir = detect_lake_project(lean_file, explicit_proj)

    thm_file_raw = args.theorem_file or lean_cfg.get("theorem_file")
    thm_file = Path(thm_file_raw) if thm_file_raw else None
    thm_name = args.theorem or lean_cfg.get("theorem_name")

    report = verify_lean_file(
        lean_file=lean_file,
        project_dir=project_dir,
        theorem_name=thm_name,
        theorem_file=thm_file,
        timeout=args.timeout,
    )
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        out_path = Path(args.out).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    print(text)
    if report["verdict"] != "PASS":
        sys.exit(1)


def cmd_register_family(args: argparse.Namespace, workspace: Path) -> None:
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    families = state.setdefault("approach_families", {})
    existing = families.get(args.id, {})
    families[args.id] = {
        "id": args.id,
        "mechanism": args.mechanism,
        "status": existing.get("status", "active"),
        "attempts": existing.get("attempts", []),
        "created_at": existing.get("created_at", utc_now_iso()),
        "updated_at": utc_now_iso(),
    }
    (run_dir / "families.md").write_text(_render_families_md(state), encoding="utf-8")
    save_state(run_dir, state)
    print(json.dumps({"registered_family": args.id, "mechanism": args.mechanism}))


def cmd_block_family(args: argparse.Namespace, workspace: Path) -> None:
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    families = state.setdefault("approach_families", {})
    fam = families.setdefault(
        args.id,
        {
            "id": args.id,
            "mechanism": args.mechanism or args.id,
            "attempts": [],
            "created_at": utc_now_iso(),
        },
    )
    fam["status"] = "blocked"
    fam["missing_lemma"] = args.missing_lemma
    fam["block_reason"] = args.reason
    fam["blocked_at"] = utc_now_iso()
    (run_dir / "families.md").write_text(_render_families_md(state), encoding="utf-8")
    save_state(run_dir, state)
    print(
        json.dumps(
            {
                "blocked_family": args.id,
                "missing_lemma": args.missing_lemma,
            }
        )
    )


def cmd_reopen_family(args: argparse.Namespace, workspace: Path) -> None:
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    families = state.setdefault("approach_families", {})
    if args.id not in families:
        raise SystemExit(f"ERROR: Approach family '{args.id}' not found.")
    fam = families[args.id]
    fam["status"] = "active"
    fam["reopen_mechanism"] = args.new_mechanism
    fam["reopened_at"] = utc_now_iso()
    (run_dir / "families.md").write_text(_render_families_md(state), encoding="utf-8")
    save_state(run_dir, state)
    print(
        json.dumps(
            {
                "reopened_family": args.id,
                "new_mechanism": args.new_mechanism,
            }
        )
    )


def cmd_record_hypothesis(args: argparse.Namespace, workspace: Path) -> None:
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    hyps = state.setdefault("hypotheses", {})
    existing = hyps.get(args.id, {})
    hyps[args.id] = {
        "id": args.id,
        "statement": args.statement,
        "status": args.status,
        "evidence": args.evidence or existing.get("evidence", ""),
        "notes": args.notes or existing.get("notes", ""),
        "promoted_to": existing.get("promoted_to"),
        "created_at": existing.get("created_at", utc_now_iso()),
        "updated_at": utc_now_iso(),
    }
    (run_dir / "hypotheses.md").write_text(
        _render_hypotheses_md(state), encoding="utf-8"
    )
    save_state(run_dir, state)
    print(
        json.dumps(
            {
                "recorded_hypothesis": args.id,
                "status": args.status,
            }
        )
    )


def cmd_promote_hypothesis(args: argparse.Namespace, workspace: Path) -> None:
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    hyps = state.setdefault("hypotheses", {})
    if args.id not in hyps:
        raise SystemExit(f"ERROR: Hypothesis '{args.id}' not found.")
    hyp = hyps[args.id]
    out_path = Path(args.out).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_line = (
        f"- **Exploratory Evidence:** `{hyp['evidence']}`\n" if hyp.get("evidence") else ""
    )
    notes_line = f"- **Notes / Context:** {hyp['notes']}\n" if hyp.get("notes") else ""
    out_path.write_text(
        f"# Formalized Problem Statement (Promoted from {args.id})\n\n"
        f"- **Source Exploration Run:** `{state['run_id']}`\n"
        f"{evidence_line}"
        f"{notes_line}\n"
        "## Exact Claim to Prove or Disprove\n\n"
        f"{hyp['statement']}\n",
        encoding="utf-8",
    )
    hyp["status"] = "PROMOTED"
    hyp["promoted_to"] = str(out_path)
    hyp["updated_at"] = utc_now_iso()
    (run_dir / "hypotheses.md").write_text(
        _render_hypotheses_md(state), encoding="utf-8"
    )
    save_state(run_dir, state)
    print(
        json.dumps(
            {
                "promoted_hypothesis": args.id,
                "problem_file": str(out_path),
            }
        )
    )


def cmd_record_audit(args: argparse.Namespace, workspace: Path) -> None:
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    mode = state.get("mode", "informal")
    lean_report_path: Path | None = None
    if args.lean_report:
        lean_report_path, _ = _validate_lean_report(args.lean_report)
    elif args.verdict == "PASS" and mode in LEAN_FINAL_MODES:
        raise SystemExit(
            f"ERROR: In '{mode}' mode, recording final audit PASS requires "
            "`--lean-report <path>` from `poganka_cli.py verify-lean` with PASS and zero sorry."
        )
    state["final_audit"] = {
        "ts": utc_now_iso(),
        "verdict": args.verdict,
        "manuscript": args.manuscript,
        "audit_file": args.audit_file,
        "lean_file": args.lean_file,
        "lean_report": str(lean_report_path) if lean_report_path else None,
    }
    save_state(run_dir, state)
    print(
        json.dumps(
            {
                "recorded": "final_audit",
                "verdict": args.verdict,
                "lean_verified": lean_report_path is not None,
            }
        )
    )


def cmd_close(args: argparse.Namespace, workspace: Path) -> None:
    run_dir, state = _require_active_run(workspace, runtime=args.runtime)
    mode = state.get("mode", "informal")
    if args.status == "done" and not args.force:
        consensus, _ = has_dual_consensus(state)
        audit_ok = has_final_audit_pass(state)
        if mode == "explore":
            if not audit_ok and budget_remaining(state) > 0:
                raise SystemExit(
                    "ERROR: In 'explore' mode, closing as 'done' requires "
                    "final audit PASS (unless budget is exhausted or --force is passed)."
                )
        elif not (consensus and audit_ok) and budget_remaining(state) > 0:
            raise SystemExit(
                "ERROR: Cannot close as 'done' without dual verification consensus AND "
                "final audit PASS (unless budget is exhausted or --force is passed)."
            )
    state["phase"] = args.status
    state["closed_at"] = utc_now_iso()
    save_state(run_dir, state)
    marker = get_active_run_marker(workspace, runtime=args.runtime)
    if marker.exists():
        marker.unlink()
    elif args.runtime is not None:
        legacy_marker = get_active_run_marker(workspace, runtime=None)
        if (
            legacy_marker.is_file()
            and legacy_marker.read_text(encoding="utf-8").strip() == state["run_id"]
        ):
            legacy_marker.unlink()
    print(json.dumps({"closed": state["run_id"], "status": args.status}))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Poganka state-machine CLI")
    parser.add_argument("--workspace", default=None, help="Override workspace root")
    parser.add_argument(
        "--runtime",
        default=None,
        choices=["antigravity", "codex", "claude"],
        help="Scope active run marker to a specific runtime for concurrent runs",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize a new Poganka run")
    p_init.add_argument("--problem-file", default=None)
    p_init.add_argument("--proof-file", default=None, help="Source proof for lean_translate mode")
    p_init.add_argument("--topic", default=None, help="Open-ended research topic for explore mode")
    p_init.add_argument("--seed-file", default=None, help="Optional seed context file for explore mode")
    p_init.add_argument("--run-id", default=None)
    p_init.add_argument("--mode", default="informal", choices=list(VALID_MODES))
    p_init.add_argument("--lean-project", default=None)
    p_init.add_argument("--theorem-file", default=None)
    p_init.add_argument("--theorem-name", default=None)
    p_init.add_argument("--max-calls", type=int, default=120)
    p_init.add_argument("--consolidate-reserve", type=int, default=12)
    p_init.add_argument("--max-rounds", type=int, default=8)
    p_init.add_argument("--max-prompt-chars", type=int, default=3500)

    p_status = sub.add_parser("status", help="Show active run status")
    p_status.add_argument("--json", action="store_true")

    p_phase = sub.add_parser("set-phase", help="Set current workflow phase")
    p_phase.add_argument("phase", choices=VALID_PHASES)

    p_round = sub.add_parser("start-round", help="Start the next prove-verify round")
    p_round.add_argument("--provers", type=int, default=3)

    p_att = sub.add_parser(
        "record-attempt", help="Append prover attempt to record.jsonl"
    )
    p_att.add_argument("--round", type=int, required=True)
    p_att.add_argument("--prover", required=True)
    p_att.add_argument("--direction", required=True)
    p_att.add_argument("--family", default=None)
    p_att.add_argument("--method", required=True)
    p_att.add_argument(
        "--status", required=True, choices=["DRAFT", "PASS", "FAIL", "REVISE"]
    )
    p_att.add_argument("--objection", default="")
    p_att.add_argument("--draft-path", required=True)
    p_att.add_argument("--lean-path", default=None)
    p_att.add_argument(
        "--lean-status", default="NONE", choices=["NONE", "PASS", "FAIL"]
    )

    p_ver = sub.add_parser(
        "record-verdict", help="Record individual or cross verifier verdict"
    )
    p_ver.add_argument("--round", type=int, required=True)
    p_ver.add_argument("--kind", required=True, choices=["individual", "cross"])
    p_ver.add_argument("--prover", required=True)
    p_ver.add_argument("--verdict", required=True, choices=["PASS", "FAIL", "REVISE"])
    p_ver.add_argument("--summary", required=True)
    p_ver.add_argument("--file", required=True)
    p_ver.add_argument("--lean-report", default=None)
    p_ver.add_argument("--allow-informal", action="store_true")

    p_lem = sub.add_parser(
        "promote-lemma", help="Promote isolated re-verified lemma to ledger.md"
    )
    p_lem.add_argument("--id", required=True)
    p_lem.add_argument("--title", required=True)
    p_lem.add_argument("--statement-file", required=True)
    p_lem.add_argument("--verification-file", required=True)
    p_lem.add_argument("--lean-report", default=None)

    p_dead = sub.add_parser(
        "record-dead-end", help="Record verified dead end / counterexample"
    )
    p_dead.add_argument("--id", required=True)
    p_dead.add_argument("--title", required=True)
    p_dead.add_argument("--summary", required=True)
    p_dead.add_argument("--evidence-file", required=True)

    p_lean = sub.add_parser(
        "verify-lean", help="Verify a Lean 4 file (sorry-free, axioms, signature)"
    )
    p_lean.add_argument("--file", required=True)
    p_lean.add_argument("--project", default=None)
    p_lean.add_argument("--theorem", default=None)
    p_lean.add_argument("--theorem-file", default=None)
    p_lean.add_argument("--timeout", type=int, default=180)
    p_lean.add_argument("--out", default=None)

    p_rfam = sub.add_parser(
        "register-family", help="Register an approach family by mathematical mechanism"
    )
    p_rfam.add_argument("--id", required=True)
    p_rfam.add_argument("--mechanism", required=True)

    p_bfam = sub.add_parser(
        "block-family",
        help="Mark an approach family BLOCKED at a theorem-strength missing lemma",
    )
    p_bfam.add_argument("--id", required=True)
    p_bfam.add_argument("--missing-lemma", required=True)
    p_bfam.add_argument("--reason", required=True)
    p_bfam.add_argument("--mechanism", default=None)

    p_ofam = sub.add_parser(
        "reopen-family",
        help="Reopen a blocked approach family with a materially new mechanism",
    )
    p_ofam.add_argument("--id", required=True)
    p_ofam.add_argument("--new-mechanism", required=True)

    p_rhyp = sub.add_parser(
        "record-hypothesis",
        help="Record or update an exploratory hypothesis (explore mode)",
    )
    p_rhyp.add_argument("--id", required=True)
    p_rhyp.add_argument("--statement", required=True)
    p_rhyp.add_argument(
        "--status", required=True, choices=list(VALID_HYPOTHESIS_STATUSES)
    )
    p_rhyp.add_argument("--evidence", default="")
    p_rhyp.add_argument("--notes", default="")

    p_phyp = sub.add_parser(
        "promote-hypothesis",
        help="Export a sharpened hypothesis to a formal problem.md file",
    )
    p_phyp.add_argument("--id", required=True)
    p_phyp.add_argument("--out", required=True)

    p_aud = sub.add_parser("record-audit", help="Record final manuscript audit result")
    p_aud.add_argument("--verdict", required=True, choices=["PASS", "FAIL"])
    p_aud.add_argument("--manuscript", required=True)
    p_aud.add_argument("--audit-file", required=True)
    p_aud.add_argument("--lean-file", default=None)
    p_aud.add_argument("--lean-report", default=None)

    p_close = sub.add_parser("close", help="Close active run and deactivate hooks")
    p_close.add_argument("--status", default="done", choices=["done", "aborted"])
    p_close.add_argument("--force", action="store_true")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    workspace = (
        Path(args.workspace).resolve() if args.workspace else resolve_workspace_root()
    )

    dispatch = {
        "init": cmd_init,
        "status": cmd_status,
        "set-phase": cmd_set_phase,
        "start-round": cmd_start_round,
        "record-attempt": cmd_record_attempt,
        "record-verdict": cmd_record_verdict,
        "promote-lemma": cmd_promote_lemma,
        "record-dead-end": cmd_record_dead_end,
        "verify-lean": cmd_verify_lean,
        "register-family": cmd_register_family,
        "block-family": cmd_block_family,
        "reopen-family": cmd_reopen_family,
        "record-hypothesis": cmd_record_hypothesis,
        "promote-hypothesis": cmd_promote_hypothesis,
        "record-audit": cmd_record_audit,
        "close": cmd_close,
    }
    dispatch[args.command](args, workspace)


if __name__ == "__main__":
    main()
