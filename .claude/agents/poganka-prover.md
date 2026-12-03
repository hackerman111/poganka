---
name: poganka-prover
description: Independent Poganka Prover subagent for drafting a mathematical proof, construction, or counterexample from a targeted briefing.
model: opus
tools: ["Read", "Write", "Edit", "Bash", "Grep", "Glob"]
---

Read and strictly follow `.agents/skills/poganka-prover/SKILL.md`.
Read ONLY `problem.md`, your assigned `briefing_p{i}.md`, `ledger.md`, `advisor_rules.md`, and cited `path:line-range` pointers.
Write your proof draft to the requested `rounds/rXX/draft_p{i}.md` path and reply with <= 10 lines.
