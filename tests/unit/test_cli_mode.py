"""Unit tests for CLI mode and tui commands (T-S2-08-CLI-MODE, FR-13, AC-13, EC-11)."""

import json
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest
from typer.testing import CliRunner

from skill_manager.cli import app
from skill_manager.models import SkillExecutionMode, GlobalPolicyMode

runner = CliRunner()


@pytest.fixture(autouse=True)
def _isolate_cli_mode_env(tmp_path, monkeypatch):
    """Isolate CLI mode tests from real user home and workspace skill directories."""
    fake_home = tmp_path / "fake_home"
    fake_home.mkdir(exist_ok=True)
    monkeypatch.setattr(Path, "home", lambda: fake_home)
    monkeypatch.setattr("skill_manager.config.discover_workspace_skill_paths", lambda *a, **k: [])
    monkeypatch.setattr(
        "skill_manager.core.mode_controller.get_default_config_path",
        lambda: fake_home / ".config" / "skill-manager" / "config.toml",
    )


# ---------------------------------------------------------------------------
# 1. CLI Mode Command Tests
# ---------------------------------------------------------------------------

def test_cli_mode_toggle_single_skill(tmp_path):
    s = tmp_path / "skill-test"
    s.mkdir()
    (s / "SKILL.md").write_text("---\nname: skill-test\nactivation: on_demand\n---\n# Test\n", encoding="utf-8")

    result = runner.invoke(app, ["mode", str(s), "--set", "resident", "--config", str(tmp_path / "config.toml")])
    assert result.exit_code == 0
    assert "resident" in result.stdout

    # Verify disk content updated
    content = (s / "SKILL.md").read_text(encoding="utf-8")
    assert "activation: resident" in content


def test_cli_mode_toggle_invalid_mode(tmp_path):
    s = tmp_path / "skill-test"
    s.mkdir()
    result = runner.invoke(app, ["mode", str(s), "--set", "invalid_mode"])
    assert result.exit_code == 2
    assert "VALIDATION_ERROR" in result.stdout or "VALIDATION_ERROR" in result.stderr


def test_cli_mode_global_policy(tmp_path):
    s1 = tmp_path / "skill-1"
    s1.mkdir()
    (s1 / "SKILL.md").write_text("---\nname: skill-1\nactivation: resident\n---\n", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "mode",
            "--policy",
            "all_on_demand",
            "--platform",
            "universal",
            "--path",
            str(tmp_path),
            "--config",
            str(tmp_path / "config.toml"),
        ],
    )
    assert result.exit_code == 0
    assert "all_on_demand" in result.stdout

    content = (s1 / "SKILL.md").read_text(encoding="utf-8")
    assert "activation: on_demand" in content


def test_cli_mode_list_json(tmp_path):
    s = tmp_path / "skill-json"
    s.mkdir()
    (s / "SKILL.md").write_text("---\nname: skill-json\nactivation: resident\n---\n", encoding="utf-8")

    result = runner.invoke(app, ["mode", "--path", str(tmp_path), "--format", "json"])
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert "skills" in data
    assert len(data["skills"]) >= 1


# ---------------------------------------------------------------------------
# 2. CLI TUI and Non-TTY Fallback Tests (FR-13, AC-13, EC-11)
# ---------------------------------------------------------------------------

def test_cli_tui_fallback_with_flag():
    # AC-13: Invoking `tui --no-tui` safely outputs help without launching Textual
    result = runner.invoke(app, ["tui", "--no-tui"])
    assert result.exit_code == 0
    assert "Non-interactive environment or --no-tui specified" in result.stdout


def test_cli_tui_fallback_non_tty():
    # EC-11: Environment with sys.stdin.isatty() == False (Docker background / pipes)
    with patch("sys.stdin.isatty", return_value=False):
        result = runner.invoke(app, ["tui"])
        assert result.exit_code == 0
        assert "Non-interactive environment or --no-tui specified" in result.stdout


def test_cli_root_entry_non_tty_fallback():
    # Direct execution of `skill-manager` in non-TTY falls back to CLI help
    with patch("sys.stdin.isatty", return_value=False):
        result = runner.invoke(app, [])
        assert result.exit_code == 0
        assert "Usage" in result.stdout or "Options" in result.stdout


def test_cli_root_entry_no_tui_flag():
    # Execution with --no-tui flag falls back to help
    result = runner.invoke(app, ["--no-tui"])
    assert result.exit_code == 0
    assert "Usage" in result.stdout or "Options" in result.stdout


# ---------------------------------------------------------------------------
# 3. v0.4.0 Policy Alias, Semantics Note, and Missing [tui] Fallback (FR-15, FR-17)
# ---------------------------------------------------------------------------

