# SkillManager 部署與維運指南 (docs/06_deployment_guide.md)

## 1. 環境需求與前置條件

- **本機原生模式 (Native Execution)**：
  - 作業系統：Windows 10/11 (PowerShell 7 / CMD)、macOS 12+ (Zsh / Bash)、Linux (Ubuntu 20.04+ / Debian 12+)
  - 套件管理與執行期：Python `>= 3.11`（推薦搭配 `uv >= 0.11`）、Git CLI `>= 2.30`
  - TUI 選配依賴：`pip install "skill-manager[tui]"`（或 `uv pip install "skill-manager[tui]"`）安裝 `textual>=0.80.0`；未安裝時核心 CLI 仍可正常運作。
- **容器化部署模式 (Containerized Deployment)**：
  - Docker Engine `>= 24.0` (Docker Desktop 4.20+ / Docker CE)
  - Docker Compose `v2.20+`

---

## 2. 容器化架構設計

### 2.1 多階段建置 (`Dockerfile`)
1. **Stage 1 (`builder`)**：
   - 基於 `ghcr.io/astral-sh/uv:debian-slim`，透過 `uv` 高速建置工具將 CPython 3.15 安裝至 `/opt/python`。
   - 建立獨立虛擬環境於 `/opt/venv`，完成 `pyyaml` 與 `skill-manager` 及其依賴套件之編譯與 Bytecode 預編譯。
2. **Stage 2 (`runtime`)**：
   - 基於輕量化 `debian:bookworm-slim`，僅安裝 `git` 與 `ca-certificates` 等必要工具。
   - 建立非特權使用者 `appuser (UID 1000 / GID 1000)`，杜絕 Root 權限逃逸風險，落實最小權限原則。
   - 映像檔僅包含編譯後之 `/opt/python` 與 `/opt/venv`，維持極簡體積。

### 2.2 服務編排與資源隔離 (`docker-compose.yml`)
- **服務名稱**：`skill-manager`（映像檔標籤：`skill-manager:0.4.0`）
- **網路隔離**：綁定專屬 Bridge 網路 `skill-net`。
- **跨平台本機專案與技能目錄掛載 (Windows / macOS / Linux)**：
  - 掛載本機專案目錄至容器工作目錄：`.:/app`，使容器內得以直接讀取主機專案之工作流定義檔與設定。
  - 於建構時自動偵測本機作業系統類型，取得各平台 Host Home 目錄（Windows: `%USERPROFILE%`，macOS / Linux: `$HOME`）。
  - 自動映射本機全域技能目錄至容器非 root 使用者環境：
    - `${HOST_GEMINI_SKILLS_DIR}:/home/appuser/.gemini/antigravity/skills`
    - `${HOST_CLAUDE_SKILLS_DIR}:/home/appuser/.claude/skills`
    - `${HOST_CODEX_SKILLS_DIR}:/home/appuser/.codex/skills`
    - `${HOST_CURSOR_SKILLS_DIR}:/home/appuser/.cursor/skills`
  - `docker-compose.yml` 支援 `${HOST_GEMINI_SKILLS_DIR:-${HOST_HOME:-${USERPROFILE:-$HOME}}/...}` 三層容錯回退機制。
- **資源限制 (NFR-05 合規)**：
  - CPU 限制：上限 `0.50 Core`（保留 `0.10 Core`）。
  - 記憶體限制：上限 `128 MB`（保留 `32 MB`）。
- **容器健康探針 (Healthcheck)**：
  - 間隔：15 秒，逾時：5 秒，重試：3 次。
  - 探針指令：`CMD skill-manager healthcheck --format json`。

---

## 3. 一鍵部署與驗證指令

### 3.1 Windows PowerShell 部署
```powershell
powershell -ExecutionPolicy Bypass -File .\deploy.ps1
```

### 3.2 Linux / macOS Bash 部署
```bash
chmod +x ./deploy.sh
./deploy.sh
```

### 3.3 實測部署驗證日誌 (Live Verification Evidence)

```text
=== [1/4] Detecting Host Operating System & Preparing Environment ===
[INFO] Host Operating System : macOS
[INFO] Host Home Directory   : /Users/yaru
[INFO] Host Gemini Skills    : /Users/yaru/.gemini/antigravity/skills
[INFO] Host Claude Skills    : /Users/yaru/.claude/skills

=== [2/4] Building SkillManager Docker Image (macOS) ===
 Image skill-manager:0.4.0 Built

=== [3/4] Starting SkillManager Container & Mounting Host Skills ===
 Container skill-manager Started

=== [4/4] Waiting for Container Healthcheck Probe ===
Attempt 1/10 : Container status = starting
Attempt 2/10 : Container status = starting
Attempt 3/10 : Container status = healthy

=== Verifying CLI Healthcheck Endpoint Inside Container ===
{
  "status": "healthy",
  "code": 200,
  "version": "0.4.0",
  "python": "3.15.2"
}
[SUCCESS] SkillManager deployed and verified HEALTHY (200) on macOS!
```

---

## 4. 常用容器操作指令

```powershell
# 1. 檢視容器運行與健康狀態
docker compose ps

# 2. 檢視容器即時日誌
docker compose logs -f skill-manager

# 3. 於容器內執行全域技能掃描
docker exec skill-manager skill-manager scan --format json

# 4. 於容器內執行遠端技能搜尋
docker exec skill-manager skill-manager search "agent-skills" --format table

# 5. 於容器內執行工作流技能審計
docker exec skill-manager skill-manager workflow-audit --workflow /app/workflow.md --format table

# 6. 停止並移除容器與網路
docker compose down
```

---

## 5. 階段交付檢核清單 (Phase 5 Gate Checklist)

