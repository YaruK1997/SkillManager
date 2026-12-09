"""End-to-end integration workflow tests (R3 Acceptance & Regression)."""

import json
import os
import subprocess
import sys
from pathlib import Path
import pytest
from typer.testing import CliRunner
from skill_manager.cli import app

runner = CliRunner()


@pytest.mark.r3
def test_e2e_full_lifecycle(sample_incomplete_skill, sample_index_file, temp_dir):
    """T-R3-E2E-01 (Source: FR-01, FR-03, FR-05): E2E lifecycle Scan -> Audit -> Complete -> Scan (JSON verification)."""
    # 1. Scan before completion
    res_scan1 = runner.invoke(app, ["scan", "--path", str(temp_dir), "--format", "json"])
    assert res_scan1.exit_code == 0
    data1 = json.loads(res_scan1.stdout)
    assert data1["summary"]["valid_skills"] >= 1

    # 2. Audit
    res_audit = runner.invoke(app, ["audit", "--target", str(sample_incomplete_skill), "--index", str(sample_index_file), "--format", "json"])
    assert res_audit.exit_code == 0
    audit_data = json.loads(res_audit.stdout)
    assert audit_data["is_compliant"] is False

    # 3. Complete
    res_comp = runner.invoke(app, ["complete", "--target", str(sample_incomplete_skill), "--index", str(sample_index_file), "--no-dry-run", "--format", "json"])
    assert res_comp.exit_code == 0
    comp_data = json.loads(res_comp.stdout)
    assert comp_data["success"] is True

    # 4. Audit again
    res_audit2 = runner.invoke(app, ["audit", "--target", str(sample_incomplete_skill), "--index", str(sample_index_file), "--format", "json"])
    assert res_audit2.exit_code == 0
    audit_data2 = json.loads(res_audit2.stdout)
    assert audit_data2["is_compliant"] is True


@pytest.mark.r3
def test_e2e_workflow_audit_and_auto_complete_lifecycle(temp_dir):
    """T-R3-E2E-02 (Source: FR-05, FR-06): E2E lifecycle for workflow-audit -> auto-complete -> re-audit."""
    wf_file = temp_dir / "workflow.md"
    wf_file.write_text(
        "# Workflow\n- 綁定技能：brainstorming, systematic-debugging\n",
        encoding="utf-8",
    )
    target_skills_dir = temp_dir / "installed_skills"
    target_skills_dir.mkdir()

    # 1. Audit and auto-complete missing workflow skills (--no-dry-run)
    res_comp = runner.invoke(
        app,
        [
            "workflow-audit",
            "--workflow",
            str(wf_file),
            "--target-dir",
            str(target_skills_dir),
            "--auto-complete",
            "--no-dry-run",
            "--format",
            "json",
        ],
    )
    assert res_comp.exit_code == 0
    comp_payload = json.loads(res_comp.stdout)
    assert comp_payload["total_required"] == 2
    assert comp_payload["completion_result"]["success"] is True
    assert "brainstorming" in comp_payload["completion_result"]["completed_skills"]
    assert (target_skills_dir / "brainstorming" / "SKILL.md").exists()
    assert (target_skills_dir / "systematic-debugging" / "SKILL.md").exists()


