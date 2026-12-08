# 跨平台全域技能管理系統 (SkillManager) 軟體需求規格書 (SRS)

## 1. 系統概述與設計背景

### 1.1 系統目標
SkillManager 為一套跨平台（支援 Windows、macOS、Linux）全域 AI 技能與插件管理工具，支援各主流 AI Agent 與 Coding Assistant 環境（包含 Claude Code、OpenAI Codex / Copilot、Google Antigravity、Cursor）。
本系統提供本機全域技能庫探測追蹤、GitHub 與 HuggingFace 遠端技能搜尋、依據 `index.md` 索引規格進行技能結構審計與自動骨架補全，以及技能版本控制與上游更新追蹤。

### 1.2 系統邊界與跨平台標準架構
本系統將不同平台之技能統一抽象為標準技能單元（Skill Entity），包含元資料、操作手冊、腳本工具及參考資源：
```text
+-----------------------------------------------------------------------------------+
|                            SkillManager 跨平台管理核心架構                         |
+-----------------------------------------------------------------------------------+
|  [外部遠端來源]                                                                    |
|   ├── GitHub Repositories (Topic: agent-skills, claude-skills)                     |
|   └── HuggingFace Hub (Spaces / Models / Datasets 標籤: skills, tool-use)          |
|                                                                                   |
|  [SkillManager 核心引擎]                                                          |
|   ├── Scanner 模組: 多平台全域路徑探測 (Claude, Antigravity, Codex, Cursor)          |
|   ├── Indexer 模組: index.md 規範解析、審計校驗、骨架補全與 Diff 生成              |
|   ├── Search 模組: GitHub REST API + HuggingFace Hub API 搜尋檢索                  |
|   └── Versioning 模組: Git Commit / HF Commit 追蹤、差異比對、快照與升級回滾       |
|                                                                                   |
|  [本機各平台全域目錄對應 (Local Storage)]                                         |
|   ├── Claude:       ~/.claude/skills/                                             |
|   ├── Antigravity:  ~/.gemini/antigravity/skills/ & builtin/skills/               |
|   ├── Codex:        ~/.codex/skills/ 或 ~/.copilot/skills/                        |
|   └── Cursor:       ~/.cursor/skills/                                             |
+-----------------------------------------------------------------------------------+
```

---

## 2. 功能需求清單 (Functional Requirements, FR)

### FR-01: 跨平台本機全域技能目錄掃描與結構追蹤
- **功能描述**：掃描並列舉各平台預設或使用者自訂之全域技能目錄，解析技能元資料（YAML frontmatter 與檔案目錄結構），並產出標準化清單。
- **輸入項目**：
  - `platform`（字串，可選：`claude`、`antigravity`、`codex`、`cursor`、`all`，預設為 `all`）。
  - `custom_paths`（字串陣列，自訂額外掃描路徑清單）。
  - `max_depth`（整數，掃描目錄深度，範圍 1 至 5，預設為 3）。
- **輸出項目**：
  - `skills`（結構化陣列，每筆包含：`id`、`name`、`platform`、`path`、`has_skill_md`、`has_scripts`、`has_references`、`version`、`description`）。
  - `summary`（統計物件：`total_scanned`、`valid_skills`、`invalid_skills`）。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-01-01 (正常)**：
  - **Given**：本機存在符合規範之技能目錄，內含 `SKILL.md` 且具有 YAML frontmatter（包含 `name` 與 `description`）。
  - **When**：執行 `skill-manager scan --platform all`。
  - **Then**：系統回傳退出碼 0，JSON 陣列內包含該技能物件，`has_skill_md` 為 `true`，且 `name` 與 YAML frontmatter 數值完全一致。
- **AC-01-02 (正常)**：
  - **Given**：系統運行於 Windows 環境，使用者未指定任何路徑。
  - **When**：執行自動探測。
  - **Then**：掃描路徑自動解析環境變數 `%USERPROFILE%`，依序檢查 `%USERPROFILE%\.claude\skills` 與 `%USERPROFILE%\.gemini\antigravity\skills`，回傳合併後之技能清單。
- **AC-01-03 (正常)**：
  - **Given**：系統運行於 Linux 或 macOS 環境，使用者未指定任何路徑。
  - **When**：執行自動探測。
  - **Then**：掃描路徑自動解析環境變數 `$HOME`，依序檢查 `$HOME/.claude/skills` 與 `$HOME/.gemini/antigravity/skills`，回傳合併後之技能清單。
- **AC-01-04 (異常)**：
  - **Given**：使用者透過 `--custom_paths` 指定一個不存在之目錄路徑 `/path/to/not_exist`。
  - **When**：執行掃描。
  - **Then**：系統輸出警告訊息至 stderr 標記 `PATH_NOT_FOUND: /path/to/not_exist`，略過該路徑並繼續掃描其餘合法路徑，最終回傳退出碼 0。
- **AC-01-05 (異常)**：
  - **Given**：指定目錄因作業系統權限限制無法讀取（Permission Denied）。
  - **When**：執行掃描。
  - **Then**：系統輸出警告至 stderr 標記 `ACCESS_DENIED: <path>`，跳過該資料夾，不引發未捕捉之例外崩潰。

---

### FR-02: GitHub 與 HuggingFace 遠端技能搜尋與資訊檢視
- **功能描述**：串接 GitHub REST API 與 HuggingFace Hub API，依關鍵字搜尋社群發布之 Agent Skills、Plugins 與 Prompts，並提供下載安裝前之詳細資訊預覽。
- **輸入項目**：
  - `query`（字串，搜尋關鍵字，長度須介於 2 至 100 字元）。
  - `source`（字串，可選：`github`、`huggingface`、`all`，預設為 `all`）。
  - `sort_by`（字串，可選：`stars`、`updated`，預設為 `stars`）。
  - `limit`（整數，單次抓取筆數上限，範圍 1 至 50，預設為 20）。
  - `page`（整數，分頁碼，大於等於 1，預設為 1）。
- **輸出項目**：
  - `items`（陣列，每筆包含：`source`、`repo_id`、`url`、`description`、`stars_or_downloads`、`updated_at`、`tags`）。
  - `pagination`（物件：`current_page`、`limit`、`total_count`）。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-02-01 (正常)**：
  - **Given**：設定有效之 GitHub Token，使用者查詢關鍵字 `docker` 且 `source=github`。
  - **When**：調用 GitHub Search API 檢索 `docker topic:agent-skills,claude-skills`。
  - **Then**：回傳 HTTP 200，解析回傳結構，包含符合該關鍵字之倉庫清單，每筆均有 `repo_id` 與 `url`。
- **AC-02-02 (正常)**：
  - **Given**：使用者查詢關鍵字 `code-review` 且 `source=huggingface`。
  - **When**：調用 HuggingFace Hub API 檢索標籤含 `skills` 或 `tool-use` 之項目。
  - **Then**：回傳 HTTP 200，解析回傳結構，每筆包含 `repo_id`、`stars_or_downloads` 數值。
- **AC-02-03 (異常)**：
  - **Given**：使用者輸入關鍵字長度少於 2 字元（例如 `a`）或超過 100 字元。
  - **When**：發起搜尋請求。
  - **Then**：系統拒絕發出網路請求，回傳退出碼 2，stderr 輸出錯誤訊息 `VALIDATION_ERROR: query length must be between 2 and 100 characters`。
- **AC-02-04 (異常)**：
  - **Given**：未提供 Token 導致 GitHub API 回傳 HTTP 429（Rate Limit Exceeded）。
  - **When**：執行搜尋。
  - **Then**：系統攔截 429 狀態碼，回傳退出碼 4，輸出明確錯誤訊息 `RATE_LIMIT_EXCEEDED` 並顯示 API 標頭所指明之重置時間（Reset Timestamp）。

---

### FR-03: 依據 index.md 規範之技能結構審計與自動骨架補全
- **功能描述**：讀取技能根目錄之 `index.md` 索引定義文件（包含該生態系或專案所規範之技能目錄結構、必要 YAML 欄位與指定 Markdown 章節），對本機技能進行合規性審計；對於缺失部分產出補全範本或直接執行補全寫入。
- **輸入項目**：
  - `target_skill_dir`（字串，目標技能資料夾路徑）。
  - `index_file_path`（字串，規範參考 `index.md` 路徑，未提供時預設使用目標技能上層目錄之 `index.md` 或內建標準規格庫）。
  - `dry_run`（布林值，`true` 代表僅產出檢查報告與 Diff，不更動磁碟檔案；`false` 代表直接寫入，預設為 `true`）。
- **輸出項目**：
  - `audit_result`（物件：`is_compliant`、`missing_fields`、`missing_sections`、`missing_dirs`）。
  - `diff_content`（字串，Unified Diff 格式之預期補全變更內容）。
  - `modified_files`（字串陣列，實際被寫入或預計更動之檔案路徑清單）。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-03-01 (正常)**：
  - **Given**：目標技能之 `SKILL.md` 僅有標題，缺少必要章節 `## When to Use` 與 `## Instructions`，且缺少 `references/` 資料夾。
  - **When**：執行 `skill-manager audit --target ./my-skill --index ./index.md`。
  - **Then**：回傳 `is_compliant=false`，`missing_sections` 包含 `["When to Use", "Instructions"]`，`missing_dirs` 包含 `["references"]`。
- **AC-03-02 (正常)**：
  - **Given**：目標技能存在審計缺漏項目，且指令帶入 `--dry-run=false`。
  - **When**：執行補全指令 `skill-manager complete --target ./my-skill --index ./index.md --dry-run=false`。
  - **Then**：系統在保留既有內容前提下，於 `SKILL.md` 底部補齊缺失章節骨架，自動建立 `references/` 目錄，並回傳退出碼 0。
- **AC-03-03 (異常)**：
  - **Given**：指定之 `index.md` 內容為空或非有效 Markdown 標題結構（無法解析章節階層）。
  - **When**：執行審計或補全。
  - **Then**：系統拒絕處理，回傳退出碼 3，stderr 輸出 `INVALID_INDEX_SCHEMA: unable to parse section headers from index.md`。
- **AC-03-04 (異常)**：
  - **Given**：目標目錄內存在同名但唯讀（Read-Only）或權限不足之 `SKILL.md`。
  - **When**：執行寫入補全。
  - **Then**：系統終止寫入，不產生局部毀損檔案，回傳退出碼 5，stderr 輸出 `WRITE_PERMISSION_DENIED: <path>`。

---

### FR-04: 技能版本控制、遠端追蹤與更新差異比對
- **功能描述**：追蹤本機技能之上游來源（Git Repository 或 HuggingFace Repo），比對本機 Commit SHA 與遠端最新版本之差距，產出差異日誌；在升級時自動建立安全快照，並支援一鍵更新與回滾。
- **輸入項目**：
  - `skill_dir`（字串，目標技能本機目錄）。
  - `action`（字串，可選：`status`、`diff`、`upgrade`、`rollback`）。
  - `target_ref`（字串，指定升級之 Git Tag、Branch 或 Commit SHA，未提供則預設為遠端預設分支最新 Commit）。
- **輸出項目**：
  - `version_status`（字串，狀態值：`UP_TO_DATE`、`BEHIND`、`AHEAD`、`DIVERGED`、`UNTRACKED`）。
  - `local_commit`（字串，40 字元 SHA 或版本標籤）。
  - `remote_commit`（字串，40 字元 SHA 或版本標籤）。
  - `behind_count`（整數，落後 Commit 數量）。
  - `diff_summary`（字串，檔案異動增減統計）。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-04-01 (正常)**：
  - **Given**：技能目錄為 Git 倉庫且設定遠端 origin，遠端已推送 2 個新 Commit。
  - **When**：執行 `skill-manager track status --target ./my-skill`。
  - **Then**：系統回傳退出碼 0，`version_status` 為 `BEHIND`，`behind_count` 等於 2。
- **AC-04-02 (正常)**：
  - **Given**：本機技能處於 `BEHIND` 狀態，且本機工作區乾淨無未提交變更。
  - **When**：執行 `skill-manager track upgrade --target ./my-skill`。
  - **Then**：系統於升級前建立 Git 標籤 `backup-pre-upgrade-<timestamp>`，將代碼更新至遠端最新 Commit，回傳退出碼 0。
- **AC-04-03 (正常)**：
  - **Given**：剛執行過升級之技能目錄，存在前次備份標籤。
  - **When**：執行 `skill-manager track rollback --target ./my-skill`。
  - **Then**：系統自動還原至備份標籤所對應之 Commit，驗證本機 HEAD 與備份標籤一致，回傳退出碼 0。
- **AC-04-04 (異常)**：
  - **Given**：本機技能目錄包含未提交之修改檔案（Dirty Working Tree）。
  - **When**：未帶 `--force` 旗標直接執行升級。
  - **Then**：系統拒絕執行合併覆蓋，回傳退出碼 6，stderr 輸出 `DIRTY_WORKTREE_DETECTED: stash or commit local changes before upgrading`。
- **AC-04-05 (異常)**：
  - **Given**：遠端 Git 倉庫 URL 無法連線或連線逾時（> 10 秒）。
  - **When**：執行狀態檢查或更新。
  - **Then**：系統標記該狀態為 `NETWORK_TIMEOUT`，回傳退出碼 7，本機檔案保持不變。

---

### FR-05: 統一 CLI 命令列與跨平台設定檔管理
- **功能描述**：提供具備結構化 JSON 輸出旗標之 CLI 介面，支援設定檔（`config.toml`）管理各平台目錄自訂映射與 API 憑證。
- **輸入項目**：
  - 全域參數：`--format`（可選：`table`、`json`，預設為 `table`）、`--config`（設定檔路徑）。
  - 子指令：`scan`、`search`、`audit`、`complete`、`track`、`config`、`workflow-audit`。
- **輸出項目**：
  - 終端控制台渲染表格，或標準 stdout 結構化 JSON 字串；執行狀態碼（0 為成功，非 0 為具體定義之錯誤碼）。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-05-01 (正常)**：
  - **Given**：執行任何查詢或操作子指令時附加 `--format json` 參數。
  - **When**：指令執行完成。
  - **Then**：stdout 輸出為合法的單一 JSON 字串，可被 `jq` 或 Python `json.loads` 解析，無任何 ANSI 彩色控制碼干擾。
- **AC-05-02 (正常)**：
  - **Given**：使用者於 `config.toml` 中配置自訂的 Claude 目錄 `D:\custom\claude\skills`。
  - **When**：執行 `skill-manager scan --platform claude`。
  - **Then**：掃描程序優先自該配置路徑讀取技能，覆蓋系統預設目錄。
- **AC-05-03 (異常)**：
  - **Given**：輸入未定義之子指令（例如 `skill-manager fly`）。
  - **When**：CLI 接收指令。
  - **Then**：回傳退出碼 2，輸出標準 Help 指引資訊至 stderr。

---

