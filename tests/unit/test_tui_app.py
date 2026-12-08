"""Unit tests for Textual TUI main app (T-S2-05-TUI-APP, FR-10, EC-14, AC-10)."""

from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest

from skill_manager.tui.app import SkillManagerApp
from skill_manager.models import SkillEntity, SkillExecutionMode, PlatformType
from skill_manager.events import SkillModeChangedEvent


@pytest.fixture
def mock_app():
    return SkillManagerApp()


def test_tui_app_init(mock_app):
    assert mock_app.TITLE == "SkillManager Dashboard"
    assert mock_app.SUB_TITLE == "v0.5.0"
    binding_keys = [b.key for b in mock_app.BINDINGS]
    assert "q" in binding_keys
    assert "slash" in binding_keys
    assert "space" in binding_keys
    assert "o" in binding_keys


def test_check_terminal_size_ec14(mock_app):
    # Test boundary < 80x24 (EC-14)
    assert mock_app.check_terminal_size(79, 24) is True
    assert mock_app.is_screen_too_small is True

    assert mock_app.check_terminal_size(80, 23) is True
    assert mock_app.is_screen_too_small is True

    assert mock_app.check_terminal_size(60, 15) is True
    assert mock_app.is_screen_too_small is True

    # Test valid >= 80x24
    assert mock_app.check_terminal_size(80, 24) is False
    assert mock_app.is_screen_too_small is False

    assert mock_app.check_terminal_size(120, 40) is False
    assert mock_app.is_screen_too_small is False


@pytest.mark.anyio
async def test_tui_app_headless_run():
    app = SkillManagerApp()
    async with app.run_test(size=(100, 30)) as pilot:
        # Check components mounted
        assert app.query_one("#tabs") is not None
        assert app.query_one("#filter-input") is not None
        assert app.query_one("#metadata-panel") is not None
        assert app.query_one("#diff-panel") is not None

        # Check EC-14 warning is hidden on 100x30
        warning = app.query_one("#size-warning")
        assert warning.display is False


@pytest.mark.anyio
async def test_tui_app_filtering_and_selection(tmp_path):
    s1 = SkillEntity(
        id="skill-alpha",
        name="Skill Alpha",
        path=str(tmp_path / "alpha"),
        execution_mode=SkillExecutionMode.RESIDENT,
    )
    s2 = SkillEntity(
        id="skill-beta",
        name="Skill Beta",
        path=str(tmp_path / "beta"),
        execution_mode=SkillExecutionMode.ON_DEMAND,
    )

    app = SkillManagerApp()
    app.skills = [s1, s2]

    async with app.run_test(size=(100, 30)) as pilot:
        app._update_skill_list()
        assert app.selected_skill == s1

        # Test filter
        app._update_skill_list(filter_text="beta")
        # Ensure filtering doesn't crash and works
        app._update_detail_panels()


@pytest.mark.anyio
async def test_tui_app_toggle_mode_action(tmp_path):
    s = SkillEntity(
        id="skill-toggle",
        name="Skill Toggle",
        path=str(tmp_path / "toggle"),
        execution_mode=SkillExecutionMode.RESIDENT,
    )
    app = SkillManagerApp()
    app.skills = [s]
    app.selected_skill = s

    with patch("skill_manager.tui.app.async_toggle_skill_mode") as mock_toggle:
        mock_toggle.return_value = SkillModeChangedEvent(
            skill_name="Skill Toggle",
            platform="universal",
            old_mode=SkillExecutionMode.RESIDENT,
            new_mode=SkillExecutionMode.ON_DEMAND,
            skill_path=s.path,
            success=True,
        )

        async with app.run_test(size=(100, 30)) as pilot:
            await app.action_toggle_mode()
            assert s.execution_mode == SkillExecutionMode.ON_DEMAND


@pytest.mark.anyio
async def test_tui_app_open_folder_action(tmp_path):
    s = SkillEntity(
        id="skill-open",
        name="Skill Open",
        path=str(tmp_path / "open"),
    )
    app = SkillManagerApp()
    app.selected_skill = s

    with patch("skill_manager.tui.app.open_folder_in_file_manager") as mock_open:
        mock_open.return_value = True
        async with app.run_test(size=(100, 30)) as pilot:
            app.action_open_folder()
            mock_open.assert_called_once_with(s.path)


