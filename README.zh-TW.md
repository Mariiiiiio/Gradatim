<div align="center">

<h1><img src="docs/images/hero.zh.png" alt="Gradatim：依賴關係，逐層揭示" width="100%"></h1>

**把你的依賴關係試算表，變成經過驗證、可直接部署的依賴圖平台的 Agent Skills。<br>上游追溯、影響分析、可稽核的編修、往返匯出，以及唯讀查詢助理。**

[![CI](https://img.shields.io/github/actions/workflow/status/Mariiiiiio/Gradatim/skills.yml?branch=main&style=flat-square&label=CI)](https://github.com/Mariiiiiio/Gradatim/actions/workflows/skills.yml)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-Claude%20Code%20·%20Codex%20·%20Cursor-0D9488?style=flat-square)](#安裝)
[![Databases](https://img.shields.io/badge/database-MySQL%20·%20PostgreSQL-4F46E5?style=flat-square)](#運作方式)
[![MIT license](https://img.shields.io/badge/license-MIT-555555?style=flat-square)](LICENSE)

[English](README.md) · **繁體中文**

[安裝](#安裝) · [與其他做法比較](#與其他做法比較) · [實際畫面](#實際畫面) · [應用場景](#應用場景) · [運作方式](#運作方式) · [確認運作正常](#確認運作正常) · [不適用的情況](#不適用的情況)

<b>安裝：</b> <code>npx skills add Mariiiiiio/Gradatim --skill '*'</code>

<br>

<img src="docs/images/demo.gif" alt="在 Claude Code 輸入需求，產生、測試並部署 Gradatim 平台，再畫出架構圖" width="100%">

<sub>高畫質影片：<a href="docs/media/gradatim-intro.mp4">docs/media/gradatim-intro.mp4</a></sub>

</div>

<br>

直接用口語告訴你的 AI 工具：

- *「幫我們的服務建一個依賴平台。區域底下有叢集，叢集執行資料庫與快取，服務依賴它們。使用 PostgreSQL。」*
- *「我們的 BOM 試算表是供應商、原料、零件、組件、產品。供應商延遲交貨時，哪些產品有風險？」*
- *「轉運中心供貨給物流中心，物流中心再供貨給門市。匯入這份 Excel，並用 Docker 部署。」*

AI 工具會寫好你的 `domain.yaml`、產生 Django 專案、在你自己的資料庫上以 networkx 標準答案驗證，再用 Docker Compose 或在你的電腦上部署。

## 安裝

支援所有可讀取 Agent Skills 的 AI 工具，包括 Claude Code、Codex、Cursor、Gemini CLI 與 GitHub Copilot：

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

<details>
<summary><b>Cursor</b>、Gemini CLI、GitHub Copilot 與其他支援 Agent Skills 的工具</summary>

用 `-a` 指定工具，例如 `-a cursor`、`-a gemini-cli` 或 `-a github-copilot`。加上 `-g` 會安裝到使用者層級，所有專案都能用。之後以 `npx skills update` 更新。

</details>

<details>
<summary><b>手動安裝</b>（任何工具）</summary>

```bash
git clone https://github.com/Mariiiiiio/Gradatim.git
cp -R Gradatim/skills/gradatim-* <skills 目錄>/
```

| 工具 | 使用者層級的 skills 目錄 |
| --- | --- |
| Claude Code | `~/.claude/skills/` |
| Codex | `~/.agents/skills/` |
| Cursor | `~/.cursor/skills/` |
| Gemini CLI | `~/.gemini/skills/` |
| GitHub Copilot | `~/.copilot/skills/` |

</details>

**需求**：Python 3.10 以上、產生器需要 `pip install pyyaml jsonschema`，執行平台需要 Docker 或你自己的 MySQL 8 / PostgreSQL 16。

## 與其他做法比較

多數團隊把依賴關係的知識放在一份很大的試算表裡，每一列是一條從根資產到末端的完整路徑。人看得懂，但沒有人能立刻說出某個資產故障時會影響什麼。

| | 試算表 | CMDB 或圖資料庫 | Gradatim |
| --- | --- | --- | --- |
| 建置方式 | 手動維護每一列 | 自行設計 Schema 並匯入資料 | 向 AI 工具描述你的領域 |
| 上游與影響範圍查詢 | 篩選與查表 | 自己寫查詢 | 點一下，或用口語提問 |
| 共用的單點故障 | 實際上做不到 | 自訂查詢 | 內建 |
| 誰改了什麼 | 檔案版本紀錄 | 視產品而定 | 稽核軌跡，一鍵還原 |
| 你的試算表 | 就是系統本身 | 只匯入一次 | 可往返：匯出能無損重建原檔 |
| 答案正確的證據 | 人工檢查 | 由你自己負責 | 每個產生的專案都以 networkx 標準答案驗證 |
| 執行環境 | 任何地方 | 伺服器或 SaaS | Docker Compose，或你自己的 MySQL / PostgreSQL |

也有實際的限制。查詢助理是規則式的，只理解固定幾類問題（搜尋、上游、影響範圍、共用上游、變更紀錄），不能自由對話。整張圖放在每個行程的記憶體裡，適合試算表規模的資料，不適合上百萬個節點。它產生的是由你擁有並維護的程式碼，不是託管服務。

## 實際畫面

以下是為灌溉系統（蓄水池、抽水站、主管線、灌溉區、苗床）產生的平台的實際畫面。

<table>
<tr>
  <td align="center" valign="top" width="33%"><a href="docs/images/gallery/dashboard.png"><img src="docs/images/gallery/dashboard.png" alt="儀表板"></a><br><b>儀表板</b><br><sub>各類別的節點數量與即時完整性檢查</sub></td>
  <td align="center" valign="top" width="33%"><a href="docs/images/gallery/tree.png"><img src="docs/images/gallery/tree.png" alt="依賴樹"></a><br><b>依賴樹</b><br><sub>從根節點一層層展開</sub></td>
  <td align="center" valign="top" width="33%"><a href="docs/images/gallery/upstream.png"><img src="docs/images/gallery/upstream.png" alt="上游路徑"></a><br><b>上游路徑</b><br><sub>一塊苗床回溯到蓄水池的每一條路徑</sub></td>
</tr>
<tr>
  <td align="center" valign="top"><a href="docs/images/gallery/impact.png"><img src="docs/images/gallery/impact.png" alt="下游影響"></a><br><b>下游影響</b><br><sub>抽水站停機時受影響的所有設備</sub></td>
  <td align="center" valign="top"><a href="docs/images/gallery/changes.png"><img src="docs/images/gallery/changes.png" alt="變更紀錄"></a><br><b>變更紀錄</b><br><sub>每次編修依操作分組，皆可還原</sub></td>
  <td align="center" valign="top"><a href="docs/images/gallery/assistant.zh.png"><img src="docs/images/gallery/assistant.zh.png" alt="查詢助理"></a><br><b>查詢助理</b><br><sub>用口語提問，嚴格唯讀</sub></td>
</tr>
</table>

完整功能清單見 [docs/FEATURES.zh-TW.md](docs/FEATURES.zh-TW.md)。

## 應用場景

<img src="docs/images/use-cases.zh.png" alt="應用場景" width="100%">

| 領域 | 典型問題 | 使用的能力 |
| --- | --- | --- |
| **IT 與雲端基礎架構** | 「DB-01 停機，哪些服務會中斷？」 | 下游影響分析 |
| **製造 BOM 與供應鏈** | 「供應商 S1 延遲交貨，哪些產品有風險？」 | 跨多層 BOM 的影響分析 |
| **物流與配送** | 「門市 22 的貨，最終是從哪裡來的？」 | 上游路徑追溯 |
| **維護排程** | 「今晚能不能讓這個資產下線？要通知誰？」 | 影響清單 + 匯出 |
| **風險與法遵** | 「列出這個資產上一季所有變更，並還原其中一筆。」 | 稽核軌跡 + 還原 |

## 內容一覽

| Skill | 功能 |
| --- | --- |
| `gradatim-domain` | 撰寫並驗證 `domain.yaml`：類別、層級、ID 規則與試算表欄位 |
| `gradatim-build` | 依 `domain.yaml` 與選擇的模組產生專案 |
| `gradatim-core` | 節點、關係、記憶體圖形、ID 規則、環路檢查、稽核與還原、角色權限、網頁介面 |
| `gradatim-ingest` | 試算表清理、透過資料庫任務佇列匯入、可往返的逆向匯出 |
| `gradatim-assistant` | 中英雙語規則式查詢助理；寫入由資料庫本身拒絕 |
| `gradatim-deploy` | Docker Compose 或本機執行、環境變數範本、CI、上線檢查清單 |
| `gradatim-verify` | 合成資料與 networkx 標準答案，每個產生的專案都以此驗證 |

## 運作方式

<img src="docs/images/how-it-works.zh.png" alt="運作方式" width="100%">

1. **匯入**：直接上傳現有的試算表，不需要事先整理格式
2. **清理與驗證**：自動處理合併儲存格、小計列與空白列，每一欄都對照唯一的 Schema 定義
3. **建立依賴圖**：重複的列收斂成唯一節點與有向邊，寫入前就擋下環路
4. **回答並行動**：追溯、影響分析、附完整歷史的編修，或匯出回原始格式

<img src="docs/images/architecture.zh.png" alt="系統架構" width="100%">

完整設計說明（含設計亮點）見 **[docs/ARCHITECTURE.zh-TW.md](docs/ARCHITECTURE.zh-TW.md)**。

<details>
<summary><b>技術選型</b></summary>

| 層 | 選擇 |
| --- | --- |
| Web 框架 | Django |
| 資料庫 | MySQL 8 或 PostgreSQL 16（遞迴 CTE） |
| 前端 | HTMX + Alpine.js，伺服器渲染，無建置流程 |
| 試算表 | openpyxl |
| 背景任務 | 以資料庫為佇列 + 獨立 Worker |
| 共享快取 | 資料庫（預設）或 Redis |
| 對話通道（選配） | Bot Framework Web Chat · Direct Line |

</details>

## 確認運作正常

- `python manage.py test verify` 在你的資料庫上通過。它會檢查上游、下游與共用上游的答案是否與 networkx 一致、匯入匯出再匯入的往返，以及查詢助理的帳號無法寫入。
- `/login/` 回應 200，儀表板顯示 **Integrity ok**。
- 匯出後再匯入，節點與關係的數量不變。
- 要求查詢助理刪除資料時會被拒絕，資料不會改變。
- `python skills/gradatim-verify/scripts/ui_check.py http://127.0.0.1:8000 USER PASSWORD` 通過：依賴樹能展開三層，查詢助理面板在點開前保持隱藏。

## 不適用的情況

- **你需要自由對話。** 內建的查詢助理只回答固定幾類問題，不會呼叫語言模型。
- **你的圖有上百萬個節點，或每秒變動很多次**，例如遙測資料流。整張圖存在記憶體中，每次變動都會重建。
- **你的依賴關係本來就有環路。** Gradatim 會拒絕任何會形成環路的關係。
- **你只能使用 SQLite 或非關聯式資料庫。** 需要 MySQL 8 或 PostgreSQL 16，才能落實查詢助理的唯讀帳號。
- **你想要託管服務。** Gradatim 產生的是由你自己執行與維護的程式碼。
- **你要在 Windows 上本機執行。** `run_local.ps1` 尚未實際測試，請改用 Docker Compose。

## 關於

<details>
<summary><b>名稱由來</b></summary>

*Gradatim* 是拉丁文的 **「一步一步地」**。全名 ***Dependentia Gradatim Patefacta*** 的意思是 **「依賴關係，逐層揭示」**，正是平台的運作方式：依賴樹一層層展開，任何一條依賴鏈都能一節一節追溯。三個字的首字母 **D · G · P**，來自最初的工作名稱 *Dependency Graph Platform*。

</details>

設計文件與 skills 都是依照本架構從零獨立實作，不含任何專有程式碼或真實資料。文中所有名稱、編號與數字皆為示意。

以 [MIT](LICENSE) 授權釋出。
