#!/usr/bin/env python3
"""Deterministic Lean 4 verification gate for Poganka.

Checks:
1. Static hygiene (no `sorry`, `admit`, custom `axiom`, `unsafe`,
   `implemented_by`, `native_decide`, or `debug.skipKernelTC`).
2. Optional exact theorem-signature fidelity against a reference `.lean` file.
3. Clean compilation via `lake env lean` (if inside a Lake project) or `lean`.
4. Optional `#print axioms <theorem>` audit confirming only standard Lean kernel
   axioms (`propext`, `Classical.choice`, `Quot.sound`) are used.

Outputs a structured JSON report and exits 0 iff `verdict == "PASS"`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

STANDARD_AXIOMS = frozenset({"propext", "Classical.choice", "Quot.sound"})

FORBIDDEN_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("sorry", re.compile(r"\bsorry\b")),
    ("admit", re.compile(r"\badmit\b")),
    (
        "custom_axiom",
        re.compile(r"^\s*(?:(?:private|protected|noncomputable)\s+)*axiom\b", re.MULTILINE),
    ),
    ("unsafe", re.compile(r"\bunsafe\b")),
    ("implemented_by", re.compile(r"@\[[^\]]*\bimplemented_by\b")),
    ("native_decide", re.compile(r"\bnative_decide\b")),
    (
        "skip_kernel_tc",
        re.compile(r"set_option\s+debug\.skipKernelTC\s+true\b"),
    ),
]


def strip_lean_comments(source: str) -> str:
    """Strip Lean 4 line comments (`--`) and nested block comments (`/- ... -/`).

    Preserves newlines so line numbers remain roughly aligned and string literals
    containing `--` or `/-` are not corrupted.
    """
    out: list[str] = []
    i = 0
    n = len(source)
    block_depth = 0
    in_string = False

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if block_depth > 0:
            if ch == "/" and nxt == "-":
                block_depth += 1
                i += 2
            elif ch == "-" and nxt == "/":
                block_depth -= 1
                i += 2
            elif ch == "\n":
                out.append("\n")
                i += 1
            else:
                i += 1
            continue

        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif ch == "-" and nxt == "-":
            # Line comment until newline
            while i < n and source[i] != "\n":
                i += 1
        elif ch == "/" and nxt == "-":
            block_depth = 1
            i += 2
        else:
            out.append(ch)
            i += 1

    return "".join(out)


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def extract_theorem_signatures(source: str) -> list[tuple[str, str]]:
    """Extract (name, normalized_signature) pairs for top-level theorem/lemma decls."""
    cleaned = strip_lean_comments(source)
    pattern = re.compile(
        r"(?:^|\n)\s*(?:@\[[^\]]*\]\s*)*(?:(?:private|protected|noncomputable)\s+)*"
        r"(theorem|lemma)\s+([A-Za-z_][A-Za-z0-9_'.]*)(.*?)(?::=|\bwhere\b)",
        re.DOTALL,
    )
    results: list[tuple[str, str]] = []
    for match in pattern.finditer(cleaned):
        kind, name, body = match.group(1), match.group(2), match.group(3)
        sig = _normalize_ws(f"{kind} {name}{body}")
        results.append((name, sig))
    return results


def find_static_violations(source: str) -> list[dict[str, Any]]:
    cleaned = strip_lean_comments(source)
    violations: list[dict[str, Any]] = []
    for label, pattern in FORBIDDEN_PATTERNS:
        for match in pattern.finditer(cleaned):
            line_no = cleaned.count("\n", 0, match.start()) + 1
            violations.append(
                {
                    "kind": label,
                    "line": line_no,
                    "snippet": match.group(0).strip(),
                }
            )
    return violations


def detect_lake_project(lean_file: Path, explicit_project: str | None) -> Path | None:
    if explicit_project:
        proj = Path(explicit_project).expanduser().resolve()
        return proj if proj.is_dir() else None
    for parent in [lean_file.parent, *lean_file.parents]:
        if (parent / "lakefile.lean").is_file() or (parent / "lakefile.toml").is_file():
            return parent
    return None


def _run_lean(
    target_file: Path, project_dir: Path | None, timeout: int
) -> tuple[int, str, str, list[str], bool]:
    """Run `lake env lean` (if project_dir & lake exist) or `lean`."""
    lake_bin = shutil.which("lake")
    lean_bin = shutil.which("lean")

    if project_dir is not None and lake_bin:
        cmd = [lake_bin, "env", "lean", str(target_file)]
        cwd = str(project_dir)
    elif lean_bin:
        cmd = [lean_bin, str(target_file)]
        cwd = str(project_dir or target_file.parent)
    else:
        return (
            127,
            "",
            "Lean 4 toolchain not found (`lake` and `lean` are not on PATH).",
            [],
            True,
        )

    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr, cmd, False
    except subprocess.TimeoutExpired as exc:
        return (
            124,
            exc.stdout or "",
            f"Lean verification timed out after {timeout}s.",
            cmd,
            False,
        )


def parse_print_axioms(output: str, theorem_name: str) -> tuple[bool, list[str]]:
    """Parse `#print axioms <theorem>` output.

    Returns (found, axioms_list).
    """
    no_ax = re.search(
        rf"'{re.escape(theorem_name)}' does not depend on any axioms", output
    )
    if no_ax:
        return True, []

    dep_match = re.search(
        rf"'{re.escape(theorem_name)}' depends on axioms:\s*\[([^\]]*)\]",
        output,
    )
    if dep_match:
        raw = dep_match.group(1).strip()
        axioms = [a.strip() for a in raw.split(",") if a.strip()]
        return True, axioms

    # Fallback: match unqualified suffix if namespaced
    short_name = theorem_name.split(".")[-1]
    no_ax_short = re.search(
        rf"'[^']*{re.escape(short_name)}' does not depend on any axioms", output
    )
    if no_ax_short:
        return True, []
    dep_short = re.search(
        rf"'[^']*{re.escape(short_name)}' depends on axioms:\s*\[([^\]]*)\]",
        output,
    )
    if dep_short:
        raw = dep_short.group(1).strip()
        axioms = [a.strip() for a in raw.split(",") if a.strip()]
        return True, axioms

    return False, []


def verify_lean_file(
    lean_file: Path,
    project_dir: Path | None = None,
    theorem_name: str | None = None,
    theorem_file: Path | None = None,
    timeout: int = 180,
) -> dict[str, Any]:
    lean_file = lean_file.expanduser().resolve()
    if not lean_file.is_file():
        return {
            "verdict": "FAIL",
            "file": str(lean_file),
            "error": f"Lean file not found: {lean_file}",
            "sorry_count": 0,
            "static_violations": [],
        }

    source = lean_file.read_text(encoding="utf-8")
    violations = find_static_violations(source)
    sorry_count = sum(1 for v in violations if v["kind"] in ("sorry", "admit"))

    report: dict[str, Any] = {
        "verdict": "FAIL",
        "file": str(lean_file),
        "project_dir": str(project_dir) if project_dir else None,
        "theorem": theorem_name,
        "theorem_file": str(theorem_file.resolve()) if theorem_file else None,
        "sorry_count": sorry_count,
        "static_violations": violations,
        "signature_check": {"checked": False, "passed": True, "missing": []},
        "compile": {
            "checked": False,
            "passed": False,
            "toolchain_missing": False,
            "command": [],
            "returncode": None,
            "stdout": "",
            "stderr": "",
        },
        "axioms": {
            "checked": False,
            "passed": True,
            "used": [],
            "non_standard": [],
        },
        "reasons": [],
    }

    if violations:
        report["reasons"].append(
            f"Forbidden constructs detected: {', '.join(sorted({v['kind'] for v in violations}))}"
        )

    # Statement fidelity check
    if theorem_file is not None:
        theorem_file = theorem_file.expanduser().resolve()
        report["signature_check"]["checked"] = True
        if not theorem_file.is_file():
            report["signature_check"]["passed"] = False
            report["reasons"].append(f"Reference theorem file not found: {theorem_file}")
        else:
            ref_sigs = extract_theorem_signatures(theorem_file.read_text(encoding="utf-8"))
            target_norm = _normalize_ws(strip_lean_comments(source))
            missing: list[dict[str, str]] = []
            for name, sig in ref_sigs:
                if sig not in target_norm:
                    missing.append({"name": name, "expected_signature": sig})
            if not ref_sigs:
                report["signature_check"]["passed"] = False
                report["reasons"].append(
                    f"No theorem/lemma declarations found in reference file {theorem_file}"
                )
            elif missing:
                report["signature_check"]["passed"] = False
                report["signature_check"]["missing"] = missing
                report["reasons"].append(
                    "Statement fidelity mismatch for: "
                    + ", ".join(m["name"] for m in missing)
                )

    # Compile check
    rc, stdout, stderr, cmd, missing_tc = _run_lean(lean_file, project_dir, timeout)
    report["compile"] = {
        "checked": True,
        "passed": rc == 0 and not missing_tc,
        "toolchain_missing": missing_tc,
        "command": cmd,
        "returncode": rc,
        "stdout": stdout[-4000:],
        "stderr": stderr[-4000:],
    }
    if missing_tc:
        report["reasons"].append("Lean 4 toolchain not installed (`lake`/`lean` missing).")
    elif rc != 0:
        report["reasons"].append(f"Lean compilation failed (exit code {rc}).")

    # Axiom audit if compilation succeeded and theorem_name is specified
    if report["compile"]["passed"] and theorem_name:
        report["axioms"]["checked"] = True
        fd, tmp_name = tempfile.mkstemp(
            prefix=".poganka_ax_", suffix=".lean", dir=str(lean_file.parent)
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(source)
                if not source.endswith("\n"):
                    handle.write("\n")
                handle.write(f"\n#print axioms {theorem_name}\n")
            ax_rc, ax_out, ax_err, _, _ = _run_lean(tmp_path, project_dir, timeout)
            combined = f"{ax_out}\n{ax_err}"
            found, axioms = parse_print_axioms(combined, theorem_name)
            non_std = [a for a in axioms if a not in STANDARD_AXIOMS]
            report["axioms"]["used"] = axioms
            report["axioms"]["non_standard"] = non_std
            if ax_rc != 0 or not found:
                report["axioms"]["passed"] = False
                report["reasons"].append(
                    f"Could not verify `#print axioms {theorem_name}` (rc={ax_rc})."
                )
            elif non_std:
                report["axioms"]["passed"] = False
                report["reasons"].append(
                    f"Non-standard axioms detected: {', '.join(non_std)}"
                )
        finally:
            if tmp_path.exists():
                tmp_path.unlink()

    all_ok = (
        not violations
        and report["signature_check"]["passed"]
        and report["compile"]["passed"]
        and report["axioms"]["passed"]
    )
    report["verdict"] = "PASS" if all_ok else "FAIL"
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Deterministic Lean 4 verifier for Poganka")
    parser.add_argument("--file", required=True, help="Path to the .lean file to check")
    parser.add_argument("--project", default=None, help="Optional Lake project directory")
    parser.add_argument(
        "--theorem",
        default=None,
        help="Optional main theorem name to audit with `#print axioms`",
    )
    parser.add_argument(
        "--theorem-file",
        default=None,
        help="Optional reference .lean file for exact statement fidelity checking",
    )
    parser.add_argument("--timeout", type=int, default=180, help="Lean timeout in seconds")
    parser.add_argument("--out", default=None, help="Optional path to write JSON report")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    lean_file = Path(args.file)
    project_dir = detect_lake_project(lean_file.expanduser().resolve(), args.project)
    theorem_file = Path(args.theorem_file) if args.theorem_file else None

    report = verify_lean_file(
        lean_file=lean_file,
        project_dir=project_dir,
        theorem_name=args.theorem,
        theorem_file=theorem_file,
        timeout=args.timeout,
    )
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        out_path = Path(args.out).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    print(text)
    sys.exit(0 if report["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
