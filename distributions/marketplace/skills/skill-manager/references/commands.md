# SkillManager CLI Reference

## Exit Codes

| Code | Meaning | Typical Cause |
| :--- | :--- | :--- |
| `0` | Success | Command completed cleanly |
| `1` | Operation Failed | Mode toggle or policy write failed, or `tui` extra missing |
| `2` | Validation / Path Error | Invalid flag/platform/policy, or target path/skill not found |
| `3` | Index Schema Error | Explicitly provided `index.md` cannot be parsed |
| `4` | Remote Search Error | GitHub/HuggingFace API error or rate limit exceeded |
| `5` | Permission Denied | Target directory or file lacks read/write permissions (`ACCESS_DENIED` / `WRITE_PERMISSION_DENIED`) |
| `6` | Dirty Worktree | Uncommitted Git changes block `track upgrade` without `--force` |
| `7` | Git / Network Error | Untracked repo, invalid Git ref, or 15s `git fetch` timeout |
| `10` | `FULL_ENGINE_REQUIRED` | Command requires full `skill-manager` engine when running under `fallback_stdlib` |
| `127` | Runtime Missing | Neither `skill-manager`, `uvx`, nor `python3 >= 3.9` is available (`PYTHON_VERSION_UNSUPPORTED`) |

## Key Options & JSON Contracts

### `healthcheck --format json`
```json
{
  "status": "healthy",
  "code": 200,
  "version": "0.4.0",
  "python": "3.14.7",
  "engine": "fallback_stdlib"
}
```
(`"engine"` is present when executed via `fallback_cli.py`.)

### `scan [-p|--platform all|antigravity|claude|codex|cursor|universal] [--path <dir>] [-d|--depth 1..5] -f json`
- Searches platform global directories plus workspace `.agents/`, `.agent/`, `_agents/`, `_agent/` roots (up to 10 levels toward nearest `.git`).
- Deduplicates by resolved absolute path and guards against circular symlinks.

### `audit -t|--target <dir> [-i|--index <index.md>] -f json`
- When `--index` is omitted, checks `<target>/../index.md` then `<target>/../../index.md`, falling back safely to default sections (`When to Use`, `Instructions`) if absent or unparseable.
- Returns `{is_compliant, missing_fields, missing_sections, missing_dirs, diff_content}`.

### `workflow-audit [-w|--workflow <file>] [-p|--platform ...] [-a|--auto-complete] [--dry-run|--no-dry-run] -f json`
- Without `--workflow`, checks `./workflow.md`, `./WORKFLOW.md`, `./.agents/workflow.md`, `./docs/workflow.md`.
- Under fallback stdlib mode, read-only `workflow-audit` runs cleanly; passing `--auto-complete` returns exit code `10`.

### `mode [<skill>] [--set resident|on_demand] [--policy all_resident|all_on_demand|custom|restore_last] [-p|--platform ...] -f json`
- `restore_last` is accepted as an alias for `custom` (restoring the pre-policy snapshot).
- Outputs include `"platform_semantics_note"` explaining that `activation`/`alwaysApply` are cross-platform markers while Antigravity loads skills on-demand.

### Fallback Exit Code `10` Payload
```json
{
  "error": "FULL_ENGINE_REQUIRED",
  "command": "track",
  "install_hint": "uv tool install skill-manager",
  "engine": "fallback_stdlib"
}
```
