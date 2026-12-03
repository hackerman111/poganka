---
name: poganka-consolidator
description: >-
  Use in the final Poganka consolidation stage after Dual Verification consensus
  (or exploratory resolution / budget exhaustion) to select the strongest
  verified proof, format publication-grade TeX, sorry-free Lean 4, fidelity
  reports, or exploratory research reports, and run an independent final audit.
---

# Poganka Consolidator & Final Audit Role

This stage turns verified run outputs into clean, self-contained final deliverables (`final/manuscript.tex` or `.md`, `final/Proof.lean`, `final/fidelity_report.md`, or `final/research_report.md`) and verifies that zero errors or claim inflation were introduced during exposition.

## Step 1: Comparator & Formal Writer

**Inputs:** `problem.md`, `literature.md`, `ledger.md`, `families.md`, and all accepted drafts (`state.json` -> `accepted_drafts`, plus `source_proof.*` in `lean_translate` or `hypotheses.md` in `explore`).

### Selection
1. If multiple drafts passed Dual Verification, compare them under identical assumptions, dimensions, accuracy criteria, and computational models by:
   - Strength of result (exact claim, tighter bound, weaker assumptions, greater generality);
   - Clarity, modularity, and self-containedness (and clean Lean proof term / Mathlib idiomaticity in `lean`/`hybrid`/`lean_translate` mode).
   Record the selection rationale in `<run_dir>/final/selection.md`.
2. **Honest Partial Consolidation (only if budget exhausted with no full consensus):** Clearly separate `[PROVED]`, `[VERIFIED_NUMERICALLY]`, `[HEURISTIC]`, `[CONJECTURE]`, and `[OPEN_GAP]`. Never present a plausible derivation or reduction as a complete proof.

### Publication-Grade Mathematical TeX Standards (`final/manuscript.tex` / `.md`)
Write a mathematically correct, self-contained, concise text ready for direct inclusion in a scientific paper:
1. **Completeness & Precision:** Prove **exactly** the stated claim; state every assumption explicitly; never drop hypotheses or hide gaps behind "analogously", "obviously", "routine", or "standard argument".
2. **Variables & Notation:**
   - Introduce every symbol, set, function, matrix, and operator (domain, codomain, dimension, index dependence, constraints) BEFORE first substantive use.
   - Preserve notation from `problem.md`; one symbol = one object; never mix `\boldsymbol{x}`, `\vec{x}`, `x` or interchangeable dimension names (`p`, `d`, `D`).
   - Delete all unused symbols/indices.
3. **Structure & Brevity:**
   - Order: (1) necessary notation, (2) exact problem statement, (3) derivation/proof or algorithm, (4) correctness/convergence conditions, (5) verification of dimensions/edge cases.
   - Expand every dependent `L#` from `ledger.md` in full (zero dangling `L#` references).
   - Every assertion must have clear status (Definition, Assumption, Lemma, Theorem, Corollary, Remark).
4. **LaTeX Hygiene:**
   - Use `equation`, `align`, `gather`, `cases`, and formal `theorem`/`lemma`/`proposition`/`proof` environments. Never use `$$ ... $$` or `eqnarray`.
   - Use `\lVert x\rVert`, `\langle x,y\rangle`, consistent transpose (`^{\mathsf T}`), `\operatorname{rank}`, `\arg\min`, `\mathbb{R}`, `\text{...}`. Number ONLY referenced equations (`\label`/`\eqref`).
5. **Numerical Algorithms (when applicable):** Include exact problem/operator, inputs/outputs, dimensions, steps, stopping criterion, explicit `matvec`/`rmatvec` (if matrix-free), per-iteration arithmetic & peak memory bounds, convergence conditions, and numerical failure modes.

### Lean 4 Consolidation (`lean` / `hybrid` / `lean_translate` mode)
1. Produce a clean, self-contained `<run_dir>/final/Proof.lean` containing all required lemmas and the exact target theorem (matching `target_theorem.lean` if provided).
2. Run:
   ```bash
   python3 .agents/scripts/poganka_cli.py verify-lean \
     --file <run_dir>/final/Proof.lean \
     --out <run_dir>/final/lean_audit.json
   ```
   Confirm `verdict == "PASS"`, `sorry_count == 0`, and only standard kernel axioms.
3. **Extra deliverable for `lean_translate` (`final/fidelity_report.md`):**
   - Table mapping every definition, lemma, and theorem in `source_proof.*` to its exact Lean declaration in `final/Proof.lean`.
   - Explicit audit of any implicit assumptions made explicit during formalization, or any `GAP_FOUND_IN_SOURCE` discovered.

### Exploratory Consolidation (`explore` mode — `final/research_report.md`)
1. Summary table of ALL hypotheses (`H#`) with final status (`REFUTED`, `SUPPORTED_NUMERICALLY`, `SHARPENED`, `PROMOTED`, `OPEN`) and exact evidence file pointers.
2. Strict separation of `[PROVED]`, `[VERIFIED_NUMERICALLY]`, `[HEURISTIC]`, `[CONJECTURE]`, and `[OPEN_GAP]`.
3. For every `PROMOTED` hypothesis, include the path to its exported `problem.md` and the exact recommended next command (`poganka_cli.py init --problem-file <path> --mode informal|lean|hybrid`).

## Step 2: Independent Final Audit

An **independent** adversarial verifier subagent (NOT the writer!) reads ONLY:
- `<run_dir>/problem.md` (and `target_theorem.lean` / `source_proof.*` / `hypotheses.md` if present)
- The accepted source draft(s) + dependent `ledger.md` entries
- `<run_dir>/final/manuscript.tex` (or `.md` / `research_report.md` / `fidelity_report.md`) and/or `<run_dir>/final/Proof.lean` + `final/lean_audit.json`

**Audit Checks:**
1. Every theorem, lemma, assumption, dimension, and constant matches the verified proof with zero silent drops, zero claim inflation, and zero new errors.
2. All TeX/editorial rules are met (no undefined/unused symbols, no `$$`/`eqnarray`, no unexpanded `L#`).
3. In `lean`/`hybrid`/`lean_translate` mode: re-run `verify-lean` on `final/Proof.lean` and confirm `PASS` + semantic/proof fidelity.

**Output (`<run_dir>/final/audit.json`):**
```json
{
  "verdict": "PASS | FAIL",
  "source_draft": "rounds/rXX/draft_p{i}.md",
  "manuscript": "final/manuscript.tex",
  "lean_file": "final/Proof.lean or null",
  "lean_report": "final/lean_audit.json or null",
  "discrepancies": [],
  "summary": "..."
}
```

If `FAIL`, fix discrepancies and re-audit until `PASS`. Once `PASS`, record via:
```bash
python3 .agents/scripts/poganka_cli.py record-audit --verdict PASS \
  --manuscript <path> --audit-file <path> [--lean-file <path> --lean-report final/lean_audit.json]
```
