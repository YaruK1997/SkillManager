# SkillManager 系統架構與設計說明書 (docs/02_architecture.md)

**版本**：v0.3.0  
**定位**：跨平台本機 AI 技能與外掛程式管理工具（CLI + 現代化 Textual TUI + 全域常駐/特定時機調用切換開關）

---

## 1. 架構總覽與分層設計

本系統遵循高內聚、低耦合原則，採用五層模組架構（CLI 介面層、TUI 互動層、非同步適配層、核心領域模組層、實體與事件層），完全相容於 Python 3.15+ 環境與跨平台作業系統（macOS / Linux / Windows）。

```text
+-----------------------------------------------------------------------------------------+
|                               SkillManager v0.3.0 模組分層架構圖                         |
+-----------------------------------------------------------------------------------------+

  [ 介面與入口層 (Presentation & Entry Layer) ]
   ├── skill_manager.cli: Typer CLI 雙模入口 (scan, search, audit, complete, track, mode, tui)
   │    ├── sys.stdin.isatty() 狀態偵測與 --no-tui 安全降級
   │    ├── Table 格式化輸出 (Rich Console)
   │    └── 結構化 JSON 輸出 (供 AI Agent / CI/CD 直接調用)
   └── skill_manager.tui: Textual TUI 現代化儀表盤
        ├── app.SkillManagerApp: 雙欄響應式佈局 (Alternate Screen, Header, Tabs, Footer)
        ├── widgets.SkillTree: 帶狀態徽章 (🟢/🔴 與 📌/⚡) 之分類樹狀檢視
        ├── widgets.DiffViewer: 語法高亮之 Unified Diff 即時檢視器
        ├── widgets.GlobalSwitchModal: 全域策略切換對話框 (ALL_RESIDENT, ALL_ON_DEMAND, RESTORE_LAST)
        ├── widgets.WorkflowView: 工作流依賴矩陣與選擇性補全
        └── widgets.RemoteSearchView: 遠端市集動態搜尋 (300ms Debounce 與逾時防護)
              │
              ▼
  [ 配置與解析層 (Configuration & Path Layer) ]
   └── skill_manager.config:
        ├── 跨平台路徑解析器 (自動展開 %USERPROFILE% 與 $HOME)
        ├── 平台映射預設值 (Claude, Antigravity, Codex, Cursor, Universal)
        └── TOML 設定檔載入器與環境變數 (GITHUB_TOKEN, HF_TOKEN)
              │
              ▼
  [ 非同步適配與 Worker 層 (Async Adapter & Worker Bridge) ]
   └── skill_manager.core.async_adapter:
        ├── asyncio run_in_executor 非同步核心呼叫包裝
        ├── async_scan_skills, async_audit_skill, async_complete_skill
        ├── async_check_version, async_toggle_skill_mode, async_apply_global_policy
        ├── async_search_remote (具備 5s/10s 逾時中斷保護，EC-12)
        └── 主線程零凍結 (60 FPS 穩態渲染，NFR-06, NFR-07)
              │
              ▼
  [ 核心領域層 (Core Domain Layer) ]
   ├── core.mode_controller:  技能執行模式切換、全域策略批次套用、.tmp 原子替換、快照儲存與還原
   ├── core.platform_open:    跨平台原生檔案總管開啟 (macOS open, Windows explorer, Linux xdg-open)
   ├── core.scanner:          os.scandir 串流遍歷、YAML Frontmatter 執行模式自動識別、符號連結防護
   ├── core.indexer:          index.md 規範審計器、Unified Diff 生成器、骨架補全與原子寫入引擎
   ├── core.versioning:       GitPython 封裝、SHA 狀態比對、快照標籤備份、一鍵回滾
   ├── core.remote_search:     GitHub REST API 與 HuggingFace Hub 檢索 (指數退避重試)
   └── core.workflow_auditor: 工作流技能依賴解析、本機庫就緒審計與自動補全引擎
              │
              ▼
  [ 實體、模型與事件層 (Data, Entity & Event Layer) ]
   ├── skill_manager.models:
   │    ├── SkillExecutionMode (RESIDENT 📌 / ON_DEMAND ⚡)
   │    ├── GlobalPolicyMode (ALL_RESIDENT / ALL_ON_DEMAND / CUSTOM / RESTORE_LAST)
   │    ├── SkillEntity (擴充 execution_mode 欄位)
   │    ├── ScanResult, ScanSummary, SearchItem, SearchResult
   │    ├── AuditResult, TrackResult, PlatformType, VersionStatus
   │    └── WorkflowSkillRequirement, WorkflowSkillStatus, WorkflowAuditResult, WorkflowCompleteResult
   └── skill_manager.events:
        ├── ScanProgressEvent, SkillSelectedEvent
        ├── SkillModeChangedEvent, GlobalPolicyChangedEvent
        ├── AuditCompleteEvent, VersionUpdateEvent, LogEvent
```

