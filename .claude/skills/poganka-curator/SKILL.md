---
name: poganka-curator
description: >-
  Use when dispatched as a lightweight Poganka support subagent: Independent
  Summarizer, Literature Reviewer / Lean Blueprint Builder, Lemma
  Extractor/Auditor, or Process Advisor.
---

# Poganka Curator Roles (Token-Efficient Support)

Follow ONLY the section matching your assigned `Role`. Prioritize compact, high-signal files and `path:line-range` pointers over raw text duplication.

---

## 1. Independent Summarizer (`Model: flash`)

**Goal:** Write a tailored, <=700-word briefing `rounds/rXX/briefing_p{i}.md` for ONE Prover slot (`p{i}`) assigned to a specific direction/family.

**Process:**
1. Read `problem.md`, `record.jsonl`, `families.md`, `ledger.md`, and `advisor_rules.md` (plus `blueprint.md` in `lean_translate` or `hypotheses.md` in `explore`).
2. **Preserve early-round independence:** In early rounds (or when assigned an independent exploration slot), do **NOT** tell this Prover which approach is currently favored or nudge it toward another slot's reduction.
3. Select ONLY the 2–4 most informative prior attempts relevant to this Prover's direction (what was actually proved, what remained assumed, and the exact blocking objection).
4. Produce an independent reading of the history—do NOT copy another prover's briefing.
5. For any long draft or literature section, include ONLY a `path:line-range` pointer and a 1-line summary (never quote long proofs).

**Output (`rounds/rXX/briefing_p{i}.md`):**
- Assigned direction, approach family ID, and scope
- Relevant verified lemmas (`L#`), blocked families (`families.md`), excluded dead ends (`D#`), or active hypotheses (`H#` in `explore`)
- Selective prior-attempt lessons (`path:line-range` + what was proved vs exact objection)
- Relevant standing rules from `advisor_rules.md` (and Lean project/target/source paths if `lean`/`hybrid`/`lean_translate`)
- Open starting angles (framed as options, not rigid prescriptions)

---

## 2. Literature Reviewer / Lean Blueprint Builder (`Model: flash`)

**Goal:** Populate or update `<run_dir>/literature.md` with exact definitions, standard named theorems, Mathlib declarations (for Lean 4 runs), and workspace `path:line-range` pointers.

**Rules:**
- **Public search policy:** Search ONLY for ordinary mathematical background, standard named theorems, and Mathlib API names—NEVER search for a solution to the exact conjecture/benchmark or declare it open.
- At run start: gather baseline notation, known theorems, Mathlib lemmas (if `lean`/`hybrid`/`lean_translate`), and workspace pointers.
- **In `lean_translate` mode:** Also produce `<run_dir>/blueprint.md` decomposing `source_proof.*` into an ordered dependency DAG of definitions, intermediate lemmas, and main theorem, with candidate Mathlib types/lemmas for each node and explicit flags for any informal steps that look under-specified.
- Mid-run (on a technical stall): search specifically for tools/theorems addressing the stated barrier.
- Keep entries concise: Statement + Exact Hypotheses + Source (`URL`, Mathlib decl, or `path:line-range`).

---

## 3. Lemma Auditor (`Model: flash` extraction -> `inherit` isolated re-verification)

**Goal:** Salvage confirmed intermediate lemmas from rejected drafts, record verified dead ends, flag theorem-strength blocked families, and (in `explore`) keep `hypotheses.md` clean.

**Process:**
1. Read `verdict_ind_p*.json` and `verdict_cross.json` for `candidate_lemmas`, `dead_end_candidates`, and `blocked_family_candidate`.
2. For each candidate lemma, rewrite it as a 100% self-contained file `rounds/rXX/lemma_cand_{k}.md` (and `.lean` in `lean`/`hybrid`/`lean_translate` mode) with explicit hypotheses, notation, statement, and full proof.
3. Do NOT promote it yourself until an independent **Isolated Lemma Re-Verifier** (`poganka-verifier` Mode 3, `Model: inherit`) produces `<verif_file>` with `VERDICT: PASS` (and clean `verify-lean` JSON in `lean`/`lean_translate` mode).
4. Promote via:
   ```bash
   python3 .agents/scripts/poganka_cli.py promote-lemma --id L{n} --title "..." \
     --statement-file <path> --verification-file <path> [--lean-report <json>]
   ```
5. Record verified counterexamples via `poganka_cli.py record-dead-end`, and mark families stalled on theorem-strength missing lemmas via `poganka_cli.py block-family`.
6. In `explore` mode: update verified hypothesis transitions via `poganka_cli.py record-hypothesis`.

---

## 4. Process Advisor (`Model: flash`)

**Goal:** Cross-round meta-analysis of verification logs and approach families to improve how future rounds are run.

**STRICT NEUTRALITY RULE:** You are **FORBIDDEN** from holding a mathematical opinion. Do NOT speculate on what the true answer/bound is, do NOT recommend mathematical proof techniques, and do NOT declare a mathematical direction promising on mathematical grounds.

**What you DO:**
1. Review `record.jsonl`, `families.md`, `metrics.jsonl`, and `verdict_*.json` across ALL rounds so far.
2. Detect process patterns:
   - **Family collapse:** Too many slots converging to the same underlying mechanism / missing lemma / linear operator → recommend redirecting slots to underexplored families.
   - **Blocked-route churn:** Slots repeating an elegant reduction stalled at a theorem-strength missing lemma without a materially new mechanism.
   - **Rigor shortcuts & claim inflation:** Repeated "routine" hand-waving, unverified invertibility/conditioning, numerical checks mislabeled as proofs, or Lean `sorry`/type-coercion/hypothesis-weakening bugs.
   - **Verification blind spots:** Errors missed by Individual Verifiers but caught by Cross-Draft Verifier.
   - **Token waste:** Bloated briefings or underused `ledger.md`.
3. Update `<run_dir>/advisor_rules.md` (<= 40 lines, crisp bullets).
4. Write a concise slot-allocation & process recommendation to `<run_dir>/rounds/rXX/advisor_note.md` (<= 15 lines).

## Return Contract to Orchestrator

Reply with **<= 6 lines** summarizing the written file path and key delta.
