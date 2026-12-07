# SkillManager Skill 化可行性評估與雙軌分割設計

本文件評估將 **SkillManager (`v0.3.0`)** 包裝為 AI Agent Skill / Plugin（以 Google Antigravity Customization System 為主要目標平台）之技術可行性、上架 Agent Marketplace 後的易用性，並確立 **「自用完整版（Personal Edition）」與「上架輕量版（Marketplace Edition）」之雙軌分割架構**。

- **評估基準版本**：`v0.3.0`（依據 [`pyproject.toml`](../pyproject.toml) 與 `src/skill_manager/` 現有程式碼）
- **更新日期**：`2026-12-06`
- **當前狀態**：已拍板定案（獨立發布分支 `marketplace`、優先執行 Track 0 + Track A、採完整五階段流程立項 `v0.4.0`）
- **驗證範圍說明**：本報告結論係基於專案原始碼（`cli.py`、`config.py`、`models.py`、`core/`、`tui/`）與 Antigravity Customization 規範之靜態盤點；另已於主機以 Python 3.14.7 通過 AST 解析驗證 `src/` 全數 22 支 `.py` 檔，確認實際最高標準庫需求僅為 Python 3.11 內建的 `tomllib`。評估期間主機環境未安裝 `uv` 且 `.venv` 為容器建置之 Linux 環境，故本報告不含本機實機執行 `skill-manager` CLI 之實測輸出。

---

## 核心結論

**技術上高度可行；但「自用現狀」與「商店上架」需求衝突，不應打包同一份產物直接上架。**

