---
name: skill-manager
description: >-
  Manage, scan, audit, and validate local AI agent skills across Claude Code,
  Antigravity, Codex/Copilot, and Cursor. Use when the user asks what skills
  are installed, wants to check SKILL.md structure or workflow dependencies,
  search remote skill hubs, toggle skill execution modes, or track/upgrade
  git-based skills.
---

# SkillManager

Invoke the bundled wrapper script `./scripts/sm.sh` from this skill directory with `--format json` so outputs are machine-readable and free of terminal color codes.

## Runtime Resolution (`sm.sh`)

`./scripts/sm.sh` automatically selects the best available engine:
1. Local installed `skill-manager` CLI.
2. `uvx --from skill-manager skill-manager` (when `uvx` is available and online).
3. Zero-dependency Python 3.9+ stdlib fallback (`scripts/fallback_cli.py`), supporting read-only `scan`, `audit`, `workflow-audit`, and `healthcheck` out of the box.

If a mutating or network subcommand runs under the fallback engine, `sm.sh` exits with code `10` and outputs JSON containing `"error": "FULL_ENGINE_REQUIRED"` plus `"install_hint": "uv tool install skill-manager"`. Present that hint to the user rather than retrying.

## Command Routing

### 1. Read-Only Commands (Safe to Run Directly)
- **Inventory local skills**: `./scripts/sm.sh scan --platform <all|antigravity|claude|codex|cursor|universal> --format json`
  - Tip: Prefer filtering by `--platform` or reading the `summary` and `skills[].{id,name,platform,execution_mode,path}` fields to keep context compact.
- **Audit a skill directory**: `./scripts/sm.sh audit --target <path> --format json`
- **Audit workspace workflow dependencies**: `./scripts/sm.sh workflow-audit --workflow <path> --format json`
- **Check runtime health**: `./scripts/sm.sh healthcheck --format json`
- **Preview completion diff (dry-run default)**: `./scripts/sm.sh complete --target <path> --format json`
- **List execution modes (full engine)**: `./scripts/sm.sh mode --format json`
- **Check Git version status (full engine, performs `git fetch`)**: `./scripts/sm.sh track status --target <path> --format json`
- **Search remote GitHub / HuggingFace hubs (full engine)**: `./scripts/sm.sh search "<query>" --format json`
- **Check config status (full engine)**: `./scripts/sm.sh config show --format json`

### 2. Mutating Commands (Require Preview + Explicit User Approval)
1. Run the read-only preview (`complete`, `workflow-audit`, `scan`, or `mode` list) first.
2. Present the exact diff, missing skeleton list, or affected skill count to the user.
3. Wait for explicit approval before invoking:
   - `./scripts/sm.sh complete --target <path> --no-dry-run --format json`
   - `./scripts/sm.sh workflow-audit --workflow <path> --auto-complete --no-dry-run --format json`
   - `./scripts/sm.sh mode <skill> --set <resident|on_demand> --format json`
   - `./scripts/sm.sh mode --policy <all_resident|all_on_demand|custom|restore_last> --format json`
   - `./scripts/sm.sh track upgrade --target <path> --format json` (never add `--force` unless explicitly requested)
   - `./scripts/sm.sh track rollback --target <path> [--ref <tag>] --format json`

### 3. Excluded Commands
- Never invoke `tui` from agent commands (interactive TTY only).

## Reference

See [commands.md](./references/commands.md) for full options, JSON schemas, and exit codes (`0–7`, `10`, `127`).
