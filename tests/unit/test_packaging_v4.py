"""Unit tests for v0.4.0 packaging, Python >= 3.11 threshold, and optional [tui] extra (FR-15, AC-15, EC-18)."""

import importlib
import sys
import tomllib
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.r1
def test_t_r1_ac_15_pyproject_python_and_optional_tui() -> None:
    """T-R1-AC-15 (Source: AC-15): pyproject.toml requires Python >=3.11 and splits textual into [tui]."""
    pyproject_path = PROJECT_ROOT / "pyproject.toml"
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))

    proj = data["project"]
    assert proj["version"] == "0.5.0"
    assert proj["requires-python"] == ">=3.11"

    core_deps = [d.lower() for d in proj["dependencies"]]
    assert not any(d.startswith("textual") for d in core_deps), "textual must not be in core dependencies"

    opt_deps = proj["optional-dependencies"]
    assert "tui" in opt_deps
    assert any(d.lower().startswith("textual>=0.80.0") for d in opt_deps["tui"])
    assert "dev" in opt_deps
    assert any(d.lower().startswith("textual") for d in opt_deps["dev"])


@pytest.mark.r1
def test_t_r1_ac_15_version_0_4_0() -> None:
    """T-R1-AC-15 (Source: AC-15): Package __version__ equals 0.5.0."""
    import skill_manager

    assert skill_manager.__version__ == "0.5.0"


@pytest.mark.r2
def test_t_r2_ec_18_core_imports_without_textual(monkeypatch: pytest.MonkeyPatch) -> None:
    """T-R2-EC-18 (Source: EC-18): Core CLI and core modules import cleanly when textual is unavailable."""
    monkeypatch.setitem(sys.modules, "textual", None)
    monkeypatch.setitem(sys.modules, "textual.app", None)
    for mod_name in list(sys.modules):
        if mod_name == "skill_manager.tui" or mod_name.startswith("skill_manager.tui."):
            monkeypatch.delitem(sys.modules, mod_name, raising=False)

    cli_mod = importlib.reload(importlib.import_module("skill_manager.cli"))
    scanner_mod = importlib.reload(importlib.import_module("skill_manager.core.scanner"))
    indexer_mod = importlib.reload(importlib.import_module("skill_manager.core.indexer"))
    mode_mod = importlib.reload(importlib.import_module("skill_manager.core.mode_controller"))

    assert hasattr(cli_mod, "app")
    assert hasattr(scanner_mod, "scan_skills")
    assert hasattr(indexer_mod, "audit_skill")
    assert hasattr(mode_mod, "toggle_skill_mode")
