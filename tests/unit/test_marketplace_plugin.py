"""Unit tests for Marketplace Plugin package & zero-dependency sm.sh/fallback_cli.py (FR-19, AC-19, EC-15/16/18/20/21, NFR-11/12/13)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PKG_ROOT = PROJECT_ROOT / "distributions" / "marketplace"
SM_SH = PKG_ROOT / "skills" / "skill-manager" / "scripts" / "sm.sh"
FALLBACK_PY = PKG_ROOT / "skills" / "skill-manager" / "scripts" / "fallback_cli.py"


def _minimal_python_env(tmp_path: Path, extra_bin_scripts: dict[str, str] | None = None) -> dict[str, str]:
    """Build an isolated PATH exposing python3 and basic POSIX tools without skill-manager or uv."""
    bin_dir = tmp_path / "isolated_bin"
    bin_dir.mkdir(exist_ok=True)
    py_link = bin_dir / "python3"
    if not py_link.exists():
        py_link.symlink_to(sys.executable)

    for tool_name in ("sh", "dirname", "pwd", "uname"):
        for sys_dir in ("/bin", "/usr/bin"):
            cand = Path(sys_dir) / tool_name
            if cand.exists() and not (bin_dir / tool_name).exists():
                (bin_dir / tool_name).symlink_to(cand)
                break

    if extra_bin_scripts:
        for name, body in extra_bin_scripts.items():
            script_path = bin_dir / name
            script_path.write_text(body, encoding="utf-8")
            script_path.chmod(0o755)

    return {
        "PATH": str(bin_dir),
        "HOME": str(tmp_path / "home"),
        "TERM": "xterm",
    }


@pytest.mark.r1
def test_t_r1_ac_19_marketplace_manifest_and_docs_compliance() -> None:
    """T-R1-AC-19 (Source: AC-19): Validate plugin.json schema, AGENTS.md plain markdown, and SKILL.md size."""
    plugin_json = PKG_ROOT / "plugin.json"
    data = json.loads(plugin_json.read_text(encoding="utf-8"))

    allowed_top_keys = {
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
    assert set(data.keys()).issubset(allowed_top_keys)
    assert data["name"] == "skill-manager"
    assert data["version"] == "0.4.0"
    assert (PKG_ROOT / data["logo"]).is_file()
    assert isinstance(data["suggestedPrompts"], list)
    assert len(data["suggestedPrompts"]) == 3
    assert all(isinstance(p, str) and p.strip() for p in data["suggestedPrompts"])
    assert isinstance(data["author"], dict) and "name" in data["author"]
    assert isinstance(data["repository"], dict) and "url" in data["repository"]

    agents_md = (PKG_ROOT / "rules" / "AGENTS.md").read_text(encoding="utf-8")
    assert not agents_md.lstrip().startswith("---"), "rules/AGENTS.md must be plain markdown without frontmatter"

    skill_md_lines = (PKG_ROOT / "skills" / "skill-manager" / "SKILL.md").read_text(encoding="utf-8").splitlines()
    assert len(skill_md_lines) <= 250
    assert (PKG_ROOT / "LICENSE").is_file()
    assert (PKG_ROOT / "README.md").is_file()
    assert (PKG_ROOT / "skills" / "skill-manager" / "references" / "commands.md").is_file()


@pytest.mark.r1
def test_t_r1_ac_19_sm_sh_fallback_readonly_commands_and_perf(tmp_path: Path) -> None:
    """T-R1-AC-19 & NFR-12: sm.sh degrades to fallback_cli.py in isolated PATH and scans 200 skills <= 500ms."""
    env = _minimal_python_env(tmp_path)
    home_dir = Path(env["HOME"])
    s1 = home_dir / ".gemini" / "config" / "skills" / "demo-skill"
    s1.mkdir(parents=True)
    (s1 / "SKILL.md").write_text(
        "---\nname: demo-skill\ndescription: Demo\n---\n# demo-skill\n## When to Use\nNow\n## Instructions\nGo\n",
        encoding="utf-8",
    )
    (s1 / "scripts").mkdir()
    (s1 / "references").mkdir()

    # 1. healthcheck
    hc = subprocess.run(["sh", str(SM_SH), "healthcheck", "--format", "json"], env=env, capture_output=True, text=True)
    assert hc.returncode == 0, hc.stderr
    hc_data = json.loads(hc.stdout)
    assert hc_data["status"] == "healthy"
    assert hc_data["code"] == 200
    assert hc_data["version"] == "0.4.0"
    assert hc_data["engine"] == "fallback_stdlib"

    # 2. scan
    sc = subprocess.run(
        ["sh", str(SM_SH), "scan", "-p", "antigravity", "--format", "json"],
        env=env,
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
    )
    assert sc.returncode == 0, sc.stderr
    sc_data = json.loads(sc.stdout)
    assert sc_data["engine"] == "fallback_stdlib"
    assert any(sk["name"] == "demo-skill" for sk in sc_data["skills"])

    # 3. audit
    au = subprocess.run(
        ["sh", str(SM_SH), "audit", "--target", str(s1), "--format", "json"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert au.returncode == 0, au.stderr
    assert json.loads(au.stdout)["is_compliant"] is True

    # 4. workflow-audit (read-only)
    wf = tmp_path / "workflow.md"
    wf.write_text("- skills/demo-skill/SKILL.md\n", encoding="utf-8")
    wa = subprocess.run(
        ["sh", str(SM_SH), "workflow-audit", "--workflow", str(wf), "--platform", "antigravity", "--format", "json"],
        env=env,
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
    )
    assert wa.returncode == 0, wa.stderr
    wa_data = json.loads(wa.stdout)
    assert wa_data["engine"] == "fallback_stdlib"
    assert wa_data["installed_count"] == 1

    # 5. NFR-12 performance benchmark: 200 skill dirs <= 500ms
    bench_root = tmp_path / "bench_skills"
    bench_root.mkdir()
    for idx in range(200):
        sd = bench_root / f"skill-{idx:03d}"
        sd.mkdir()
        (sd / "SKILL.md").write_text(f"---\nname: skill-{idx:03d}\ndescription: bench\n---\n", encoding="utf-8")

    t0 = time.perf_counter()
    bench = subprocess.run(
        [sys.executable, str(FALLBACK_PY), "scan", "--path", str(bench_root), "-p", "universal", "--format", "json"],
        env=env,
        capture_output=True,
        text=True,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert bench.returncode == 0
    assert json.loads(bench.stdout)["summary"]["valid_skills"] == 200
    assert elapsed_ms <= 500.0, f"NFR-12 violated: 200-skill scan took {elapsed_ms:.1f}ms"


@pytest.mark.r2
def test_t_r2_ec_15_and_ec_16_fallback_missing_dirs_and_symlink_loop(tmp_path: Path) -> None:
    """T-R2-EC-15 / T-R2-EC-16: fallback_cli.py skips missing dirs and stops circular symlinks."""
    env = _minimal_python_env(tmp_path)
    Path(env["HOME"]).mkdir(parents=True, exist_ok=True)
    loop_root = tmp_path / "loop_root"
    sub = loop_root / "sub"
    sub.mkdir(parents=True)
    (sub / "back").symlink_to(loop_root, target_is_directory=True)

    res = subprocess.run(
        ["sh", str(SM_SH), "scan", "--path", str(tmp_path / "nonexistent"), "--path", str(loop_root), "--format", "json"],
        env=env,
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    assert isinstance(json.loads(res.stdout)["skills"], list)


@pytest.mark.r2
def test_t_r2_ec_18_fallback_blocked_commands_offline_uvx_and_old_python(tmp_path: Path) -> None:
    """T-R2-EC-18: Blocked write/network cmds exit 10; offline uvx falls back; python < 3.9 exits 127."""
    # Fake failing (offline) uvx in PATH -> must fall back to fallback_cli.py
    env_offline_uvx = _minimal_python_env(
        tmp_path,
        extra_bin_scripts={"uvx": "#!/bin/sh\nexit 1\n"},
    )
    Path(env_offline_uvx["HOME"]).mkdir(parents=True, exist_ok=True)

    for cmd in (
        ["track", "status", "--target", str(tmp_path)],
        ["complete", "--target", str(tmp_path), "--no-dry-run"],
        ["mode"],
        ["workflow-audit", "--workflow", str(tmp_path / "wf.md"), "--auto-complete"],
    ):
        res = subprocess.run(["sh", str(SM_SH)] + cmd, env=env_offline_uvx, capture_output=True, text=True)
        assert res.returncode == 10, f"Expected exit 10 for {cmd}, got {res.returncode}: {res.stderr}"
        data = json.loads(res.stdout)
        assert data["error"] == "FULL_ENGINE_REQUIRED"
        assert "install_hint" in data
        assert data["engine"] == "fallback_stdlib"

    # Mock python3 < 3.9 in isolated PATH without skill-manager or uvx -> exit 127
    old_py_dir = tmp_path / "old_py_bin"
    old_py_dir.mkdir()
    for tool_name in ("sh", "dirname", "pwd", "uname"):
        for sys_dir in ("/bin", "/usr/bin"):
            cand = Path(sys_dir) / tool_name
            if cand.exists() and not (old_py_dir / tool_name).exists():
                (old_py_dir / tool_name).symlink_to(cand)
                break
    fake_py = old_py_dir / "python3"
    fake_py.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    fake_py.chmod(0o755)
    res_127 = subprocess.run(
        ["sh", str(SM_SH), "healthcheck"],
        env={"PATH": str(old_py_dir), "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert res_127.returncode == 127
    assert "PYTHON_VERSION_UNSUPPORTED" in res_127.stderr


@pytest.mark.r2
def test_t_r2_ec_20_sm_sh_handles_spaces_and_shell_metachars(tmp_path: Path) -> None:
    """T-R2-EC-20: sm.sh safely quotes paths containing spaces and $(...) without eval injection."""
    env = _minimal_python_env(tmp_path)
    Path(env["HOME"]).mkdir(parents=True, exist_ok=True)
    tricky = tmp_path / "skill with spaces $(touch pwned)"
    tricky.mkdir()
    (tricky / "SKILL.md").write_text("---\nname: safe-skill\ndescription: safe\n---\n", encoding="utf-8")
    (tricky / "scripts").mkdir()
    (tricky / "references").mkdir()

    res = subprocess.run(
        ["sh", str(SM_SH), "audit", "--target", str(tricky), "--format", "json"],
        env=env,
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    assert not (tmp_path / "pwned").exists()


@pytest.mark.r2
def test_t_r2_ec_21_fallback_audit_permission_denied(tmp_path: Path) -> None:
    """T-R2-EC-21: fallback_cli.py audit/workflow-audit exits 5 with ACCESS_DENIED on unreadable SKILL.md."""
    if os.geteuid() == 0:
        pytest.skip("Root ignores chmod 0o000 permissions")

    skill_dir = tmp_path / "locked_skill"
    skill_dir.mkdir()
    skill_md = skill_dir / "SKILL.md"
    skill_md.write_text("---\nname: locked\ndescription: x\n---\n", encoding="utf-8")
    skill_md.chmod(0o000)
    try:
        res = subprocess.run(
            [sys.executable, str(FALLBACK_PY), "audit", "--target", str(skill_dir), "--format", "json"],
            capture_output=True,
            text=True,
        )
        assert res.returncode == 5
        assert "ACCESS_DENIED" in res.stderr
    finally:
        skill_md.chmod(0o644)