### FR-06: 啟動時工作流所需技能審計與自動補全
- **功能描述**：在系統啟動或工作階段初始化時，主動解析工作流程定義文件（預設 `./workflow.md`、`.agents/workflow.md` 或指定文件），提取宣告綁定與調用之技能清單。比對本機已安裝技能庫，判定每項技能之就緒狀態（`INSTALLED`、`MISSING`、`INCOMPLETE`），並支援從備用技能庫（如 `skill-packs/`、本機共用目錄）自動複製補全或調用 indexer 引擎生成標準骨架，確保開發環境所需技能 100% 齊備。
- **輸入項目**：
  - `workflow_file`（字串，工作流規格文件路徑，未指定時自動探測 `./workflow.md`、`workflow.md`）。
  - `platform`（字串，目標平台：`antigravity`、`claude`、`codex`、`cursor`、`all`，預設為 `all`）。
  - `target_dir`（字串，補全目標路徑，未指定時預設安裝至專案 `.agents/skills` 或全域技能目錄）。
  - `skill_sources`（字串陣列，備用技能來源目錄清單）。
  - `auto_complete`（布林值，是否自動執行補全安裝，預設為 `false`）。
  - `dry_run`（布林值，補全時是否僅輸出變更預覽而不寫入磁碟，預設為 `true`）。
- **輸出項目**：
  - `workflow_path`（字串，解析之工作流檔案路徑）。
  - `total_required`（整數，工作流所需技能總數）。
  - `installed_count`（整數，已安裝且完整之技能數）。
  - `missing_count`（整數，缺失之技能數）。
  - `incomplete_count`（整數，存在但章節結構不合規之技能數）。
  - `skills`（陣列，每筆包含：`name`、`status`、`installed_path`、`missing_sections`、`missing_dirs`）。
  - `completion_summary`（物件，可選：`completed_skills`、`modified_files`、`dry_run`）。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-06-01 (正常)**：
  - **Given**：專案根目錄存在宣告技能依賴之 `workflow.md`。
  - **When**：執行 `skill-manager workflow-audit --workflow ./workflow.md --format json`。
  - **Then**：系統回傳退出碼 0，JSON 結構內包含 `total_required` 與 `skills` 項目，正確標註 `INSTALLED`、`MISSING` 或 `INCOMPLETE`。
- **AC-06-02 (正常)**：
  - **Given**：審計結果發現缺失技能，且使用者提供備用來源目錄並指定 `--auto-complete --no-dry-run`。
  - **When**：執行自動補全。
  - **Then**：系統自動自來源目錄複製對應技能資料夾或生成合規骨架，寫入至目標目錄，回傳退出碼 0，且再次審計該技能狀態變更為 `INSTALLED`。
- **AC-06-03 (正常)**：
  - **Given**：審計發現缺失技能，執行帶有 `--auto-complete --dry-run`。
  - **When**：執行補全指令。
  - **Then**：系統僅輸出預計複製或產出之檔案清單與 Diff，不異動任何磁碟檔案，回傳退出碼 0。
- **AC-06-04 (異常)**：
  - **Given**：使用者指定不存在之工作流檔案路徑（如 `--workflow ./not_found.md`）。
  - **When**：發起工作流審計。
  - **Then**：系統終止操作，stderr 輸出 `ERR_WORKFLOW_NOT_FOUND`，回傳退出碼 2。
- **AC-06-05 (異常)**：
  - **Given**：指定之 `workflow.md` 為空檔案，或未含有任何技能標記。
  - **When**：執行審計。
  - **Then**：系統安全回傳退出碼 0，`total_required` 為 0，輸出提示 `NO_SKILL_REQUIREMENTS_FOUND`。
- **AC-06-06 (異常)**：
  - **Given**：自動補全寫入之目標資料夾為唯讀或無寫入權限。
  - **When**：執行 `--auto-complete --no-dry-run`。
  - **Then**：系統攔截權限異常，終止寫入，回傳退出碼 5，stderr 輸出 `WRITE_PERMISSION_DENIED: <path>`。

---

## 3. 非功能需求 (Non-Functional Requirements, NFR)

### 3.1 量化指標
- **NFR-01 (跨平台相容性)**：
  - 核心程式庫必須相容於 Windows 10/11 (PowerShell 7 / CMD)、macOS 12+ (Zsh / Bash)、Linux (Ubuntu 20.04+, Debian 11+)。所有檔案路徑解析須採用作業系統相容格式，禁止寫死 `/` 或 `\` 分隔符。
- **NFR-02 (掃描效能門檻)**：
  - 在本機 SSD 環境下，掃描包含 500 個技能資料夾、檔案總數 5000 個之目錄結構，整體掃描、解析元資料並輸出清單之耗時不得超過 1500 ms。
- **NFR-03 (網路連線與逾時重試)**：
  - GitHub REST API 與 HuggingFace Hub API 之連線建立逾時時間設定為 5 秒，封包傳輸逾時設定為 10 秒。
  - 面對 HTTP 500、502、503、504 或網路中斷，必須自動執行重試，重試次數上限為 3 次，採用指數退避間隔（1 秒、2 秒、4 秒）。
- **NFR-04 (測試覆蓋率門檻與核心模組清單)**：
  - 專案整體行覆蓋率（Line Coverage）必須達到 80% 以上。
  - **核心模組清單（門檻 ≥ 90%）**：
    1. `core.scanner`（多平台目錄遍歷與檔案過濾器）
    2. `core.indexer`（`index.md` 語法解析、規則審計器與模板渲染器）
    3. `core.versioning`（Git 狀態檢查器、快照備份器與回滾控制器）
    4. `core.remote_search`（GitHub 與 HuggingFace API 請求轉換與結果標準化解析器）
    5. `core.workflow_auditor`（工作流技能需求解析、就緒審計與自動補全引擎）
- **NFR-05 (資源消耗限制)**：
  - 執行批次掃描或版本更新時，系統常駐記憶體（RSS）峰值不得超過 128 MB。

---

## 4. 邊界與異常情境推演 (R2 邊界檢驗清單)

依據 7 類邊界測試情境（空值、極大值、非法格式、網路逾時、資料遺失、併發衝突、權限不足）進行全面推演：

| 邊界編號 | 歸屬需求 | 邊界類別 | 情境具體說明 | 預期行為 (拒絕 / 重試 / 降級 / 回報錯誤) |
| :--- | :--- | :--- | :--- | :--- |
| **EC-01-01** | FR-01 | 空值 | 指定掃描之路徑資料夾存在，但內部為完全空白無任何檔案 | **降級**：回傳空陣列 `[]`，統計數量為 0，回傳退出碼 0 |
| **EC-01-02** | FR-01 | 極大值 | 單一全域目錄內包含超過 10,000 個技能子資料夾 | **降級**：採串流讀取（Generator）分批載入，維持記憶體小於 128 MB，完成全部列舉 |
| **EC-01-03** | FR-01 | 非法格式 | 目錄內存在符號連結（Symlink）且形成循環迴圈（Circular Symlink） | **回報錯誤**：追蹤已存取之真實路徑 Inode/Realpath，偵測到迴圈即刻跳過並記錄警告，不陷入無窮迴圈 |
| **EC-01-04** | FR-01 | 網路逾時 | N/A | 本功能為純本機磁碟掃描，不涉及網路連線 |
| **EC-01-05** | FR-01 | 資料遺失 | 讀取過程中其他行程刪除正在讀取之檔案 | **降級**：攔截 `FileNotFoundError`，標記該項目為讀取失效，繼續掃描其餘項目 |
| **EC-01-06** | FR-01 | 併發衝突 | N/A | 本功能僅執行唯讀（Read-Only）檢視，無檔案鎖定衝突問題 |
| **EC-01-07** | FR-01 | 權限不足 | 系統管理員專屬目錄無法以一般使用者權限開啟 | **回報錯誤**：輸出 `ACCESS_DENIED` 警告至 stderr，跳過該節點，回傳其餘合法檔案 |
| **EC-02-01** | FR-02 | 空值 | 搜尋參數 `query` 僅包含空白鍵或長度為 0 | **拒絕**：驗證攔截，回報參數錯誤，不發起遠端連線 |
| **EC-02-02** | FR-02 | 極大值 | 請求分頁參數 `limit=9999` | **降級**：強制收斂限制數值至上限 50，回傳第 1 頁之 50 筆資料 |
| **EC-02-03** | FR-02 | 非法格式 | API 回傳不合法的非 JSON 內容（例如 Cloudflare HTML 攔截頁） | **回報錯誤**：解析器攔截 JSONDecodeError，封裝為 `ERR_REMOTE_RESPONSE_INVALID` 回傳退出碼 4 |
| **EC-02-04** | FR-02 | 網路逾時 | 連線 GitHub 或 HuggingFace 伺服器連續 3 次超過 10 秒無回應 | **重試後回報錯誤**：以 1s、2s、4s 間隔重試 3 次，若仍失敗回報 `NETWORK_TIMEOUT`，退出碼 7 |
| **EC-02-05** | FR-02 | 資料遺失 | N/A | 遠端搜尋為即時查詢，不持久化寫入本機資料 |
| **EC-02-06** | FR-02 | 併發衝突 | 頻繁連續觸發搜尋導致觸發 Client 端 Rate Limit | **降級**：內部佇列控制請求頻率，限制發起請求速率不大於每秒 5 次 |
| **EC-02-07** | FR-02 | 權限不足 | 未授權之私有倉庫搜尋或 Token 無效 | **回報錯誤**：攔截 HTTP 401/403，提示 `AUTH_REQUIRED: invalid token` |
| **EC-03-01** | FR-03 | 空值 | 目標技能資料夾內不存在任何檔案 | **拒絕**：無法審計空白目錄，提示 `TARGET_DIR_EMPTY` |
| **EC-03-02** | FR-03 | 極大值 | `SKILL.md` 檔案大小超過 50 MB | **拒絕**：AI 技能手冊常態規格大小應小於 5 MB，超過 50 MB 判定為異常二進位檔案，拒絕載入 |
| **EC-03-03** | FR-03 | 非法格式 | `SKILL.md` 之 YAML frontmatter 語法錯誤（冒號未加空格、無結尾） | **回報錯誤**：解析器回報具體行號語法錯誤，標記為 `INVALID_YAML_FRONTMATTER` |
| **EC-03-04** | FR-03 | 網路逾時 | N/A | 結構審計與骨架補全為本機檔案處理，無網路交互 |
| **EC-03-05** | FR-03 | 資料遺失 | 補全過程中系統斷電或磁碟已滿（Disk Full） | **回報錯誤**：採用原子寫入機制（先寫入暫存檔 `.tmp`，成功後再置換 Atomic Replace），防止檔案內容遺失 |
| **EC-03-06** | FR-03 | 併發衝突 | 兩個不同終端同時對同一個技能執行 `complete --dry-run=false` | **回報錯誤**：寫入前檢查檔案鎖（FileLock），取得失敗回傳 `RESOURCE_LOCKED` |
| **EC-03-07** | FR-03 | 權限不足 | 目標技能檔案為唯讀檔案系統或無寫入權限 | **回報錯誤**：寫入前檢查寫入權限，無權限則回傳退出碼 5 `WRITE_PERMISSION_DENIED` |
| **EC-04-01** | FR-04 | 空值 | 指定之目錄並非 Git 倉庫，且無任何上游來源記錄檔 | **拒絕**：回傳 `UNTRACKED: directory is not a git repository and has no upstream info` |
| **EC-04-02** | FR-04 | 極大值 | 遠端倉庫落後超過 1,000 個 Commits | **降級**：僅比對最新 HEAD Commit SHA 與顯示落後數量，不載入全量異動 Commit 內文 |
| **EC-04-03** | FR-04 | 非法格式 | 本機 `.git` 資料夾毀損（Git Repository Corrupt） | **回報錯誤**：攔截 GitCommandError，回報 `GIT_CORRUPT` 並建議修復方式 |
| **EC-04-04** | FR-04 | 網路逾時 | `git fetch` 執行超過 15 秒 | **重試後回報錯誤**：重試 1 次，失敗後回傳 `NETWORK_TIMEOUT`，本機代碼維持現狀 |
| **EC-04-05** | FR-04 | 資料遺失 | 升級過程遇到衝突覆蓋未備份檔案 | **拒絕**：未提交變更時拒絕執行，強制要求備份或暫存（Stash），確保 0 資料遺失 |
| **EC-04-06** | FR-04 | 併發衝突 | Git index.lock 正在被其他 Git 程序佔用 | **回報錯誤**：偵測到 `index.lock` 時暫停 500 ms，若仍佔用則回報 `GIT_INDEX_LOCKED` |
| **EC-04-07** | FR-04 | 權限不足 | 存取需 SSH Key 或 Private Token 之私有遠端倉庫 | **回報錯誤**：攔截驗證錯誤，提示 `REMOTE_AUTH_FAILED` |
| **EC-06-01** | FR-06 | 空值 | 指定之 `workflow.md` 為 0 byte 空白檔案 | **降級**：回傳空需求陣列，`total_required=0`，退出碼 0 |
| **EC-06-02** | FR-06 | 極大值 | `workflow.md` 包含超過 1,000 條技能定義，或檔案大小 > 5 MB | **拒絕**：檔案大小 > 5 MB 拒絕載入並提示 `WORKFLOW_FILE_TOO_LARGE`；正常大小則串流解析去重 |
| **EC-06-03** | FR-06 | 非法格式 | `workflow.md` 包含無效字元編碼或無法辨識之 Markdown 語法 | **降級**：以 UTF-8 `replace` 模式容錯讀取，略過無法解析之章節 |
| **EC-06-04** | FR-06 | 網路逾時 | N/A | 本功能優先執行本機目錄比對與複製，無遠端網路阻斷相依 |
| **EC-06-05** | FR-06 | 資料遺失 | 自動補全目標目錄已存在同名但客製化技能 | **拒絕**：若目標已存在 `SKILL.md`，僅補齊缺失章節，絕不覆寫原有內容，確保 0 資料遺失 |
| **EC-06-06** | FR-06 | 併發衝突 | 多個行程同時發起補全寫入同一個技能資料夾 | **回報錯誤**：寫入前採用 PID 隔離暫存檔與原子置換，防止寫入碰撞 |
| **EC-06-07** | FR-06 | 權限不足 | 自動補全寫入目標為唯讀目錄或無權限存取 | **回報錯誤**：攔截 `PermissionError`，終止寫入，回傳退出碼 5，提示 `WRITE_PERMISSION_DENIED` |

---

## 5. FR × NFR 衝突分析矩陣

| 交叉比對項目 | NFR-01 (跨平台) | NFR-02 (掃描效能 ≤1.5s) | NFR-03 (網路逾時重試) | NFR-04 (測試覆蓋率 ≥80%/90%) | NFR-05 (記憶體 ≤128MB) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **FR-01 (本機目錄掃描)** | **已決**：採用 `pathlib.Path` 與規範化路徑分隔，適配 Windows 與 POSIX。 | **已決**：使用底層 `os.scandir` 串流走訪取代遞迴 `os.walk`，達成 500 個目錄小於 500 ms。 | **無衝突**：本機掃描不使用網路。 | **已決**：Scanner 模組屬於核心模組，單元測試覆蓋率門檻設定為 ≥ 90%。 | **已決**：使用產生器（Generator）惰性載入，避免一次性將所有檔案結構載入記憶體。 |
| **FR-02 (遠端搜尋)** | **已決**：使用統一 HTTP 客戶端（`httpx`），無平台相依問題。 | **無衝突**：搜尋走網路 I/O，不計入磁碟掃描效能。 | **已決**：設定 5 秒連線逾時、10 秒讀取逾時與 3 次指數退避重試。 | **已決**：Remote Search 模組屬於核心模組，透過 Mock API 達成 ≥ 90% 測試覆蓋率。 | **已決**：限制單次搜尋回傳筆數最大 50 筆，JSON 負載量小於 500 KB。 |
| **FR-03 (結構審計與補全)** | **已決**：統一採用 UTF-8 編碼與 LF/CRLF 自動相容解析。 | **已決**：僅解析 Markdown 標題層級與 YAML 頭部，不解析全文正文，維持極低運算耗時。 | **無衝突**：純本機檔案操作。 | **已決**：Indexer 模組屬於核心模組，覆蓋率門檻 ≥ 90%。 | **已決**：限制單一檔案大小小於 50 MB，讀取時採用逐行解析。 |
| **FR-04 (版本追蹤更新)** | **已決**：封裝標準 Git CLI 與 GitPython，相容各平台 Git 路徑。 | **已決**：僅抓取 Commit SHA 元數據，不抓取全量物件樹（Tree Object）。 | **已決**：Git Fetch 設定逾時門檻 15 秒，逾時後終止網路連線並重試 1 次。 | **已決**：Versioning 模組屬於核心模組，覆蓋率門檻 ≥ 90%。 | **已決**：Diff 比對使用串流比對，記憶體耗用小於 10 MB。 |
| **FR-05 (CLI 與配置)** | **已決**：CLI 引數採用標準 POSIX 相容語法，各平台解析一致。 | **無衝突**：CLI 框架啟動時間小於 100 ms。 | **無衝突**：配置管理為純本機讀寫。 | **已決**：CLI 介面層設定覆蓋率門檻 ≥ 80%。 | **已決**：Rich 渲染器於非 TTY 模式自動降級為純文字，避免渲染暫存區過大。 |
| **FR-06 (工作流技能審計補全)** | **已決**：相容 Windows、macOS 與 Linux 路徑，解析工作流檔案無平台鎖定。 | **已決**：正則預熱快取比對，50 個技能解析與本機比對 ≤ 800 ms。 | **無衝突**：優先採用本機檔案比對與複製，無遠端網路相依。 | **已決**：Workflow Auditor 模組納入核心模組清單，覆蓋率門檻 ≥ 90%。 | **已決**：解析工作流採用串流逐行掃描，記憶體增量小於 15 MB。 |

---

## 6. 技術選型建議與評估矩陣 (Tech Stack Recommendation)

為達成跨平台、輕量高效、易於整合各 AI Agent（Claude Code, Codex, Antigravity）與易於發布之目標，針對四種候選技術架構進行評估：

### 6.1 候選架構分析與權衡矩陣

| 評估維度 | 方案 A: Python 3.15+ (Typer + Pydantic + httpx + GitPython) | 方案 B: TypeScript / Node.js (Commander + Octokit + Zod + simple-git) | 方案 C: Rust (Clap + Tokio + Reqwest + Git2) | 方案 D: Go (Cobra + BubbleTea + go-git) |
| :--- | :--- | :--- | :--- | :--- |
| **開發速度與維護成本** | **極高** (語法簡潔、生態成熟) | **高** (型別完整、非同步健全) | **中** (生命週期與借用檢查開發週期長) | **高** (簡潔、標準函式庫豐富) |
| **AI 生態系與 HuggingFace 原生整合度** | **最高** (`huggingface_hub` 原生 SDK、直接調用模型) | **良好** (`@huggingface/hub` JS SDK) | **普通** (需自行封裝 REST API) | **普通** (需自行封裝 REST API) |
| **各平台 AI Agent 呼叫整合 (MCP / JSON)** | **極佳** (可直接透過 FastMCP 封裝為 MCP Server) | **極佳** (Model Context Protocol 官方原生 SDK 支援度最好) | **普通** (需額外整合非官方 MCP SDK) | **良好** (社群有 Go MCP 實作) |
| **跨平台執行檔案分發便捷性** | **良好** (支援 `uv` 一鍵執行 `uvx skill-manager`，或 PyInstaller 打包) | **極佳** (支援 `npx skill-manager` 零安裝即跑) | **最高** (編譯為單一靜態二進位檔，0 依賴) | **最高** (單一執行檔，跨平台交叉編譯極易) |
| **掃描效能與資源消耗** | 優秀 (SSD 500 個目錄 < 400ms，記憶體 ~35MB) | 優秀 (500 個目錄 < 350ms，記憶體 ~45MB) | 最極致 (500 個目錄 < 50ms，記憶體 ~12MB) | 極致 (500 個目錄 < 80ms，記憶體 ~18MB) |

### 6.2 推薦技術選型結論
**推薦採用「方案 A (Python 3.15+)」為主體實作，並具備封裝為 FastMCP Server 之擴充性**：
1. **核心技術組合**：
   - **CLI 框架**：`typer` + `rich`（提供直覺之命令列互動、表格渲染與進度條，兼具 `--format json` 結構化輸出）。
   - **資料校驗與模型定義**：`pydantic v2`（提供嚴格之設定檔、技能元資料與 API 回傳結構校驗）。
   - **遠端 API 請求**：`httpx`（具備非同步、連線池、重試與逾時控制）+ `huggingface_hub`（官方 Python Hub API）。
   - **Git 操作**：`gitpython` 與本機 fallback 呼叫系統 `git` CLI。
   - **分發機制**：使用現代 Python 套件管理器 `uv`，使用者無需手動建立虛擬環境，可直接以 `uvx --from . skill-manager` 或 `pip install -e .` 立即使用。
2. **未來 Phase 擴充性（MCP Server 整合）**：
   - 由於 Claude Code、Antigravity、Cursor 均深度支援 Model Context Protocol (MCP)，採用 Python 架構可藉由 `mcp` / `fastmcp` 將本工具無縫暴露出 `scan_skills`、`search_remote_skills`、`audit_skill` 等 MCP Tools，直接讓各大 AI Agent 在對話中呼叫。

---

## 7. 系統介面定義與資料流 (Data Flow & Interfaces)

### 7.1 本機技能元資料實體 (Skill Entity Schema)
```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "required": ["id", "name", "platform", "path", "has_skill_md", "version_status"],
  "properties": {
    "id": { "type": "string" },
    "name": { "type": "string" },
    "description": { "type": "string" },
    "platform": { "type": "string", "enum": ["claude", "antigravity", "codex", "cursor", "universal"] },
    "path": { "type": "string" },
    "has_skill_md": { "type": "boolean" },
    "has_scripts": { "type": "boolean" },
    "has_references": { "type": "boolean" },
    "yaml_metadata": { "type": "object" },
    "version_status": { "type": "string", "enum": ["UP_TO_DATE", "BEHIND", "AHEAD", "DIVERGED", "UNTRACKED"] },
    "commit_sha": { "type": "string" },
    "upstream_url": { "type": "string" }
  }
}
```

### 7.2 資料流架構圖
```text
+------------------+         +--------------------+         +--------------------+
|  CLI / MCP 調用  | ------> | Config & Platform  | ------> |  Scanner Engine    |
| (scan / audit..) |         | Path Resolver      |         | (os.scandir / Pyd) |
+------------------+         +--------------------+         +--------------------+
                                                                      |
                                                                      v
