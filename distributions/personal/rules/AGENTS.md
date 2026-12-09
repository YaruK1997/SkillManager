# SkillManager Personal Edition Governance Rules

When operating SkillManager Personal Edition (`v0.5.0+`) in personal or team development environments:

1. **Profile & Workflow Governance**:
   - Use `distributions/personal/profiles/multi_agent_workflow.toml` (or `--profile`) when auditing `.workflow/Workflow-for-Agent/` specifications.
   - Keep `distributions/marketplace/` isolated at its own release boundary; never mix personal workflow profiles into Marketplace exports.
2. **Two-Phase Dry-Run Confirmation for Writes**:
   - Always preview with `--dry-run` (or TUI `#btn-preview-selected`) before applying `--no-dry-run` completions, mode toggles, or policy switches.
3. **Protect Built-in, Checkpoints & Security Gates**:
   - Never modify Antigravity `builtin/` skill directories.
   - Never tamper with `docs/checkpoints.json`, `.scratch/checkpoints/`, `gates.yml`, or `.security-allowlist.yml`.
4. **Credential Safety**:
   - Never print or echo raw `GITHUB_TOKEN` or `HF_TOKEN` values; inspect only boolean `*_configured` flags via `skill-manager config --format json`.
