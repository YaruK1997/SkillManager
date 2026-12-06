#!/usr/bin/env sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
FALLBACK_CLI="$SCRIPT_DIR/fallback_cli.py"

if command -v skill-manager >/dev/null 2>&1; then
    exec skill-manager "$@"
fi

if command -v uvx >/dev/null 2>&1 && [ "${SKILL_MANAGER_OFFLINE:-0}" != "1" ]; then
    if uvx --from skill-manager skill-manager --version >/dev/null 2>&1; then
        exec uvx --from skill-manager skill-manager "$@"
    else
        printf '%s\n' "[WARN] uvx failed to launch full skill-manager engine; falling back to stdlib CLI." >&2
    fi
fi

if command -v python3 >/dev/null 2>&1; then
    if python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
        exec python3 "$FALLBACK_CLI" "$@"
    fi
fi

printf '%s\n' "PYTHON_VERSION_UNSUPPORTED: Python 3.9+ is required to run SkillManager." >&2
exit 127
