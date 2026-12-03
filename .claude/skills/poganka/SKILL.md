---
name: poganka
description: >-
  Use when solving an open mathematical, theoretical CS, numerical optimization,
  or Lean 4 formal proof problem, translating an existing proof into Lean 4 and
  verifying it, or conducting open-ended exploratory research without a fixed
  problem statement upfront.
---

# Poganka Orchestrator

Multi-agent proof-discovery, Lean 4 formalization, and open-ended research harness adapted for Antigravity, Codex CLI, and Claude Code with pointer-only context slicing, tiered subagent models, optional Python/SymPy/numerical checks, and Lean 4 formal verification.

**REQUIRED BACKGROUND:** Follow `agent-rigor` (epistemic calibration & zero claim inflation) and `workspace-hygiene` (directory & git discipline) in every run.

## Hard Invariants (Enforced by `.agents/hooks.json` & `poganka_cli.py`)

1. **No mathematical opinions (strict modes):** In `informal`, `lean`, `hybrid`, and `lean_translate`, the Orchestrator and Process Advisor NEVER perform derivations, speculate on which bound/answer is true, or recommend a specific proof technique.
2. **Pointer-only delegation:** Never paste long drafts, literature, or logs into subagent prompts (hard-blocked above `max_prompt_chars`, default 3500 chars). Pass file paths and `path:line-range` pointers.
3. **Independent briefings & early diversity:** Every Prover MUST receive its own `rounds/rXX/briefing_p{i}.md` written by an independent Summarizer. During early rounds, do **NOT** tell independent provers which approach is currently favored.
4. **Explicit Approach Family Registry (`families.md`):** Group approaches by underlying mathematical mechanism (not superficial notation). If multiple approaches reduce to the same missing lemma or linear operator, treat them as ONE family and redirect slots to underexplored formulations. Mark stalled routes `BLOCKED` (`poganka_cli.py block-family`) and reopen (`reopen-family`) ONLY with a materially new invariant, construction, estimate, or mechanism.
5. **Dual Adversarial Consensus (+ Lean Gate in `lean`/`hybrid`/`lean_translate`):** A draft is accepted ONLY when both its Individual Verifier (`verdict_ind_p{i}.json`) AND the Cross-Draft Verifier (`verdict_cross.json`) return `PASS`. In `lean`, `lean_translate`, and `hybrid` (final), `PASS` also requires a clean `poganka_cli.py verify-lean` report (zero `sorry`/`admit`/custom axioms, exact theorem signature match).
6. **Isolated Ledger Promotion:** Never edit `ledger.md` directly (blocked by hook). Promote only via `poganka_cli.py promote-lemma` (requires isolated `PASS` verification, plus clean Lean report in `lean`/`lean_translate`) or `record-dead-end`.
7. **Public Search Integrity:** Use web search ONLY for standard definitions, named background theorems, and Mathlib APIs—never to search for solutions to the exact benchmark/conjecture or to claim it is open.

## Modes

- `informal` (default): Rigorous mathematical / algorithmic proof in Markdown or TeX from `--problem-file`.
- `lean`: Formal proof in Lean 4 (`rounds/rXX/draft_p{i}.lean` + `final/Proof.lean`). Every `PASS` verdict, lemma promotion, and final audit requires a `PASS` report from `poganka_cli.py verify-lean`.
- `hybrid`: Informal proof discovery + Lean 4 formalization (`final/manuscript.tex` + `final/Proof.lean`). Intermediate informal rounds may pass `--allow-informal` to `record-verdict`, but final consensus and final audit require a clean `verify-lean` report.
- `lean_translate`: **Translate an existing informal proof into Lean 4 and verify it.** Initialized with `--proof-file <path>` (`.md`/`.tex`, plus optional `--theorem-file` / `--theorem-name` / `--lean-project`). Decomposes the source proof into a Mathlib blueprint, formalizes faithfully without weakening hypotheses, runs the deterministic Lean Gate + Statement & Proof Fidelity Audit, and reports any genuine source gaps honestly as `GAP_FOUND_IN_SOURCE`.
- `explore`: **Open-ended research without a strict problem statement upfront.** Initialized with `--topic "..."` and/or `--seed-file <path>` (`--problem-file` optional). Runs falsification-first hypothesis cycles (`record-hypothesis`), numerical/symbolic probes, and adversarial audits against claim inflation. Surviving sharpened conjectures can be exported via `promote-hypothesis --id H1 --out <path>` to launch a strict `informal`/`lean`/`hybrid` run. Closes cleanly after `final/research_report.md` passes Final Audit.