- [x] **輕量化映像檔建置**：`Dockerfile` 採用多階段構建（Builder / Runtime），非 root 使用者 `appuser (1000:1000)` 運行。
- [x] **服務編排與資源控制**：`docker-compose.yml` 配置獨立網路、Named Volume 與 128MB 記憶體上限。
- [x] **容器啟動與健康檢查**：容器啟動無報錯，Healthcheck 探針回傳 `healthy`，`healthcheck` 端點回傳 200/Healthy（Version 0.4.0）。
- [x] **一鍵部署腳本**：`deploy.ps1` 與 `deploy.sh` 實作自動建置、啟動、探針等待與終端驗證流程。

---

## 6. v0.4.0 雙軌發布、Marketplace 上架套件與健康探針實測

### 6.1 Track A Marketplace 輕量版打包與獨立分支匯出

- **輕量版構件目錄**：`distributions/marketplace/`（9 項必要檔案，總體積 ≤ 512 KB，零內部開發測試與 `docs/01_*` 殘留）。
- **雙層保底啟動鏈 (`skills/skill-manager/scripts/sm.sh`)**：
  1. 優先調用本機 `skill-manager` CLI 或 `uvx skill-manager`。
  2. 無上述工具時自動退回零外部依賴之標準庫引擎 `skills/skill-manager/scripts/fallback_cli.py`（支援 `healthcheck`、`scan`、`audit`、`workflow-audit`）。
- **隔離分支匯出 (`scripts/export_marketplace.sh`)**：
  ```bash
  # 乾跑檢核（不異動 refs/heads/marketplace）
  bash scripts/export_marketplace.sh --sync-branch marketplace --dry-run

  # 同步產出乾淨發布包至獨立 marketplace 分支
  bash scripts/export_marketplace.sh --sync-branch marketplace
  ```

### 6.2 v0.4.0 連續 3 次健康探針、容器加固與 Trivy 安全掃描實測 (`Live Probes & Trivy`)

- **容器映像建置與最小權限檢核（`deploy.sh` 實測）**：
  - 映像檔：`skill-manager:0.4.0`（ID `171b22992a28`，體積 `491MB`，Python `3.15.2`）。
  - 執行身分：`docker exec skill-manager id` ➔ `uid=1000(appuser) gid=1000(appgroup) groups=1000(appgroup)`（非 root）。
  - 容器內掃描：`docker exec skill-manager skill-manager scan --format json` ➔ `{"summary": {"total_scanned": 6, "valid_skills": 1, "invalid_skills": 0}, "sample_count": 1}`。
  - `.env` 版控防護：`git ls-files --error-unmatch .env` 未被納入追蹤，且重跑 `tools/run_stage4.py` 回傳 Exit Code `0`。
- **容器內連續 3 次健康探針（3/3 PASSED）**：
  ```json
  {
    "status": "healthy",
    "code": 200,
    "version": "0.4.0",
    "python": "3.15.2"
  }
  ```
- **本機主核心 CLI（3/3 PASSED）**：
  ```json
  {
    "status": "healthy",
    "code": 200,
    "version": "0.4.0",
    "python": "3.14.7"
  }
  ```
- **Marketplace `sm.sh` ➔ `fallback_cli.py`（隔離 PATH，3/3 PASSED）**：
  ```json
  {
    "status": "healthy",
    "code": 200,
    "version": "0.4.0",
    "python": "3.14.7",
    "engine": "fallback_stdlib"
  }
  ```
- **Trivy 容器映像掃描（`aquasec/trivy:latest`）**：
  - 加固前初次掃描發現 11 項可修復 HIGH（6 項 Debian OS 套件：`libpam-*`, `libzstd1`, `zlib1g`；5 項建置期 Python 套件：`msgpack 1.1.2`, `setuptools 70.3.0`, `urllib3 2.7.0`），0 項 CRITICAL。
  - 加固 `Dockerfile`（Runtime 加入 `apt-get upgrade -y`，Builder 階段於安裝完成後卸載 `setuptools`/`wheel` 並移除建置期 `/opt/python/*/ensurepip` 與 `pip*`）並透過 `deploy.sh` 重建後重掃：
    - `python-pkg`：**0 項漏洞**。
    - `fixable CRITICAL / HIGH`：**`{"CRITICAL": 0, "HIGH": 0}`**（剩餘 `1 CRITICAL + 92 HIGH` 皆為 Debian `bookworm-slim 12.15` 上游未提供修復版本之系統層條目）。
- [x] **文件齊備**：`docs/06_deployment_guide.md` 與 `docs/07_changelog.md` 已完整更新。


### 6.3 v0.5.0 Track B 連續 3 次健康探針與 Trivy 安全掃描實測 (`Full Auto CP-0 ~ CP-5`)

- **容器映像建置與最小權限檢核**：
  - 映像檔：`skill-manager:0.5.0`（多階段建置 Non-root `appuser`，Python `3.15.2`）。
  - 執行身分：`uid=1000(appuser) gid=1000(appgroup) groups=1000(appgroup)`。
- **連續 3 次容器健康探針（`docker run --rm skill-manager:0.5.0 healthcheck --format json`，3/3 PASSED）**：
  ```json
  {
    "status": "healthy",
    "code": 200,
    "version": "0.5.0",
    "python": "3.15.2"
  }
  ```
- **Trivy 容器映像掃描**：
  - `trivy image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 skill-manager:0.5.0` ➔ Exit Code `0`（`0` 項可修復 Debian/Python HIGH/CRITICAL 漏洞、`0` Secrets）。
  - 全掃描統計（含上游 Debian `bookworm-slim 12.15` 未發布修復版項目）：`TOTAL = 93`、`FIXABLE = 0`。