@pytest.mark.r3
def test_t_r3_v0_4_0_marketplace_fallback_and_export_e2e(tmp_path):
    """T-R3-V4-E2E (Source: AC-19, AC-20, EC-19, EC-20, NFR-11, NFR-13):
    E2E lifecycle for sm.sh -> fallback_cli.py (minimal PATH without skill-manager/uvx)
    and clean export via scripts/export_marketplace.sh.
    """
    repo_root = Path(__file__).resolve().parents[2]
    sm_sh = repo_root / "distributions" / "marketplace" / "skills" / "skill-manager" / "scripts" / "sm.sh"
    export_sh = repo_root / "scripts" / "export_marketplace.sh"

    # Prepare isolated environment with ONLY python3 + /usr/bin:/bin (no skill-manager or uvx)
    bin_dir = tmp_path / "isolated_bin"
    bin_dir.mkdir()
    py_link = bin_dir / "python3"
    py_link.symlink_to(Path(sys.executable).resolve())

    fake_home = tmp_path / "fake_home"
    fake_home.mkdir()
    env = {
        "HOME": str(fake_home),
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "TERM": "dumb",
    }

    # Prepare parent index.md + local skill + workflow.md
    skills_dir = tmp_path / "skills"
    s1 = skills_dir / "demo-skill"
    (s1 / "scripts").mkdir(parents=True)
    (s1 / "references").mkdir(parents=True)
    (skills_dir / "index.md").write_text("# Index\n## When to Use\n## Instructions\n", encoding="utf-8")
    skill_md = s1 / "SKILL.md"
    skill_md.write_text(
        "---\nname: demo-skill\ndescription: Demo skill\nactivation: resident\n---\n"
        "# Demo\n\n## When to Use\nNow.\n\n## Instructions\nRun.\n",
        encoding="utf-8",
    )
    wf_file = tmp_path / "workflow.md"
    wf_file.write_text("# Workflow\n- 綁定技能：demo-skill\n", encoding="utf-8")

    def run_sm(*args: str) -> dict:
        proc = subprocess.run(
            ["bash", str(sm_sh), *args],
            cwd=str(repo_root),
            env=env,
            text=True,
            capture_output=True,
            timeout=30,
        )
        assert proc.returncode == 0, f"sm.sh {args} failed: stdout={proc.stdout}\nstderr={proc.stderr}"
        return json.loads(proc.stdout)

    # 1. healthcheck via zero-dep fallback_cli.py
    hc = run_sm("healthcheck", "--format", "json")
    assert hc["status"] == "healthy"
    assert hc["code"] == 200
    assert hc["version"] == "0.4.0"
    assert hc.get("engine") == "fallback_stdlib"

    # 2. scan via fallback_cli.py
    sc = run_sm("scan", "--path", str(skills_dir), "--format", "json")
    assert sc["summary"]["valid_skills"] == 1
    assert sc["skills"][0]["name"] == "demo-skill"

    # 3. audit via fallback_cli.py (exercises parent index.md auto-discovery)
    au = run_sm("audit", "--target", str(s1), "--format", "json")
    assert au.get("engine") == "fallback_stdlib"
    assert au["is_compliant"] is True

    # 4. workflow-audit via fallback_cli.py
    wa = run_sm("workflow-audit", "--workflow", str(wf_file), "--target-dir", str(skills_dir), "--format", "json")
    assert wa["total_required"] == 1
    assert wa["installed_count"] == 1

    # 5. Export marketplace package and verify exact 9 files, <= 512 KB, zero forbidden paths
    out_dir = tmp_path / "exported_marketplace"
    exp_proc = subprocess.run(
        ["bash", str(export_sh), "--output", str(out_dir)],
        cwd=str(repo_root),
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert exp_proc.returncode == 0, f"export failed: {exp_proc.stdout}\n{exp_proc.stderr}"

    exported_files = sorted(p.relative_to(out_dir).as_posix() for p in out_dir.rglob("*") if p.is_file())
    expected_files = sorted([
        "LICENSE",
        "README.md",
        "assets/logo.svg",
        "plugin.json",
        "rules/AGENTS.md",
        "skills/skill-manager/SKILL.md",
        "skills/skill-manager/references/commands.md",
        "skills/skill-manager/scripts/fallback_cli.py",
        "skills/skill-manager/scripts/sm.sh",
    ])
    assert exported_files == expected_files
    total_size = sum((out_dir / rel).stat().st_size for rel in exported_files)
    assert total_size <= 512 * 1024
    for forbidden in ("src", "tests", "docs", ".git", "pyproject.toml"):
        assert not (out_dir / forbidden).exists()



@pytest.mark.r3
def test_e2e_v5_track_b_personal_workflow_and_flexible_index(tmp_path, monkeypatch):
    """T-R3-V5-TRACK-B: E2E verification of personal profile, CJK workflow parsing, flexible index.md, and selective completion."""
    from skill_manager.models import PlatformType
    from skill_manager.core.workflow_auditor import (
        audit_workflow_skills,
        complete_workflow_skills,
        find_default_workflow_file,
        load_workflow_profile,
    )

    repo_root = Path(__file__).resolve().parents[2]
    personal_profile = repo_root / "distributions" / "personal" / "profiles" / "multi_agent_workflow.toml"
    prof = load_workflow_profile(personal_profile)

    # 1. Create isolated workspace with .workflow/Workflow-for-Agent/multi_agent_workflow.md and flexible index.md
    ws = tmp_path / "workspace"
    wf_dir = ws / ".workflow" / "Workflow-for-Agent"
    wf_dir.mkdir(parents=True)
    wf_file = wf_dir / "multi_agent_workflow.md"
    wf_file.write_text(
        "# Multi Agent Workflow\n"
        "- 階段 1（綁定：`brainstorming`、`writing-plans`）。\n"
        "- 階段 2（綁定：`tdd`）<br>階段 5（綁定 `verification-before-completion`）\n",
        encoding="utf-8",
    )

    skills_root = ws / ".agents" / "skills"
    skills_root.mkdir(parents=True)
    (skills_root / "index.md").write_text(
        "---\n"
        "required_fields: [name, description]\n"
        "required_sections: [使用時機, 操作指南]\n"
        "recommended_dirs: []\n"
        "---\n"
        "# Personal Skill Schema\n",
        encoding="utf-8",
    )
    # Pre-install brainstorming using bilingual English headings (matched by synonym rules!)
    bs_dir = skills_root / "brainstorming"
    bs_dir.mkdir()
    (bs_dir / "SKILL.md").write_text(
        "---\nname: brainstorming\ndescription: Ideation\n---\n"
        "# brainstorming\n## When to Use\nStart\n## Instructions\nThink\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(ws)
    detected = find_default_workflow_file(start_dir=ws, profile=prof)
    assert detected == wf_file.resolve()

    audit_res = audit_workflow_skills(
        workflow_path=detected,
        platform=PlatformType.UNIVERSAL,
        custom_paths=[str(skills_root)],
        profile=prof,
    )
    by_name = {req.name: req for req in audit_res.skills}
    assert by_name["brainstorming"].status.value == "INSTALLED"
    assert by_name["writing-plans"].status.value == "MISSING"
    assert by_name["test-driven-development"].status.value == "MISSING"
    assert by_name["verification-before-completion"].status.value == "MISSING"

    # 2. Selective completion of only writing-plans
    comp_res = complete_workflow_skills(
        audit_res,
        target_dir=skills_root,
        dry_run=False,
        selected_skills=["writing-plans"],
    )
    assert comp_res.completed_skills == ["writing-plans"]
    assert (skills_root / "writing-plans" / "SKILL.md").is_file()
    assert not (skills_root / "test-driven-development").exists()
