#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="distributions/marketplace"
OUTPUT_DIR=""
SYNC_BRANCH=""
DRY_RUN=0

usage() {
    cat <<'EOF'
Usage: export_marketplace.sh [--source <dir>] [--output <dir>] [--sync-branch <branch>] [--dry-run]
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --source)
            if [ $# -lt 2 ] || [ -z "${2:-}" ] || [ "${2#-}" != "$2" ]; then
                printf '%s\n' "EXPORT_VALIDATION_FAILED: --source requires a non-empty directory path." >&2
                exit 2
            fi
            SOURCE_DIR="$2"
            shift 2
            ;;
        --output)
            if [ $# -lt 2 ] || [ -z "${2:-}" ] || [ "${2#-}" != "$2" ]; then
                printf '%s\n' "EXPORT_VALIDATION_FAILED: --output requires a non-empty directory path." >&2
                exit 2
            fi
            OUTPUT_DIR="$2"
            shift 2
            ;;
        --sync-branch)
            if [ $# -lt 2 ] || [ -z "${2:-}" ] || [ "${2#-}" != "$2" ]; then
                printf '%s\n' "EXPORT_VALIDATION_FAILED: --sync-branch requires a non-empty branch name." >&2
                exit 2
            fi
            SYNC_BRANCH="$2"
            shift 2
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            printf '%s\n' "EXPORT_VALIDATION_FAILED: Unknown argument '$1'." >&2
            exit 2
            ;;
    esac
done

if [ -z "$OUTPUT_DIR" ] && [ -z "$SYNC_BRANCH" ]; then
    printf '%s\n' "EXPORT_VALIDATION_FAILED: Must specify --output <dir> or --sync-branch <branch>." >&2
    exit 2
fi

if [ ! -d "$SOURCE_DIR" ]; then
    printf '%s\n' "EXPORT_VALIDATION_FAILED: Source directory not found: $SOURCE_DIR" >&2
    exit 2
fi

TMP_WORK=$(mktemp -d)
cleanup() {
    rm -rf "$TMP_WORK"
}
trap cleanup EXIT INT TERM

TMP_STAGE="$TMP_WORK/stage"
mkdir -p "$TMP_STAGE"

# Step 1 & 2: Pre-copy source validation + whitelist clean copy + post-copy verification
python3 -B - "$SOURCE_DIR" "$TMP_STAGE" <<'PY'
import ast
import json
import os
import shutil
import sys
from pathlib import Path

source_dir = Path(sys.argv[1])
stage_dir = Path(sys.argv[2])

REQUIRED_FILES = [
    "plugin.json",
    "README.md",
    "LICENSE",
    "assets/logo.svg",
    "rules/AGENTS.md",
    "skills/skill-manager/SKILL.md",
    "skills/skill-manager/references/commands.md",
    "skills/skill-manager/scripts/sm.sh",
    "skills/skill-manager/scripts/fallback_cli.py",
]

FORBIDDEN_NAMES = {
    "Workflow-for-Agent",
    "docs",
    "tools",
    "tests",
    "src",
    ".env",
    ".scratch",
    ".worktrees",
    "pyproject.toml",
    ".git",
    ".venv",
}

WHITELIST_ITEMS = ("plugin.json", "README.md", "LICENSE", "assets", "rules", "skills")

ALLOWED_PLUGIN_KEYS = {
    "name",
    "displayName",
    "version",
    "description",
    "logo",
    "suggestedPrompts",
    "author",
    "homepage",
    "repository",
    "disabled",
}

def fail(msg: str) -> None:
    sys.stderr.write(f"EXPORT_VALIDATION_FAILED: {msg}\n")
    sys.exit(2)

resolved_source = source_dir.resolve()

# 1. Pre-copy source scan: forbidden files and symlink escape check
for root, dirs, files in os.walk(source_dir, followlinks=False):
    root_path = Path(root)
    for name in list(dirs) + list(files):
        entry = root_path / name
        if name in FORBIDDEN_NAMES:
            fail(f"Forbidden artifact detected in source: {entry}")
        if entry.is_symlink():
            try:
                target_resolved = entry.resolve(strict=True)
            except OSError:
                fail(f"Broken or unreadable symlink in source: {entry}")
            if not target_resolved.is_relative_to(resolved_source):
                fail(f"Symlink escapes source boundary: {entry} -> {target_resolved}")

# 2. Check all 9 required files exist in source
for rel in REQUIRED_FILES:
    fpath = source_dir / rel
    if not fpath.is_file():
        fail(f"Missing required file in source: {rel}")

# 3. Validate plugin.json, SKILL.md line count, and fallback_cli.py AST
try:
    plugin_data = json.loads((source_dir / "plugin.json").read_text(encoding="utf-8"))
except Exception as exc:
    fail(f"Invalid plugin.json: {exc}")

unknown_keys = set(plugin_data.keys()) - ALLOWED_PLUGIN_KEYS
if unknown_keys:
    fail(f"Unknown top-level keys in plugin.json: {sorted(unknown_keys)}")

prompts = plugin_data.get("suggestedPrompts")
if not isinstance(prompts, list) or len(prompts) != 3 or not all(isinstance(x, str) and x.strip() for x in prompts):
    fail("plugin.json suggestedPrompts must be an array of 3 non-empty strings")

skill_lines = (source_dir / "skills/skill-manager/SKILL.md").read_text(encoding="utf-8").splitlines()
if len(skill_lines) > 250:
    fail(f"SKILL.md exceeds 250 lines ({len(skill_lines)})")

try:
    ast.parse((source_dir / "skills/skill-manager/scripts/fallback_cli.py").read_text(encoding="utf-8"))
except SyntaxError as exc:
    fail(f"Syntax error in fallback_cli.py: {exc}")

# 4. Whitelist copy excluding __pycache__, *.pyc, .DS_Store
ignore_fn = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store")
for item in WHITELIST_ITEMS:
    src_item = source_dir / item
    dst_item = stage_dir / item
    if src_item.is_dir():
        shutil.copytree(src_item, dst_item, ignore=ignore_fn, symlinks=False)
    elif src_item.is_file():
        shutil.copy2(src_item, dst_item)

# 5. Post-copy reverse blacklist and size check (NFR-13 <= 512 KB)
total_bytes = 0
for root, dirs, files in os.walk(stage_dir, followlinks=False):
    for d in dirs:
        if d in FORBIDDEN_NAMES or d == "__pycache__":
            fail(f"Forbidden directory in staged export: {d}")
    for f in files:
        if f in FORBIDDEN_NAMES or f.endswith((".pyc", ".pyo")) or f == ".DS_Store":
            fail(f"Forbidden file in staged export: {f}")
        total_bytes += (Path(root) / f).stat().st_size

for rel in REQUIRED_FILES:
    if not (stage_dir / rel).is_file():
        fail(f"Missing required file in staged export: {rel}")

if total_bytes > 512 * 1024:
    fail(f"Export size {total_bytes} bytes exceeds 512 KB limit")
PY

# Step 3: Handle --output <dir>
if [ -n "$OUTPUT_DIR" ]; then
    if [ "$DRY_RUN" -eq 1 ]; then
        printf '[DRY-RUN] Verified clean marketplace package for output: %s\n' "$OUTPUT_DIR"
    else
        if ! python3 -B - "$TMP_STAGE" "$OUTPUT_DIR" <<'PY'
import os
import shutil
import sys
from pathlib import Path

stage_dir = Path(sys.argv[1])
out_dir = Path(sys.argv[2])

try:
    out_dir.mkdir(parents=True, exist_ok=True)
    if not os.access(out_dir, os.W_OK):
        raise PermissionError(f"Output directory is not writable: {out_dir}")
    for item in stage_dir.iterdir():
        target = out_dir / item.name
        if target.exists():
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        if item.is_dir():
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)
except (OSError, PermissionError) as exc:
    sys.stderr.write(f"EXPORT_WRITE_FAILED: {exc}\n")
    sys.exit(2)