+------------------+         +--------------------+         +--------------------+
| Formatted Output | <------ | Indexer / Version  | <------ | Skill Entity Store |
| (Rich / JSON)    |         | Compare & Auditor  |         | (In-Memory Cache)  |
+------------------+         +--------------------+         +--------------------+
                                       ^
                                       | (HTTP / Git fetch)
                             +--------------------+
                             | Remote Providers   |
                             | (GitHub / HF Hub)  |
                             +--------------------+
```

---

## 8. 需求與測試追溯矩陣 (Traceability Matrix)

| 功能需求編號 | 驗收標準 / 邊界編號 | 類型 | 實作任務標籤 (Phase 2) | 預定測試 ID |
| :--- | :--- | :--- | :--- | :--- |
| **FR-01** | AC-01-01 | 正常 | TASK-01-SCANNER-CORE | `T-R1-AC-01-01` |
| **FR-01** | AC-01-02 | 正常 | TASK-01-PATH-RESOLVER-WIN | `T-R1-AC-01-02` |
| **FR-01** | AC-01-03 | 正常 | TASK-01-PATH-RESOLVER-POSIX | `T-R1-AC-01-03` |
| **FR-01** | AC-01-04 | 異常 | TASK-01-SCANNER-ERROR-PATH | `T-R2-AC-01-04` |
| **FR-01** | AC-01-05 | 異常 | TASK-01-SCANNER-ERROR-PERM | `T-R2-AC-01-05` |
| **FR-01** | EC-01-01 | 異常 | TASK-01-SCANNER-EMPTY-DIR | `T-R2-EC-01-01` |
| **FR-01** | EC-01-02 | 異常 | TASK-01-SCANNER-STREAMING | `T-R2-EC-01-02` |
| **FR-01** | EC-01-03 | 異常 | TASK-01-SCANNER-SYMLOOP | `T-R2-EC-01-03` |
| **FR-01** | EC-01-05 | 異常 | TASK-01-SCANNER-CONCURRENT-DEL | `T-R2-EC-01-05` |
| **FR-01** | EC-01-07 | 異常 | TASK-01-SCANNER-ACCESS-DENIED | `T-R2-EC-01-07` |
| **FR-02** | AC-02-01 | 正常 | TASK-02-GITHUB-SEARCH-API | `T-R1-AC-02-01` |
| **FR-02** | AC-02-02 | 正常 | TASK-02-HF-SEARCH-API | `T-R1-AC-02-02` |
| **FR-02** | AC-02-03 | 異常 | TASK-02-QUERY-VALIDATOR | `T-R2-AC-02-03` |
| **FR-02** | AC-02-04 | 異常 | TASK-02-RATE-LIMIT-HANDLER | `T-R2-AC-02-04` |
| **FR-02** | EC-02-01 | 異常 | TASK-02-QUERY-BLANK-VALIDATOR | `T-R2-EC-02-01` |
| **FR-02** | EC-02-02 | 異常 | TASK-02-LIMIT-CAP-HANDLER | `T-R2-EC-02-02` |
| **FR-02** | EC-02-03 | 異常 | TASK-02-INVALID-JSON-HANDLER | `T-R2-EC-02-03` |
| **FR-02** | EC-02-04 | 異常 | TASK-02-RETRY-BACKOFF-CLIENT | `T-R2-EC-02-04` |
| **FR-02** | EC-02-06 | 異常 | TASK-02-CLIENT-RATE-LIMITER | `T-R2-EC-02-06` |
| **FR-02** | EC-02-07 | 異常 | TASK-02-AUTH-ERROR-HANDLER | `T-R2-EC-02-07` |
| **FR-03** | AC-03-01 | 正常 | TASK-03-INDEX-AUDITOR | `T-R1-AC-03-01` |
| **FR-03** | AC-03-02 | 正常 | TASK-03-SKILL-COMPLETER | `T-R1-AC-03-02` |
| **FR-03** | AC-03-03 | 異常 | TASK-03-INDEX-SCHEMA-VALIDATE | `T-R2-AC-03-03` |
| **FR-03** | AC-03-04 | 異常 | TASK-03-WRITE-PERM-GUARD | `T-R2-AC-03-04` |
| **FR-03** | EC-03-01 | 異常 | TASK-03-EMPTY-DIR-GUARD | `T-R2-EC-03-01` |
| **FR-03** | EC-03-02 | 異常 | TASK-03-MAX-FILE-SIZE-GUARD | `T-R2-EC-03-02` |
| **FR-03** | EC-03-03 | 異常 | TASK-03-YAML-SYNTAX-GUARD | `T-R2-EC-03-03` |
| **FR-03** | EC-03-05 | 異常 | TASK-03-ATOMIC-FILE-WRITER | `T-R2-EC-03-05` |
| **FR-03** | EC-03-06 | 異常 | TASK-03-FILE-LOCK-HANDLER | `T-R2-EC-03-06` |
| **FR-03** | EC-03-07 | 異常 | TASK-03-READONLY-FS-GUARD | `T-R2-EC-03-07` |
| **FR-04** | AC-04-01 | 正常 | TASK-04-GIT-STATUS-CHECKER | `T-R1-AC-04-01` |
| **FR-04** | AC-04-02 | 正常 | TASK-04-GIT-UPGRADE-BACKUP | `T-R1-AC-04-02` |
| **FR-04** | AC-04-03 | 正常 | TASK-04-GIT-ROLLBACK-EXEC | `T-R1-AC-04-03` |
| **FR-04** | AC-04-04 | 異常 | TASK-04-DIRTY-WORKTREE-GUARD | `T-R2-AC-04-04` |
| **FR-04** | AC-04-05 | 異常 | TASK-04-GIT-FETCH-TIMEOUT | `T-R2-AC-04-05` |
| **FR-04** | EC-04-01 | 異常 | TASK-04-UNTRACKED-DIR-GUARD | `T-R2-EC-04-01` |
| **FR-04** | EC-04-02 | 異常 | TASK-04-LARGE-COMMIT-CAP | `T-R2-EC-04-02` |
| **FR-04** | EC-04-03 | 異常 | TASK-04-GIT-CORRUPT-HANDLER | `T-R2-EC-04-03` |
| **FR-04** | EC-04-04 | 異常 | TASK-04-FETCH-TIMEOUT-RETRY | `T-R2-EC-04-04` |
| **FR-04** | EC-04-05 | 異常 | TASK-04-ZERO-DATALOSS-GUARD | `T-R2-EC-04-05` |
| **FR-04** | EC-04-06 | 異常 | TASK-04-INDEX-LOCK-RETRY | `T-R2-EC-04-06` |
| **FR-04** | EC-04-07 | 異常 | TASK-04-REMOTE-AUTH-GUARD | `T-R2-EC-04-07` |
| **FR-05** | AC-05-01 | 正常 | TASK-05-CLI-JSON-OUTPUT | `T-R1-AC-05-01` |
| **FR-05** | AC-05-02 | 正常 | TASK-05-CONFIG-PATH-MAPPING | `T-R1-AC-05-02` |
| **FR-05** | AC-05-03 | 異常 | TASK-05-CLI-SUBCOMMAND-ERROR | `T-R2-AC-05-03` |
| **FR-06** | AC-06-01 | 正常 | TASK-06-WORKFLOW-AUDITOR-CORE | `T-R1-AC-06-01` |
| **FR-06** | AC-06-02 | 正常 | TASK-06-WORKFLOW-AUTO-COMPLETE | `T-R1-AC-06-02` |
| **FR-06** | AC-06-03 | 正常 | TASK-06-WORKFLOW-DRY-RUN | `T-R1-AC-06-03` |
| **FR-06** | AC-06-04 | 異常 | TASK-06-WORKFLOW-MISSING-FILE | `T-R2-AC-06-04` |
| **FR-06** | AC-06-05 | 異常 | TASK-06-WORKFLOW-EMPTY-FILE | `T-R2-AC-06-05` |
| **FR-06** | AC-06-06 | 異常 | TASK-06-WORKFLOW-WRITE-GUARD | `T-R2-AC-06-06` |
| **FR-06** | EC-06-01 | 異常 | TASK-06-WORKFLOW-EMPTY-DIR | `T-R2-EC-06-01` |
| **FR-06** | EC-06-02 | 異常 | TASK-06-WORKFLOW-LARGE-FILE | `T-R2-EC-06-02` |
| **FR-06** | EC-06-03 | 異常 | TASK-06-WORKFLOW-CORRUPT-CHAR | `T-R2-EC-06-03` |
| **FR-06** | EC-06-05 | 異常 | TASK-06-WORKFLOW-PRESERVE-SKILL | `T-R2-EC-06-05` |
| **FR-06** | EC-06-06 | 異常 | TASK-06-WORKFLOW-ATOMIC-REPLACE | `T-R2-EC-06-06` |
| **FR-06** | EC-06-07 | 異常 | TASK-06-WORKFLOW-PERM-DENIED | `T-R2-EC-06-07` |


---

## 9. v0.3.0 功能規格增補 (TUI 現代化與技能全域執行開關)

依據 `docs/08_update_plan.md` 規劃，v0.3.0 為 SkillManager 引入現代化 Text User Interface (TUI) 常駐介面與雙層級技能執行模式控制。

### FR-07: 技能執行與調用模式定義及原子切換 (Resident vs On-Demand)
- **功能描述**：支援針對單一技能即時切換「📌 全域常駐執行 (`RESIDENT`)」與「⚡ 特定時機調用 (`ON_DEMAND`)」。以原子化安全寫入更新目標 `SKILL.md` YAML Frontmatter（`activation` 與 `alwaysApply` 欄位），並同步更新 `config.toml` 之狀態紀錄。
- **輸入項目**：
  - `skill_path` (Path / str): 目標技能根目錄路徑。
  - `target_mode` (SkillExecutionMode): `RESIDENT` 或 `ON_DEMAND`。
- **輸出項目**：
  - `SkillModeChangedEvent` 或操作結果物件（包含舊模式、新模式、原子寫入狀態）。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-07 (正常與異常)**：
  - **Given**：選定存在合法 `SKILL.md` 之技能目錄，目前 Frontmatter 標記為 `activation: resident` 且 `alwaysApply: true`。
  - **When**：使用者於 TUI 按下 `[Space]` 或執行 `skill-manager mode <skill-name> --set on-demand`。
  - **Then**：系統透過 `.tmp` 臨時檔與 `os.replace` 原子寫入 `SKILL.md`，將 Frontmatter 替換為 `activation: on_demand` 與 `alwaysApply: false`，並於 `config.toml` 紀錄 `[skill_modes]`；若原檔案無 Frontmatter 則自動安全前置補齊，無殘留臨時檔案。

### FR-08: 全域開關策略切換與狀態快照還原 (Global Policy Master Switch)
- **功能描述**：提供全域總開關，支援三種全域策略：`ALL_RESIDENT`（全數常駐）、`ALL_ON_DEMAND`（全數按需，極限節省 Token 模式）、`CUSTOM`（依個別技能偏好調度）。切換為全域策略時自動備份當前個別偏好快照，切回 `CUSTOM` 時完整無失真還原。
- **輸入項目**：
  - `policy` (GlobalPolicyMode): `ALL_RESIDENT`, `ALL_ON_DEMAND`, `CUSTOM`。
  - `platform` (PlatformType): 指定作用平台（預設 `ALL`）。
- **輸出項目**：
  - `GlobalPolicyChangedEvent`（受影響技能數量、策略狀態、快照時間戳）。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-08 (正常與異常)**：
  - **Given**：多個技能分別設定為常駐與按需之混合狀態。
  - **When**：使用者按下 `[G]` 選擇「全數特定時機調用 (`ALL_ON_DEMAND`)」或執行 CLI `skill-manager mode --global all-on-demand`。
  - **Then**：系統自動於 `config.toml` 儲存目前個別偏好快照，並將所有技能原子切換為 `on_demand`；當使用者後續選擇切回 `CUSTOM` 模式時，系統依據快照 100% 還原所有技能原先之個別模式。

### FR-09: TUI 核心非同步配接層與事件資料系統 (Async Core Adapter & Typed Event Bus)
- **功能描述**：建立型別安全純淨事件集合 (`src/skill_manager/events.py`) 與非同步配接器 (`src/skill_manager/core/async_adapter.py`)，將掃描、審計、Git fetch、遠端搜尋等耗時操作封裝為 Async Worker 與非同步生成器，提供進度回呼。
- **輸入項目**：事件資料類別與回調協程。
- **輸出項目**：非同步事件串流與任務進度回報。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-09 (正常與異常)**：
  - **Given**：啟動 TUI 背景掃描或執行 Git remote fetch 網路請求。
  - **When**：非同步工作執行緒（Worker）在背後運行。
  - **Then**：事件匯流排依序派發 `ScanProgressEvent`、`VersionUpdateEvent` 等強型別事件，TUI 介面保持 60 FPS 順暢響應，無任何 Main Thread 凍結或阻塞現象。

### FR-10: Textual 雙欄響應式常駐 TUI 儀表盤介面
- **功能描述**：以 Textual 框架打造全螢幕 Alternate Screen 雙欄介面。左側為帶有徽章（🟢/🟡/🔴/⚪ 與 📌/⚡）之技能清單/樹狀圖，右上方為技能元數據面板，右下方為 Unified Diff 語法高亮檢視面板，支援 `/` 快速關鍵字篩選與 Tabbed 分頁導覽。
- **輸入項目**：鍵盤熱鍵（`Tab`, `1-4`, `Space/M`, `G`, `A`, `C`, `U`, `R`, `O`, `/`, `Q`）與滑鼠事件。
- **輸出項目**：響應式終端視窗渲染與彈窗互動。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-10 (正常與異常)**：
  - **Given**：在終端執行 `skill-manager tui`。
  - **When**：介面啟動後使用者以箭頭鍵瀏覽技能並按下 `[A]` 鍵審計。
  - **Then**：左側徽章動態反映執行模式與健康度，右下方即時高亮呈現 Unified Diff 與缺失結構；按下 `[Q]` 退出時乾淨還原終端畫面，零殘留破版。

### FR-11: 工作流矩陣互動式選擇性審計與骨架補全
- **功能描述**：在 TUI [Tab 2] 提供工作流審計互動矩陣，自動探測專案 `workflow.md`，以多選清單（Selection List）呈現所有宣告技能，支援使用者勾選特定項目進行選擇性補全與 Diff 預覽。
- **輸入項目**：使用者勾選技能清單、`[Enter]` 預覽、`[C]` 補全確認。
- **輸出項目**：選擇性骨架建立與來源複製結果。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-11 (正常與異常)**：
  - **Given**：工作流宣告 5 項技能，其中 2 項 MISSING、1 項 INCOMPLETE。
  - **When**：使用者於矩陣中僅勾選 1 項 MISSING 技能並按下 `[C]` 鍵確認。
  - **Then**：僅針對該勾選技能進行建立與補全，其餘項目狀態維持不變，清單即時更新為 INSTALLED。

### FR-12: 遠端市集動態非同步防手震搜尋與一鍵拉取
- **功能描述**：在 TUI [Tab 3] 提供遠端 GitHub / HuggingFace 技能市集，支援輸入即搜尋（Debounce 300ms），即時顯示 Star/下載量，並支援按下 `[I]` 彈出安裝目標平台選擇對話框執行自動拉取。
- **輸入項目**：搜尋關鍵字、安裝目標平台。
- **輸出項目**：遠端清單動態呈現與本機技能安裝。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-12 (正常與異常)**：
  - **Given**：使用者於遠端市集搜尋列連續鍵入關鍵字。
  - **When**：輸入暫停超過 300ms。
  - **Then**：非同步客戶端送出查詢並顯示 Spinner，查詢完成後動態填充結果表格；按下 `[I]` 選擇平台後無縫 Clone/複製至本機技能目錄。

### FR-13: 雙模入口整合、CLI mode 指令與無 TTY 降級機制
- **功能描述**：整合 `src/skill_manager/cli.py`：新增 `skill-manager mode` 指令；在直接下達 `skill-manager` 且具備 TTY 時預設啟動 TUI；當環境無 TTY（管線、CI/CD）或傳入 `--no-tui` 時自動安全降級為經典 Help 輸出或純 JSON 輸出。
- **輸入項目**：命令列旗標、標準輸入 TTY 狀態 (`sys.stdin.isatty()`)。
- **輸出項目**：TUI 互動介面或 CLI 純文字/JSON 輸出。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-13 (正常與異常)**：
  - **Given**：在無 TTY 環境（例如 `skill-manager scan --format json | cat`）或指定 `--no-tui`。
  - **When**：執行指令。
  - **Then**：系統不初始化 Textual，直接輸出標準 stdout 訊息，退出碼為 0，無任何 TTY 例外拋出。

### FR-14: 跨平台原生檔案總管開啟目錄
- **功能描述**：於 TUI 選定技能後按下 `[O]` 鍵，自動判斷作業系統類型（Windows: `explorer.exe`、macOS: `open`、Linux: `xdg-open`）呼叫原生檔案總管並聚焦目標目錄。
- **輸入項目**：目標技能絕對路徑。
- **輸出項目**：作業系統原生視窗開啟，異常時記錄 LogEvent。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-14 (正常與異常)**：
  - **Given**：選定特定技能目錄。
  - **When**：使用者按下 `[O]` 鍵。
  - **Then**：正確調用該作業系統之對應開啟指令；若目錄不存在或路徑包含特殊字元，自動安全轉義處理，不引發 Command Injection 或程式崩潰。

---

## 10. 7 類邊界情境表 (Edge Cases, EC-07 ~ EC-14)

| 邊界編號 | 邊界類別 | 觸發情境描述 | 預期防護行為與錯誤碼 | 對應需求 |
| :--- | :--- | :--- | :--- | :--- |
| **EC-07** | 空值 / 格式損毀 | 切換模式時目標 `SKILL.md` 缺少 Frontmatter 或 YAML 語法損毀 | 自動安全補全標準頭部或報告語法錯誤，不覆蓋正文內容 | FR-07 |
| **EC-08** | 資料遺失防護 | 模式切換寫入過程中遭遇斷電或非預期中斷 | 採用 `.tmp` 寫入後 `os.replace` 原子替換，確保原檔無損 | FR-07, FR-08 |
| **EC-09** | 狀態快照回滾 | 全域策略切換過程中部分技能寫入失敗 | 自動觸發回滾邏輯，將已修改檔案還原為切換前之快照配置 | FR-08 |
| **EC-10** | 併發衝突 | 同時有兩個進程修改同一技能模式或 `config.toml` | 採用檔案鎖防護或捕獲 `FileExistsError` 重試 | FR-07, FR-08 |
| **EC-11** | 環境相容性 (無 TTY) | 於 Docker 背景執行或管線重導向中啟動 TUI | 檢測 `isatty()`，自動降級為標準 CLI Help，退出碼 0 | FR-13 |
| **EC-12** | 網路逾時 / 斷線 | 遠端市集搜尋遭遇連線逾時 (HTTP Timeout) | 捕獲例外並於狀態列顯示警告 Spinner 停止，介面不凍結 | FR-12 |
| **EC-13** | 指令注入防護 | 開啟檔案總管之路徑包含空白或 Shell 元字元 | 嚴禁 `shell=True`，使用參數陣列傳遞至 `subprocess.Popen` | FR-14 |
| **EC-14** | 極小視窗尺寸 | 終端視窗尺寸小於 80x24 字元 | 於畫面中央提示請調整視窗大小，避免 Grid 排版崩潰 | FR-10 |

---

## 11. 非功能需求增補 (NFR-06 ~ NFR-10)

- **NFR-06 (啟動時間與記憶體)**：TUI 冷啟動至畫面完成渲染時間 ≤ 500ms；穩態記憶體佔用 ≤ 50MB。
- **NFR-07 (介面流暢度)**：終端畫面更新穩態維持 60 FPS，背景 Worker 網路或 I/O 操作零凍結 Main Event Loop。
- **NFR-08 (跨平台相容性)**：支援 Windows Terminal、macOS Terminal / iTerm2、Linux xterm-256color，支援 ANSI 24-bit TrueColor。
- **NFR-09 (向下相容性)**：100% 保留現行所有 CLI 子指令與輸出格式，既有 112 項測試 100% 通過。
- **NFR-10 (測試覆蓋率)**：新增模組單元測試覆蓋率 ≥ 85%，核心模式控制模組 ≥ 90%。

### FR × NFR 衝突分析矩陣

| 功能需求 | 可能衝突之非功能需求 | 衝突成因 | 調和與緩解策略 |
| :--- | :--- | :--- | :--- |
| **FR-10 (TUI 雙欄渲染)** | NFR-06 (啟動時間) | Textual CSS 解析與大量技能項目掛載節點耗時 | 採用非同步分頁/延遲掛載 (Lazy Mounting) 與純字串快取 |
| **FR-12 (遠端市集動態搜尋)** | NFR-07 (介面流暢度) | 快速鍵入觸發大量 HTTP 請求導致 Worker 排隊 | 實作 300ms Debounce 防手震，取消未完成之上一次請求 |
| **FR-08 (全域開關批次切換)** | NFR-09 (零破壞) | 大量修改檔案若遇中斷可能導致部分技能狀態不同步 | 採用交易式快照清單，先寫快照再批次原子替換，失敗即還原 |

---

## 12. v0.3.0 需求與測試追溯矩陣 (Traceability Matrix)

| 功能需求編號 | 驗收標準 / 邊界編號 | 類型 | 實作任務標籤 (Phase 2) | 預定測試 ID |
| :--- | :--- | :--- | :--- | :--- |
| **FR-07** | AC-07 | 正常 | T-S2-02-MODE | `T-R1-AC-07` |
| **FR-07** | EC-07 | 異常 | T-S2-02-MODE | `T-R2-EC-07` |
| **FR-07** | EC-08 | 異常 | T-S2-02-MODE | `T-R2-EC-08` |
| **FR-08** | AC-08 | 正常 | T-S2-02-MODE | `T-R1-AC-08` |
| **FR-08** | EC-09 | 異常 | T-S2-02-MODE | `T-R2-EC-09` |
| **FR-08** | EC-10 | 異常 | T-S2-02-MODE | `T-R2-EC-10` |
| **FR-09** | AC-09 | 正常 | T-S2-04-ASYNC | `T-R1-AC-09` |
| **FR-10** | AC-10 | 正常 | T-S2-05-TUI-APP | `T-R1-AC-10` |
| **FR-10** | EC-14 | 異常 | T-S2-05-TUI-APP | `T-R2-EC-14` |
| **FR-11** | AC-11 | 正常 | T-S2-06-TUI-WIDGETS | `T-R1-AC-11` |
| **FR-12** | AC-12 | 正常 | T-S2-06-TUI-WIDGETS | `T-R1-AC-12` |
| **FR-12** | EC-12 | 異常 | T-S2-06-TUI-WIDGETS | `T-R2-EC-12` |
| **FR-13** | AC-13 | 正常 | T-S2-08-CLI-MODE | `T-R1-AC-13` |
| **FR-13** | EC-11 | 異常 | T-S2-08-CLI-MODE | `T-R2-EC-11` |
| **FR-14** | AC-14 | 正常 | T-S2-07-PLATFORM-OPEN | `T-R1-AC-14` |
| **FR-14** | EC-13 | 異常 | T-S2-07-PLATFORM-OPEN | `T-R2-EC-13` |

---

## 13. 階段 2 人工審核基準表 (Stage 2 Human Review Rubric)

依據 `multi_agent_workflow.md` 第 6 節規定，階段 2 實作合併後必須產出 `docs/02_human_review.md`，並逐條核對以下四大維度審核基準，取得人類簽署 Approved 後始得放行：

| 審核維度 | 檢核項目與標準 | 合格條件 |
| :--- | :--- | :--- |
| **維度 1：AC 驗收符合度** | `AC-07` ~ `AC-14` 每一項 Given/When/Then 行為均有具體實作與測試對應 | 100% 標註對應代碼行號與測試通過證據 |
| **維度 2：EC 7 類邊界防禦** | `EC-07` ~ `EC-14` 覆蓋空值、損毀、資料遺失、併發、無 TTY、網路逾時、路徑跳脫等情境 | 0 未捕獲未受測邊界情境，原子寫入防禦完整 |
| **維度 3：NFR 與架構分層** | Textual UI 與核心業務邏輯 100% 透過非同步配接層與事件解耦；無阻塞主線程行為 | 模組職責清晰，啟動流暢，無循環依賴 |
| **維度 4：相容性與無回歸** | 現行 CLI 所有指令（`scan`, `audit`, `complete`, `track` 等）行為不變，既有測試全數通過 | 既有 112 項測試 100% 通過，無 Breaking Changes |


---

## 14. v0.4.0 需求增補（Track 0 共用底座修補 + Track A 上架輕量版與獨立發布分支）

本節依 [`docs/09_skillification_feasibility.md`](./09_skillification_feasibility.md) 之拍板決策增補 `v0.4.0` 功能規格，優先解決共用執行期與路徑探索限制（Track 0），並建立上架輕量版套件與獨立 `marketplace` 發布分支流程（Track A）。

### FR-15: Python 執行期門檻放寬與 TUI 選配化
- **功能描述**：調整套件版本與依賴分層。將 `pyproject.toml` 之 `requires-python` 放寬為 `>=3.11`，版本號升至 `0.4.0`（同步更新 `src/skill_manager/__init__.py` 中 `__version__`）；將 `textual>=0.80.0` 從核心必裝 `dependencies` 移至 `[project.optional-dependencies]` 的 `tui` 群組（並保留於 `dev` 開發測試群組以確保執行全量測試時 `v0.3.0` 既有 TUI 測試無須額外旗標即可通過），確保純 CLI 與 Skill 環境無須安裝終端 GUI 依賴即可運作。
- **輸入項目**：
  - `pyproject.toml` 套件設定與環境變數／直譯器版本（Python `>= 3.11`）。
  - CLI `skill-manager` 執行指令與可選依賴狀態（已安裝或未安裝 `textual`）。
- **輸出項目**：
  - 核心指令乾淨退出碼 `0`；缺少 `textual` 時執行 `tui` 子指令之友善升級提示與退出碼 `1`。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-15 (正常與異常)**：
  - **Given**：在 Python 3.11 以上且未安裝 `textual` 的執行環境（主 CLI 已內建既有的 `healthcheck` 子指令回傳系統健康狀態）。
  - **When**：檢查 `pyproject.toml`、`skill_manager.__version__`，並依序執行 `skill-manager scan --format json`、`audit`、`mode`、`healthcheck --format json`（正常），以及在無 `textual` 時執行 `skill-manager tui` 與無子指令執行 `skill-manager`（異常／降級）。
  - **Then**：`pyproject.toml` 宣告 `requires-python = ">=3.11"` 且 `textual` 僅位於 `[project.optional-dependencies].tui`；`skill_manager.__version__` 等於 `"0.4.0"`；所有核心非 TUI 指令均回傳退出碼 `0`（其中 `healthcheck --format json` 回傳 `{"status": "healthy", "code": 200, "version": "0.4.0", "python": "<python_version>"}`）；執行 `skill-manager tui` 時於 `stderr` 輸出含 `pip install "skill-manager[tui]"` 安裝指引並回傳退出碼 `1`（不印出未捕獲 Traceback）；僅於無子指令且未安裝 `textual` 或無 TTY 時，直接執行 `skill-manager` 安全降級顯示 CLI Help 並回傳退出碼 `0`（若已安裝 `textual` 且具備 TTY 仍維持 `FR-13` 預設啟動 TUI）。

### FR-16: Antigravity 全域與工作區路徑完整覆蓋探測
- **功能描述**：擴充 `src/skill_manager/config.py` 與 `src/skill_manager/core/scanner.py` 之平台路徑探測邏輯，消除 Antigravity 新版設定目錄、Plugin 內嵌技能與專案工作區技能之漏掃：
  1. `get_default_platform_paths()` 針對 `PlatformType.ANTIGRAVITY` 納入 `~/.gemini/config/skills` 與 `~/.gemini/config/plugins`，同時保留 `~/.gemini/antigravity/skills` 與 `~/.gemini/antigravity/builtin/skills`。
  2. 新增 `discover_workspace_skill_paths(start_dir: Optional[Path] = None, max_upward_levels: int = 10) -> List[Path]`：自 `start_dir`（預設 `Path.cwd()`）由近至遠向上遍歷至最近一個包含 `.git` 之目錄（含該目錄本身，且總層數不超過 `max_upward_levels` 層），在每一層依序收集實際存在之 `.agents/skills`、`.agents/plugins`、`.agent/skills`、`.agent/plugins`、`_agents/skills`、`_agents/plugins`、`_agent/skills`、`_agent/plugins`（回傳順序為由近至遠並去重）。
  3. `resolve_platform_paths()` 新增 `include_workspace: bool = True` 參數：當 `platform` 為 `ALL`、`ANTIGRAVITY` 或 `UNIVERSAL`，且該平台未在 `config.custom_platform_paths` 覆寫時，併入 `discover_workspace_skill_paths()` 回傳之路徑並保持全域順序去重。
  4. `scanner.py` 預設掃描深度 `max_depth=3` 涵蓋 `plugins/<plugin>/skills/<skill>/SKILL.md`（相對於 `plugins/` 根目錄共 3 層）；於 `platform == PlatformType.ALL` 進行路徑推斷時，將路徑包含 `.gemini`、`antigravity`、`.agents`、`.agent`、`_agents` 或 `_agent` 均歸類為 `PlatformType.ANTIGRAVITY`；並維持隱藏目錄與忽略目錄跳過原則，但由 `resolve_platform_paths()` 直接傳入之 `.agents/skills` 等根目錄入口不受外層隱藏名稱過濾影響。
- **輸入項目**：
  - `platform` (`PlatformType`)、`start_dir` (`Optional[Path]`)、`max_upward_levels` (`int`, 預設 `10`)、`include_workspace` (`bool`, 預設 `True`)。
- **輸出項目**：
  - `resolve_platform_paths()` 回傳去重後之 `List[Path]`；`scan_skills()` 回傳含全部全域、Plugin 與工作區技能之 `ScanResult`。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-16 (正常與異常)**：
  - **Given**：分別於模擬家目錄建立 `~/.gemini/config/skills/s1/SKILL.md`、`~/.gemini/config/plugins/my-plug/skills/s2/SKILL.md`，以及於 Git 工作區建立 `.agents/skills/s3/SKILL.md`（皆含合法 YAML Frontmatter）。
  - **When**：呼叫 `scan_skills(platform=PlatformType.ANTIGRAVITY)`（正常），以及在無 `.agents/` 目錄、無全域 `plugins/` 或包含循環符號連結之環境呼叫 `scan_skills(platform=PlatformType.ANTIGRAVITY)`（異常）。
  - **Then**：正常情境可 100% 掃描並回傳 `s1`、`s2`、`s3` 三項技能且 `path` 不重複；異常情境不拋出未處理例外，循環符號連結寫入 `stderr` 警告後跳過，並以退出碼 `0` 回傳合法 `ScanResult`。

### FR-17: CLI `mode --policy` 回復別名修復與跨平台語意標註
- **功能描述**：修復 `src/skill_manager/cli.py` 中 `mode --policy` 與 `GlobalPolicyMode` 枚舉之契合缺陷，並補上跨平台語意說明：
  1. `mode` 指令之 `--policy` 參數同時接受 `all_resident`、`all_on_demand`、`custom` 及別名 `restore_last`（輸入 `restore_last` 時自動正規化映射為 `GlobalPolicyMode.CUSTOM` 觸發快照還原）。
  2. 同步更新 CLI `--policy` 說明文字與驗證錯誤訊息，使提示與實際可執行選項 100% 一致。
  3. `mode` 列表查詢、單一模式切換及全域策略套用之 JSON 輸出新增 `"platform_semantics_note"` 字串欄位（標準附註：`activation/alwaysApply are SkillManager cross-platform markers; Antigravity loads skills on-demand via progressive disclosure regardless of resident flag.`），Table 輸出亦於表尾顯示對應附註。
- **輸入項目**：
  - `policy` (`all_resident` | `all_on_demand` | `custom` | `restore_last`，不區分大小寫)。
- **輸出項目**：
  - 標準 JSON payload（含 `platform_semantics_note`）或 Rich 表格輸出，以及對應退出碼 `0` 或 `2`。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-17 (正常與異常)**：
  - **Given**：本機存在含混合執行模式技能之目錄。
  - **When**：先執行 `skill-manager mode --policy all_on_demand --format json` 建立快照，接著分別執行 `skill-manager mode --policy restore_last --format json` 與 `skill-manager mode --policy custom --format json`（正常）；以及傳入非法值 `skill-manager mode --policy invalid_mode`（異常）。
  - **Then**：正常情境兩者皆回傳退出碼 `0`、JSON `"success": true` 且 `"policy": "custom"`，成功還原先前模式並包含非空 `"platform_semantics_note"` 欄位；異常情境於 `stderr` 輸出 `VALIDATION_ERROR` 並明確列舉 `all_resident, all_on_demand, custom, restore_last`，回傳退出碼 `2`。

### FR-18: `indexer.py` 上層 `index.md` 自動回退搜尋
- **功能描述**：補齊 `src/skill_manager/core/indexer.py` 對上層 `index.md` 規格檔之自動探索，對齊 FR-03 既有設計契約：
  1. 當 `audit_skill(skill_dir, index_path=None)` 或 `complete_skill(skill_dir, index_path=None)` 未明確傳入 `index_path` 時，依序檢查 `skill_dir.parent / "index.md"` 與 `skill_dir.parent.parent / "index.md"`，取第一個存在且為一般檔案之路徑作為審計規格來源。
  2. 若使用者明確傳入 `index_path` 參數但檔案毀損、空白或無法解析標題，維持嚴格失敗並拋出 `IndexSchemaError`（CLI 退出碼 `3`）。
  3. 若屬自動回退探測到之上層 `index.md` 無法解析標題（`IndexSchemaError`），於 `stderr` 輸出警告訊息後安全回退使用內建預設規格（`DEFAULT_REQUIRED_FIELDS`、`DEFAULT_REQUIRED_SECTIONS`、`DEFAULT_RECOMMENDED_DIRS`），不中斷審計與補全流程。
- **輸入項目**：
  - `skill_dir` (`Path`)、`index_path` (`Optional[Path]`)。
- **輸出項目**：
  - 採用對應 `index.md` 規則產出之 `AuditResult` 或補全 Diff。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-18 (正常與異常)**：
  - **Given**：父目錄存在 `index.md` 宣告 `## Overview` 與 `## Examples`，子目錄 `my-skill/SKILL.md` 僅包含基本標題。
  - **When**：未傳入 `index_path` 同時驗證呼叫 `audit_skill(parent / "my-skill")` 與 `complete_skill(parent / "my-skill", dry_run=True)`（正常），以及明確傳入空 `index.md` 呼叫 `audit_skill(parent / "my-skill", index_path=bad_index)` 與未傳入 `index_path` 但上層 `index.md` 為空檔案時呼叫 `audit_skill`（異常）。
  - **Then**：正常情境下 `audit_skill()` 與 `complete_skill()` 皆自動載入 `parent/index.md`，於 `missing_sections` 檢出 `"Overview"` 與 `"Examples"` 並於預覽 Diff 補上 `## Overview` 與 `## Examples`；明確傳入無效 `bad_index` 時維持拋出 `IndexSchemaError`；上層自動探測之 `index.md` 無效時於 `stderr` 輸出警告並安全降級使用 `DEFAULT_REQUIRED_SECTIONS` 完成審計。