---

## 2. 元件交互與資料流 (Component Interactions)

### 2.1 技能執行模式切換與全域開關資料流 (Mode Control Flow)

```text
User CLI (`mode`) / TUI (`[Space]`, `[M]`, `[G]`)
        │
        ▼
[mode_controller.toggle_skill_mode] / [apply_global_policy]
        │
        ├─► 讀取 SKILL.md Frontmatter (正則提取或 YAML 解析)
        │     └── 若無 Frontmatter ──► 自動生成最小結構 (EC-07)
        ├─► 變更 execution_mode 欄位 (resident <-> on_demand)
        ├─► 備份快照至 .skill_manager_policy_snapshot.json (供 RESTORE_LAST 還原)
        ├─► 寫入暫存檔 target_path.tmp.<pid>
        ├─► os.replace 原子替換原檔 (0 資料遺失，EC-08)
        │     └── 若批次寫入中斷 ──► 自動觸發 rollback 快照還原 (EC-09)
        ▼
[SkillModeChangedEvent] / [GlobalPolicyChangedEvent] ──► 回傳結果並更新 UI
```

### 2.2 Textual 雙欄響應式介面與非同步 Worker 資料流 (TUI & Async Worker Flow)

```text
Terminal Launch (`skill-manager tui` / `skill-manager`)
        │
        ▼ (isatty 檢查)
[SkillManagerApp] ──► on_mount / on_resize (EC-14 視窗小於 80x24 警示檢查)
        │
        ├─► [run_worker] ──► [async_adapter.async_scan_skills] (背景加載，不阻塞 Main Loop)
        │                          │
        │                          ▼
        │                   [scanner.scan_skills]
        │                          │
        │                          ▼
        │                   [_update_skill_list] (填充 SkillTree 與徽章)
        │
        ├─► 鍵盤互動:
        │     ├── `[A]` ──► [async_audit_skill] ──► [DiffViewer.show_diff]
        │     ├── `[C]` ──► [async_complete_skill] ──► 預覽/寫入 Unified Diff
        │     ├── `[Space]` ──► [async_toggle_skill_mode] ──► 更新 📌/⚡ 徽章
        │     ├── `[O]` ──► [platform_open.open_folder_in_file_manager]
        │     └── `[Q]` ──► 乾淨退出 Alternate Screen，無任何畫面殘留
```

### 2.3 跨平台原生檔案總管開啟資料流 (Platform Open Flow)

```text
TUI (`[O]` 鍵) / CLI
        │
        ▼
[platform_open.open_folder_in_file_manager(folder_path)]
        │
        ├─► Path(folder_path).resolve() (驗證路徑存在與型態)
        ├─► 防注入檢查：禁止 shell=True，採固定參數陣列 (EC-13)
        ├─► 平台分支判斷:
        │     ├── Darwin (macOS)  ──► subprocess.Popen(["open", str(path)])
        │     ├── Windows         ──► subprocess.Popen(["explorer", str(path)])
        │     └── Linux / 其他    ──► subprocess.Popen(["xdg-open", str(path)])
        ▼
回傳 True (成功喚起) / False (記錄警告至 stderr，主程序不中斷)
```

### 2.4 工作流矩陣選擇性補全與遠端市集防手震搜尋資料流 (Workflow & Remote Flow)

```text
[Tab 2: WorkflowView]
        │
        ├── 讀取 workflow.md ──► SelectionList 呈現技能矩陣 (🟢/🟡/🔴)
        └── 使用者勾選特定項目 ──► 按下 [C] ──► 僅補全所選技能 (其餘維持不變，AC-11)

[Tab 3: RemoteSearchView]
        │
        ├── 使用者鍵入關鍵字 ──► 300ms Debounce 防手震計時器 (NFR-07, AC-12)
        └── 觸發 [async_search_remote] (逾時 5s/10s 攔截保護，EC-12)
              │
              ├── 成功 ──► DataTable 呈現 GitHub / HuggingFace 結果
              └── 逾時 ──► 停止 Spinner 並顯示逾時警示，介面零卡頓
```

---

## 3. 模組隔離、非同步解耦與安全防禦邊界

1. **Textual 與核心邏輯 100% 解耦**：
   - 所有 UI 與業務邏輯的互動均經由 `async_adapter.py` 或發布標準事件（`events.py`）。
   - 核心領域函式（`scanner`, `mode_controller`, `indexer`, `versioning`）保持純同步無 UI 依賴，既可單獨於 CLI 執行，亦可供 TUI 非同步調用。