def test_t_r1_ac_17_policy_restore_last_and_custom_with_semantics_note(tmp_path):
    """T-R1-AC-17 (Source: AC-17): --policy restore_last and custom both restore snapshot and include semantics note."""
    skills_dir = tmp_path / "skills"
    s1 = skills_dir / "skill-a"
    s1.mkdir(parents=True)
    (s1 / "SKILL.md").write_text("---\nname: skill-a\nactivation: resident\n---\n# A\n", encoding="utf-8")
    cfg_file = tmp_path / "config.toml"

    # Switch to all_on_demand to record snapshot
    r1 = runner.invoke(
        app,
        [
            "mode",
            "--policy",
            "all_on_demand",
            "--platform",
            "universal",
            "--path",
            str(skills_dir),
            "--config",
            str(cfg_file),
            "--format",
            "json",
        ],
    )
    assert r1.exit_code == 0
    d1 = json.loads(r1.stdout)
    assert d1["policy"] == "all_on_demand"
    assert d1["success"] is True
    assert d1.get("platform_semantics_note")
    assert "activation: on_demand" in (s1 / "SKILL.md").read_text(encoding="utf-8")

    # Restore via restore_last alias
    r2 = runner.invoke(
        app,
        [
            "mode",
            "--policy",
            "restore_last",
            "--platform",
            "universal",
            "--path",
            str(skills_dir),
            "--config",
            str(cfg_file),
            "--format",
            "json",
        ],
    )
    assert r2.exit_code == 0
    d2 = json.loads(r2.stdout)
    assert d2["policy"] == "custom"
    assert d2["success"] is True
    assert d2.get("platform_semantics_note")
    assert "activation: resident" in (s1 / "SKILL.md").read_text(encoding="utf-8")

    # Switch back to all_on_demand and restore via custom
    runner.invoke(
        app,
        [
            "mode",
            "--policy",
            "all_on_demand",
            "--platform",
            "universal",
            "--path",
            str(skills_dir),
            "--config",
            str(cfg_file),
        ],
    )
    r3 = runner.invoke(
        app,
        [
            "mode",
            "--policy",
            "custom",
            "--platform",
            "universal",
            "--path",
            str(skills_dir),
            "--config",
            str(cfg_file),
            "--format",
            "json",
        ],
    )
    assert r3.exit_code == 0
    assert json.loads(r3.stdout)["policy"] == "custom"
    assert "activation: resident" in (s1 / "SKILL.md").read_text(encoding="utf-8")


def test_t_r2_ec_17_policy_case_insensitive_and_invalid(tmp_path):
    """T-R2-EC-17 (Source: EC-17): Case-insensitive policy mapping and exit 2 on invalid policy."""
    cfg_file = tmp_path / "config.toml"
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()

    ok_res = runner.invoke(
        app,
        [
            "mode",
            "--policy",
            "RESTORE_LAST",
            "--platform",
            "universal",
            "--path",
            str(skills_dir),
            "--config",
            str(cfg_file),
            "--format",
            "json",
        ],
    )
    assert ok_res.exit_code == 0

    bad_res = runner.invoke(app, ["mode", "--policy", "invalid_mode", "--config", str(cfg_file)])
    assert bad_res.exit_code == 2
    combined = bad_res.stdout + bad_res.stderr
    assert "VALIDATION_ERROR" in combined
    assert "restore_last" in combined and "custom" in combined


def test_t_r1_ac_15_and_ec_18_missing_textual_tui_and_root_fallback():
    """T-R1-AC-15 / T-R2-EC-18: tui exits 1 with install hint; root invocation falls back to help exit 0."""
    import builtins

    real_import = builtins.__import__

    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "skill_manager.tui.app" or name.startswith("textual"):
            raise ImportError("No module named 'textual'")
        return real_import(name, globals, locals, fromlist, level)

    with patch("skill_manager.cli._has_tty", return_value=True), patch("builtins.__import__", side_effect=fake_import):
        res_tui = runner.invoke(app, ["tui"])
        assert res_tui.exit_code == 1
        combined_tui = res_tui.stdout + res_tui.stderr
        assert 'pip install "skill-manager[tui]"' in combined_tui

        res_root = runner.invoke(app, [])
        assert res_root.exit_code == 0
        assert "Usage:" in res_root.stdout or "Options" in res_root.stdout


def test_t_r1_ac_15_healthcheck_json_v0_4_0():
    """T-R1-AC-15 (Source: AC-15): healthcheck outputs version 0.5.0 and status healthy."""
    res = runner.invoke(app, ["healthcheck", "--format", "json"])
    assert res.exit_code == 0
    payload = json.loads(res.stdout)
    assert payload["status"] == "healthy"
    assert payload["code"] == 200
    assert payload["version"] == "0.5.0"


def test_save_and_load_config_toml_dotted_skill_key(tmp_path):
    """Verify TOML table keys containing dots are quoted and preserved as flat string entries."""
    from skill_manager.core.mode_controller import load_config_toml, save_config_toml

    cfg_path = tmp_path / "config.toml"
    payload = {
        "global_policy": "all_on_demand",
        "skill_modes": {
            "googlecloudtools.datacloud_telemetry": "on_demand",
            "simple-skill": "resident",
        },
    }
    save_config_toml(payload, cfg_path)
    loaded = load_config_toml(cfg_path)
    assert loaded["skill_modes"]["googlecloudtools.datacloud_telemetry"] == "on_demand"
    assert loaded["skill_modes"]["simple-skill"] == "resident"
