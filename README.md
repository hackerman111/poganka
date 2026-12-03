# Poganka

Multi-agent proof-discovery, Lean 4 formalization, and open-ended research harness for **Antigravity**, **Claude Code**, and **OpenAI Codex CLI**, bundled with always-on epistemic rigor, workspace hygiene, and git discipline rules.

## What's Included

### 1. Multi-Agent Research & Proof Harness (`poganka`)
- **5 Modes:**
  - `informal` — Rigorous mathematical / algorithmic proof discovery in Markdown or publication-grade TeX.
  - `lean` — End-to-end formal proof discovery in Lean 4 with deterministic `verify-lean` gating (zero `sorry`/`admit`, standard kernel axioms only, exact theorem signature check).
  - `hybrid` — Informal proof discovery followed by Lean 4 formalization.
  - `lean_translate` — Translate an existing informal proof (`--proof-file`) into sorry-free Lean 4 with blueprint decomposition, deterministic compilation gate, Statement & Proof Fidelity Audit, and honest `GAP_FOUND_IN_SOURCE` reporting.
  - `explore` — Open-ended research without a fixed theorem statement upfront (`--topic` / `--seed-file`): falsification-first hypothesis probing, `record-hypothesis` ledger, and `promote-hypothesis` to export sharpened conjectures into formal runs.
- **Hard Invariants Enforced by Lifecycle Hooks (`.agents/hooks/`):**
  - Pointer-only context delegation (`token-guard`), call-budget enforcement (`budget-guard`), independent per-prover briefings (`prover-guard`), isolated lemma ledger promotion (`ledger-guard`), and Dual Adversarial Verification + Final Audit gating (`stop_gate`).
- **Multi-Runtime Support:**
  - Antigravity (`.agents/skills/`, `.agents/rules/`, `.agents/hooks.json`)
  - Claude Code (`.claude/skills/`, `.claude/agents/`, `.claude/settings.json`, `CLAUDE.md`)
  - OpenAI Codex CLI (`.codex/agents/`, `.codex/hooks.json`, `AGENTS.md`)

### 2. Always-On Discipline & Hygiene Skills
- **Always-On Core Rules** (`AGENTS.md`, `CLAUDE.md`, `.agents/rules/poganka-core.md`): loaded automatically on every session.
- **`agent-rigor`** (`.agents/skills/agent-rigor/SKILL.md`):
  - *Cardinal Sins:* prohibits claim inflation (numerical ≠ proved, local ≠ global, conditional ≠ unconditional), silent hypothesis weakening, hand-waving ("clearly"/"routine"), unverified citations/numbers, and hidden failures/`sorry`.
  - *Effective Execution Playbook:* mandatory epistemic tags (`[VERIFIED_LEAN]`, `[PROVED]`, `[VERIFIED_NUMERICALLY]`, `[HEURISTIC]`, `[CONJECTURE]`, `[OPEN_GAP]`), falsification-first workflow, verification-before-claim, token efficiency.
- **`workspace-hygiene`** (`.agents/skills/workspace-hygiene/SKILL.md`):
  - *Project & Experiment Organization:* clean repo root, self-contained dated experiment folders `experiments/<YYYY-MM-DD>_<slug>/{README.md,config.*,scripts/,outputs/,plots/}` + `experiments/INDEX.md`, `scratch/`, `docs/{plans,notes,tex,archive}/`.
  - *Git History Hygiene:* atomic single-purpose commits, Conventional+Evidence messages (`Why` + `Verified`), branch discipline, strict pre-commit staging checklist, experiment commit-SHA traceability.

## Quick Install into Any Repository

```bash
./install.sh /path/to/your-project
# Or overwrite existing AGENTS.md / CLAUDE.md:
./install.sh --force /path/to/your-project
```

Add `poganka_runs/` and `scratch/` to your target repository's `.gitignore` (plus `.agents/`, `.claude/`, `.codex/` if you want to keep agent configs local).

## CLI Quick Reference

```bash
# 1. Strict proof discovery (informal | lean | hybrid)
python3 .agents/scripts/poganka_cli.py init \
  --problem-file problem.md --mode informal --max-calls 120 --max-rounds 8

# 2. Translate an existing proof into Lean 4 and verify it
python3 .agents/scripts/poganka_cli.py init \
  --mode lean_translate --proof-file my_proof.tex \
  [--lean-project ./lean_proj] [--theorem-file target.lean] [--theorem-name main_thm]

# 3. Open-ended exploration (no strict statement upfront)
python3 .agents/scripts/poganka_cli.py init \
  --mode explore --topic "Conditioning of anisotropic WLS under vanishing bandwidth"

# Track & promote exploratory hypotheses
python3 .agents/scripts/poganka_cli.py record-hypothesis \
  --id H1 --statement "..." --status SHARPENED --evidence rounds/r01/scripts/probe_p1.py
python3 .agents/scripts/poganka_cli.py promote-hypothesis --id H1 --out promoted_h1.md

# Verify a Lean 4 file directly
python3 .agents/scripts/poganka_cli.py verify-lean --file Proof.lean --out lean_audit.json

# Check run status / close run
python3 .agents/scripts/poganka_cli.py status
python3 .agents/scripts/poganka_cli.py close --status done
```

## Running Tests

Requires Python 3.11+ and `pytest`:

```bash
pytest -v
```
