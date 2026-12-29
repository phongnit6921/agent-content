---
name: codex-antigravity-workflow
description: Coordinate coding work in this repository with Codex planning and reviewing, and Antigravity implementing the plan. Use for code changes delegated to Antigravity.
---

# Codex and Antigravity workflow

## Planning and review role

1. Inspect the relevant code and existing changes. Define a scoped plan with acceptance criteria and test commands.
2. Save the plan as UTF-8 and invoke `scripts/invoke-antigravity.ps1 -PlanPath <path>` from the repository. The script pins Gemini Helium (Medium).
3. Inspect the actual file changes and run relevant checks. Review against the acceptance criteria and report any remaining issues. Send a focused follow-up plan if fixes are needed.

## Antigravity implementation role

1. Follow the supplied plan and repository instructions. Preserve existing user changes.
2. Edit only files needed for the task. Avoid reading or changing secrets and credential files.
3. Run relevant tests when permissions allow. Report changed files, test results and blockers.
4. Do not commit, push or deploy without explicit authorization.