## Model Tiering & Multi-Runtime Mapping (Token Optimization)

| Subagent Role | Antigravity (`invoke_subagent`) | Codex CLI (`.codex/agents/`) | Claude Code (`Agent` / `.claude/agents/`) | Skill to Read |
| :--- | :--- | :--- | :--- | :--- |
| Literature Reviewer / Blueprint | `TypeName: self`, `Model: flash` | `poganka-curator` (light) | `poganka-curator` (`haiku`) | `.agents/skills/poganka-curator/SKILL.md` |
| Independent Summarizer | `TypeName: self`, `Model: flash` | `poganka-curator` (light) | `poganka-curator` (`haiku`) | `.agents/skills/poganka-curator/SKILL.md` |
| Parallel Prover / Formalizer / Explorer (`p1..pk`) | `TypeName: self`, `Model: inherit`/`pro` | `poganka-prover` (strong) | `poganka-prover` (`opus`) | `.agents/skills/poganka-prover/SKILL.md` |
| Individual Adversarial Verifier | `TypeName: self`, `Model: inherit`/`pro` | `poganka-verifier` (strong) | `poganka-verifier` (`opus`) | `.agents/skills/poganka-verifier/SKILL.md` |
| Cross-Draft Adversarial Verifier | `TypeName: self`, `Model: inherit`/`pro` | `poganka-verifier` (strong) | `poganka-verifier` (`opus`) | `.agents/skills/poganka-verifier/SKILL.md` |
| Lemma Extractor / Process Advisor | `TypeName: self`, `Model: flash` | `poganka-curator` (light) | `poganka-curator` (`haiku`) | `.agents/skills/poganka-curator/SKILL.md` |
| Isolated Lemma Re-Verifier | `TypeName: self`, `Model: inherit` | `poganka-verifier` (strong) | `poganka-verifier` (`opus`) | `.agents/skills/poganka-verifier/SKILL.md` |
| Consolidator & Final Auditor | `TypeName: self`, `Model: inherit`/`pro` | `poganka-consolidator` (strong) | `poganka-consolidator` (`opus`) | `.agents/skills/poganka-consolidator/SKILL.md` |

## Round Lifecycle Workflow

All state commands use `python3 .agents/scripts/poganka_cli.py --runtime <antigravity|codex|claude>`.

### Phase 0: Initialize
Choose the `init` invocation matching the mode:
```bash
# Strict proof discovery (informal | lean | hybrid)
python3 .agents/scripts/poganka_cli.py init \
  --problem-file <path> --mode informal|lean|hybrid \
  [--lean-project <dir>] [--theorem-file <path>] [--theorem-name <name>] \
  --max-calls 120 --max-rounds 8

# Existing proof -> Lean 4 translation & verification
python3 .agents/scripts/poganka_cli.py init \
  --mode lean_translate --proof-file <path> \
  [--lean-project <dir>] [--theorem-file <path>] [--theorem-name <name>] \
  --max-calls 120 --max-rounds 8

# Open-ended exploration (no strict statement upfront)
python3 .agents/scripts/poganka_cli.py init \
  --mode explore --topic "<question or research direction>" \
  [--seed-file <path>] --max-calls 80 --max-rounds 6
```
Then run `set-phase lit_review` and spawn a **Literature Reviewer** (`Model: "flash"`) to populate `literature.md` (and `blueprint.md` in `lean_translate` mode with lemma dependency DAG + Mathlib declarations).

### Phase 1: Start Round & Independent Briefings
1. Run `python3 .agents/scripts/poganka_cli.py start-round --provers 3`.
2. Partition slots across genuinely diverse approach families (or distinct lemma decomposition / formalization strategies in `lean_translate`, or distinct hypotheses / falsification probes in `explore`). Register families with `register-family --id F1 --mechanism "..."`.
3. Spawn `k` independent **Summarizers** in parallel (`Model: "flash"`). Each writes `rounds/rXX/briefing_p{i}.md` (<=700 words) with file pointers—without revealing a "favored" approach in early rounds.

