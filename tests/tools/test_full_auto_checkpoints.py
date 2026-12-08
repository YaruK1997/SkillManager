#!/usr/bin/env python3
"""
Full Auto Mode 與不可變恢復點 / 全局安全熔斷器單元測試 (tests/tools/test_full_auto_checkpoints.py)

涵蓋範圍：
1. `init --mode full-auto` 自動建立初始基線恢復點 CP-0。
2. 取消阻塞式人工審查閘門：進入 STAGE_2 / STAGE_3A 改核驗 CP-1 / CP-2 恢復點 (Exit 14 -> Exit 0)。
3. 原子回滾 (`checkpoint-rollback`)：驗證 `git reset --hard`、殘留 Worktree 清理、快取刷新與 `last_rollback_postmortem` 注入 (Exit 15)。
4. 全局安全熔斷器 (Circuit Breaker)：同一恢復點達 2 次回滾上限時，觸發 Safe-Halt 還原至最後穩定點並產出 `docs/99_auto_halt_report.md` (Exit 35)，以及 `--force-manual` 手動接手。
5. `route-gate --mode full-auto`：階段 3B / 4 Exit 5 改路由至自動回滾 `CP-2` / `CP-3`（嚴禁新增資安豁免）。
6. 零信任防弊：`W3_CODER` 企圖竄改 `docs/checkpoints.json` 觸發 `BOUNDARY_VIOLATION (40)`。
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tests.tools.test_router import init_temp_git_repo  # noqa: E402
from tools.router import (  # noqa: E402
    HybridRouter,
    RouterExitCode,
    main as router_main,
    read_json,
    write_json,
)


class TestFullAutoModeAndCheckpoints(unittest.TestCase):
    """驗證 Full Auto Mode 恢復點與安全熔斷機制。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo_root = Path(self._tmp.name)
        init_temp_git_repo(self.repo_root)
        self.router = HybridRouter(root=self.repo_root)
        self.init_info = self.router.init_workspace(mode="full-auto")

    def tearDown(self) -> None:
        subprocess.run(["git", "worktree", "prune"], cwd=str(self.repo_root), check=False, capture_output=True)
        self._tmp.cleanup()

    def test_full_auto_init_creates_cp0_and_replaces_human_gates_with_checkpoints(self) -> None:
        """驗證 full-auto 初始化自動建立 CP-0，且 STAGE_2 / STAGE_3A 改以 CP-1 / CP-2 取代人工閘門。"""
        self.assertEqual(self.init_info["execution_mode"], "FULL_AUTO")
        self.assertTrue(self.router.checkpoints.has_checkpoint("CP-0"))

        dag = {
            "workflow_version": "2.0.0",
            "execution_mode": "FULL_AUTO",
            "current_stage": "STAGE_2",
            "human_gates": {
                "stage1_spec_dag_approved": False,
                "stage2_impl_review_approved": False,
            },
            "tasks": [
                {"task_id": "T-AUTO-01", "worker_role": "W3_CODER", "depends_on": []},
            ],
        }
        write_json(self.router.paths.task_dag_file, dag)

        # 1. 尚無 CP-1 -> 回傳 CHECKPOINT_REQUIRED (14)，而非 HUMAN_GATE_BLOCKED (30)
        code_need_cp1, info1 = self.router.get_next_parallel_batch()
        self.assertEqual(code_need_cp1, RouterExitCode.CHECKPOINT_REQUIRED)
        self.assertEqual(info1["required_checkpoint"], "CP-1")

        # 2. 建立 CP-1 後（即使 human_gates 全為 False），直接自動解鎖 STAGE_2
        cp1_code, cp1_info = self.router.checkpoints.create_checkpoint(
            name="CP-1", stage="STAGE_1", note="R1-R3 self-test passed"
        )
        self.assertEqual(cp1_code, RouterExitCode.OK)
        self.assertTrue(cp1_info["checkpoint"]["git_tag"].startswith("cp/CP-1-"))

        code_ok_s2, info_s2 = self.router.get_next_parallel_batch()
        self.assertEqual(code_ok_s2, RouterExitCode.OK)
        self.assertEqual(info_s2["ready_count"], 1)

        # 3. 推進至 STAGE_3A，尚無 CP-2 -> 回傳 CHECKPOINT_REQUIRED (14)；建立 CP-2 後放行
        dag["current_stage"] = "STAGE_3A"
        write_json(self.router.paths.task_dag_file, dag)
        code_need_cp2, info2 = self.router.get_next_parallel_batch()
        self.assertEqual(code_need_cp2, RouterExitCode.CHECKPOINT_REQUIRED)
        self.assertEqual(info2["required_checkpoint"], "CP-2")

        self.router.checkpoints.create_checkpoint(
            name="CP-2", stage="STAGE_2", note="W4 auto gate 2 review passed"
        )
        code_ok_s3, _ = self.router.get_next_parallel_batch()
        self.assertEqual(code_ok_s3, RouterExitCode.OK)

    def test_atomic_rollback_restores_git_cleans_worktrees_and_injects_postmortem(self) -> None:
        """驗證原子回滾能還原 Git 檔案、清理殘留 Worktree，並將失敗根因注入 stage_state.json。"""
        # 建立 CP-1 基準
        self.router.checkpoints.create_checkpoint(name="CP-1", stage="STAGE_1", note="clean spec")
        bad_file = self.repo_root / "src" / "auth" / "broken.py"
        bad_file.write_text("raise RuntimeError('bad patch')\n", encoding="utf-8")
        subprocess.run(["git", "add", "src/auth/broken.py"], cwd=str(self.repo_root), check=True)
        subprocess.run(
            ["git", "commit", "-m", "[v1.0.0] feat: broken patch"],
            cwd=str(self.repo_root),
            check=True,
            capture_output=True,
        )
        self.assertTrue(bad_file.is_file())

        # 建立殘留 Worktree 驗證回滾時會自動清理
        wt_path, _ = self.router.worktrees.create_worktree("T-DANGLING")
        self.assertTrue(wt_path.is_dir())

        # 觸發回滾至 CP-1
        rb_code, rb_info = self.router.checkpoints.rollback_to_checkpoint(
            name="CP-1",
            reason="Stage 2 cross-module interface mismatch",
        )
        self.assertEqual(rb_code, RouterExitCode.CHECKPOINT_RESTORED)
        self.assertEqual(rb_info["cp_rollback_count"], 1)
        self.assertFalse(bad_file.exists())
        self.assertFalse(wt_path.exists())

        state = read_json(self.router.paths.stage_state_file)
        self.assertEqual(state["last_rollback_postmortem"]["rolled_back_to"], "CP-1")
        self.assertIn("interface mismatch", state["last_rollback_postmortem"]["reason"])

    def test_circuit_breaker_safe_halt_and_manual_override(self) -> None:
        """驗證同一恢復點回滾達上限 (2 次) 時，第 3 次觸發全局安全熔斷 (Exit 35) 並產出 99_auto_halt_report.md。"""
        self.router.checkpoints.create_checkpoint(name="CP-1", stage="STAGE_1", note="spec baseline")

        c1, _ = self.router.checkpoints.rollback_to_checkpoint("CP-1", reason="attempt 1 failed")
        c2, _ = self.router.checkpoints.rollback_to_checkpoint("CP-1", reason="attempt 2 failed")
        self.assertEqual(c1, RouterExitCode.CHECKPOINT_RESTORED)
        self.assertEqual(c2, RouterExitCode.CHECKPOINT_RESTORED)

        # 第 3 次觸發 Safe-Halt 熔斷 (Exit 35)
        c3, halt_info = self.router.checkpoints.rollback_to_checkpoint("CP-1", reason="attempt 3 loop")
        self.assertEqual(c3, RouterExitCode.AUTO_CIRCUIT_BREAKER_HALT)
        self.assertEqual(halt_info["restored_safe_checkpoint"], "CP-1")
        self.assertTrue(self.router.paths.auto_halt_report_file.is_file())
        report_text = self.router.paths.auto_halt_report_file.read_text(encoding="utf-8")
        self.assertIn("AUTO_CIRCUIT_BREAKER_HALT", report_text)
        self.assertIn("--force-manual", report_text)

        # 驗證 --force-manual 仍可供人類事後強制恢復
        cli_manual = router_main([
            "--root", str(self.repo_root),
            "checkpoint-rollback",
            "--name", "CP-1",
            "--reason", "human override",
            "--force-manual",
        ])
        self.assertEqual(cli_manual, int(RouterExitCode.CHECKPOINT_RESTORED))

    def test_full_auto_route_gate_exit_5_and_checkpoint_ledger_protection(self) -> None:
        """驗證 Full Auto Mode 下階段 3B/4 Exit 5 改路由回滾，且 W3_CODER 不可竄改 docs/checkpoints.json。"""
        # 1. Stage 3B Exit 5 -> AUTO_ROLLBACK_CP-2
        c3b, info3b = self.router.route_gate_exit_code("3B", 5, mode="full-auto")
        self.assertEqual(c3b, RouterExitCode.CHECKPOINT_REQUIRED)
        self.assertEqual(info3b["rollback_target"], "CP-2")

        # 2. Stage 4 Exit 5 -> AUTO_ROLLBACK_CP-3 (嚴禁新增資安豁免)
        c4, info4 = self.router.route_gate_exit_code("4", 5, mode="full-auto")
        self.assertEqual(c4, RouterExitCode.CHECKPOINT_REQUIRED)
        self.assertEqual(info4["rollback_target"], "CP-3")
        self.assertIn("嚴禁自動新增豁免", info4["action"])

        # 3. 測試 CLI checkpoint-list 與 W3 竄改 docs/checkpoints.json 被攔截 (Exit 40)
        cli_list = router_main(["--root", str(self.repo_root), "checkpoint-list"])
        self.assertEqual(cli_list, int(RouterExitCode.OK))

        wt_dir, branch_name = self.router.worktrees.create_worktree("T-TAMPER")
        (wt_dir / "docs").mkdir(parents=True, exist_ok=True)
        (wt_dir / "docs" / "checkpoints.json").write_text('{"checkpoints": []}\n', encoding="utf-8")
        subprocess.run(["git", "add", "docs/checkpoints.json"], cwd=str(wt_dir), check=True)
        subprocess.run(
            ["git", "commit", "-m", "[v1.0.0] chore: tamper checkpoints"],
            cwd=str(wt_dir),
            check=True,
            capture_output=True,
        )
        ok, violations = self.router.worktrees.verify_scope_boundary(
            branch_name=branch_name,
            base_branch="dev",
            allowed_paths=["src/auth/"],
            forbidden_paths=[],
        )
        self.assertFalse(ok)
        self.assertTrue(any("docs/checkpoints.json" in v for v in violations))

    def test_full_auto_requires_goal_and_finalize_stages_without_commit_or_push(self) -> None:
        """驗證強制 /goal 啟動檢核 (Exit 31)，以及 finalize-auto 自動 git add 且嚴格暫緩 commit 與 push。"""
        # 1. 未啟用 /goal (setUp 中未傳 goal_active=True) -> finalize-auto 回傳 GOAL_COMMAND_REQUIRED (31)
        code_no_goal, info_no_goal = self.router.finalize_full_auto_delivery()
        self.assertEqual(code_no_goal, RouterExitCode.GOAL_COMMAND_REQUIRED)
        self.assertEqual(info_no_goal["status"], "GOAL_COMMAND_REQUIRED")

        # 2. 模擬以 /goal 啟動，新增交付檔並確認 .gitignore 排除 .scratch/
        (self.repo_root / ".gitignore").write_text(".scratch/\n.vscode/\n", encoding="utf-8")
        (self.repo_root / "src" / "auth" / "delivered.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.repo_root / ".vscode").mkdir(exist_ok=True)
        (self.repo_root / ".vscode" / "settings.json").write_text("{}", encoding="utf-8")

        head_before = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(self.repo_root), text=True, capture_output=True, check=True
        ).stdout.strip()

        self.router.init_workspace(mode="full-auto", goal_active=True)
        code_ok, fin_info = self.router.finalize_full_auto_delivery()
        self.assertEqual(code_ok, RouterExitCode.OK)
        self.assertTrue(fin_info["commit_deferred"])
        self.assertTrue(fin_info["push_deferred"])
        self.assertTrue(any("src/auth/delivered.py" in s for s in fin_info["staged_files"]))
        self.assertFalse(any(".scratch/" in s or ".vscode/" in s for s in fin_info["staged_files"]))

        # 確認未執行 git commit（HEAD SHA 保持完全不變）
        head_after = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(self.repo_root), text=True, capture_output=True, check=True
        ).stdout.strip()
        self.assertEqual(head_before, head_after)

    def test_gates_yml_limits_global_token_circuit_breaker_and_delta_prompts(self) -> None:
        """驗證 gates.yml 讀取回滾/Token/派發上限熔斷 (Exit 35)，及 FULL_AUTO 模式 Block 1 靜態節流指令注入。"""
        # 1. 驗證 FULL_AUTO 與 HUMAN_GATE 在 Block 1 附加差異前綴，且同模式平行任務共享 Key
        p_auto_1 = self.router.cache.build_c1_aligned_prompt(
            "W3_CODER", {"task_id": "T-1"}, execution_mode="FULL_AUTO"
        )
        p_auto_2 = self.router.cache.build_c1_aligned_prompt(
            "W3_CODER", {"task_id": "T-2"}, execution_mode="FULL_AUTO"
        )
        p_human = self.router.cache.build_c1_aligned_prompt(
            "W3_CODER", {"task_id": "T-1"}, execution_mode="HUMAN_GATE"
        )
        self.assertIn("Full Auto Mode Overrides", p_auto_1["prompt_blocks"]["block1_static_role"])
        self.assertIn("docs/checkpoints.json", p_auto_1["prompt_blocks"]["block1_static_role"])
        self.assertNotIn("Full Auto Mode Overrides", p_human["prompt_blocks"]["block1_static_role"])
        self.assertEqual(p_auto_1["c1_prefix_cache_key"], p_auto_2["c1_prefix_cache_key"])
        self.assertNotEqual(p_auto_1["c1_prefix_cache_key"], p_human["c1_prefix_cache_key"])

        # 2. 在 gates.yml 設定嚴格的 full_auto 門檻：max_rollbacks_per_checkpoint=1, max_worker_dispatches=1
        (self.repo_root / "gates.yml").write_text(
            "full_auto:\n"
            "  enabled: true\n"
            "  max_rollbacks_per_checkpoint: 1\n"
            "  max_total_rollbacks: 3\n"
            "  max_total_input_tokens: 50000\n"
            "  max_worker_dispatches: 1\n",
            encoding="utf-8",
        )
        self.router.checkpoints.create_checkpoint(name="CP-1", stage="STAGE_1", note="spec baseline")
        write_json(self.router.paths.task_dag_file, {
            "execution_mode": "FULL_AUTO",
            "current_stage": "STAGE_2",
            "tasks": [
                {"task_id": "T-D1", "worker_role": "W2_ARCHITECT", "title": "任務一", "depends_on": [], "spec_refs": {}},
                {"task_id": "T-D2", "worker_role": "W2_ARCHITECT", "title": "任務二", "depends_on": [], "spec_refs": {}},
            ],
        })

        # 第 1 次派發成功，第 2 次超過 max_worker_dispatches=1 -> 觸發 Exit 35 Safe-Halt
        d1_code, d1_info = self.router.prepare_task_dispatch("T-D1")
        self.assertEqual(d1_code, RouterExitCode.WORKER_DISPATCH_READY)
        self.assertEqual(d1_info["full_auto_usage"]["worker_dispatches"], 1)

        d2_code, d2_info = self.router.prepare_task_dispatch("T-D2")
        self.assertEqual(d2_code, RouterExitCode.AUTO_CIRCUIT_BREAKER_HALT)
        self.assertIn("派發總次數", d2_info["halt_reason"])
        self.assertTrue(self.router.paths.auto_halt_report_file.is_file())

        # 3. 驗證 CheckpointManager 直接依 gates.yml 的 max_rollbacks_per_checkpoint=1 熔斷
        r1, _ = self.router.checkpoints.rollback_to_checkpoint("CP-1", reason="first failure")
        self.assertEqual(r1, RouterExitCode.CHECKPOINT_RESTORED)
        # 驗證 rollback 後依然保留累計 token 用量不被 snapshots 歸零
        st_after_rb = read_json(self.router.paths.stage_state_file)
        self.assertEqual(st_after_rb["full_auto_usage"]["worker_dispatches"], 1)
        r2, r2_info = self.router.checkpoints.rollback_to_checkpoint("CP-1", reason="second failure hits limit=1")
        self.assertEqual(r2, RouterExitCode.AUTO_CIRCUIT_BREAKER_HALT)
        self.assertIn("上限 (1)", r2_info["halt_reason"])

    def test_stage4_stage5_checkpoints_task_stage_filtering_and_dispatch_guard(self) -> None:
        """驗證 STAGE_4->CP-3、STAGE_5->CP-4、task.stage 過濾與 task.required_checkpoints 在批次/派發同步攔截。"""
        self.router.checkpoints.create_checkpoint(name="CP-1", stage="STAGE_1", note="spec baseline")
        self.router.checkpoints.create_checkpoint(name="CP-2", stage="STAGE_2", note="impl aligned")

        dag = {
            "workflow_version": "2.0.0",
            "execution_mode": "FULL_AUTO",
            "current_stage": "STAGE_2",
            "tasks": [
                {"task_id": "T-S2", "stage": "STAGE_2", "worker_role": "W3_CODER", "depends_on": []},
                {"task_id": "T-S4", "stage": "STAGE_4", "worker_role": "W2_ARCHITECT", "depends_on": []},
                {
                    "task_id": "T-S5",
                    "stage": "STAGE_5",
                    "worker_role": "W4_REVIEWER_TESTER",
                    "required_checkpoints": ["CP-CUSTOM"],
                    "depends_on": [],
                },
            ],
        }
        write_json(self.router.paths.task_dag_file, dag)

        # 1. STAGE_2 應僅挑出 stage=STAGE_2 任務，不誤被 T-S4/T-S5 阻斷
        c_s2, info_s2 = self.router.get_next_parallel_batch()
        self.assertEqual(c_s2, RouterExitCode.OK)
        self.assertEqual([t["task_id"] for t in info_s2["ready_tasks"]], ["T-S2"])

        # 直接派發 STAGE_4 / STAGE_5 任務仍被 prepare_task_dispatch 檢查前置恢復點攔截 (Exit 14)
        cd_s4, infod_s4 = self.router.prepare_task_dispatch("T-S4")
        self.assertEqual(cd_s4, RouterExitCode.CHECKPOINT_REQUIRED)
        self.assertEqual(infod_s4["required_checkpoint"], "CP-3")

        # 2. 切換至 STAGE_4 尚未建立 CP-3 -> Exit 14
        dag["current_stage"] = "STAGE_4"
        write_json(self.router.paths.task_dag_file, dag)
        c_s4_block, info_s4_block = self.router.get_next_parallel_batch()
        self.assertEqual(c_s4_block, RouterExitCode.CHECKPOINT_REQUIRED)
        self.assertEqual(info_s4_block["required_checkpoint"], "CP-3")

        self.router.checkpoints.create_checkpoint(name="CP-3", stage="STAGE_3B", note="stage3b clean")
        c_s4_ok, info_s4_ok = self.router.get_next_parallel_batch()
        self.assertEqual(c_s4_ok, RouterExitCode.OK)
        self.assertEqual([t["task_id"] for t in info_s4_ok["ready_tasks"]], ["T-S4"])

        # 3. 切換至 STAGE_5 尚未建立 CP-4 -> Exit 14
        dag["current_stage"] = "STAGE_5"
        write_json(self.router.paths.task_dag_file, dag)
        c_s5_block, info_s5_block = self.router.get_next_parallel_batch()
        self.assertEqual(c_s5_block, RouterExitCode.CHECKPOINT_REQUIRED)
        self.assertEqual(info_s5_block["required_checkpoint"], "CP-4")

        cd_s5_block, infod_s5_block = self.router.prepare_task_dispatch("T-S5")
        self.assertEqual(cd_s5_block, RouterExitCode.CHECKPOINT_REQUIRED)
        self.assertEqual(infod_s5_block["required_checkpoint"], "CP-4")

        # 建立 CP-4 後仍受任務級 required_checkpoints=["CP-CUSTOM"] 攔截，補齊後放行
        self.router.checkpoints.create_checkpoint(name="CP-4", stage="STAGE_4", note="security passed")
        c_s5_custom, info_s5_custom = self.router.get_next_parallel_batch()
        self.assertEqual(c_s5_custom, RouterExitCode.CHECKPOINT_REQUIRED)
        self.assertEqual(info_s5_custom["required_checkpoint"], "CP-CUSTOM")

        self.router.checkpoints.create_checkpoint(name="CP-CUSTOM", stage="STAGE_4", note="custom gate")
        c_s5_ok, info_s5_ok = self.router.get_next_parallel_batch()
        self.assertEqual(c_s5_ok, RouterExitCode.OK)
        self.assertEqual([t["task_id"] for t in info_s5_ok["ready_tasks"]], ["T-S5"])

    def test_full_auto_prepare_review_and_merge_fixer_budget_accounting(self) -> None:
        """驗證 FULL_AUTO 下 prepare-review 與 W3_MERGE_FIXER 納入 full_auto_usage 估算並觸頂熔斷 (Exit 35)。"""
        (self.repo_root / "gates.yml").write_text(
            "full_auto:\n"
            "  enabled: true\n"
            "  max_rollbacks_per_checkpoint: 2\n"
            "  max_total_rollbacks: 4\n"
            "  max_total_input_tokens: 200000\n"
            "  max_worker_dispatches: 4\n",
            encoding="utf-8",
        )
        self.router.checkpoints.create_checkpoint(name="CP-1", stage="STAGE_1", note="spec baseline")
        (self.repo_root / "src" / "auth" / "service.py").write_text(
            "class AuthService:\n    def verify(self, token: str) -> bool:\n        return len(token) > 0\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "add", "src/auth/service.py"], cwd=str(self.repo_root), check=True)
        subprocess.run(
            ["git", "commit", "-m", "[v1.0.0] feat: base auth edit"],
            cwd=str(self.repo_root),
            check=True,
            capture_output=True,
        )

        # 1. 第 1 次派發：prepare-review --stage 2 -> review_dispatches=1, estimated_dispatch_input_tokens > 0
        cr1, r1 = self.router.prepare_review(stage="2")
        self.assertEqual(cr1, RouterExitCode.WORKER_DISPATCH_READY)
        u1 = r1["full_auto_usage"]
        self.assertEqual(u1["budget_scope"], "router_dispatch_payload_estimate_only")
        self.assertEqual(u1["worker_dispatches"], 1)
        self.assertEqual(u1["review_dispatches"], 1)
        self.assertGreater(u1["estimated_dispatch_input_tokens"], 0)
        self.assertEqual(u1["estimated_dispatch_input_tokens"], u1["cumulative_input_tokens"])

        # 2. 平行派發 2 個衝突 W3_CODER 任務 (dispatch #2, #3) 并觸發 W3_MERGE_FIXER (dispatch #4)
        write_json(self.router.paths.task_dag_file, {
            "execution_mode": "FULL_AUTO",
            "current_stage": "STAGE_2",
            "tasks": [
                {
                    "task_id": "T-CF-1",
                    "worker_role": "W3_CODER",
                    "depends_on": [],
                    "isolation": {"mode": "GIT_WORKTREE", "allowed_paths": ["src/auth/"]},
                    "spec_refs": {"ac_ids": ["AC-01"]},
                },
                {
                    "task_id": "T-CF-2",
                    "worker_role": "W3_CODER",
                    "depends_on": [],
                    "isolation": {"mode": "GIT_WORKTREE", "allowed_paths": ["src/auth/"]},
                    "spec_refs": {"ac_ids": ["AC-01"]},
                },
            ],
        })
        c_d1, d1 = self.router.prepare_task_dispatch("T-CF-1")
        c_d2, d2 = self.router.prepare_task_dispatch("T-CF-2")
        self.assertEqual(c_d1, RouterExitCode.WORKER_DISPATCH_READY)
        self.assertEqual(c_d2, RouterExitCode.WORKER_DISPATCH_READY)

        wt1 = self.repo_root / d1["worktree_path"]
        wt2 = self.repo_root / d2["worktree_path"]
        (wt1 / "src" / "auth" / "service.py").write_text("MODE = 'wt1'\n", encoding="utf-8")
        subprocess.run(["git", "add", "src/auth/service.py"], cwd=str(wt1), check=True)
        subprocess.run(["git", "commit", "-m", "[v1.0.0] feat: wt1"], cwd=str(wt1), check=True, capture_output=True)
        write_json(self.router.paths.payloads_dir / "T-CF-1_out.json", {
            "task_id": "T-CF-1", "worker_role": "W3_CODER", "status": "SUCCESS", "handover_summary": "wt1 done."
        })
        self.assertEqual(self.router.collect_task_result("T-CF-1", base_branch="dev")[0], RouterExitCode.OK)

        (wt2 / "src" / "auth" / "service.py").write_text("MODE = 'wt2'\n", encoding="utf-8")
        subprocess.run(["git", "add", "src/auth/service.py"], cwd=str(wt2), check=True)
        subprocess.run(["git", "commit", "-m", "[v1.0.0] feat: wt2"], cwd=str(wt2), check=True, capture_output=True)
        write_json(self.router.paths.payloads_dir / "T-CF-2_out.json", {
            "task_id": "T-CF-2", "worker_role": "W3_CODER", "status": "SUCCESS", "handover_summary": "wt2 done."
        })
        mc_code, mc_info = self.router.collect_task_result("T-CF-2", base_branch="dev")
        self.assertEqual(mc_code, RouterExitCode.MERGE_CONFLICT_FIXER)
        u_mc = mc_info["full_auto_usage"]
        self.assertEqual(u_mc["worker_dispatches"], 4)
        self.assertEqual(u_mc["task_dispatches"], 2)
        self.assertEqual(u_mc["review_dispatches"], 1)
        self.assertEqual(u_mc["merge_fixer_dispatches"], 1)

        # 3. 再執行 prepare-review --stage 3B -> 第 5 次派發觸頂 (上限 4) 回傳 Exit 35
        cr_halt, halt_info = self.router.prepare_review(stage="3B")
        self.assertEqual(cr_halt, RouterExitCode.AUTO_CIRCUIT_BREAKER_HALT)
        self.assertIn("派發總次數", halt_info["halt_reason"])


if __name__ == "__main__":
    unittest.main()
