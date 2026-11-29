<div align="center">

[English](README.md) · **繁體中文**

<h1>Gradatim</h1>

<img src="docs/images/hero.zh.png" alt="Gradatim" width="100%"/>

### 在問題發生之前，就知道什麼依賴著什麼。

[![License: MIT](https://img.shields.io/badge/License-MIT-4F46E5.svg)](LICENSE)
![Agent Skills](https://img.shields.io/badge/Agent%20Skills-Claude%20Code%20·%20Codex%20·%20Cursor-0D9488.svg)
![Stack](https://img.shields.io/badge/stack-Django%20·%20MySQL%20·%20PostgreSQL%20·%20HTMX-0F172A.svg)

[快速開始](#快速開始) · [內容一覽](#內容一覽) · [為什麼需要 Gradatim](#為什麼需要-gradatim) · [應用場景](#應用場景) · [運作方式](#運作方式) · [核心能力](#核心能力) · [系統架構](#系統架構)

</div>

<img src="docs/images/demo.gif" alt="在 Claude Code 輸入需求，產生、測試並部署 Gradatim 平台，再畫出架構圖" width="100%"/>

<p align="center"><sub>高畫質影片：<a href="docs/media/gradatim-intro.mp4">docs/media/gradatim-intro.mp4</a></sub></p>

## 快速開始

Gradatim 以一組 [Agent Skills](https://skills.sh) 發佈。描述你的領域，就能產生一套可運作的平台。

**1. 安裝**：支援所有可讀取 Agent Skills 的 AI 工具（Claude Code、Codex、Cursor、Gemini CLI、GitHub Copilot 等）：

```bash
npx skills add Mariiiiiio/Gradatim --skill '*'
```

請一次安裝全部七個 skills。`gradatim-build` 會從相鄰的資料夾讀取其他 skills 的範本。

<details open>
<summary><b>Claude Code</b>：外掛市集（建議，可自動更新）</summary>

```text
/plugin marketplace add Mariiiiiio/Gradatim
/plugin install gradatim@gradatim
```

要自動更新：執行 `/plugin`，開啟 **Marketplaces**，選擇 **gradatim**，再選 **Enable auto-update**。

</details>

<details open>
<summary><b>Codex</b></summary>

```bash
npx skills add Mariiiiiio/Gradatim --skill '*' -a codex        # 目前專案：.agents/skills/
npx skills add Mariiiiiio/Gradatim --skill '*' -a codex -g     # 所有專案：~/.agents/skills/
```

安裝後開啟新的 Codex 工作階段。

</details>

<details open>
<summary><b>Cursor</b>、Gemini CLI、GitHub Copilot 與其他支援 Agent Skills 的工具</summary>

用 `-a` 指定工具，例如 `-a cursor`、`-a gemini-cli` 或 `-a github-copilot`。加上 `-g` 會安裝到使用者層級，所有專案都能用。之後以 `npx skills update` 更新。

</details>

<details open>
<summary><b>手動安裝</b>（任何工具）</summary>

```bash
git clone https://github.com/Mariiiiiio/Gradatim.git
cp -R Gradatim/skills/gradatim-* <skills 目錄>/
```

| 工具 | 使用者層級的 skills 目錄 |
|---|---|
| Claude Code | `~/.claude/skills/` |
| Codex | `~/.agents/skills/` |
| Cursor | `~/.cursor/skills/` |
| Gemini CLI | `~/.gemini/skills/` |
| GitHub Copilot | `~/.copilot/skills/` |

</details>

**2. 用口語描述你的領域**：

> *「幫我建一個倉儲網路的依賴平台。轉運中心供貨給物流中心，物流中心再供貨給門市。我的 Excel 欄位是：……」*

**3. 取得經過驗證的平台**：skills 會寫好你的 `domain.yaml`、產生 Django 專案、在你的資料庫上以 networkx 標準答案驗證，再用 Docker Compose 或在你自己的電腦上部署。

**需求**：Python 3.10 以上、產生器需要 `pip install pyyaml jsonschema`，執行平台需要 Docker 或你自己的 MySQL 8 / PostgreSQL 16。

## 內容一覽

| Skill | 功能 |
|---|---|
| `gradatim-domain` | 撰寫並驗證 `domain.yaml`：類別、層級、ID 規則與試算表欄位 |
| `gradatim-build` | 依 `domain.yaml` 與選擇的模組產生專案 |
| `gradatim-core` | 節點、關係、記憶體圖形、ID 規則、環路檢查、稽核與還原、角色權限、網頁介面 |
| `gradatim-ingest` | 試算表清理、透過資料庫任務佇列匯入、可往返的逆向匯出 |
| `gradatim-assistant` | 中英雙語規則式查詢助理；寫入由資料庫本身拒絕 |
| `gradatim-deploy` | Docker Compose 或本機執行、環境變數範本、CI、上線檢查清單 |
| `gradatim-verify` | 合成資料與 networkx 標準答案，每個產生的專案都以此驗證 |

每個產生的專案都附有自己的測試：上游、下游與共用上游的答案必須與 networkx 完全一致；匯入、匯出再匯入要得到相同的圖；並確認查詢助理的資料庫帳號無法寫入。

## 為什麼需要 Gradatim

在多數組織裡，最關鍵的依賴關係知識都存在**一份巨大的試算表**中：每一列描述一條從根資產到末端的完整路徑，同一個上游資產被複製了上千次。人看得懂，但沒有人能快速回答：

- **這個資產的上游是誰？**（上游追溯）
- **它一旦故障，會連帶影響哪些下游？**（影響範圍）
- **這兩個資產是否共用同一個單點故障？**
- **誰改了這筆資料？能不能還原？**

**Gradatim** 把那份試算表變成一張**即時、可查詢的依賴關係圖**。維運、工程、規劃團隊能立即得到答案，安全地修改資料並留下完整稽核，也能用口語提問。原始試算表格式可完整還原，資料永遠不會被系統綁住。

<details open>
<summary><b>名稱由來</b></summary>

*Gradatim* 是拉丁文的 **「一步一步地」**。全名 ***Dependentia Gradatim Patefacta*** 的意思是 **「依賴關係，逐層揭示」**，正是平台的運作方式：依賴樹一層層展開，任何一條依賴鏈都能一節一節追溯。三個字的首字母 **D · G · P**，來自最初的工作名稱 *Dependency Graph Platform*。

</details>

## 應用場景

<img src="docs/images/use-cases.zh.png" alt="應用場景" width="100%"/>

| 領域 | 典型問題 | 使用的能力 |
|---|---|---|
| **IT 與雲端基礎架構** | 「DB-01 停機，哪些服務會中斷？」 | 下游影響分析 |
| **製造 BOM 與供應鏈** | 「供應商 S1 延遲交貨，哪些產品有風險？」 | 跨多層 BOM 的影響分析 |
| **物流與配送** | 「門市 22 的貨，最終是從哪裡來的？」 | 上游路徑追溯 |
| **維護排程** | 「今晚能不能讓這個資產下線？要通知誰？」 | 影響清單 + 匯出 |
| **風險與法遵** | 「列出這個資產上一季所有變更，並還原其中一筆。」 | 稽核軌跡 + 還原 |

## 運作方式

<img src="docs/images/how-it-works.zh.png" alt="運作方式" width="100%"/>

1. **匯入**：直接上傳現有的試算表，不需要事先整理格式
2. **清理與驗證**：自動處理合併儲存格、小計列與空白列，每一欄都對照唯一的 Schema 定義
3. **建立依賴圖**：重複的列收斂成唯一節點與有向邊，寫入前就擋下環路
4. **回答並行動**：追溯、影響分析、附完整歷史的編修，或匯出回原始格式

## 核心能力

| | 能力 | 帶來的價值 |
|---|---|---|
| 🔍 | **智慧搜尋** | 全文搜尋 + 多條件篩選，結果與依賴樹採用同一套分組規則 |
| 🌳 | **互動式依賴樹** | 從根節點逐層載入、一鍵定位節點、每個分支的末端統計 |
| 💥 | **影響分析** | 替換、停用、移除之前，先看見所有下游影響 |
| 🔗 | **共用上游偵測** | 找出任意兩個資產之間隱藏的單點故障 |
| ✏️ | **引導式資料維護** | 依層級自動調整表單、即時預覽 ID、替換 / 移除前預覽影響 |
| 🕓 | **稽核軌跡與一鍵還原** | 每次寫入都保存前後值，可還原單筆或整批變更 |
| 📥 | **背景匯入** | 即時進度條、隨時可取消、問題清單可下載 |
| 📤 | **逆向匯出** | 由依賴圖重建原始試算表，可原封不動再匯入 |
| 📴 | **離線快照** | 單一自足的 HTML 檔，適用演練與無網路的現場 |
| 🩺 | **資料品質檢查** | 環路、孤兒節點、多根、層級錯誤、容量超限 |
| 💬 | **口語查詢助理** | 用自然語言提問；嚴格唯讀；可完全在內部網路運作 |
| 🔐 | **角色權限控管** | viewer / editor / admin，查詢助理的每次查詢都有稽核紀錄 |

### 設計亮點

- **不需要重型基礎設施也能秒回**：整張圖常駐在行程記憶體，各實例只同步一個極小的版本號。每次請求零序列化，也不需要另外維護圖資料庫
- **不需要訊息佇列中介**：資料庫兼任任務佇列（`SELECT … FOR UPDATE SKIP LOCKED`），介面用 HTMX 輪詢顯示進度
- **從架構上就無法寫入的查詢助理**：三層唯讀防護，包括僅有 SELECT 權限的資料庫帳號、任何寫入都會拋錯的 ORM 路由，以及在 API 層拒絕寫入意圖
- **封閉網路也能用**：預設的查詢助理採規則式意圖解析，不需要 LLM、不需要對外連線；環境允許時可再接上外部對話平台
- **不被綁住**：無損匯出回原始試算表格式是一級功能，不是事後補上的
- **單一事實來源**：ID 組合、欄位 Schema、規格解析，全系統各只有一份實作

## 系統架構

<img src="docs/images/architecture.zh.png" alt="系統架構" width="100%"/>

完整設計說明見 **[docs/ARCHITECTURE.zh-TW.md](docs/ARCHITECTURE.zh-TW.md)**，涵蓋資料模型、圖形快取、匯入管線、環路偵測、稽核與還原、查詢助理與權限控管。

<details open>
<summary><b>技術選型</b></summary>

| 層 | 選擇 |
|---|---|
| Web 框架 | Django |
| 資料庫 | MySQL 8 或 PostgreSQL 16（遞迴 CTE） |
| 前端 | HTMX + Alpine.js，伺服器渲染，無建置流程 |
| 試算表 | openpyxl |
| 背景任務 | 以資料庫為佇列 + 獨立 Worker |
| 共享快取 | 資料庫（預設）或 Redis |
| 對話通道（選配） | Bot Framework Web Chat · Direct Line |

</details>

## 關於本 repo

設計文件與 skills 都是依照本架構從零獨立實作，不含任何專有程式碼或真實資料。文中所有名稱、編號與數字皆為示意。

以 [MIT](LICENSE) 授權釋出。