### FR-19: 上架輕量版 Plugin 套件與零依賴開箱保底啟動鏈
- **功能描述**：於倉庫 `distributions/marketplace/` 建置符合 Antigravity Customization 規範之上架專用 Plugin 套件：
  1. `distributions/marketplace/plugin.json`：嚴格僅使用 loader 支援之頂層欄位，不得包含未知頂層欄位。各欄位型別與契約定義如下：
     - `name` (`string`): `"skill-manager"`
     - `displayName` (`string`): `"SkillManager"`
     - `version` (`string`): `"0.4.0"`
     - `description` (`string`): 1 至 2 句說明跨平台技能盤點、結構審計與工作流檢核用途
     - `logo` (`string`): `"assets/logo.svg"`
     - `suggestedPrompts` (`string[]`): 恰好 3 條非空純字串提示詞陣列（不可使用物件格式）
     - `author` (`object`): `{"name": "YaruK", "url": "https://github.com/YaruK1997"}`
     - `homepage` (`string`): `"https://github.com/YaruK1997/SkillManager"`
     - `repository` (`object`): `{"type": "git", "url": "https://github.com/YaruK1997/SkillManager.git"}`
  2. `distributions/marketplace/README.md`、`distributions/marketplace/LICENSE`（MIT）、`distributions/marketplace/assets/logo.svg`（128x128 SVG，高對比與 10% 留白邊距）。
  3. `distributions/marketplace/rules/AGENTS.md`：Plain Markdown（無 YAML Frontmatter），明確規範所有寫入型指令必先執行 dry-run 展示 Diff 或受影響技能清單並取得使用者確認、禁止修改 `builtin/` 目錄及本 Plugin 自身、禁止印出環境 Token 原值、禁止擅自附加 `--force`。
  4. `distributions/marketplace/skills/skill-manager/SKILL.md`（含標準 `name` 與 `description` Frontmatter，總行數 ≤ 250 行）與 `references/commands.md`（完整 CLI 旗標、JSON Schema 與退出碼 `1–7`、`10` 對照表）。
  5. `distributions/marketplace/skills/skill-manager/scripts/sm.sh`：具備確定性三階段啟動解析：
     - 第一階：若 `command -v skill-manager` 可用，直接執行 `skill-manager "$@"`。
     - 第二階：否則若 `command -v uvx` 可用且 `SKILL_MANAGER_OFFLINE` 未設為 `"1"`，先以 `uvx --from skill-manager skill-manager --version` 驗證完整引擎可用（若 `uvx` 因離線或 PyPI 連線失敗無法啟動，則記錄警告並平滑降級至第三階）；成功時執行 `uvx --from skill-manager skill-manager "$@"`。
     - 第三階：呼叫系統 `python3`（`>= 3.9`）執行同目錄下 `fallback_cli.py "$@"`；若宿主機無 `python3` 或版本低於 `3.9`，輸出 `"PYTHON_VERSION_UNSUPPORTED"` 至 `stderr` 並回傳退出碼 `127`。所有參數傳遞採用 `"$@"` 安全引用，禁止 `eval`。
  6. `distributions/marketplace/skills/skill-manager/scripts/fallback_cli.py`：僅使用 Python 3.9+ 標準庫（0 第三方依賴；在 Python 3.9–3.10 無 `tomllib` 時自動略過 `config.toml` 解析並僅採用預設與工作區探測路徑），對齊 `FR-16` 路徑覆蓋（含 `~/.gemini/config/skills`、`~/.gemini/config/plugins` 與工作區向上 10 層 `.agents/`）與 `FR-18` 上層 `index.md` 自動回退邏輯，支援以下指令與契約：
     - `healthcheck [--format json|table]`：輸出相容 `cli.py` 之 JSON 結構 `{"status": "healthy", "code": 200, "version": "0.4.0", "python": "<sys.version.split()[0]>", "engine": "fallback_stdlib"}`（退出碼 `0`）。
     - `scan`、`audit`、`workflow-audit`（僅限純唯讀模式，不允許 `--auto-complete`）：輸出相容 `--format json` 結構並附帶 `"engine": "fallback_stdlib"`；其中 `audit` 或 `workflow-audit --workflow <path>` 遇目標不可讀時輸出 `ACCESS_DENIED` 至 `stderr` 並回傳退出碼 `5`。
     - 凡屬寫入、模式切換、設定檢視、遠端連網或互動指令（`complete`、`mode`、`track`、`search`、`tui`、`config`，以及帶 `--auto-complete` 之 `workflow-audit`）：不寫入磁碟，於 `stdout` 輸出 JSON `{"error": "FULL_ENGINE_REQUIRED", "command": "<subcommand>", "install_hint": "uv tool install skill-manager", "engine": "fallback_stdlib"}` 並回傳退出碼 `10`。
