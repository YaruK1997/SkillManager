# SkillManager Plugin

Cross-platform local AI skills & plugins governance for **Claude Code**, **Google Antigravity**, **OpenAI Codex / Copilot**, and **Cursor**.

## What This Plugin Provides

- **Out-of-the-Box Read-Only Governance**: Immediately scan installed skills (`scan`), audit `SKILL.md` compliance (`audit`), validate workflow dependencies (`workflow-audit`), and verify runtime health (`healthcheck`) using Python's standard library fallback (`python3 >= 3.9`) — no extra installation required.
- **Full Lifecycle Engine (Optional Install)**: For disk writes (`complete --no-dry-run`), execution-mode switching (`mode`), remote GitHub/HuggingFace search (`search`), or Git version tracking/upgrade/rollback (`track`), install the full CLI engine (`Python >= 3.11`):

```bash
uv tool install skill-manager
# or
pip install skill-manager
```

## Safety Guarantees

- All write operations require a dry-run preview and explicit user confirmation first.
- Built-in platform directories (`builtin/`) and this plugin's own files are strictly read-only.
- API tokens (`GITHUB_TOKEN`, `HF_TOKEN`) are never echoed.

## License

MIT License — see [LICENSE](./LICENSE).
