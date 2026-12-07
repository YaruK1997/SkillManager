"""Unit tests for scripts/export_marketplace.sh (FR-20, AC-20, EC-15/19/20/21, NFR-13)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXPORT_SH = PROJECT_ROOT / "scripts" / "export_marketplace.sh"
MARKETPLACE_SRC = PROJECT_ROOT / "distributions" / "marketplace"

FORBIDDEN_ARTIFACTS = {
    "Workflow-for-Agent",
    "docs",
    "tools",
    "tests",
    "src",
    ".env",
    ".scratch",
    ".worktrees",
    "pyproject.toml",
    "__pycache__",
}


def _init_temp_repo_with_dev(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "dev"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "tester@example.com"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.name", "Test Runner"], cwd=str(repo), check=True)

    dst_pkg = repo / "distributions" / "marketplace"
    shutil.copytree(MARKETPLACE_SRC, dst_pkg)
    (repo / "README.md").write_text("# Root Dev Repo\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-m", "init dev"], cwd=str(repo), check=True, capture_output=True)
    return repo


@pytest.mark.r1
def test_t_r1_ac_20_clean_output_export_and_nfr13_size(tmp_path: Path) -> None:
    """T-R1-AC-20 & NFR-13: Clean export succeeds, excludes __pycache__, and stays <= 512 KB."""
    out_dir = tmp_path / "exported"
    res = subprocess.run(
        ["bash", str(EXPORT_SH), "--source", str(MARKETPLACE_SRC), "--output", str(out_dir)],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    assert (out_dir / "plugin.json").is_file()
    assert (out_dir / "skills" / "skill-manager" / "SKILL.md").is_file()
    assert (out_dir / "skills" / "skill-manager" / "scripts" / "sm.sh").is_file()
    assert (out_dir / "skills" / "skill-manager" / "scripts" / "fallback_cli.py").is_file()

    total_bytes = 0
    for root, dirs, files in os.walk(out_dir):
        assert not (set(dirs) & FORBIDDEN_ARTIFACTS)
        assert not (set(files) & FORBIDDEN_ARTIFACTS)
        assert not any(f.endswith(".pyc") for f in files)
        for f in files:
            total_bytes += (Path(root) / f).stat().st_size

    assert total_bytes <= 512 * 1024


@pytest.mark.r2
def test_t_r2_ec_15_missing_required_or_forbidden_in_source_and_missing_args(tmp_path: Path) -> None:
    """T-R2-EC-15: Missing file, forbidden artifact in source, or missing branch arg fails with exit 2."""
    # 1. Empty directory
    empty_src = tmp_path / "empty"
    empty_src.mkdir()
    r1 = subprocess.run(
        ["bash", str(EXPORT_SH), "--source", str(empty_src), "--output", str(tmp_path / "o1")],
        capture_output=True,
        text=True,
    )
    assert r1.returncode == 2
    assert "EXPORT_VALIDATION_FAILED" in r1.stderr

    # 2. Source missing plugin.json
    bad_src = tmp_path / "no_plugin_json"
    shutil.copytree(MARKETPLACE_SRC, bad_src)
    (bad_src / "plugin.json").unlink()
    r2 = subprocess.run(
        ["bash", str(EXPORT_SH), "--source", str(bad_src), "--output", str(tmp_path / "o2")],
        capture_output=True,
        text=True,
    )
    assert r2.returncode == 2
    assert "EXPORT_VALIDATION_FAILED" in r2.stderr

    # 3. Forbidden .env / tools/ inside source (BLOCKING-1 regression check)
    dirty_src = tmp_path / "dirty_src"
    shutil.copytree(MARKETPLACE_SRC, dirty_src)
    (dirty_src / ".env").write_text("SECRET=123\n", encoding="utf-8")
    r3 = subprocess.run(
        ["bash", str(EXPORT_SH), "--source", str(dirty_src), "--output", str(tmp_path / "o3")],
        capture_output=True,
        text=True,
    )
    assert r3.returncode == 2
    assert "EXPORT_VALIDATION_FAILED" in r3.stderr

    # 4. --sync-branch missing value
    r4 = subprocess.run(
        ["bash", str(EXPORT_SH), "--source", str(MARKETPLACE_SRC), "--sync-branch"],
        capture_output=True,
        text=True,
    )
    assert r4.returncode == 2
    assert "EXPORT_VALIDATION_FAILED" in r4.stderr


@pytest.mark.r2
def test_t_r2_ec_19_sync_branch_dry_run_and_isolated_commit_preserves_dev(tmp_path: Path) -> None:
    """T-R2-EC-19 & AC-20: --sync-branch --dry-run touches nothing; real sync preserves dev dirty files."""
    repo = _init_temp_repo_with_dev(tmp_path)
    # Create uncommitted work on dev
    dirty_file = repo / "README.md"
    dirty_file.write_text("# Root Dev Repo - UNCOMMITTED WORK\n", encoding="utf-8")
    untracked_file = repo / "scratch_note.txt"
    untracked_file.write_text("keep me safe\n", encoding="utf-8")

    # 1. Dry-run must NOT create refs/heads/marketplace
    dry_res = subprocess.run(
        ["bash", str(EXPORT_SH), "--source", "distributions/marketplace", "--sync-branch", "marketplace", "--dry-run"],
        cwd=str(repo),
        capture_output=True,
        text=True,
    )
    assert dry_res.returncode == 0, dry_res.stderr
    ref_check = subprocess.run(
        ["git", "rev-parse", "--verify", "refs/heads/marketplace"],
        cwd=str(repo),
        capture_output=True,
        text=True,
    )
    assert ref_check.returncode != 0

    # 2. Real sync creates isolated marketplace branch with plugin.json at root
    sync_res = subprocess.run(
        ["bash", str(EXPORT_SH), "--source", "distributions/marketplace", "--sync-branch", "marketplace"],
        cwd=str(repo),
        capture_output=True,
        text=True,
    )
    assert sync_res.returncode == 0, sync_res.stderr

    tree_files = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", "marketplace"],
        cwd=str(repo),
        text=True,
    ).splitlines()
    assert "plugin.json" in tree_files
    assert "skills/skill-manager/SKILL.md" in tree_files
    assert "README.md" in tree_files
    assert not any(f.startswith("distributions/") for f in tree_files)

    # Verify dev branch HEAD and dirty/untracked files completely intact
    cur_branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=str(repo), text=True).strip()
    assert cur_branch == "dev"
    assert "UNCOMMITTED WORK" in dirty_file.read_text(encoding="utf-8")
    assert untracked_file.read_text(encoding="utf-8") == "keep me safe\n"


@pytest.mark.r2
def test_t_r2_ec_20_symlink_escape_rejected(tmp_path: Path) -> None:
    """T-R2-EC-20: Symlink escaping source directory is blocked with exit 2."""
    src_copy = tmp_path / "src_with_escape"
    shutil.copytree(MARKETPLACE_SRC, src_copy)
    outside = tmp_path / "secret.txt"
    outside.write_text("top-secret\n", encoding="utf-8")
    (src_copy / "skills" / "skill-manager" / "leak.txt").symlink_to(outside)

    res = subprocess.run(
        ["bash", str(EXPORT_SH), "--source", str(src_copy), "--output", str(tmp_path / "out")],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 2
    assert "EXPORT_VALIDATION_FAILED" in res.stderr


@pytest.mark.r2
def test_t_r2_ec_21_unwritable_output_dir(tmp_path: Path) -> None:
    """T-R2-EC-21: Read-only output target fails with EXPORT_WRITE_FAILED and exit 2."""
    if os.geteuid() == 0:
        pytest.skip("Root ignores chmod 0o555 permissions")

    ro_dir = tmp_path / "readonly_out"
    ro_dir.mkdir()
    ro_dir.chmod(0o555)
    try:
        res = subprocess.run(
            ["bash", str(EXPORT_SH), "--source", str(MARKETPLACE_SRC), "--output", str(ro_dir)],
            capture_output=True,
            text=True,
        )
        assert res.returncode == 2
        assert "EXPORT_WRITE_FAILED" in res.stderr
    finally:
        ro_dir.chmod(0o755)