- **輸入項目**：
  - `sm.sh` 接收之子指令與參數陣列。
- **輸出項目**：
  - JSON 或文字輸出；標準退出碼 `0`（成功）、`2`（參數或路徑錯誤）、`3`（Schema 錯誤）、`5`（權限不足）、`10`（保底模式下要求進階功能）或 `127`（無可用 Python 3.9+ 直譯器）。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-19 (正常與異常)**：
  - **Given**：乾淨 `distributions/marketplace/` 套件目錄與隔離執行環境。
  - **When**：在排除 `skill-manager` 與 `uv`（僅保留 `python3`）之最小 `PATH` 下執行 `sh distributions/marketplace/skills/skill-manager/scripts/sm.sh scan --format json`、`audit --target <skill> --format json`、`workflow-audit --workflow <wf> --format json`、`healthcheck --format json`（正常）；以及於同保底環境執行 `sm.sh track status --target .`、`sm.sh complete --target . --no-dry-run`、`sm.sh mode`（異常）。
  - **Then**：`plugin.json` 通過結構驗證（僅含合法頂層欄位、恰好 3 條非空純字串 `suggestedPrompts`、`author` 與 `repository` 為定義之物件格式）；正常情境 `sm.sh` 自動切換至 `fallback_cli.py`，回傳退出碼 `0` 且輸出含 `"engine": "fallback_stdlib"` 之合法 JSON（`healthcheck` 含 `status="healthy"`、`code=200`、`version="0.4.0"`）；異常情境不更動任何目標檔案，輸出含 `"error": "FULL_ENGINE_REQUIRED"` 與 `"install_hint"` 之合法 JSON 並回傳退出碼 `10`。