PY
        then
            exit 2
        fi
        printf 'Exported clean marketplace package to: %s\n' "$OUTPUT_DIR"
    fi
fi

# Step 4: Handle --sync-branch <branch> (never touches HEAD/dev, never pushes)
if [ -n "$SYNC_BRANCH" ]; then
    if ! git rev-parse --git-dir >/dev/null 2>&1; then
        printf '%s\n' "EXPORT_VALIDATION_FAILED: Current directory is not a Git repository." >&2
        exit 2
    fi

    if [ "$DRY_RUN" -eq 1 ]; then
        printf '[DRY-RUN] Verified clean branch tree for refs/heads/%s (branch ref untouched).\n' "$SYNC_BRANCH"
    else
        BRANCH_REF="refs/heads/$SYNC_BRANCH"
        OLD_OID=$(git rev-parse -q --verify "$BRANCH_REF" || true)
        ISO_INDEX="$TMP_WORK/git_index"

        TREE_OID=$(
            GIT_INDEX_FILE="$ISO_INDEX" git --work-tree="$TMP_STAGE" add -A &&
            GIT_INDEX_FILE="$ISO_INDEX" git write-tree
        )

        AUTHOR_NAME=$(git config user.name || printf '%s' "SkillManager Exporter")
        AUTHOR_EMAIL=$(git config user.email || printf '%s' "exporter@skillmanager.local")
        COMMIT_MSG="chore(marketplace): sync clean Marketplace plugin package"

        if [ -n "$OLD_OID" ]; then
            NEW_COMMIT=$(
                GIT_AUTHOR_NAME="$AUTHOR_NAME" GIT_AUTHOR_EMAIL="$AUTHOR_EMAIL" \
                GIT_COMMITTER_NAME="$AUTHOR_NAME" GIT_COMMITTER_EMAIL="$AUTHOR_EMAIL" \
                git commit-tree "$TREE_OID" -p "$OLD_OID" -m "$COMMIT_MSG"
            )
            if ! git update-ref "$BRANCH_REF" "$NEW_COMMIT" "$OLD_OID"; then
                printf '%s\n' "EXPORT_VALIDATION_FAILED: Unable to update branch ref '$BRANCH_REF'." >&2
                exit 2
            fi
        else
            NEW_COMMIT=$(
                GIT_AUTHOR_NAME="$AUTHOR_NAME" GIT_AUTHOR_EMAIL="$AUTHOR_EMAIL" \
                GIT_COMMITTER_NAME="$AUTHOR_NAME" GIT_COMMITTER_EMAIL="$AUTHOR_EMAIL" \
                git commit-tree "$TREE_OID" -m "$COMMIT_MSG"
            )
            if ! git update-ref "$BRANCH_REF" "$NEW_COMMIT" "0000000000000000000000000000000000000000"; then
                printf '%s\n' "EXPORT_VALIDATION_FAILED: Unable to create branch ref '$BRANCH_REF'." >&2
                exit 2
            fi
        fi
        printf 'Synced clean marketplace package to local branch %s (%s)\n' "$SYNC_BRANCH" "$NEW_COMMIT"
    fi
fi