@pytest.mark.anyio
@pytest.mark.r1
async def test_t_r1_ac_24_tui_tab_workflows_selective_completion(tmp_path):
    """T-R1-AC-24 / NFR-16 (Source: AC-24, NFR-16): Mount WorkflowView in #tab-workflows, preview diff, and selectively apply."""
    import time
    from textual.widgets import SelectionList, TabbedContent
    from skill_manager.models import WorkflowSkillStatus
    from skill_manager.tui.widgets.workflow_view import WorkflowView

    wf_file = tmp_path / "workflow.md"
    wf_file.write_text("- skills/wf-one/SKILL.md\n- skills/wf-two/SKILL.md\n", encoding="utf-8")
    target_dir = tmp_path / "skills_out"
    target_dir.mkdir()

    t0 = time.perf_counter()
    app = SkillManagerApp(
        custom_paths=[str(target_dir)],
        platform=PlatformType.UNIVERSAL,
        workflow_path=wf_file,
        workflow_target_dir=target_dir,
    )
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        tabs = app.query_one("#tabs", TabbedContent)
        tabs.active = "tab-workflows"
        wf_view = app.query_one("#workflow-view", WorkflowView)
        sel_list = wf_view.query_one("#workflow-selection-list", SelectionList)

        # Select only wf-one
        sel_list.deselect_all()
        sel_list.select("wf-one")
        assert wf_view.get_selected_skill_names() == ["wf-one"]

        # Preview dry-run: must not write to disk
        wf_view.query_one("#btn-preview-selected").press()
        await pilot.pause()
        assert not (target_dir / "wf-one").exists()
        assert "wf-one" in str(wf_view.query_one("#workflow-diff-panel").render())

        # Apply selective completion: wf-one created, wf-two untouched
        wf_view.query_one("#btn-complete-selected").press()
        await pilot.pause()
        assert (target_dir / "wf-one" / "SKILL.md").is_file()
        assert not (target_dir / "wf-two").exists()
        wf_one_item = [it for it in wf_view._items if it.name == "wf-one"][0]
        assert wf_one_item.status == WorkflowSkillStatus.INSTALLED

    elapsed = time.perf_counter() - t0
    assert elapsed <= 5.0


@pytest.mark.anyio
@pytest.mark.r2
async def test_t_r2_ec_22_tui_workflow_empty_selection(tmp_path):
    """T-R2-EC-22 (Source: EC-22): Clicking preview/complete with empty selection writes 0 files and stays responsive."""
    from textual.widgets import SelectionList
    from skill_manager.tui.widgets.workflow_view import WorkflowView

    wf_file = tmp_path / "workflow.md"
    wf_file.write_text("- skills/wf-empty-sel/SKILL.md\n", encoding="utf-8")
    target_dir = tmp_path / "target"

    app = SkillManagerApp(
        custom_paths=[str(tmp_path)],
        platform=PlatformType.UNIVERSAL,
        workflow_path=wf_file,
        workflow_target_dir=target_dir,
    )
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        wf_view = app.query_one("#workflow-view", WorkflowView)
        sel_list = wf_view.query_one("#workflow-selection-list", SelectionList)
        sel_list.deselect_all()

        wf_view.query_one("#btn-complete-selected").press()
        await pilot.pause()
        assert not target_dir.exists()
        assert "No skills selected" in str(wf_view.query_one("#workflow-status-label").render())


@pytest.mark.anyio
@pytest.mark.r2
async def test_t_r2_ec_27_tui_missing_workflow_and_permission_error(tmp_path):
    """T-R2-EC-27 (Source: EC-27): Missing workflow or PermissionError during completion is handled gracefully."""
    from textual.widgets import SelectionList
    from skill_manager.tui.widgets.workflow_view import WorkflowView

    # 1. Missing workflow file
    missing_wf = tmp_path / "does_not_exist.md"
    app_missing = SkillManagerApp(
        custom_paths=[str(tmp_path)],
        platform=PlatformType.UNIVERSAL,
        workflow_path=missing_wf,
    )
    async with app_missing.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        await app_missing.workers.wait_for_complete()
        await pilot.pause()
        wf_view = app_missing.query_one("#workflow-view", WorkflowView)
        assert "No workflow" in str(wf_view.query_one("#workflow-status-label").render())

    # 2. PermissionError during selective completion
    wf_file = tmp_path / "workflow.md"
    wf_file.write_text("- skills/perm-denied-skill/SKILL.md\n", encoding="utf-8")
    app_perm = SkillManagerApp(
        custom_paths=[str(tmp_path)],
        platform=PlatformType.UNIVERSAL,
        workflow_path=wf_file,
        workflow_target_dir=tmp_path / "out",
    )
    with patch("skill_manager.tui.app.async_complete_workflow", side_effect=PermissionError("WRITE_PERMISSION_DENIED")):
        async with app_perm.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            await app_perm.workers.wait_for_complete()
            await pilot.pause()
            wf_view = app_perm.query_one("#workflow-view", WorkflowView)
            sel_list = wf_view.query_one("#workflow-selection-list", SelectionList)
            sel_list.select_all()
            wf_view.query_one("#btn-complete-selected").press()
            await pilot.pause()
            assert "Completion error" in str(wf_view.query_one("#workflow-status-label").render())


def test_cli_tui_passes_workflow_and_profile(tmp_path):
    """T-R1-AC-24: CLI tui --workflow and --profile forward paths to SkillManagerApp."""
    from typer.testing import CliRunner
    from skill_manager.cli import app as cli_app

    wf = tmp_path / "wf.md"
    wf.write_text("# wf", encoding="utf-8")
    prof = tmp_path / "prof.toml"
    prof.write_text('[profile]\nname = "p"\nversion = "1.0"\n', encoding="utf-8")

    runner = CliRunner()
    with patch("skill_manager.cli._has_tty", return_value=True), patch(
        "skill_manager.tui.app.SkillManagerApp"
    ) as mock_cls:
        res = runner.invoke(cli_app, ["tui", "--workflow", str(wf), "--profile", str(prof)])
        assert res.exit_code == 0
        assert mock_cls.called
        _, kwargs = mock_cls.call_args
        assert kwargs["workflow_path"] == wf.resolve()
        assert kwargs["workflow_profile_path"] == prof.resolve()
        mock_cls.return_value.run.assert_called_once()