### FR-20: 上架版淨化匯出與獨立 `marketplace` 分支同步腳本
- **功能描述**：建立 `scripts/export_marketplace.sh`，負責從 `distributions/marketplace/` 產出純淨商店交付物並同步至獨立 Git 分支 `marketplace`：
  1. 強制校驗 9 項必要檔案全部存在：`plugin.json`、`README.md`、`LICENSE`、`assets/logo.svg`、`rules/AGENTS.md`、`skills/skill-manager/SKILL.md`、`skills/skill-manager/references/commands.md`、`skills/skill-manager/scripts/sm.sh`、`skills/skill-manager/scripts/fallback_cli.py`。
  2. **雙重淨化驗證（複製前檢查來源 + 複製後檢查輸出）**：
     - 複製前先掃描 `--source` 目錄，若存在任何禁止開發與治理工件（`Workflow-for-Agent`、`docs`、`tools`、`tests`、`src`、`.env`、`.scratch`、`.worktrees`、`pyproject.toml`），立即中止並於 `stderr` 輸出 `EXPORT_VALIDATION_FAILED`（退出碼 `2`）。
     - 複製時嚴格僅納入白名單檔案樹並自動過濾 `__pycache__/`、`*.pyc` 與 `.DS_Store`。
     - 複製完成後再反向掃描輸出目標，確認無 `__pycache__`、`*.pyc` 及任何禁止開發與治理工件。
  3. 參數契約：`--source <dir>`（預設 `distributions/marketplace`）、`--output <dir>`、`--sync-branch <branch>`（必須提供非空 `<branch>` 參數，否則輸出 `EXPORT_VALIDATION_FAILED` 並回傳退出碼 `2`）、`--dry-run`；必須至少指定 `--output` 或 `--sync-branch` 其一，若兩者皆未提供則於 `stderr` 輸出 `EXPORT_VALIDATION_FAILED` 並回傳退出碼 `2`。
  4. 執行語意：
     - **`--output <dir>`**：正常模式寫入純淨檔案樹至 `<dir>`；搭配 `--dry-run` 時僅於 `mktemp -d` 暫存區執行完整校驗後清除，不寫入亦不建立 `<dir>`。
     - **`--sync-branch <branch>`（非 dry-run 模式）**：於唯一 `mktemp -d` 隔離臨時工作區初始化獨立索引並提交淨化檔案至 `refs/heads/<branch>`（分支根目錄直接為 `plugin.json`、`README.md`、`LICENSE`、`assets/`、`rules/`、`skills/`），完成後清理暫存目錄，不切換或污染當前 `dev` 工作區，且嚴禁自動執行 `git push`。
     - **`--sync-branch <branch> --dry-run` 模式**：於 `mktemp -d` 隔離暫存目錄執行全部白名單複製、淨化黑名單檢核與樹狀目錄驗證後立即清理暫存目錄，**嚴禁修改或建立 `refs/heads/<branch>`**。
- **輸入項目**：
  - `--source <dir>`、`--output <dir>`、`--sync-branch <branch>`、`--dry-run`。
- **輸出項目**：
  - 淨化匯出目錄或本地獨立 Git 分支提交結果（非 dry-run 時）與驗證退出碼（`0` 成功、`2` 驗證/寫入/參數錯誤）。

#### 驗收標準 (Acceptance Criteria, AC)
- **AC-20 (正常與異常)**：
  - **Given**：臨時 Git 測試倉庫含完整 `distributions/marketplace/` 與 `dev` 分支（含尚未提交檔案）。
  - **When**：分別執行 `scripts/export_marketplace.sh --output <tmp_dir>`、`scripts/export_marketplace.sh --sync-branch marketplace --dry-run`，以及在臨時測試倉庫執行 `scripts/export_marketplace.sh --sync-branch marketplace`（正常）；以及模擬來源缺少 `plugin.json`、於來源混入禁止檔案（`.env` 或 `tools/`）或執行 `--sync-branch` 卻漏傳分支名稱（異常）。
  - **Then**：`--output <tmp_dir>` 回傳退出碼 `0` 且 `<tmp_dir>` 僅含允許之 9 項以上純淨檔案樹（無 `__pycache__` 與禁止工件）；`--sync-branch marketplace --dry-run` 回傳退出碼 `0` 且驗證 `refs/heads/marketplace` 未被建立或異動；非 dry-run `--sync-branch marketplace` 回傳退出碼 `0`，該分支根目錄直接存在 `plugin.json` 與 `skills/skill-manager/SKILL.md`，同時 `dev` 未提交檔案完全無損；所有異常情境均立即中止，於 `stderr` 輸出 `EXPORT_VALIDATION_FAILED` 並回傳退出碼 `2`。

---

## 15. v0.4.0 7 類邊界情境表 (Edge Cases, EC-15 ~ EC-21)

| 邊界編號 | 邊界類別 | 觸發情境描述 | 預期防護行為與退出碼 | 對應需求 |
| :--- | :--- | :--- | :--- | :--- |
| **EC-15** | 空值 / 缺失目錄 | 工作區不存在 `.agents/`、`~/.gemini/config/plugins/` 不存在、或傳入空目錄進行匯出與審計 | 路徑探測與 `fallback_cli.py` 安全跳過不存在目錄（回傳退出碼 `0`）；`export_marketplace.sh` 對空或缺少 9 項必要檔案任一項之來源輸出 `EXPORT_VALIDATION_FAILED` 並回傳退出碼 `2` | FR-16, FR-19, FR-20 |
| **EC-16** | 極大值 / 深度與符號連結迴圈 | 工作區目錄深度超過 `max_upward_levels`（10 層）或技能目錄內存在指向祖先目錄之循環符號連結 | 向上搜尋嚴格在 10 層內中止不越界；`scanner.py` 與 `fallback_cli.py` 均使用 `visited_realpaths` 追蹤真實路徑並對循環連結輸出 `stderr` 警告後跳過，不陷入無限迴圈 | FR-16, FR-19 |
| **EC-17** | 非法格式 | `mode --policy` 傳入大寫混合或無效字串；明確傳入空白/毀損 `--index` 相對比於自動回退探測到毀損之上層 `index.md` | `--policy` 忽略大小寫並精準映射 `restore_last` 與 `custom`，非法值回傳退出碼 `2`；明確傳入壞 `index.md` 拋出 `IndexSchemaError`（退出碼 `3`），自動回退發現之壞 `index.md` 寫入警告並降級預設規格 | FR-17, FR-18 |
| **EC-18** | 環境缺失／網路離線降級 | 未安裝 `textual` 環境執行 `tui`；宿主機缺乏 `skill-manager` 與 `uv`（或 `uvx` 存在但處於離線/PyPI 連線逾時）；或宿主機僅具 `python3 < 3.9` | `tui` 輸出 `[tui]` 安裝指令回傳退出碼 `1`（無子指令直接執行則降級 Help 回傳 `0`）；`sm.sh` 於無 `uvx` 或 `uvx` 啟動失敗時無縫降級 `fallback_cli.py` 執行唯讀子指令回傳 `0`，遇進階指令回傳 `FULL_ENGINE_REQUIRED` 與退出碼 `10`；無可用 Python 3.9+ 時回傳 `127` | FR-15, FR-19 |
| **EC-19** | 資料遺失／併發同步防護 | 當前 `dev` 分支含有未提交修改時執行 `export_marketplace.sh --sync-branch marketplace`，或兩個匯出行程併發執行 | 每次調用使用獨立 `mktemp -d` 隔離暫存區與獨立 `GIT_INDEX_FILE` 操作目標分支（遇到分支鎖定衝突則清楚報錯退出碼 `2` 並清理暫存），`dev` 未提交檔案 0 覆蓋、0 遺失，且絕不自動執行 `git push` | FR-20 |
| **EC-20** | 安全 / 指令注入防護 | 傳遞含空白、引號或 `$()` 等 Shell 元字元之路徑至 `sm.sh`，或於來源內企圖以異常路徑/符號連結逃逸匯出目錄 | `sm.sh` 全程使用 `"$@"` 雙引號陣列轉發參數，0 `eval` 與 0 `shell=True`；`fallback_cli.py` 與 `export_marketplace.sh` 嚴格檢查路徑範圍，拒絕任何符號連結逃逸或禁止檔名（失敗回傳 `2`） | FR-19, FR-20 |
| **EC-21** | 權限不足 | 掃描、`fallback_cli.py audit` / `workflow-audit` 目標檔案或目錄無讀取權限（`PermissionError`），或 `export_marketplace.sh` 目標 `--output` 目錄不可寫入 | `scan` 於 `stderr` 記錄 `ACCESS_DENIED` 後安全略過（退出碼 `0`）；`fallback_cli.py audit` / `workflow-audit` 攔截讀取權限不足輸出 `ACCESS_DENIED` 回傳退出碼 `5`；`export_marketplace.sh` 目標不可寫入時於 `stderr` 輸出 `EXPORT_WRITE_FAILED` 並回傳退出碼 `2` | FR-16, FR-19, FR-20 |

---

## 16. v0.4.0 非功能需求增補 (NFR-11 ~ NFR-14)

- **NFR-11 (跨版本相容性與零依賴保底)**：核心套件於 Python `3.11` 至 `3.15` 完整相容運行；`fallback_cli.py` 相容 Python `3.9` 至 `3.15` 且外部套件依賴數嚴格為 `0`（100% 僅使用標準庫）。
- **NFR-12 (保底腳本效能與記憶體)**：`fallback_cli.py scan --format json` 於 200 個技能目錄內冷啟動加上掃描總耗時 `<= 500 ms`，執行期 RSS 記憶體峰值 `<= 32 MB`。
- **NFR-13 (上架交付物體積與純淨度)**：經 `export_marketplace.sh` 匯出後之完整上架包總體積 `<= 512 KB`；`SKILL.md` 行數 `<= 250` 行；禁止項目檢出數嚴格為 `0`。
- **NFR-14 (測試覆蓋率與零迴歸)**：全專案測試行覆蓋率 `>= 80%`、`src/skill_manager/core/` 核心模組 `>= 90%`、本版 `EC-15` 至 `EC-21` 與既有邊界案例之測試對應率 `100%`，且 `v0.3.0` 既有測試套件 `100%` 通過（0 迴歸）。

### v0.4.0 FR × NFR 衝突分析矩陣