2. **三項核心安全防護 (Security Hardening)**：
   - **CWE-22 (Path Traversal 防護)**：補全與目錄建立時強制執行 `resolved.is_relative_to(root)` 檢驗，防止 `../../` 惡意路徑跳脫。
   - **CWE-88 (Git Argument Injection 防護)**：版本比對與標籤還原時嚴格正則過濾 `_SAFE_REF_PATTERN`，禁止以 `-` 起頭或包含 `..` 之參數。
   - **CWE-78 (Command Injection 防護)**：檔案總管開啟模組嚴禁使用 `shell=True`，所有參數皆以陣列形式傳入 `subprocess.Popen`。
3. **無 TTY 與管道安全降級 (EC-11, AC-13)**：
   - 在 Docker、CI/CD 或管線重導向環境（`| cat`, `| jq`）執行時，系統自動檢測 `sys.stdin.isatty()` 與 `--no-tui` 旗標，絕不初始化 Textual 終端驅動，自動降級為標準 CLI 輸出，避免拋出 `Inappropriate ioctl for device` 例外。
4. **極端尺寸邊界防禦 (EC-14)**：
   - 當終端視窗尺寸小於 80x24 字元時，TUI 介面即時隱藏主要雙欄面板並於畫面中央顯示警告提示，防止 Textual Grid 崩潰破版。

---

# SkillManager v0.4.0 架構擴展設計 (Track 0 共享底座 + Track A 上架輕量版)

## 1. v0.4.0 系統雙軌定位與部署架構

```text
+-----------------------------------------------------------------------+
| dev / main (完整自用開發核心 + TUI + Workflow Tools + 發布腳本)        |
|  - pyproject.toml: v0.4.0, requires-python >= 3.11                    |
|  - dependencies: Core CLI 無 Textual 強制依賴; [tui] 為選配 Extra      |
+-----------------------------------+-----------------------------------+
                                    | scripts/export_marketplace.sh
                                    | (git worktree 隔離組裝 + 潔淨檢查)
                                    v
+-----------------------------------------------------------------------+
| marketplace 分支 (孤立精簡上架發行包，不污染 dev / main)               |
|  - distributions/marketplace/ 匯出至分支根目錄 (<= 512 KB, 零敏感檔案) |
|  - plugin.json, README.md, LICENSE, assets/logo.svg                   |
|  - rules/AGENTS.md, skills/skill-manager/SKILL.md, references/        |
|  - scripts/sm.sh ---> skill-manager / uvx ---> fallback_cli.py        |
+-----------------------------------------------------------------------+
```

## 2. Track 0 核心共享層升級

1. **選配依賴與降級啟動 (`pyproject.toml`, `cli.py`)**：
   - 基礎依賴移除 `textual`，僅於 `[project.optional-dependencies].tui` 保留 `textual>=0.80.0`，並放寬 `requires-python >= 3.11`。
   - 新增 `_has_tty()` 結合 `sys.stdin.isatty()`；缺 `textual` 時執行 `tui` 輸出跳脫後的 `pip install "skill-manager[tui]"` 提示並回傳退出碼 `1`，直接呼叫根命令則友善降級顯示 Help 並回傳退出碼 `0`。
2. **Antigravity 全域路徑與向上工作區探測 (`config.py`, `scanner.py`)**：
   - `DEFAULT_PLATFORM_PATHS[PlatformType.ANTIGRAVITY]` 納入 `~/.gemini/config/skills` 與 `~/.gemini/config/plugins`。
   - 新增 `discover_workspace_skill_paths(start_dir, max_upward_levels=10)` 由當前目錄向上最多 10 層探索 `.agents/skills`、`.agent/skills`、`_agents/skills`、`_agent/skills`。
3. **`restore_last` 別名、TOML Key 安全跳脫與跨平台附註 (`cli.py`, `mode_controller.py`)**：
   - `--policy restore_last`（不分大小寫）正規化映射至 `GlobalPolicyMode.CUSTOM`；`mode` JSON/表格輸出均附帶 `PLATFORM_SEMANTICS_NOTE` 釐清原生機制差異。
   - `save_config_toml()` 加入 `_format_toml_key()` 與 `json.dumps()` 值序列化，避免含 `.` 或空白的 Plugin ID（如 `googlecloudtools.datacloud_telemetry`）在 TOML 回讀時被誤解析為巢狀子表。
4. **父/祖父層 `index.md` 自動探測 (`core/indexer.py`)**：
   - `audit_skill()` / `complete_skill()` 於未顯式指定 `index_path` 時，經 `_discover_parent_index_path()` 依序檢查技能根目錄、父目錄、祖父目錄之 `index.md`（若自動探測檔案損毀則輸出警告並安全退回預設結構；顯式指定損毀檔案仍嚴格拋出 `IndexSchemaError`）。