### Phase 2: Parallel Proving / Formalizing / Exploring
1. Run `python3 .agents/scripts/poganka_cli.py set-phase proving`.
2. Spawn `k` independent **Provers** in parallel (`Model: "inherit"`). Give each ONLY:
   - Role: `Prover p{i}`
   - Skill path: `.agents/skills/poganka-prover/SKILL.md`
   - Pointers: `problem.md`, its own `rounds/rXX/briefing_p{i}.md`, `ledger.md`, `advisor_rules.md`, `literature.md` (plus `source_proof.*` + `blueprint.md` in `lean_translate`, `target_theorem.lean` if present, or `hypotheses.md` in `explore`)
   - Output target: `rounds/rXX/draft_p{i}.md` (and `rounds/rXX/draft_p{i}.lean` in `lean`/`hybrid`/`lean_translate`, plus scripts in `rounds/rXX/scripts/`).
3. Record each attempt via `poganka_cli.py record-attempt --family F{m} ...` (and in `explore`, update hypotheses via `record-hypothesis`).

### Phase 3: Dual Adversarial Verification
1. **Individual Verification:** `set-phase verifying_individual`. Spawn `k` **Individual Verifiers** in parallel.
   - In `lean`/`hybrid`/`lean_translate`, each verifier MUST run `poganka_cli.py verify-lean --file rounds/rXX/draft_p{i}.lean --out rounds/rXX/lean_p{i}.json` AND perform semantic/statement-fidelity audit (plus proof-fidelity audit against `source_proof.*` in `lean_translate`).
   - In `explore`, verifiers audit epistemic calibration (zero claim inflation), reproduce numerical/counterexample scripts, and test edge cases.
   - Record each verdict via `record-verdict --kind individual [--lean-report rounds/rXX/lean_p{i}.json]`.
2. **Cross-Draft Verification:** `set-phase verifying_cross`. Spawn 1 **Cross-Draft Verifier** receiving paths to ALL `draft_p*.md` (and `.lean`/`.json` reports) and `verdict_ind_p*.json`. Record each with `--kind cross`.

### Phase 4: Cross-Round Curation & Process Adaptation
1. `set-phase curating`:
   - Salvage valid self-contained lemmas via **Lemma Auditor** (`flash` extract -> `inherit` isolated re-verification -> `promote-lemma`).
   - Record verified counterexamples via `record-dead-end` and stalled routes via `block-family`.
   - In `explore`: update `hypotheses.md` via `record-hypothesis`; if a conjecture is sharp and ready for formal proof, export it via `promote-hypothesis --id H# --out <path>`.
2. `set-phase advising`: Spawn **Process Advisor** (`Model: "flash"`) to update `advisor_rules.md` + slot allocation.
3. Check `poganka_cli.py status`. Continue rounds until Dual Consensus (or sufficient exploratory resolution in `explore`), or consolidate honestly when budget is exhausted.

### Phase 5: Consolidation, Final Audit & Close
1. Run `set-phase consolidating` and spawn **Consolidator** (`.agents/skills/poganka-consolidator/SKILL.md`):
   - `informal`/`hybrid`: `final/manuscript.tex` (or `.md`)
   - `lean`/`hybrid`: `final/Proof.lean` + `final/lean_audit.json`
   - `lean_translate`: `final/Proof.lean` + `final/lean_audit.json` + `final/fidelity_report.md`
   - `explore`: `final/research_report.md` (strictly tagged epistemic table + promoted `problem.md` pointers)
2. Run an independent **Final Auditor** (`final/audit.json`).
3. Record audit and close:
   ```bash
   python3 .agents/scripts/poganka_cli.py record-audit --verdict PASS \
     --manuscript <path> --audit-file <path> [--lean-file <path> --lean-report final/lean_audit.json]
   python3 .agents/scripts/poganka_cli.py close --status done
   ```

## Subagent Prompt Template (Keep <= 1500 chars)

```text
Read `.agents/skills/<role-skill>/SKILL.md` first and follow it strictly.
Run directory: <abs_run_dir>
Mode: <informal|lean|hybrid|lean_translate|explore>
Direction / Family: <1-2 sentences + family ID>
Required inputs (read selectively):
- <abs_run_dir>/problem.md
- <abs_run_dir>/rounds/rXX/briefing_p1.md
- <abs_run_dir>/ledger.md
- <abs_run_dir>/advisor_rules.md
Write output to: <abs_output_path>
Reply to Orchestrator with ONLY a <=10-line summary + output file path.
```
