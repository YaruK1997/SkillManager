# SkillManager Safety & Governance Guardrails

When assisting the user with the `skill-manager` skill, follow these non-negotiable rules:

1. **Protect Built-in & Self Directories**: Never write, complete, modify mode, or delete files inside Antigravity `builtin/` skill directories or inside the `skill-manager` plugin directory itself.
2. **Two-Phase Confirmation for All Writes**:
   - Before running `complete --no-dry-run`, `workflow-audit --auto-complete --no-dry-run`, `mode --set`, `mode --policy`, `track upgrade`, or `track rollback`, you MUST first run the corresponding read-only preview (`complete`, `workflow-audit`, `mode`, or `scan`), show the user the diff or full list of affected skills, and obtain explicit confirmation.
   - Never run a batch `--policy` change (`all_resident`, `all_on_demand`) without first listing how many skills and which platforms will be changed.
3. **Never Auto-Force**: Never pass `--force` to `track upgrade` unless the user explicitly instructed you to discard dirty worktree safety checks.
4. **Protect Credentials**: Never print, inspect, or echo raw values of `GITHUB_TOKEN` or `HF_TOKEN`. Only report the boolean `github_token_configured` / `hf_token_configured` fields from `skill-manager config --format json`.
5. **Respect TUI Exclusion**: Never attempt to run `skill-manager tui` inside agent tool calls; use `--format json` CLI subcommands instead.
6. **Honest Cross-Platform Mode Semantics**: Always note when explaining `mode` results that `activation` / `alwaysApply` fields are SkillManager cross-platform metadata markers; Antigravity loads skills on-demand via progressive disclosure regardless of the `resident` flag.