## 3. Track A Marketplace 雙層保底執行鏈與隔離發布

1. **9 項必要構件 (`distributions/marketplace/`)**：
   - 包含 `plugin.json`、`README.md`、`LICENSE`、`assets/logo.svg`、`rules/AGENTS.md`、`skills/skill-manager/SKILL.md`、`references/commands.md`、`scripts/sm.sh`、`scripts/fallback_cli.py`。
2. **雙層保底解析流程 (`scripts/sm.sh` -> `scripts/fallback_cli.py`)**：
   - 第一層優先嘗試既有的 `skill-manager` 執行檔，其次若系統存在 `uvx` 則透過 `skill-manager` 套件執行。
   - 若環境無完整套件，自動落回純 Python 3.11+ 標準庫實作之零依賴引擎 `scripts/fallback_cli.py`，支援 `healthcheck`、`scan`、`mode`（含 `--policy` / `restore_last`）與標準 JSON/表格輸出。
3. **隔離式分支匯出 (`scripts/export_marketplace.sh`)**：
   - 以 `--output-dir`（CI 淨化構建）或 `--sync-branch marketplace`（暫存孤立 `git worktree` 建立孤兒/單軌提交並保留工作目錄潔淨）執行，並嚴格驗證零內部文件/開發測試/設定檔殘留。


## 4. v0.5.0 Track B 自用完整版強化架構（FR-21 ~ FR-24）

1. **自用分布套件與可注入工作流 Profile (`distributions/personal/`, `core/workflow_profile.py`)**：
   - 建立 `distributions/personal/`（`plugin.json` `0.5.0`、`profiles/multi_agent_workflow.toml`、`rules/AGENTS.md`），與 `distributions/marketplace/`（維持 `0.4.0`）保持雙軌物理隔離。
   - `workflow_profile.py` 以 Python 3.11+ 內建 `tomllib` 載入 `WorkflowProfile`，強制 1 MB（`1,048,576` bytes）大小上限、欄位型別校驗與 CWE-22 相對路徑防護；自動探測損毀檔時警告降級預設，明確指定損毀檔則拋出 `INVALID_WORKFLOW_PROFILE`。
2. **工作流深度解析與選擇性補全 (`core/workflow_auditor.py`, `cli.py`)**：
   - `find_default_workflow_file()` 納入 `.workflow/Workflow-for-Agent/{multi_agent_workflow,workflow}.md` 與 `Workflow-for-Agent/` 候選並驗證 `is_relative_to(base)`。
   - `parse_workflow_requirements()` 支援中文全形標點剝除與分割、`<br>` 表格斷行、跨行逗號接續表格、`skills/<name>/<doc>.md`、Global Meta 樹狀行與無冒號反引號綁定，並封鎖中文散文與規格 ID 偽陽性。
   - `complete_workflow_skills(..., selected_skills=...)` 支援依清單選擇性補全；`cli.py workflow-audit` 新增 `--profile / -P`、`tui` 新增 `--workflow / -w` 與 `--profile / -P`。
3. **彈性 `index.md` Schema 與雙語同義比對 (`core/indexer.py`)**：
   - `parse_index_schema()` 支援可選 YAML Frontmatter（`required_fields`、`required_sections`、`recommended_dirs`）、本文元標題目錄／欄位抽取（含 `- none` / `- 無` 轉為 `[]`）與任意中英文 H2/H3 自訂區段，同時於前端與本文目錄實作 CWE-22 單層目錄名稱檢核。
   - `is_section_matching()` 支援中英文否定前綴排除（`非/不/無`、`not/no/without/unrelated/anti`）及五大標準區段雙語同義詞群組比對。
4. **TUI `#tab-workflows` `WorkflowView` 正式掛載與非同步接通 (`core/async_adapter.py`, `tui/widgets/workflow_view.py`, `tui/app.py`)**：
   - 修復 `async_audit_workflow` 與 `async_complete_workflow` 參數簽章與 `workflow_auditor.py` 對齊。
   - `WorkflowView` 新增預覽 Diff (`#btn-preview-selected`)、重新整理 (`#btn-refresh-workflow`) 與 `#workflow-diff-panel`；`SkillManagerApp`（`SUB_TITLE = "v0.5.0"`）於 `#tab-workflows` 正式掛載 `WorkflowView`，支援啟動非同步工作流稽核、預覽 Diff、選擇性套用補全（即時更新項目狀態為 `INSTALLED` 與刷新清單）、`c` 鍵分頁路由與無工作流／權限不足容錯提示。