| 功能需求 | 可能衝突之非功能需求 | 衝突成因 | 調和與緩解策略 |
| :--- | :--- | :--- | :--- |
| **FR-15 & FR-19 (主套件 Python 3.11+ 與保底腳本 Python 3.9+)** | NFR-11 (`0` 第三方依賴) | Python 3.9–3.10 標準庫尚無 `tomllib`，且不支援 `X \| Y` Union Type 寫法 | `fallback_cli.py` 採用 `from __future__ import annotations` 與 `typing.Optional/List/Dict`，僅以標準庫解析單行/簡單 YAML Frontmatter；於 Python 3.9–3.10 自動略過 `config.toml` 讀取並使用預設與工作區探測路徑 |
| **FR-16 & FR-19 (工作區向上 10 層與插件深度掃描)** | NFR-12 (保底腳本掃描耗時 <= 500 ms) | 若工作區祖先目錄存在深層雜訊資料夾或循環符號連結，過度遞迴將拉長 `fallback_cli.py` 與 `scanner.py` 掃描時間 | 限制僅探測規定之 `.agents` / `.agent` / `_agents` / `_agent` 指定子目錄名稱，遇 `.git` 邊界立即停止向上遍歷並共用 `visited_realpaths` 集合去重 |
| **FR-19 (標準庫保底腳本免安裝開箱運行)** | NFR-11 (`0` 第三方依賴) vs `SKILL.md` 解析精準度 | 標準庫無 `pyyaml` 與 `pydantic`，複雜多行 YAML 可能因手寫解析器失真或效能低落 | `fallback_cli.py` 鎖定僅需支援唯讀欄位（單行與簡單列表型 `name` / `description` / `activation` / `alwaysApply`）並容錯跳過未知鍵值；需要寫入模式切換、設定檢視或 Git 升級時回傳 `FULL_ENGINE_REQUIRED`（退出碼 `10`）引導安裝完整引擎 |
| **FR-20 (獨立 `marketplace` 分支同步)** | NFR-13 (0 內部檔案外洩) & EC-19 (保護 `dev` 工作區) | 若直接於目前工作樹執行 `git checkout marketplace` 切換分支，將干擾開發中未提交檔案或殘留忽略檔 | 強制於 `mktemp -d` 建立隔離臨時工作區並僅從白名單複製 9 項以上合法檔案，同時過濾 `__pycache__`/`*.pyc`/`.DS_Store`；提交前執行反向黑名單掃描校驗，驗證失敗即放棄提交並清除暫存目錄 |

---

## 17. v0.4.0 需求與測試追溯矩陣 (Traceability Matrix)

| 功能需求編號 | 驗收標準 / 邊界編號 | 類型 | 實作任務標籤 (Phase 2) | 預定測試 ID |
| :--- | :--- | :--- | :--- | :--- |
| **FR-15** | AC-15 | 正常/異常 | `T-S2-V4-01-DEPS`, `T-S2-V4-03-CLI-POLICY` | `T-R1-AC-15` |
| **FR-15** | EC-18 | 異常 | `T-S2-V4-01-DEPS`, `T-S2-V4-03-CLI-POLICY` | `T-R2-EC-18` |
| **FR-16** | AC-16 | 正常/異常 | `T-S2-V4-02-CONFIG-PATHS` | `T-R1-AC-16` |
| **FR-16** | EC-15 | 異常 | `T-S2-V4-02-CONFIG-PATHS` | `T-R2-EC-15` |
| **FR-16** | EC-16 | 異常 | `T-S2-V4-02-CONFIG-PATHS` | `T-R2-EC-16` |
| **FR-16** | EC-21 | 異常 | `T-S2-V4-02-CONFIG-PATHS` | `T-R2-EC-21` |
| **FR-17** | AC-17 | 正常/異常 | `T-S2-V4-03-CLI-POLICY` | `T-R1-AC-17` |
| **FR-17** | EC-17 | 異常 | `T-S2-V4-03-CLI-POLICY` | `T-R2-EC-17` |
| **FR-18** | AC-18 | 正常/異常 | `T-S2-V4-04-INDEXER-FALLBACK` | `T-R1-AC-18` |
| **FR-18** | EC-17 | 異常 | `T-S2-V4-04-INDEXER-FALLBACK` | `T-R2-EC-17` |
| **FR-19** | AC-19, NFR-12 | 正常/異常/效能 | `T-S2-V4-05-MARKETPLACE-PKG` | `T-R1-AC-19`（含 `NFR-12` 200 目錄 <= 500ms 斷言） |
| **FR-19** | EC-15 | 異常 | `T-S2-V4-05-MARKETPLACE-PKG` | `T-R2-EC-15` |
| **FR-19** | EC-16 | 異常 | `T-S2-V4-05-MARKETPLACE-PKG` | `T-R2-EC-16` |
| **FR-19** | EC-18 | 異常 | `T-S2-V4-05-MARKETPLACE-PKG` | `T-R2-EC-18` |
| **FR-19** | EC-20 | 異常 | `T-S2-V4-05-MARKETPLACE-PKG` | `T-R2-EC-20` |
| **FR-19** | EC-21 | 異常 | `T-S2-V4-05-MARKETPLACE-PKG` | `T-R2-EC-21` |
| **FR-20** | AC-20, NFR-13 | 正常/異常/體積 | `T-S2-V4-06-EXPORT-BRANCH` | `T-R1-AC-20`（含 `NFR-13` <= 512 KB 與 0 禁止項斷言） |
| **FR-20** | EC-15 | 異常 | `T-S2-V4-06-EXPORT-BRANCH` | `T-R2-EC-15` |
| **FR-20** | EC-19 | 異常 | `T-S2-V4-06-EXPORT-BRANCH` | `T-R2-EC-19` |
| **FR-20** | EC-20 | 異常 | `T-S2-V4-06-EXPORT-BRANCH` | `T-R2-EC-20` |
| **FR-20** | EC-21 | 異常 | `T-S2-V4-06-EXPORT-BRANCH` | `T-R2-EC-21` |

---

## 18. v0.4.0 階段 2 人工審核基準表 (Stage 2 Human Review Rubric)

依據 `Workflow-for-Agent/multi_agent_workflow.md` 規範，階段 2 實作合併至 `dev` 後須於 `docs/02_human_review.md` 補充以下四大維度檢核證據並取得人類簽核 Approved：

| 審核維度 | 檢核項目與標準 | 合格條件 |
| :--- | :--- | :--- |
| **維度 1：AC 驗收符合度** | `AC-15` 至 `AC-20` 每一條 Given/When/Then 均具備實作行號與對應測試通過證據 | 100% 標註實作位置與通過紀錄 |
| **維度 2：EC-15 ~ EC-21 邊界防禦** | 覆蓋缺失目錄、10 層上限與符號連結迴圈、無效政策與 `index.md` 分流、無 `textual`/無 `uv` 降級、隔離同步保護、Shell 元字元防注入與唯讀權限攔截 | 0 未捕獲異常，7 類邊界 100% 通過測試 |
| **維度 3：NFR 與零依賴開箱體驗** | Python 3.11+ 相容與 `[tui]` 選配拆離、無 `uv` 環境透過 `sm.sh` ➔ `fallback_cli.py` 開箱運行 `scan` / `audit`、`plugin.json` 欄位完全合規 | 上架包體積 <= 512 KB、`SKILL.md` <= 250 行、`fallback_cli.py` 0 第三方依賴 |
| **維度 4：獨立 `marketplace` 分支淨化與無回歸** | `export_marketplace.sh --sync-branch marketplace` 產出根目錄即為純淨套件之獨立分支（未執行 `git push`），且 `v0.3.0` 既有測試套件全數通過 | 0 內部檔案外洩，既有測試 100% 通過 |


---

## 19. v0.5.0 需求增補（Track B 自用完整版強化：Profile、工作流解析、彈性 Schema 與 TUI WorkflowView）

本節依 [09_skillification_feasibility.md](09_skillification_feasibility.md) Track B 規劃與 Full Auto Mode 規範立項 `v0.5.0`，在不影響 `distributions/marketplace/`（維持 `0.4.0` 純淨隔離）的前提下，強化自用完整版工作流治理、工作流解析精度、彈性 `index.md` Schema 與 TUI `#tab-workflows` 互動補全能力。

### FR-21: `distributions/personal/` 自用套件與 `multi_agent_workflow.toml` Profile
- **功能描述**：建立個人／專案自用分布目錄 `distributions/personal/` 與可注入工作流萃取規則 `WorkflowProfile`，並將核心套件版本推進至 `0.5.0`：
  1. 版本號統一升級為 `0.5.0`（`pyproject.toml`、`src/skill_manager/__init__.py`、`distributions/personal/plugin.json`）；`distributions/marketplace/` 維持 `0.4.0` 不受干擾（`tui/app.py` 之 `SUB_TITLE` 由 `FR-24` 同步升級為 `"v0.5.0"`）。
  2. `distributions/personal/plugin.json`：宣告 `name = "skill-manager-personal"`（`str`）、`displayName = "SkillManager (Personal)"`（`str`）、`version = "0.5.0"`（`str`）、`author`（`{"name": str, "url": str}`）、`repository`（`{"type": "git", "url": str}`）與 `suggestedPrompts`（3 條非空字串清單 `list[str]`）。
  3. `distributions/personal/profiles/multi_agent_workflow.toml`：以 TOML 宣告四個區段：
     - `[profile]`：`name: str`、`version: str`
     - `[detection]`：`default_candidates: list[str]`
     - `[aliases]`：`dict[str, str]`（含 `tdd = "test-driven-development"`、`pwg = "PWG"`）
     - `[extraction]`：`strip_chars: str`、`binding_keywords: list[str]`、`extract_backticks_in_binding: bool`、`extract_multiline_tables: bool`、`extract_tree_global_meta: bool`、`ignore_words: list[str]`
  4. `distributions/personal/rules/AGENTS.md`：規範自用完整版操作安全守則（CLI/TUI/Profile 使用、寫入前 dry-run 預覽確認、禁止輸出憑證原值、禁止篡改恢復點與資安豁免）。
  5. 新增專用模組 `src/skill_manager/core/workflow_profile.py`（並於 `skill_manager.core.workflow_auditor` 轉匯出），定義扁平資料模型 `WorkflowProfile`（欄位：`name`, `version`, `default_candidates`, `aliases`, `strip_chars`, `binding_keywords`, `extract_backticks_in_binding`, `extract_multiline_tables`, `extract_tree_global_meta`, `ignore_words`，並提供完整預設值）與 `load_workflow_profile(profile_path: Optional[Path] = None) -> WorkflowProfile`（使用 Python 3.11+ 內建 `tomllib`）：
     - 明確指定不存在路徑拋出 `FileNotFoundError`；檔案大於 `1,048,576` bytes（`> 1 MB`）拋出 `ValueError("WORKFLOW_PROFILE_TOO_LARGE: ...")`。
     - TOML 語法錯誤、欄位型別不符（如 `default_candidates` / `binding_keywords` / `ignore_words` 非 `list[str]`、`strip_chars` 非 `str`、`aliases` 非 `dict[str, str]`、布林旗標非 `bool`）或 `default_candidates` 含絕對路徑／`..` 路徑跳脫段落（CWE-22）拋出 `ValueError("INVALID_WORKFLOW_PROFILE: ...")`。
     - `profile_path is None` 時自動探測工作區 `distributions/personal/profiles/multi_agent_workflow.toml`；若自動探測到損毀檔則記錄 `stderr` 警告並回退預設 `WorkflowProfile`。
- **AC-21 (正常與異常)**：
  - **Given**：倉庫存在 `distributions/personal/plugin.json`、`distributions/personal/profiles/multi_agent_workflow.toml`、`distributions/personal/rules/AGENTS.md`。
  - **When**：從 `skill_manager.core.workflow_profile` 呼叫 `load_workflow_profile()` 載入預設或指定 TOML Profile，或執行 `scripts/export_marketplace.sh --output <dir>`。
  - **Then**：`skill_manager.__version__ == "0.5.0"`；`load_workflow_profile()` 正確回傳對應 `WorkflowProfile` 欄位與別名；損毀、型別錯誤或含路徑跳脫之明確 Profile 拋出 `ValueError("INVALID_WORKFLOW_PROFILE: ...")`；且 `export_marketplace.sh` 匯出產物嚴格為 `0` 筆 `distributions/personal/` 檔案外洩。

### FR-22: `workflow_auditor.py` 中文全形標點、多行表格、`.workflow/Workflow-for-Agent/` 探測與 CLI `--profile`
- **功能描述**：強化 `src/skill_manager/core/workflow_auditor.py` 與 `src/skill_manager/cli.py`：
  1. `find_default_workflow_file(start_dir: Optional[Path] = None, profile: Optional[WorkflowProfile] = None) -> Optional[Path]`：預設探測順序涵蓋 `workflow.md`、`WORKFLOW.md`、`.agents/workflow.md`、`docs/workflow.md`、`.workflow/Workflow-for-Agent/multi_agent_workflow.md`、`.workflow/Workflow-for-Agent/workflow.md`、`Workflow-for-Agent/multi_agent_workflow.md`、`Workflow-for-Agent/workflow.md`，並強制 CWE-22 邊界檢查確保所有候選路徑解析後皆位於 `base = (start_dir or Path.cwd()).resolve()` 目錄內（`is_relative_to(base)`）。
  2. `parse_workflow_requirements(workflow_path: Path, profile: Optional[WorkflowProfile] = None) -> List[str]`：
     - 剝除中文全形標點（`：、，。；！？（）【】「」『』《》〈〉`）與半形標點並支援全形分隔符切分（`[,;、，。；\s]+`）；檔案大小超過 `5,242,880` bytes（`> 5 MB`）拋出 `ValueError("WORKFLOW_FILE_TOO_LARGE: ...")`。
     - 解析含全形括號與 `<br>` 分隔之綁定語法（如 `（綁定：\`brainstorming\`, \`writing-plans\`）`、`（綁定 \`verification-before-completion\`）`、`綁定技能：...`）。
     - 避免散文誤判：無冒號之獨立 `綁定` 僅於緊鄰反引號技能名稱時抽取，絕不誤抽「取消綁定特定商用」等普通敘述文字。
     - 解析跨行接續的 ASCII/Markdown 表格列（前一行結尾為 `,` 或 `、` 時延續至下一行抽取）。
     - 解析 `skills/<name>/SKILL.md`、`skills/<name>/<doc>.md`（如 `skills/PWG/core-governance.md`）、`plugins/*/skills/<name>/SKILL.md` 與 Global Meta 樹狀行（`├── using-superpowers (...)`）。
     - 過濾非技能識別碼（`.py`/`.json`/`.yml`/`.yaml`/`.toml`/`.sh`/`.log` 檔名、規格/工單 ID `^(?:AC|EC|FR|NFR|CP|T-S\d|DEF)-`、純數字、單字元與 `ignore_words`）。
  3. `audit_workflow_skills` 支援可選 `profile_path: Optional[Path] = None` 與 `profile: Optional[WorkflowProfile] = None`，並相容字串型別 `workflow_path`。
  4. `complete_workflow_skills` 支援 `selected_skills: Optional[List[str]] = None`（僅補全指定技能；空清單 `[]` 執行 `0` 寫入並回傳空結果）。
  5. `cli.py`：`workflow-audit` 新增 `--profile / -P` 選項（無效/缺失 Profile 回傳退出碼 `2`）；`healthcheck` 隨 `__version__` 自動回傳 `"0.5.0"`。
