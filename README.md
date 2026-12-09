# SkillManager — Cross-Platform Local AI Skills & Plugins Manager

[![Version](https://img.shields.io/badge/version-0.5.0-blue.svg)](docs/07_changelog.md)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)
[![Tests](https://img.shields.io/badge/tests-213%20passed-success.svg)](docs/04_test_report.md)
[![Coverage](https://img.shields.io/badge/coverage-85.6%25%20(core%2090.9%25)-brightgreen.svg)](docs/04_test_report.md)
[![Security](https://img.shields.io/badge/security-0%20blocking%20vulns-brightgreen.svg)](docs/05_security_audit.md)
[![Docker](https://img.shields.io/badge/docker-healthy-brightgreen.svg)](docs/06_deployment_guide.md)

**SkillManager** 是一套跨平台（Windows / macOS / Linux）本機全域 AI 技能與插件治理工具，支援 **Claude Code**、**Google Antigravity**、**OpenAI Codex / Copilot** 與 **Cursor** 等主流 Agent 開發環境。自 `v0.4.0`–`v0.5.0` 起採用 **「單一核心（`src/skill_manager/`）＋ 雙軌發行（Personal 自用完整版 / Marketplace 上架輕量版）」** 架構，兼顧進階終端 TUI、專案工作流自動化治理與外部商店開箱即用體驗。

---

## 🌟 核心功能

1. **跨平台全域與工作區技能掃描 (`scan`)**：
   - 自動探測 Claude、Antigravity（含 `~/.gemini/config/skills` 與 `~/.gemini/config/plugins/*/skills`）、Codex、Cursor 與工作區向上最多 10 層之 `.agents/` / `.agent/` / `_agents/` / `_agent/` 目錄。
   - 採用 `os.scandir` 串流走訪與 `visited_realpaths` 循環符號連結防護，完整解析 `SKILL.md` 之 YAML Frontmatter 與 Git 版本元數據。
2. **執行模式與全域策略控制 (`mode`)**：
   - 支援單一技能切換常駐／按需標記（`resident` / `on_demand`），以及批次策略切換（`--policy all_resident|all_on_demand|restore_last|custom`）。
   - 自動於輸出附帶 `platform_semantics_note`，誠實區分跨平台 `activation` / `alwaysApply` 語意差異，並以安全 TOML Key 引號跳脫寫入 `config.toml`。
3. **彈性 `index.md` 結構審計與原子補全 (`audit` / `complete`)**：
   - 未顯式指定 `--index` 時自動回退搜尋技能上兩層目錄之 `index.md`；支援可選 YAML Frontmatter（`required_fields`、`required_sections`、`recommended_dirs`，含 `[]` 與 CWE-22 防護）、Markdown 本文目錄／欄位元標題（含 `- none` / `- 無`）與自訂中英文 H2/H3 區段。
   - 支援五大標準區段雙語同義比對（如 `When to Use` ↔ `使用時機`、`Instructions` ↔ `操作指南`）及中文否定前綴排除（`非` / `不` / `無`），並以 PID 隔離暫存檔搭配 `Path.replace()` 原子置換寫入。
4. **工作流依賴審計、Profile 注入與選擇性補全 (`workflow-audit`)**：
   - 支援預設探測 `workflow.md`、`WORKFLOW.md`、`.agents/workflow.md`、`docs/workflow.md` 與 `.workflow/Workflow-for-Agent/{multi_agent_workflow,workflow}.md`（受 CWE-22 `is_relative_to(base)` 邊界保護）。
   - 支援透過 `--profile / -P` 載入 TOML Profile（如 `distributions/personal/profiles/multi_agent_workflow.toml`），精準解析中文全形標點、`<br>` 斷行表格、跨行逗號接續表格、`skills/<name>/<doc>.md`、`plugins/*/skills/<name>/` 與 Global Meta 樹狀清單，並過濾中文散文與規格／工單 ID 誤抽。
   - 支援從來源庫複製或調用 Indexer 生成骨架（`--auto-complete` / `--dry-run`），並提供 `selected_skills` 選擇性補全。
5. **現代化互動終端儀表板 (`tui`)**：
   - 基於選配 `textual>=0.80.0`（`[tui]` extra）打造雙欄與多分頁介面 `SkillManagerApp`（`#tab-skills`、`#tab-workflows`、`#tab-remote`、`#tab-audit`），支援無 TTY 或缺少 `textual` 時友善降級。
   - `#tab-workflows` 正式掛載 `WorkflowView`，支援背景非同步載入工作流稽核、Diff 預覽（`#btn-preview-selected`）、選擇性套用補全（`#btn-complete-selected` / `c` 鍵）與即時更新狀態為 `🟢 [INSTALLED]`，亦可透過 `skill-manager tui --workflow ... --profile ...` 直接指定工作流與規則檔。
6. **Git 版本追蹤 (`track`)、遠端檢索 (`search`)、設定管理 (`config`) 與雙模輸出 (`--format table|json`)**：
   - 支援 GitHub / HuggingFace 搜尋（3 次指數退避重試）、升級前自動建立 `backup-pre-upgrade-<timestamp>` 快照標籤與 `rollback`，以及無 ANSI 色碼之乾淨 JSON 輸出。
7. **單核雙軌發行套件 (`distributions/personal/` & `distributions/marketplace/`)**：
   - **Personal Edition (`0.5.0`)**：包含 `distributions/personal/` 自用 Plugin 宣告、工作流 TOML Profile 與治理規範，配合全功能 CLI + TUI + Docker。
   - **Marketplace Edition (`0.4.0`)**：透過 `scripts/export_marketplace.sh` 淨化匯出至獨立 `marketplace` 分支，內建 `sm.sh` ➔ `uvx` ➔ 零第三方依賴標準庫保底 `fallback_cli.py`，與開發／個人檔案物理隔離（0 外洩）。

---

## 📁 專案資料夾結構 (Project Structure)

```text
SkillManager/
├── .dockerignore                  # Docker 構建忽略清單
├── .env.example                   # 環境變數設定範本 (支援跨平台路徑定義)
├── .gitignore                     # Git 版本控制忽略清單
├── .security-allowlist.yml        # 階段 4 資安豁免清單（Full Auto 嚴禁自動寫入）
├── gates.yml                      # 階段 3B / 4 / Full Auto 確定性閘門門檻設定
├── deploy.ps1                     # Windows PowerShell 一鍵容器建置、啟動與健康檢查腳本
├── deploy.sh                      # Linux / macOS Bash 一鍵容器建置與部署腳本
├── docker-compose.yml             # Docker Compose 服務編排、網路隔離與資源限制定義
├── Dockerfile                     # 多階段輕量化 Docker 構建檔 (CPython 3.15 + uv + Debian)
├── pyproject.toml                 # 專案套件配置 (requires-python >= 3.11; version 0.5.0; extras: [tui], [dev])
├── uv.lock                        # uv 套件依賴版本鎖定檔
├── README.md                      # 專案主說明文件
│
├── distributions/                 # 雙軌發行分布目錄
│   ├── personal/                  # 自用完整版套件 (0.5.0)
│   │   ├── plugin.json
│   │   ├── profiles/
│   │   │   └── multi_agent_workflow.toml
│   │   └── rules/
│   │       └── AGENTS.md
│   └── marketplace/               # 上架輕量版套件 (0.4.0，物理隔離匯出)
│       ├── plugin.json
│       ├── README.md
│       ├── LICENSE
│       ├── assets/logo.svg
│       ├── rules/AGENTS.md
│       └── skills/skill-manager/
│           ├── SKILL.md
│           ├── references/commands.md
│           └── scripts/ (sm.sh, fallback_cli.py)
│
├── scripts/                       # 跨平台與發行自動化腳本
│   ├── detect_os.sh               # 跨平台作業系統檢測腳本
│   └── export_marketplace.sh      # 上架包淨化校驗與獨立 marketplace 分支同步腳本
│
├── tools/                         # 多 Agent 協作調度與確定性閘門引擎
│   ├── router.py                  # L2 Hybrid Router、Worktree 隔離、四層快取與 CP-0~CP-5 引擎
│   ├── run_stage3b.py             # 階段 3B R1–R3 測試、覆蓋率、EC 對應與防抖閘門
│   ├── run_stage4.py              # 階段 4 Secrets / SAST / SCA / 最小權限掃描閘門
│   └── defect_logger.py           # 結構化瑕疵工單擷取與去重紀錄器
│
├── docs/                          # 專案工程文件與各階段交付物
│   ├── 00_task_dag.json           # 任務相依拓撲與 Worktree 隔離邊界契約
│   ├── 01_plan.md                 # 階段 1：實作計畫與模組化任務清單
│   ├── 01_spec.md                 # 階段 1：系統需求規格說明書 (FR-01 ~ FR-24, AC-01 ~ AC-24, EC-01 ~ EC-28)
│   ├── 01_spec_review.md          # 階段 1：三輪規格自測與 R3 冷讀審查紀錄
│   ├── 02_architecture.md         # 階段 2：系統架構設計、雙軌與 Track B 演進說明
│   ├── 02_auto_review.md          # 階段 2：Full Auto W4 自動對齊審查報告 (Gate 2)
│   ├── 03_test_plan.md            # 階段 3A：多輪測試計畫與追溯矩陣
│   ├── 04_test_report.md          # 階段 3B：自動化多輪測試與覆蓋率驗收報告
│   ├── 05_security_audit.md       # 階段 4：資安合規與弱點掃描報告
│   ├── 06_deployment_guide.md     # 階段 5：容器化部署、健康探針與 Trivy 掃描報告
│   ├── 07_changelog.md            # 版本演進日誌 (v0.1.0 ~ v0.5.0)
│   ├── 08_update_plan.md          # v0.3.0 TUI 現代化更新計畫
│   ├── 09_skillification_feasibility.md # Skill 化可行性評估與雙軌分割架構決策
│   ├── checkpoints.json           # 不可變恢復點帳本
│   └── stage_state.json           # 流水線階段與任務狀態追蹤
│
├── src/
│   └── skill_manager/             # SkillManager 核心與 TUI 套件
│       ├── __init__.py            # 套件版本號定義 (__version__ = "0.5.0")
│       ├── cli.py                 # Typer CLI (scan, search, audit, complete, mode, track, workflow-audit, config, healthcheck, tui)
│       ├── config.py              # 跨平台預設目錄、工作區向上 10 層探索與 config.toml 解析
│       ├── events.py              # 模式切換與掃描進度事件模型
│       ├── models.py              # Pydantic 資料模型與狀態列舉定義
│       ├── core/                  # 核心業務邏輯模組
│       │   ├── async_adapter.py   # TUI 非同步背景調度配接器
│       │   ├── indexer.py         # 彈性 index.md Schema 解析、雙語比對與原子補全引擎
│       │   ├── mode_controller.py # 技能常駐／按需切換與安全 TOML Key 序列化
│       │   ├── platform_open.py   # 跨平台原生檔案總管開啟
│       │   ├── remote_search.py   # GitHub REST API 與 HuggingFace Hub 遠端檢索引擎
│       │   ├── scanner.py         # 本機與工作區目錄掃描及 YAML Frontmatter 解析
│       │   ├── versioning.py      # Git 版本狀態追蹤、快照備份標籤與安全回滾引擎
│       │   ├── workflow_auditor.py# 工作流規格解析、狀態審查與選擇性補全引擎
│       │   └── workflow_profile.py# WorkflowProfile 模型與 TOML Profile 驗證載入器
│       └── tui/                   # Textual TUI 介面 (選配 [tui])
│           ├── app.py             # SkillManagerApp 主儀表板 (v0.5.0)
│           └── widgets/           # SkillTree, DiffViewer, GlobalSwitchModal, WorkflowView, RemoteSearchView
│
└── tests/                         # 自動化測試套件 (213 項測試案例，通過率 100%)
    ├── conftest.py                # 全域 Fixture 與跨平台隔離環境
    ├── integration/               # R3 端到端生命週期與雙軌整合測試
    ├── tools/                     # Router、Checkpoint、Stage 3B/4 閘門測試
    └── unit/                      # 核心、CLI、Profile、Indexer、TUI 與邊界單元測試
```

---

## 🚀 快速開始 (本機模式)

### 1. 環境安裝 (Python `>= 3.11`，推薦使用 `uv`)

```bash
# 核心 CLI 模式（不含 Textual）
uv venv --python 3.14
uv pip install -e .

# 自用完整版（含 Textual TUI 互動儀表板）
uv pip install -e ".[tui]"

# 開發與測試環境
uv pip install -e ".[dev]"
```

### 2. 常用本機 CLI 與 TUI 指令

```bash
# 掃描本機全域與工作區技能
skill-manager scan --format table

# 檢視與切換執行模式 / 全域策略
skill-manager mode --format table
skill-manager mode --policy all_on_demand
skill-manager mode --policy restore_last

# 搜尋 GitHub 與 HuggingFace 遠端技能
skill-manager search "code-review" --source all --format table

# 依據彈性 index.md 審計技能結構（省略 --index 時自動向上回退探測）
skill-manager audit --target ./my-skill --index ./index.md
skill-manager complete --target ./my-skill --index ./index.md --no-dry-run

# 檢查 Git 版本狀態、升級與回滾
skill-manager track status --target ./my-skill
skill-manager track upgrade --target ./my-skill
skill-manager track rollback --target ./my-skill

# 審計工作流技能（預設自動探測 .workflow/Workflow-for-Agent/ 或 workflow.md，支援 --profile）
skill-manager workflow-audit --profile ./distributions/personal/profiles/multi_agent_workflow.toml --format table
skill-manager workflow-audit --workflow ./.workflow/Workflow-for-Agent/multi_agent_workflow.md --auto-complete --no-dry-run

# 啟動 Textual TUI 互動儀表板（可指定工作流與 Profile）
skill-manager tui --workflow ./.workflow/Workflow-for-Agent/multi_agent_workflow.md --profile ./distributions/personal/profiles/multi_agent_workflow.toml

# 檢視目前設定與憑證布林狀態（不回顯 Token 原值）
skill-manager config --format json

# 淨化匯出上架輕量版套件至指定目錄或獨立 marketplace 分支
bash scripts/export_marketplace.sh --output /tmp/skill-manager-marketplace
```

---

## 🐳 容器化部署與維運 (Docker & Docker Compose)

SkillManager 提供符合生產規範之多階段建構 Docker 映像檔，具備非特權使用者運行、記憶體上限保護、獨立網路與內建 Healthcheck 探針。

### 1. 一鍵自動化部署與實測驗證

- **Windows PowerShell**：
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\deploy.ps1
  ```
- **Linux / macOS Bash**：
  ```bash
  chmod +x ./deploy.sh
  ./deploy.sh
  ```

`v0.5.0` 容器實測建置（`docker build -t skill-manager:0.5.0 .`，映像大小 `491MB`，非 root `uid=1000(appuser)`）連續 3 次健康探針皆通過：
```json
{
  "status": "healthy",
  "code": 200,
  "version": "0.5.0",
  "python": "3.15.2"
}
```
並通過 `trivy image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 skill-manager:0.5.0`（**0 項可修復 HIGH/CRITICAL 漏洞**）。

### 2. 手動 Docker Compose 操作指令

```bash
# 建置並於背景啟動容器
docker compose up -d --build

# 檢查容器運行與健康檢查狀態
docker compose ps

# 檢視即時日誌
docker compose logs -f skill-manager

# 於容器內執行健康檢查與技能掃描
docker exec skill-manager skill-manager healthcheck --format json
docker exec skill-manager skill-manager scan --format table

# 停止並清理容器
docker compose down
```

### 3. 容器架構與安全規格

| 特性 | 規格說明 |
| :--- | :--- |
| **基礎映像檔** | Stage 1: `ghcr.io/astral-sh/uv:debian-slim` (CPython 3.15)<br>Stage 2: `debian:bookworm-slim` (極簡執行期，執行 `apt-get upgrade -y` 並清除建置期 `pip`/`setuptools`/`wheel`) |
| **執行身分** | 非 Root 使用者 `appuser (UID 1000 / GID 1000)`，落實最小權限原則 |
| **網路隔離** | 專屬 Bridge 網路 `skill-net` |
| **資源限制** | CPU 限制 `0.50 Core`；記憶體限制 `128 MB`（保留 `32 MB`） |
| **資料持久化與掛載** | 自動跨平台判斷本機 OS（Windows `%USERPROFILE%` / macOS `$HOME` / Linux `$HOME`），映射本機技能目錄至容器內 |
| **健康檢查探針** | 週期執行 `CMD skill-manager healthcheck --format json`，回傳 `200 / healthy` |

---

## 🔒 資訊安全與合規防禦 (Security & CWE Defense)

SkillManager 遵循嚴格的安全編碼與自動化資安閘門驗證（`tools/run_stage4.py`）：
- **CWE-78 (指令注入)**：0 處 `shell=True`、`os.system` 或 `eval`/`exec`；啟動腳本 `sm.sh` 全程雙引號陣列轉發參數。
- **CWE-88 (參數注入)**：`_validate_git_ref` 白名單正則過濾，攔截 `--upload-pack` 等惡意 Git 旗標注入。
- **CWE-22 (路徑周遊)**：`indexer` 嚴格檢核單層目錄名稱與 `is_relative_to()`；`workflow_profile` 與 `workflow_auditor` 拒絕對外逃逸的 `../` 與絕對路徑候選。
- **CWE-502 (反序列化)**：YAML 強制 `safe_load()`；設定檔與工作流 Profile 採用唯讀 `tomllib.loads()`。
- **CWE-400 (資源耗盡)**：前置檔案大小門檻（`1 MB` Profile / `5 MB` Workflow / `50 MB` SKILL.md）、循環 Symlink 集合攔截與連線逾時保護。
- **零自動豁免與容器掃描**：階段 4 資安掃描 **0 阻擋弱點、0 過期豁免**；Trivy 容器映像掃描 **0 可修復 HIGH/CRITICAL 漏洞**。

---

## 📖 專案工程文件導覽

本專案各階段規格、自動審查與部署文件均歸檔於 `docs/` 目錄：

- 📋 [需求規格說明書 (docs/01_spec.md)](docs/01_spec.md)：`FR-01` 至 `FR-24` 需求定義、驗收標準 (`AC`) 與 7 類邊界情境 (`EC-01`–`EC-28`)。
- 📐 [系統架構設計說明 (docs/02_architecture.md)](docs/02_architecture.md)：核心模組架構、雙軌發行設計與 Track B 演進說明。
- ✅ [階段 2 自動對齊審查報告 (docs/02_auto_review.md)](docs/02_auto_review.md)：W4 乾淨上下文自動審查 4 維度核驗紀錄 (`0 Critical / 0 Important`)。
- 🧪 [測試計畫設計 (docs/03_test_plan.md)](docs/03_test_plan.md)：`R1`–`R3` 測試矩陣與追溯表。
- 📊 [測試執行與驗證報告 (docs/04_test_report.md)](docs/04_test_report.md)：階段 3B R1–R3 全通過紀錄（全域覆蓋率 `85.6%`、核心模組平均 `90.93%`、`213` 項測試案例 100% 通過）。
- 🛡️ [資訊安全審計報告 (docs/05_security_audit.md)](docs/05_security_audit.md)：階段 4 確定性資安掃描報告（0 阻擋弱點）。
- 🚢 [部署與維運指南 (docs/06_deployment_guide.md)](docs/06_deployment_guide.md)：容器化編排、3 次健康探針與 Trivy 掃描實測紀錄。
- 📝 [版本變更日誌 (docs/07_changelog.md)](docs/07_changelog.md)：`v0.1.0` 至 `v0.5.0` 完整版本演進紀錄。
- 💡 [TUI 更新計畫 (docs/08_update_plan.md)](docs/08_update_plan.md)：`v0.3.0` 終端互動式介面架構與事件驅動規劃。
- 🧭 [Skill 化可行性與雙軌設計 (docs/09_skillification_feasibility.md)](docs/09_skillification_feasibility.md)：Personal / Marketplace 雙軌切割與 Track A/B/C 路線圖。
