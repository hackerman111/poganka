---
name: workspace-hygiene
description: >-
  Use whenever creating files, running experiments, organizing research notes,
  or making git commits and branches, to prevent directory clutter, keep
  experiments systematically structured, and maintain a clean, useful git
  history.
---

# Workspace Hygiene: Project Organization & Git Discipline

**Core Principle:** Every file has one canonical home, every experiment is self-contained and indexed, and every git commit tells a clear, atomic story. Never dump scripts, plots, outputs, or drafts into the repo root or a single shared folder.

---

## Part I: Project & Experiment Organization

### Canonical Directory Map

| Path | What Belongs Here | What Does NOT Belong Here |
| :--- | :--- | :--- |
| Repo root (`/`) | Project config (`pyproject.toml`, `.gitignore`), `README.md`, `AGENTS.md`, `CLAUDE.md` | Ad-hoc scripts, plots, `.json`/`.npz` dumps, temporary notes |
| `experiments/<YYYY-MM-DD>_<slug>/` | One self-contained folder per experiment (see layout below) | Mixing multiple unrelated experiments in one folder |
| `experiments/INDEX.md` | One-line-per-experiment registry (date, slug, commit, status, key finding, path) | Full logs or raw data |
| `poganka_runs/<run_id>/` | Automated Poganka multi-agent proof/formalization/exploration runs | Manual scripts or production library code |
| `docs/plans/` | Approved design docs & implementation plans (`YYYY-MM-DD-<topic>.md`) | Raw experiment outputs |
| `docs/notes/` | Structured technical/math notes (`<topic>.md`) | One-off scratch calculations |
| `docs/tex/` | LaTeX manuscripts & reports (build junk ignored by `.gitignore`) | Compiled `.aux`/`.log`/`.fls`/`.synctex.gz` in git |
| `docs/archive/` | Superseded notes/drafts kept for reference | Active working files |
| `scratch/` | Disposable one-off probes/checks (gitignored; promote or delete when done) | Anything needed for reproducibility |
| `<package>/` (e.g. `ADP/`) & `tests/` | Production/library code and deterministic automated tests | Experiment driver scripts or benchmark dumps |

### Mandatory Experiment Folder Layout

Never put experiment scripts, configs, and outputs loose in one folder. Every experiment gets its own dated folder:

```text
experiments/
  INDEX.md
  2026-12-04_anisotropic-ridge-ablation/
    README.md          # Goal, exact command to reproduce, git commit hash, key findings (with epistemic tags)
    config.yaml        # (or config.json) exact hyperparameters & seeds
    scripts/           # Self-contained runner & analysis scripts
    outputs/           # Raw metrics/JSON/NPZ (heavy binaries gitignored; small summary CSV/JSON ok)
    plots/             # Generated figures (only keep figures referenced in README/paper)
```

### Naming & Lifecycle Rules
1. **ISO dates + kebab-case slugs:** `YYYY-MM-DD_short-descriptive-slug`. Never use `test2.py`, `final_v3_new.tex`, or `misc/`.
2. **Update `experiments/INDEX.md` on every experiment:** Add/update the row with `Date | Slug | Git SHA | Status | Key Result (calibrated) | Path`.
3. **Promote or delete `scratch/`:** If a scratch probe reveals a bug, counterexample, or reusable check, promote it to `tests/` or `experiments/<date>_<slug>/`; otherwise delete it.
4. **Never leave stray build artifacts:** Clean or ignore LaTeX aux files, `__pycache__`, `.pytest_cache`, and temporary `.npz`/`.pkl` files.

---

## Part II: Git History & Commit Hygiene

A useful git history lets you `git log --oneline` or `git bisect` months later and immediately understand *what* changed, *why*, and *how it was verified*.

### 1. Atomic, Single-Purpose Commits
- **One logical change = one commit.** Never bundle a library bugfix, a refactor, and an experiment run into one commit.
- If you touched multiple unrelated areas, stage selectively (`git add -p` or explicit file paths) into separate commits.

### 2. Commit Message Format (Conventional + Evidence)
```text
<type>(<scope>): <imperative summary, <= 72 chars>

Why: <1-2 sentences on motivation or root cause>
Verified: <exact test/check command or experiment ID>
```
- **Allowed `<type>`:** `feat`, `fix`, `proof`, `exp`, `refactor`, `test`, `docs`, `chore`.
- **Forbidden messages:** `wip`, `fix`, `update`, `changes`, `misc`, `tmp`, `asdf`, `minor`.

### 3. Branching Discipline
- Keep `main` clean, tested, and reproducible.
- Use short-lived branches for features (`feat/<slug>`), fixes (`fix/<slug>`), proofs (`proof/<slug>`), and experiments (`exp/<YYYY-MM-DD>-<slug>`).
- Before merging an exploratory branch, squash/reword noisy intermediate commits so `main` keeps only meaningful milestones.

### 4. Pre-Commit Staging Checklist (Mandatory)
Before EVERY `git commit`:
1. Run `git status -s` and `git diff --cached --stat` — **never** run blind `git add -A` or `git add .`.
2. Confirm NO `scratch/`, NO `poganka_runs/`, NO secrets/`.env`, NO heavy binary outputs (`.npz`, `.pt`, `.pkl`, large `.csv`), and NO LaTeX build junk (`.aux`, `.log`, `.fls`, `.fdb_latexmk`, `.synctex.gz`) are staged.
3. Confirm relevant tests/checks pass on the staged state.

### 5. Experiment Traceability
- Commit lightweight experiment definitions (`README.md`, `config.*`, `scripts/`, `experiments/INDEX.md`) so any result can be reproduced.
- Record `git rev-parse --short HEAD` (and dirty/clean status) inside every experiment's `README.md` or output metadata JSON.

---

## Red Flags — STOP Before Writing or Committing
- Creating a `.py`, `.png`, `.json`, or `.md` experiment file directly in the repo root.
- Putting a second experiment's files into an existing experiment folder.
- Running `git add -A && git commit -m "update"`.
- Committing raw `.npz`/`.pdf`/`.aux` dumps instead of lightweight scripts + configs + summary.