- **AC-22 (正常與異常)**：
  - **Given**：專案存在 `.workflow/Workflow-for-Agent/multi_agent_workflow.md` 與 `.workflow/Workflow-for-Agent/workflow.md`。
  - **When**：不帶參數呼叫 `find_default_workflow_file()`，並對兩份文件執行 `parse_workflow_requirements()` 及 `skill-manager workflow-audit --profile ... --format json`。
  - **Then**：自動探測定位 `.workflow/Workflow-for-Agent/multi_agent_workflow.md`；自該檔完整萃取出全部 11 項核心工作流技能（`using-superpowers`, `brainstorming`, `writing-plans`, `systematic-debugging`, `test-driven-development`, `using-git-worktrees`, `PWG`, `executing-plans`, `receiving-code-review`, `requesting-code-review`, `verification-before-completion`），且自 `workflow.md` 跨行表格完整萃取 `tdd` -> `test-driven-development` 等技能，0 散文誤抽；無效 `--profile` 回傳退出碼 `2`。

### FR-23: `indexer.py` 彈性 `index.md` Schema 解析與雙語區段比對
- **功能描述**：擴充 `src/skill_manager/core/indexer.py` 之 `parse_index_schema()` 與 `is_section_matching()`：
  1. `parse_index_schema(index_path: Path)` 支援可選 YAML Frontmatter 欄位 `required_fields`、`required_sections`、`recommended_dirs`（允許 `recommended_dirs: []`；驗證字串清單型別並以 CWE-22 防護阻擋 `..`、絕對路徑或含 `/` 路徑，若明確宣告 `required_sections: []` 或型別無效亦拋出 `IndexSchemaError("INVALID_INDEX_SCHEMA: ...")`）。
  2. Markdown 本文解析（Frontmatter 未宣告之鍵值）：
     - 自目錄元標題（`Recommended Directories`、`Required Directories`、`Directory Structure`、`建議目錄`、`必要目錄`、`目錄結構`）底下之清單抽取 `recommended_dirs`（支援 `- none` / `- 無` 轉為 `[]`，並阻擋路徑跳脫）；未宣告時預設 `["scripts", "references"]`。
     - 自欄位元標題（`Required Fields`、`Frontmatter`、`必要欄位`）底下之清單抽取 `required_fields`；未宣告時預設 `["name", "description"]`。
     - 抽取非元標題之 H2/H3 作為 `required_sections`，保留標準英文標題規範大小寫（`When to Use`、`Instructions`、`Overview`、`Examples`、`References`），同時支援任意自訂英文或中文／雙語標題（如 `Prerequisites`、`安全邊界`、`使用時機`、`操作指南`），自動跳過 H1 總標題與元標題（`Required Structure`、`Directory Structure`、`Recommended Directories`、`Required Directories`、`Required Fields`、`Frontmatter`、`Metadata`、`Specification`、`Schema`、`目錄結構`、`建議目錄`、`必要目錄`、`必要欄位`、`前置資訊`、`規格說明`）。
     - 維持空白檔或無標題且無 Frontmatter `required_sections` 之 `index.md` 拋出 `IndexSchemaError("INVALID_INDEX_SCHEMA: ...")` 契約。
  3. `is_section_matching(target_sec: str, existing_heading: str) -> bool` 支援中英文正規化精確比對、否定詞阻擋（英文 `not/no/without/unrelated/anti` 與中文 `非/不/無`）、ASCII 詞邊界比對、CJK 子字串比對及雙語同義詞群組映射（`When to Use` ↔ `使用時機`/`適用情境`、`Instructions` ↔ `操作指南`/`執行步驟`/`使用說明`、`Overview` ↔ `概覽`/`總覽`/`簡介`、`Examples` ↔ `範例`/`使用範例`、`References` ↔ `參考資料`/`參考`）。
- **AC-23 (正常與異常)**：
  - **Given**：具 Frontmatter `required_sections`/`recommended_dirs: []` 或含自訂中英文標題（如 `## Prerequisites`、`## 安全邊界`）之 `index.md`。
  - **When**：執行 `parse_index_schema(index_path)` 與 `audit_skill(skill_dir, index_path=index_path)`。
  - **Then**：精準萃取自訂區段與推薦目錄清單；雙語同義區段比對通過；空檔、無標題、`required_sections: []` 或型別錯誤／含 `../` 路徑跳脫之 `index.md` 均拋出 `IndexSchemaError("INVALID_INDEX_SCHEMA: ...")`。

### FR-24: TUI `#tab-workflows` `WorkflowView` 正式掛載、非同步配接修復與選擇性補全
- **功能描述**：打通 TUI Tab 2 (`#tab-workflows`) 與背景核心引擎：
  1. 修復 `src/skill_manager/core/async_adapter.py`：`async_audit_workflow(workflow_path=None, platform=PlatformType.ALL, custom_paths=None, config=None, profile_path=None, profile=None)` 與 `async_complete_workflow(audit_result, target_dir=None, skill_sources=None, dry_run=True, selected_skills=None)` 參數完全對齊 `workflow_auditor.py`。
  2. 擴充 `src/skill_manager/tui/widgets/workflow_view.py`：保留全部既有元件 ID（`#workflow-header`、`#workflow-selection-list`、`#btn-select-all`、`#btn-deselect-all`、`#btn-complete-selected`、`#workflow-status-label`）與公開方法；新增 `dry_run: bool = False` 欄位至 `SelectiveCompletionRequested`、新增 `RefreshRequested` 訊息、`#btn-preview-selected`、`#btn-refresh-workflow`、`#workflow-diff-panel` 預覽窗格及 `set_audit_result()`、`set_status()`、`set_diff_preview()` 方法；未勾選任何項目點擊預覽或補全時皆安全發送或提示而不崩潰。
  3. 修改 `src/skill_manager/tui/app.py` 與 `src/skill_manager/cli.py`：`SkillManagerApp.SUB_TITLE = "v0.5.0"`、`SkillManagerApp.__init__` 支援可選 `workflow_path`、`workflow_profile_path`、`workflow_target_dir`（`cli.py` `tui` 指令新增 `--workflow / -w` 與 `--profile / -P` 並傳入上述參數）；`compose()` 於 `#tab-workflows` 正式掛載 `WorkflowView(workflow_path=self.workflow_path, id="workflow-view")` 取代靜態佔位文字；掛載後背景非同步載入工作流稽核結果，接通預覽 (`dry_run=True`)、選擇性補全套用 (`dry_run=False` 並即時更新狀態為 `INSTALLED` 與刷新技能列表)、重新掃描 (`RefreshRequested`) 與快捷鍵 `c` 在 `#tab-workflows` 分頁導向工作流選擇性補全。
- **AC-24 (正常與異常)**：
  - **Given**：在包含 `workflow.md`（或 `.workflow/Workflow-for-Agent/multi_agent_workflow.md`）的工作區啟動 `SkillManagerApp`（Headless `run_test`）。
  - **When**：切換至 `#tab-workflows`，勾選單一缺失技能並點擊預覽（`#btn-preview-selected`）或套用補全（`#btn-complete-selected`）。
  - **Then**：`SkillManagerApp.SUB_TITLE == "v0.5.0"`；`WorkflowView` 顯示準確依賴狀態；預覽模式不寫入磁碟且顯示 Unified Diff；套用模式僅為所選技能建立檔案，未選取之缺失技能維持原狀，且該技能狀態即時更新為 `🟢 [INSTALLED]`；未勾選任何技能時點擊預覽或補全顯示友善提示不崩潰。

---

## 20. v0.5.0 7 類邊界情境表 (Edge Cases, EC-22 ~ EC-28)

| 編號 | 邊界類別 | 觸發情境與輸入條件 | 預期系統防禦行為與結果 | 關聯 FR |
| :--- | :--- | :--- | :--- | :--- |
| **EC-22** | 空值 / 空清單 | 空白 `workflow.md`（0 bytes），或呼叫 `complete_workflow_skills(..., selected_skills=[])` 與 TUI 未勾選任何項目即點擊預覽／補全 | 解析回傳空清單 `[]`（`total_required=0`）；選擇性補全執行 `0` 寫入並回傳 `completed_skills=[]`；TUI 顯示提示訊息不崩潰 | FR-22, FR-24 |
| **EC-23** | 極大值 / 檔案超限 | `multi_agent_workflow.toml`（或指定 Profile）超過 `1,048,576` bytes（1 MB），或 `workflow.md` 超過 `5,242,880` bytes（5 MB） | 立即拒絕讀取並拋出 `ValueError("WORKFLOW_PROFILE_TOO_LARGE: ...")` 或 `ValueError("WORKFLOW_FILE_TOO_LARGE: ...")`，CLI 回傳退出碼 `2` | FR-21, FR-22 |
| **EC-24** | 非法格式 / 散文誤報防禦 | 毀損 TOML 語法 Profile、`index.md` Frontmatter 欄位型別非法（如字串而非清單或 `required_sections: []`），或工作流散文含「取消綁定特定商用」無技能語法 | 明確指定壞 Profile 拋出 `INVALID_WORKFLOW_PROFILE`（自動探測則警告降級預設）；壞 `index.md` Schema 拋出 `INVALID_INDEX_SCHEMA`；散文 `0` 誤抽非技能詞彙 | FR-21, FR-22, FR-23 |
| **EC-25** | 中文全形標點與跨行表格 | 含 `（綁定：\`brainstorming\`、\`writing-plans\`）。`、`（綁定 \`verification-before-completion\`）`、`<br>` 表格儲存格、跨行逗號換行表格，以及中文 `index.md` 標題與否定詞（`非操作指南`） | 100% 精準抽出雙端點全部技能並保留規範別名；中文同義標題正確匹配，否定前綴標題正確排除 | FR-22, FR-23 |
| **EC-26** | 安全性 / CWE-22 路徑跳脫 | Profile `default_candidates` 含 `../` 或絕對路徑，或 `index.md` `recommended_dirs` 夾帶 `../escape`、`/etc/passwd` 或子路徑逃逸 | `load_workflow_profile` 靜態拒絕跳脫與絕對路徑拋出 `INVALID_WORKFLOW_PROFILE`，`find_default_workflow_file` 驗證 `is_relative_to(base)`；`parse_index_schema` 拋出 `IndexSchemaError("INVALID_INDEX_SCHEMA: ...")` | FR-21, FR-22, FR-23 |
| **EC-27** | TUI 缺失工作流與寫入權限不足 | 在無任何 `workflow.md` 的工作區掛載 `SkillManagerApp`，或選擇性補全目標目錄發生 `PermissionError` | `WorkflowView` 顯示友善狀態訊息保持畫面可操作，不拋出未捕獲例外崩潰；權限錯誤觸發 `notify(..., severity="error")` 並維持狀態安全 | FR-24 |
| **EC-28** | 非同步併發與雙軌物理隔離 | 非同步同時呼叫 `async_audit_workflow` 與 `async_complete_workflow`，以及新增 `distributions/personal/` 後執行 `scripts/export_marketplace.sh` | `async_adapter` 正確透傳參數並安全完成事件迴圈調度；`export_marketplace.sh` 匯出之 Marketplace 套件 `0` 筆 `personal/`、`multi_agent_workflow.toml` 或內部文件外洩 | FR-21, FR-24 |

---

## 21. v0.5.0 非功能需求增補 (NFR-15 ~ NFR-16)

- **NFR-15 (工作流解析效能)**：`parse_workflow_requirements()` 解析 `.workflow/Workflow-for-Agent/multi_agent_workflow.md`（約 74 KB）耗時須 `<= 200 ms`。
- **NFR-16 (TUI 非同步無阻塞)**：`SkillManagerApp` 於 `#tab-workflows` 執行工作流自動探測、非同步稽核與選擇性補全時，不阻塞 Textual 主事件迴圈（Headless 測試循環總耗時 `<= 2.0 s`）。

---

## 22. v0.5.0 需求與測試追溯矩陣 (Traceability Matrix)

| 功能需求編號 | 驗收標準 / 邊界 / NFR 編號 | 類型 | 實作任務標籤 (Phase 2) | 預定測試 ID |
| :--- | :--- | :--- | :--- | :--- |
| **FR-21** | AC-21 | 正常/異常 | `T-S2-V5-01-PERSONAL-PROFILE` | `T-R1-AC-21` |
| **FR-21** | EC-23, EC-24, EC-26, EC-28 | 異常/安全 | `T-S2-V5-01-PERSONAL-PROFILE` | `T-R2-EC-23`, `T-R2-EC-24`, `T-R2-EC-26`, `T-R2-EC-28` |
| **FR-22** | AC-22, NFR-15 | 正常/效能 | `T-S2-V5-02-WORKFLOW-AUDITOR` | `T-R1-AC-22` |
| **FR-22** | EC-22, EC-23, EC-24, EC-25, EC-26 | 異常/中文標點 | `T-S2-V5-02-WORKFLOW-AUDITOR` | `T-R2-EC-22`, `T-R2-EC-23`, `T-R2-EC-24`, `T-R2-EC-25`, `T-R2-EC-26` |
| **FR-23** | AC-23 | 正常/異常 | `T-S2-V5-03-FLEXIBLE-INDEXER` | `T-R1-AC-23` |
| **FR-23** | EC-24, EC-25, EC-26 | 異常/安全 | `T-S2-V5-03-FLEXIBLE-INDEXER` | `T-R2-EC-24`, `T-R2-EC-25`, `T-R2-EC-26` |
| **FR-24** | AC-24, NFR-16 | 正常/非同步 | `T-S2-V5-04-TUI-WORKFLOW-VIEW` | `T-R1-AC-24` |
| **FR-24** | EC-22, EC-27, EC-28 | 異常/併發 | `T-S2-V5-04-TUI-WORKFLOW-VIEW` | `T-R2-EC-22`, `T-R2-EC-27`, `T-R2-EC-28` |

---

## 23. v0.5.0 階段 2 自動對齊審查基準表 (Stage 2 Automated Gate 2 Rubric)

| 審核維度 | 檢核項目與標準 | 合格條件 |
| :--- | :--- | :--- |
| **維度 1：AC 驗收符合度** | `AC-21` 至 `AC-24` 每條 Given/When/Then 均於實作與測試中完整對應 | 0 Critical 缺漏 |
| **維度 2：EC-22 ~ EC-28 邊界防禦** | 覆蓋空值、超限、非法格式/散文誤報、中文全形與跨行表格、CWE-22 路徑跳脫、TUI 缺失/權限錯誤、非同步併發與雙軌隔離 | 0 Important 缺漏，7 類邊界 100% 測試通過 |
| **維度 3：NFR 與雙軌隔離** | `parse_workflow_requirements` `<= 200 ms`、TUI 非同步無阻塞、`distributions/marketplace/` 維持 `0.4.0` 且匯出零外洩 | 100% 達標 |
| **維度 4：Plan Traceability** | `docs/01_plan.md` 四項任務單元全數落地並與 `00_task_dag.json` 一致 | 0 未落地任務 |