1. **為何不可直接以現狀上架**：Agent Marketplace 安裝 Plugin 只會複製目錄檔案，不會自動執行 `pip install` 或幫外部用戶安裝 `uv` / Python 3.15。現行 [`pyproject.toml`](../pyproject.toml#L10-L24) 鎖死 `requires-python = ">=3.15"` 並綁定 8 個重依賴套件（含 `textual`），若現狀直包上架，多數用戶在安裝後第一次對話就會遇到環境失敗。
2. **核心架構策略（單核雙軌發行）**：保留並修補 `src/skill_manager/core/` 作為**單一共用核心**，將發行層分割為：
   - **自用完整版（Personal / Full Edition）**：面向個人／團隊開發環境，保留 CLI、Textual TUI、Docker 容器部署，以及針對 [`Workflow-for-Agent/multi_agent_workflow.md`](../Workflow-for-Agent/multi_agent_workflow.md) 的客製工作流解析與實驗性功能。
   - **上架輕量版（Marketplace Edition）**：面向商店外部一般用戶，剝離 TUI 與容器依賴、放寬 Python 至 `>=3.11`，並於 Plugin 內建「`skill-manager` → `uvx` → 零第三方依賴標準庫保底腳本」雙層啟動鏈，確保點選 Install 後**開箱即用**；交付物亦透過匯出腳本淨化，不夾帶專案內部開發與治理工件。
3. **純 Markdown Skill 仍不建議**：寫入類操作依賴 PID 隔離原子寫入（`.tmp.<pid>` + `Path.replace()`）、批次例外回滾、`os.scandir` 符號連結防迴圈與 Git snapshot tag 安全升級，必須保留確定性 Python 執行層。

---

## 1. 上架商店（Marketplace）易用性評估

當目標從「本機自用」轉為「上架 Agent Marketplace 供一般用戶一鍵安裝」時，評估重點由功能數量轉向 **Onboarding 零阻力**、**結果準確度** 與 **跨目錄修改信任感**。

| 評估維度 | 現況直接上架 | 調整為上架輕量版後 | 關鍵原因分析 |
| :--- | :--- | :--- | :--- |
| **首次開箱體驗 (Onboarding)** | **極差** | **高** | [`pyproject.toml`](../pyproject.toml#L10-L24) 要求 `>=3.15` 並強制安裝 `textual` 等 8 個套件，外部用戶本機多無 `uv` 或 Python 3.15；改成 `>=3.11`、拆離 `[tui]` 並內附標準庫保底腳本後，連 macOS 內建 `python3` 也能立刻完成核心掃描與審計。 |
| **對話互動體驗 (UX)** | **高** | **高** | 透過 `plugin.json` 提供 `displayName`、`logo` 與 3 條 `suggestedPrompts`，使用者無須記憶 CLI 參數，點選提示詞即由 Agent 呼叫 `--format json` 並消化長輸出與 Diff。 |
| **功能準確度與差異化** | **中低** | **高** | Antigravity 內建 `plugin` skill 已可管理 Antigravity 自身 Plugin 生命週期；SkillManager 上架的不可替代賣點是 **跨平台治理（Claude / Antigravity / Codex / Cursor）**、**工作流依賴審計補全** 與 **Git 版本升級回滾**。先行修補 Gap 1 / Gap 3 / Gap 5 才能避免首次試用即漏掃或失敗。 |
| **安全與信任感 (Trust)** | **中** | **高** | 會修改 `~/.claude/`、`~/.cursor/`、`~/.gemini/` 的第三方 Plugin 容易引發戒心；透過 `rules/AGENTS.md` 鎖定「唯讀直出、寫入必先 dry-run 展示 Diff 與影響清單並獲同意、禁碰 `builtin/` 與本 Plugin 自身」，可大幅提高信任與上架審核通過率。 |

### 上架商店三種分發方案比較

| 方案 | 外部用戶點「Install」後的實際體驗 | 優點 | 缺點 | 上架推薦度 |
| :--- | :--- | :--- | :--- | :--- |
| **方案 1：現狀直包 CLI** | 絕大多數用戶首次觸發即報 `command not found` 或 Python 版本不符，需自行進終端安裝環境 | 開發最快 | **安裝即無法執行**，商店留存率極低 | ❌ 不推薦 |
| **方案 2：Plugin + 輕量化 PyPI (`>=3.11`) + 雙層啟動器（含零依賴保底）** ⭐ | 1. 若有 `skill-manager` 或 `uv` ➔ 自動呼叫完整引擎<br>2. 若兩者皆無 ➔ **自動降級執行內附標準庫保底腳本**完成 `scan` / `audit` / `workflow-audit` 唯讀功能；僅遠端搜尋或 Git 升級才提示安裝一行指令 | 1. **100% 開箱即用**<br>2. 拆離 `textual` 後套件輕量化<br>3. 不會在啟動時因 MCP Server 失敗出現紅字錯誤 | 需維護一份精簡標準庫保底腳本（約 150–200 行，僅含唯讀邏輯）並將主套件發布至 PyPI | ⭐ **最推薦（上架首版）** |
| **方案 3：Plugin + Stdio MCP Server (`mcp_config.json`)** | Plugin 啟用時 Language Server 即於背景啟動 MCP Server 進程（例如 `uvx skill-manager mcp`） | 強型別 Tool JSON Schema、參數零拼錯風險、唯讀工具容易實體隔離 | 若用戶機器沒有 `uv` 或對應 Python，**一安裝即連線失敗並於 UI 報錯** | ⚠️ 列為 **v0.5.0 進階版** |

---

## 2. 自用版 vs 上架版雙軌分割架構

### 2.1 定位與功能邊界對照

| 切分面向 | 自用完整版（Personal / Full Edition） | 上架輕量版（Marketplace Edition） |
| :--- | :--- | :--- |
| **目標對象** | 作者本人與專案內部團隊開發環境 | Agent Marketplace 下載安裝的外部一般使用者 |
| **執行介面** | Full CLI + Textual TUI（`[tui]`）+ Docker (`Dockerfile` / `docker-compose.yml`) + 自用 Plugin | **Agent Skill / Plugin 優先**（排除 `tui` 與容器流程），背景支援雙層 CLI / 保底啟動器 |
| **Python 門檻與依賴** | `>=3.11`（可於本機或容器安裝完整 `[tui]` 與全套套件） | 核心 `>=3.11` 並拆離 `textual`；Plugin 內附零第三方依賴標準庫保底腳本（唯讀直通） |
| **工作流解析依據** | 預設與客製 Profile 支援 [`Workflow-for-Agent/workflow.md`](../Workflow-for-Agent/workflow.md) 與 [`multi_agent_workflow.md`](../Workflow-for-Agent/multi_agent_workflow.md) 語法與中文標點 | 通用標準格式（`./workflow.md`、`./WORKFLOW.md`、`./.agents/workflow.md`、`./docs/workflow.md`），不寫死特定中文工作流規則 |
| **`execution_mode` 處理** | 預留空間可實驗 Antigravity `always_on` Rule Adapter（不影響上架包） | **僅誠實標註跨平台語意差異**，不擅自寫入外部用戶的 Rules 目錄 |
| **安全邊界** | 完整功能授權，配合專案流程規範與閘門腳本 | `rules/AGENTS.md` 強制：禁止修改 `builtin/` 與本 Plugin 自身；寫入前必須先 dry-run 並獲使用者明確確認；不讀取或回顯 Token 原值 |
| **打包與交付產物** | 完整開發倉庫（含 `docs/`、`tools/`、`tests/`、`Workflow-for-Agent/`） | 經 `scripts/export_marketplace.sh` 淨化產出：僅含 `plugin.json`、`README.md`、`LICENSE`、`rules/`、`skills/`（零內部文件與開發工具） |

### 2.2 倉庫切分策略比較：單一 Repo 雙軌 vs 一開始拆雙 Repo

| 策略 | 做法說明 | 優點 | 缺點 | 結論 |
| :--- | :--- | :--- | :--- | :--- |
| **單一 Repo 雙軌 + 淨化匯出腳本（獨立發布分支 `marketplace`）** ⭐ | 共用 `src/skill_manager/`；於 `dev` 分支維護 `distributions/marketplace/` 與 `distributions/personal/`，透過 `scripts/export_marketplace.sh --sync-branch marketplace` 將純淨產物同步至獨立 `marketplace` 分支（根目錄即為 `plugin.json`、`README.md`、`LICENSE`、`assets/`、`rules/`、`skills/`，完全不含內部開發與治理檔案） | 1. `core/` 修一個 Bug（例如路徑掃描或原子寫入），雙版本同步受益，無同步分叉風險<br>2. 可共用單一測試與階段 3B/4 資安閘門<br>3. 上架交付物透過獨立 `marketplace` 分支實現與開發文件物理隔離 | 需撰寫與維護一支匯出/檢查腳本確保獨立分支與發布包不混入內部開發文件 | ⭐ **已拍板採用** |
| **一開始就拆雙 Repo** | 把上架版完全複製獨立成新倉庫維護 | 公開倉庫乾淨直覺 | 每修一個底層掃描或寫入 Bug 都要跨兩個 Repo 手動搬運，雙倍維護與測試負擔 | ❌ 現階段不建議 |

### 2.3 雙軌目錄結構與相依拓撲

```mermaid
flowchart TB
  CORE["共用核心層: src/skill_manager/ (cli.py, config.py, models.py, core/)"]
  TUI["選配終端介面: src/skill_manager/tui/ (extras: tui)"]

  subgraph PERSONAL ["自用完整版 (Personal Edition)"]
    P_CONF["distributions/personal/ (自用 Plugin + Workflow-for-Agent Profile)"]
    P_DOCKER["Dockerfile / docker-compose.yml / deploy.sh"]
    P_WF["Workflow-for-Agent/ & tools/ (五階段多 Agent 治理工件)"]
  end

  subgraph MARKET ["上架輕量版 (Marketplace Edition)"]
    M_DIR["distributions/marketplace/"]
    M_META["plugin.json (displayName, logo, 3 suggestedPrompts) + README.md + LICENSE"]
    M_RULE["rules/AGENTS.md (寫入前 dry-run + 人工確認鐵律)"]
    M_SKILL["skills/skill-manager/SKILL.md + references/commands.md"]
    M_SH["scripts/sm.sh (skill-manager -> uvx -> fallback_cli.py)"]
  end

  EXPORT["scripts/export_marketplace.sh (淨化打包 / 上架檢核)"]
  STORE["Agent Marketplace 發布包"]

  CORE --> P_CONF
  TUI --> P_CONF
  CORE --> P_DOCKER
  CORE -->|"PyPI 發行 / uvx"| M_SH
  M_DIR --> M_META
  M_DIR --> M_RULE
  M_DIR --> M_SKILL
  M_SKILL --> M_SH
  M_DIR --> EXPORT --> STORE
```

建議新增於倉庫之分布目錄如下（開發期自用與上架各自掛載測試，互不干擾）：

```text
SkillManager/
├── src/skill_manager/                   # [共用] 核心引擎 (cli, config, models, core/) 與選配 tui/
├── pyproject.toml                       # [共用] requires-python >= 3.11; textual 拆為 [project.optional-dependencies].tui
├── distributions/
│   ├── marketplace/                     # [上架版乾淨根目錄] 匯出即可直上商店或軟連結測試
│   │   ├── plugin.json                  # name, displayName, description, logo, 3 suggestedPrompts, author, license
│   │   ├── README.md                    # 面向外部用戶之安裝與使用說明（Agent 不載入）
│   │   ├── LICENSE                      # MIT License
│   │   ├── assets/
│   │   │   └── logo.svg                 # 正方形高對比圖示（內含約 10% 留白）
│   │   ├── rules/
│   │   │   └── AGENTS.md                # 安全邊界：寫入必先 dry-run 確認、禁碰 builtin/ 與本 Plugin
│   │   └── skills/
│   │       └── skill-manager/
│   │           ├── SKILL.md             # 觸發條件、雙層執行引導、寫入確認流程（不含內部專案詞彙）
│   │           ├── references/
│   │           │   └── commands.md      # CLI 旗標、JSON Schema 範例與退出碼 (1-7) 對照（按需讀取）
│   │           └── scripts/
│   │               ├── sm.sh            # 雙層啟動器：skill-manager -> uvx skill-manager -> fallback_cli.py
│   │               └── fallback_cli.py  # 零第三方依賴標準庫保底腳本（覆蓋 scan / audit / workflow-audit）
│   └── personal/                        # [自用版] 個人／團隊專屬擴充與 Workflow-for-Agent 設定
│       ├── plugin.json                  # 本機開發版 Plugin 宣告
│       ├── profiles/
│       │   └── multi_agent_workflow.toml# 專案工作流萃取規則 Profile（綁定/調用/中文標點規則）
│       └── rules/
│           └── AGENTS.md
└── scripts/
    └── export_marketplace.sh            # 驗證並輸出純淨 distributions/marketplace/ 打包產物
```

---

## 3. CLI 子指令適配矩陣（自用 vs 上架版對照）

依據 [`cli.py`](../src/skill_manager/cli.py) 與各核心模組實作盤點各子指令的讀寫行為、退出碼與雙軌覆蓋策略：

| 子指令 | 讀 / 寫 / 網路 | 失敗退出碼 | 上架版 Skill 涵蓋策略 | 自用版策略 |
| :--- | :--- | :--- | :--- | :--- |
| `scan` | 純本地讀取（含讀取本地 `.git` remote URL） | `2`（無效 platform） | ✅ **核心支援（含保底腳本）**；指引搭配 `--platform` 或解析 JSON `summary` 控制 Context | ✅ 全功能（CLI + TUI） |
| `mode`（列表模式） | 純本地讀取 | `2`（找不到或無效參數） | ✅ **核心支援**；顯示目前跨平台標記狀態 | ✅ 全功能（CLI + TUI） |
| `audit` | 純本地讀取 | `2` / `3`（schema）/ `5`（權限） | ✅ **核心支援（含保底腳本）**；比對 `index.md` 輸出缺失與 Diff | ✅ 全功能（CLI + TUI） |
| `workflow-audit`（僅審計） | 純本地讀取 | `2`（找不到或檔案 >5MB） | ✅ **核心支援（含保底腳本）**；採通用標準 workflow 解析 | ✅ 額外掛載 `Workflow-for-Agent` Profile |
| `complete`（預設 `--dry-run`） | 純本地讀取（產 Diff） | `2` / `3` / `5` | ✅ **直接預覽**；先展示 Diff 給使用者 | ✅ 全功能 |
| `config` / `healthcheck` | 純本地讀取 | — | ✅ **環境診斷**（僅檢查 Token 布林狀態，不回顯值） | ✅ 全功能 + 容器健康探針 |
| `track status` | 讀取本地 + **執行 `git fetch`**（預設 `fetch_remote=True`，15 秒逾時） | `2` / `7`（Git / 逾時） | ✅ **需完整引擎（`uvx` / 已安裝）**；提示若無網路或權限會回傳 `NETWORK_TIMEOUT` 與退出碼 `7` | ✅ 全功能 |
| `search` | **連網讀取**（GitHub / HuggingFace API） | `2` / `4`（Rate Limit / 遠端錯誤） | ✅ **需完整引擎**；未設 Token 時優雅降級提示配額限制 | ✅ 全功能 |
| `complete --no-dry-run` | **磁碟寫入** | `2` / `3` / `5` | ⚠️ **需完整引擎 + 強制先 dry-run 與人工確認** | ⚠️ CLI / TUI 操作 |
| `workflow-audit --auto-complete` | **磁碟寫入**（若帶 `--no-dry-run`） | `2` / `5` | ⚠️ **強制先 `--dry-run` 預覽，獲確認才套用** | ⚠️ CLI + TUI Tab 2 `WorkflowView` |
| `mode --set` / `--policy` | **磁碟寫入**（改 `SKILL.md` 及 `config.toml`） | `1` / `2` | ⚠️ **須列受影響清單並確認**；標註跨平台語意差異，禁寫 `builtin/` | ⚠️ CLI / TUI（可實驗 Adapter） |
| `track upgrade` / `rollback` | **連網 + Git 寫入** | `2` / `6`（Dirty）/ `7` | ⚠️ **須明確確認**；嚴禁 Agent 自行補加 `--force` | ✅ 全功能 |
| `tui` | 終端全螢幕互動 | `1`（依賴缺失） | ❌ **完全排除於 Skill 之外**（無 TTY 觸發 EC-11 降級） | ✅ 保留於 `[tui]` 選配與本機終端 |
| Docker / `deploy.sh` | 容器編排與部署 | — | ❌ **完全排除於上架包之外** | ✅ 保留於根目錄供自用部署 |

---

## 4. 阻擋性缺口與現況瑕疵（Gap 1 – Gap 5）

無論優先推進哪一軌，以下五項從現行程式碼盤點出的缺口均須在對應階段排除：

### Gap 1：Antigravity 技能路徑覆蓋不完整（雙軌高優先）
[`get_default_platform_paths()`](../src/skill_manager/config.py#L49-L70) 目前針對 `PlatformType.ANTIGRAVITY` 僅配置 `~/.gemini/antigravity/skills` 與 `~/.gemini/antigravity/builtin/skills`，遺漏三個實際載入位置：
1. `~/.gemini/config/skills/`（使用者全域自訂路徑）
2. `~/.gemini/config/plugins/*/skills/`（Marketplace / 手動安裝 Plugin 內的 Skills，例如本機實存的 `data-agent-kit-plugin`、`modern-web-guidance-plugin`）
3. 工作區層級：`.agents/skills/`（及 `.agent/`、`_agents/`、`_agent/`）與 `.agents/plugins/*/skills/`

**影響**：會導致「我裝了哪些 skill」清單漏報，並連帶讓 `workflow-audit` 把已安裝於 Plugin 內的技能誤判為 `MISSING`。

### Gap 2：`activation` / `alwaysApply` 與 Antigravity 原生機制語意不一致
依據 [`mode_controller.py`](../src/skill_manager/core/mode_controller.py#L31-L88)，切換模式時實際寫入 `SKILL.md` frontmatter 的是 `activation: resident|on_demand` 與 `alwaysApply: true|false`。然而 Antigravity 對 Skill 一律採 Progressive Disclosure（僅預設讀取 `name` 與 `description`），只有 Rule（`AGENTS.md` / `GEMINI.md` / `.agents/rules/*.md`）才支援 `trigger: always_on` 常駐。
- **上架版決策**：採 **誠實標註語意**（說明在 Cursor 等支援 `alwaysApply` 平台生效，在 Antigravity 為分類標記），避免未經預期在使用者 Rule 目錄增刪檔案造成汙染與權限疑慮。
- **自用版決策**：可視需要於未來探索 Rule Adapter，不影響上架版穩定性。

### Gap 3：`cli.py` `--policy` 回復選項與 `GlobalPolicyMode` 枚舉不匹配（Bug）
- [`cli.py`](../src/skill_manager/cli.py#L479) 說明與第 498 行錯誤訊息皆提示使用者傳入 `--policy restore_last`。
- 但第 496 行直接呼叫 `GlobalPolicyMode(policy.lower())`，而 [`GlobalPolicyMode`](../src/skill_manager/models.py#L36-L40) 與 [`apply_global_policy()`](../src/skill_manager/core/mode_controller.py#L275-L288) 實際接收的還原枚舉值為 **`custom`**。
- **結果**：照說明執行 `--policy restore_last` 會拋出 `ValueError` 並以退出碼 `2` 失敗。須於共用修復階段統一介面（保留 `custom` 並映射 `restore_last` 別名）。

### Gap 4：`pyproject.toml` 門檻過嚴與套件依賴未分層（阻擋上架）
- [`pyproject.toml`](../pyproject.toml#L10-L24) 宣告 `requires-python = ">=3.15"` 並將 `textual>=0.80.0` 列為核心必裝。
- **實測結果**：`src/` 全數 22 支 `.py` 檔於 Python 3.14.7 皆可乾淨通過 AST 語法解析，最高標準庫版本需求僅為 Python 3.11 起內建的 `tomllib`（[`config.py`](../src/skill_manager/config.py#L125)、[`mode_controller.py`](../src/skill_manager/core/mode_controller.py#L127)）。
- **處置**：將 `requires-python` 放寬至 `>=3.11`，並把 `textual` 拆移至 `[project.optional-dependencies] tui`。

### Gap 5：自動補全清單依據失真與 TUI `WorkflowView` 未掛載
經檢查工作流與結構補全相關模組並對專案自身文件實測，發現五處斷鏈（影響自用版較深，通用架構面亦須對齊）：
1. **工作流正則解析漏抓嚴重**：以現行 [`parse_workflow_requirements()`](../src/skill_manager/core/workflow_auditor.py#L50-L125) 解析 [`Workflow-for-Agent/multi_agent_workflow.md`](../Workflow-for-Agent/multi_agent_workflow.md)，僅抽出 3 個技能（`using-git-worktrees`、`PWG`、`executing-plans`）；行尾帶中文全形標點 `）。` 的 `test-driven-development`，以及 `（綁定：\`brainstorming\`, \`writing-plans\`）`、多行表格與無前綴全域技能全數漏抓。
2. **預設探測未含專案位置**：[`find_default_workflow_file()`](../src/skill_manager/core/workflow_auditor.py#L35-L47) 不包含 `Workflow-for-Agent/workflow.md`。
3. **未依規格自動回退尋找上層 `index.md`**：[`docs/01_spec.md`](../docs/01_spec.md#L107) 定義未指定 `--index` 時應尋找目標技能上層目錄之 `index.md`，但 [`audit_skill()`](../src/skill_manager/core/indexer.py#L106-L123) 並未實作自動尋找，導致 `workflow_auditor` 一律落回硬編碼常數。
4. **`parse_index_schema()` 自由度不足**：[`indexer.py`](../src/skill_manager/core/indexer.py#L69-L103) 目前只篩選 `"When to Use"`、`"Instructions"`、`"Overview"`、`"Examples"`、`"References"` 五個固定英文標題子字串，且固定強迫建議目錄為 `["scripts", "references"]`，容易誤判實務 Skill 為 `INCOMPLETE`。
5. **TUI Tab 2 實作斷鏈**：雖然 [`WorkflowView`](../src/skill_manager/tui/widgets/workflow_view.py) 與非同步配接已寫好，但 [`SkillManagerApp.compose()`](../src/skill_manager/tui/app.py#L181-L182) 的 `#tab-workflows` 目前仍是靜態文字佔位符 `Static("Workflow auditor view placeholder")`，未實際掛載事件與執行選擇性補全。

---

## 5. 安全風險與上架淨化檢核

| 風險類別 | 風險描述 | 防護與處理規範 |
| :--- | :--- | :--- |
| **自我修改與提示詞污染** | Agent 透過 Skill 回寫 `builtin/`、本 Plugin 自身或其他技能，造成非預期指令竄改 | 於 `rules/AGENTS.md` 硬性規範：禁止修改 `builtin/skills/` 與本 Plugin 目錄；所有寫入類操作強制採「先 dry-run 展示 Diff / 影響清單 ➔ 獲使用者同意 ➔ 實際套用」兩段式流程。 |
| **批次 `--policy` 誤用** | 一次覆寫跨平台全部技能造成使用者既有設定遺失 | 執行 `--policy` 前必須先列出受影響平台與技能數供確認；修妥 Gap 3 後於手冊標註回復方式。 |
| **環境憑證洩漏** | `search` 依賴 `GITHUB_TOKEN` / `HF_TOKEN`，除錯時誤印環境變數 | 僅允許透過 `skill-manager config --format json` 查詢布林旗標（`*_configured`），嚴禁讀取或輸出實際憑證內容。 |
| **Context 膨脹** | 跨平台 `scan --format json` 含大量 `yaml_metadata` 塞爆對話視窗 | 指引 Agent 優先帶 `--platform` 篩選或僅擷取 `summary` 與關鍵欄位。 |
| **上架包污染（雙軌新增風險）** | 誤將 `Workflow-for-Agent/`、`docs/00_task_dag.json`、`tools/router.py` 等內部開發流程檔案打包進上架 Plugin | 由 `scripts/export_marketplace.sh` 執行白名單淨化與內容稽核，禁止任何內部專案路徑或測試腳本出現在 `distributions/marketplace/`。 |

---

## 6. 雙軌分期實施路線圖（建議立項為 `v0.4.0`）

透過「共用底座（Track 0）+ 雙線推進（Track A / B）」設計，確保兩條發行線共享乾淨核心且能獨立驗證進度：

| 軌道 | 核心任務與交付物 | 涉及範圍 | 需重跑階段 3B / 4 閘門 |
| :--- | :--- | :--- | :--- |
| **Track 0：共用底座修復**（雙方受惠） | 1. 調整 [`pyproject.toml`](../pyproject.toml)：`requires-python >= 3.11` 並拆離 `[tui]` 選配（Gap 4）。<br>2. 修補 [`config.py`](../src/skill_manager/config.py)：補齊 Antigravity `~/.gemini/config/`、Plugin skills 與工作區 `.agents/` 探測（Gap 1）。<br>3. 修復 [`cli.py`](../src/skill_manager/cli.py)：相容 `--policy restore_last` 與 `custom`（Gap 3）。<br>4. 修補 [`indexer.py`](../src/skill_manager/core/indexer.py)：依原規格補上目標上層 `index.md` 自動回退搜尋（Gap 5-3）。 | `pyproject.toml`、`src/`、`tests/` | **是** |
| **Track A：上架輕量版 MVP** | 1. 建立 `distributions/marketplace/` 完整結構（`plugin.json`、`logo.svg`、`README.md`、`LICENSE`、`rules/AGENTS.md`、`SKILL.md`、`references/commands.md`）。<br>2. 實作雙層啟動器 `scripts/sm.sh` 與零依賴標準庫保底腳本 `fallback_cli.py`（開箱支援 `scan`/`audit`/`workflow-audit`）。<br>3. 建立 `scripts/export_marketplace.sh` 淨化打包檢查並準備 PyPI 發布設定。 | `distributions/marketplace/`、`scripts/`、`tests/` | 是（若納保底腳本單測與資安掃描） |
| **Track B：自用完整版強化** | 1. 建立 `distributions/personal/` 與工作流解析 Profile（`multi_agent_workflow.toml`）。<br>2. 強化 [`workflow_auditor.py`](../src/skill_manager/core/workflow_auditor.py) 支援中文標點、通用反引號/多行表格與可注入 Profile（Gap 5-1/2），並擴充 `parse_index_schema()`（Gap 5-4）。<br>3. 將 [`WorkflowView`](../src/skill_manager/tui/widgets/workflow_view.py) 正式掛載入 [`tui/app.py`](../src/skill_manager/tui/app.py#L181-L182) `#tab-workflows` 並接通選擇性補全（Gap 5-5）。 | `distributions/personal/`、`src/`、`tests/` | **是** |
| **Track C：未來演進（v0.5.0 選配）** | 視上架回饋與自用需求，評估於進階版引入 `skill-manager mcp`（Stdio MCP Server）或實驗性自用版 Antigravity `always_on` Rule Adapter。 | `src/`、`mcp_config.json` | 是 |

---

## 7. 已拍板決策紀錄

已於 `2026-12-06` 拍板確認以下三項執行決策，正式啟動 `v0.4.0` 開發流程：

1. **獨立發布分支 (`marketplace`)**：採單一倉庫開發共用核心（於 `dev` 維護 `src/` 與 `distributions/marketplace/`），並透過 `scripts/export_marketplace.sh --sync-branch marketplace` 同步純淨上架套件至獨立 `marketplace` 分支。
2. **推進順序（先 Track 0 + Track A）**：優先完成共用底座修補（Track 0：`requires-python >= 3.11`、拆離 `[tui]`、Gap 1 路徑、Gap 3 `--policy`、`indexer.py` 上層 `index.md` 回退）與上架輕量版 MVP（Track A：`distributions/marketplace/` 與 `scripts/export_marketplace.sh`）；Track B（自用版 Profile 與 TUI `WorkflowView`）留待後續迭代。
3. **完整五階段流程與文件先行入版**：依 [`multi_agent_workflow.md`](../Workflow-for-Agent/multi_agent_workflow.md) 執行 `v0.4.0` 五階段多 Agent 協作（含階段 1 規格審查、DAG 拓撲與雙人工閘門），並先將本評估定案文件提交至本地 `dev` 分支（暫不推遠端）。
