"""Unit tests for distributions/personal/ and WorkflowProfile loader (FR-21, AC-21, EC-23, EC-24, EC-26, EC-28)."""

import json
import subprocess
from pathlib import Path

import pytest

from skill_manager.core.workflow_profile import (
    MAX_WORKFLOW_PROFILE_SIZE,
    WorkflowProfile,
    load_workflow_profile,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.r1
def test_t_r1_ac_21_personal_distribution_and_profile(temp_dir: Path) -> None:
    """T-R1-AC-21 (Source: AC-21): Validate distributions/personal/ artifacts and TOML profile loading."""
    personal_dir = PROJECT_ROOT / "distributions" / "personal"
    plugin_json = personal_dir / "plugin.json"
    profile_toml = personal_dir / "profiles" / "multi_agent_workflow.toml"
    agents_md = personal_dir / "rules" / "AGENTS.md"

    assert plugin_json.is_file()
    assert profile_toml.is_file()
    assert agents_md.is_file()

    meta = json.loads(plugin_json.read_text(encoding="utf-8"))
    assert meta["name"] == "skill-manager-personal"
    assert meta["displayName"] == "SkillManager (Personal)"
    assert meta["version"] == "0.5.0"
    assert isinstance(meta["author"], dict) and meta["author"].get("name")
    assert isinstance(meta["repository"], dict) and meta["repository"].get("url")
    assert isinstance(meta["suggestedPrompts"], list) and len(meta["suggestedPrompts"]) == 3

    profile = load_workflow_profile(profile_toml)
    assert profile.name == "multi_agent_workflow"
    assert ".workflow/Workflow-for-Agent/multi_agent_workflow.md" in profile.default_candidates
    assert profile.aliases["tdd"] == "test-driven-development"
    assert profile.aliases["pwg"] == "PWG"
    assert "綁定技能" in profile.binding_keywords
    assert profile.extract_backticks_in_binding is True
    assert profile.extract_multiline_tables is True
    assert profile.extract_tree_global_meta is True

    # Auto-discovery from project root picks up distributions/personal/profiles/multi_agent_workflow.toml
    auto_profile = load_workflow_profile(start_dir=PROJECT_ROOT)
    assert auto_profile.name == "multi_agent_workflow"

    # Missing workspace profile returns built-in default cleanly
    default_profile = load_workflow_profile(start_dir=temp_dir)
    assert isinstance(default_profile, WorkflowProfile)
    assert default_profile.name == "default"

    # Explicit missing path raises FileNotFoundError
    with pytest.raises(FileNotFoundError, match="ERR_WORKFLOW_PROFILE_NOT_FOUND"):
        load_workflow_profile(temp_dir / "missing.toml")


@pytest.mark.r2
def test_t_r2_ec_23_workflow_profile_oversized(temp_dir: Path) -> None:
    """T-R2-EC-23 (Source: EC-23): Profile file larger than 1 MB raises WORKFLOW_PROFILE_TOO_LARGE."""
    big_profile = temp_dir / "huge.toml"
    big_profile.write_bytes(b"a" * (MAX_WORKFLOW_PROFILE_SIZE + 1))

    with pytest.raises(ValueError, match="WORKFLOW_PROFILE_TOO_LARGE"):
        load_workflow_profile(big_profile)


@pytest.mark.r2
def test_t_r2_ec_24_invalid_toml_or_field_types(temp_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """T-R2-EC-24 (Source: EC-24): Corrupt TOML / invalid field types raise INVALID_WORKFLOW_PROFILE; auto-discover falls back."""
    bad_toml = temp_dir / "bad.toml"
    bad_toml.write_text("[profile\nname = broken", encoding="utf-8")
    with pytest.raises(ValueError, match="INVALID_WORKFLOW_PROFILE"):
        load_workflow_profile(bad_toml)

    bad_type = temp_dir / "bad_type.toml"
    bad_type.write_text('[profile]\nname = "x"\nversion = "1.0"\n[extraction]\nstrip_chars = 123\n', encoding="utf-8")
    with pytest.raises(ValueError, match="INVALID_WORKFLOW_PROFILE"):
        load_workflow_profile(bad_type)

    # Auto-discovered corrupt profile logs warning and falls back to default
    auto_dir = temp_dir / "distributions" / "personal" / "profiles"
    auto_dir.mkdir(parents=True)
    (auto_dir / "multi_agent_workflow.toml").write_text("not = [valid toml", encoding="utf-8")
    fallback = load_workflow_profile(start_dir=temp_dir)
    captured = capsys.readouterr()
    assert fallback.name == "default"
    assert "[WARN]" in captured.err


@pytest.mark.r2
def test_t_r2_ec_26_profile_candidate_path_traversal(temp_dir: Path) -> None:
    """T-R2-EC-26 (Source: EC-26): Path traversal or absolute paths in default_candidates are rejected."""
    traversal_toml = temp_dir / "traversal.toml"
    traversal_toml.write_text(
        '[profile]\nname = "evil"\nversion = "1.0"\n[detection]\ndefault_candidates = ["../secret.md"]\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="INVALID_WORKFLOW_PROFILE"):
        load_workflow_profile(traversal_toml)

    abs_toml = temp_dir / "abs.toml"
    abs_toml.write_text(
        '[profile]\nname = "evil"\nversion = "1.0"\n[detection]\ndefault_candidates = ["/etc/passwd"]\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="INVALID_WORKFLOW_PROFILE"):
        load_workflow_profile(abs_toml)


@pytest.mark.r2
def test_t_r2_ec_28_marketplace_export_isolation(temp_dir: Path) -> None:
    """T-R2-EC-28 (Source: EC-28): Exporting marketplace package leaks zero personal/ artifacts."""
    out_dir = temp_dir / "marketplace_out"
    export_script = PROJECT_ROOT / "scripts" / "export_marketplace.sh"
    proc = subprocess.run(
        ["bash", str(export_script), "--source", str(PROJECT_ROOT / "distributions" / "marketplace"), "--output", str(out_dir)],
        cwd=str(PROJECT_ROOT),
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"export failed: {proc.stderr}"
    exported_files = [p.relative_to(out_dir).as_posix() for p in out_dir.rglob("*") if p.is_file()]
    assert not any("personal" in f or "multi_agent_workflow" in f for f in exported_files)
    mkt_meta = json.loads((out_dir / "plugin.json").read_text(encoding="utf-8"))
    assert mkt_meta["version"] == "0.4.0"
