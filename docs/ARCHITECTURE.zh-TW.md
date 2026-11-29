[English](ARCHITECTURE.md) · **繁體中文**

# 系統架構設計

<img src="images/architecture.zh.png" alt="系統架構" width="100%"/>

本文件描述平台的整體架構、資料模型與關鍵設計決策。
所有名稱、編號與數字皆為示意。

---

## 1. 問題模型

- **節點（Node）**：一個資產，有類別、所屬區域、狀態（啟用 / 停用）
- **邊（Edge）**：有向依賴，上游 → 下游
- **層級**：根層 → 中繼層 → 容器層 → 葉節點
- **原始資料**：寬表試算表，一列是一條從根到葉的完整路徑

平台目標：

1. 把「路徑式」寬表正規化成「節點 + 邊」的圖
2. 在圖上做雙向追溯（上游路徑 / 下游影響）
3. 讓使用者能安全地維護圖（含稽核與還原）
4. 能把圖原樣還原成寬表（round-trip），資料不被鎖死在系統內

---

## 2. 整體架構

```mermaid
flowchart LR
    subgraph Client
        B[Browser<br/>HTMX + Alpine.js]
        W[查詢助理 Widget]
        C[外部對話平台<br/>Connector]
    end

    subgraph App["Web Application"]
        MW[登入 Middleware<br/>HTMX / API 感知]
        V[頁面與 Partial Views]
        API["查詢助理 API"]
        SVC[寫入服務 / ID 規則 / 稽核]
        GS[圖形快照<br/>行程記憶體]
        ETL[清理 → 驗證 → 匯入]
        JOB[Job Queue<br/>存在資料庫]
        AG[意圖解析 → 唯讀查詢 → 圖演算法]
        R[唯讀作用域 DB Router]
    end

    subgraph Storage
        DB[(主資料庫連線)]
        RO[(唯讀帳號連線)]
        SC[(共享快取<br/>只存版本號)]
        FS[檔案儲存<br/>上傳·匯出·快照]
    end

    WK[Worker<br/>獨立行程]

    B --> MW --> V --> SVC --> DB
    V --> GS
    V --> JOB
    W --> API
    C -->|API Key| API
    API --> AG --> R
    R -->|讀| RO
    AG --> GS
    GS <-->|版本號| SC
    GS --> DB
    WK --> JOB --> ETL --> DB
    ETL --> FS
```

所有互動都是伺服器渲染的 HTML partial + HTMX swap；Alpine.js 只負責收合、
彈窗等純 UI 狀態。沒有 SPA、沒有前端打包。

---

## 3. 資料模型

```mermaid
erDiagram
    Node ||--o| PathSummary : "路徑摘要"
    Node ||--o{ ContainerSlot : "容器槽位"
    Node ||--o{ Edge : "from"
    Node ||--o{ Edge : "to"
    RawBatch ||--o{ RawRow : "原始列"
    Job ||--o{ JobIssue : ""
    User ||--|| UserProfile : "role"

    Node {
        string node_id PK "組合 ID"
        string base_code "原始代號（群組鍵）"
        string category "決定所在層級"
        string zone
        string status
    }
    Edge {
        string from_node FK
        string to_node FK
    }
    ChangeLog {
        string table_name
        string record_id
        string action
        text old_value
        text new_value
        string operator
    }
```

| 實體 | 角色 |
| --- | --- |
| Node | 圖的節點 |
| Edge | 圖的有向邊 |
| PathSummary | 葉節點上游鏈的反正規化摘要，供列表快速顯示 |
| ContainerSlot | 容器節點內的槽位明細（有上限） |
| RawBatch / RawRow | 保存原始試算表列，讓逆向匯出能取回資料庫沒有欄位的資訊 |
| ChangeLog | 所有寫入的前後值，支援還原 |
| Job / JobIssue | 背景匯入 / 匯出任務與結構化錯誤 |
| Snapshot | 已產生的離線 HTML 紀錄 |
| Assistant* | 查詢助理的同義詞表、查詢快取、稽核紀錄 |

### 3.1 層級規則

後端強制「子節點層級 ≥ 父節點層級」。UI 上的型別建議只是提示，
真正的防線在後端。

### 3.2 ID 組合規則：單一實作

節點 ID 由「代號 + 區域 + 位置屬性」組成。
**匯入、表單新增、逆向匯出全部呼叫同一個模組**。
各處自行拼 ID 會讓新舊資料分裂成兩套命名，群組合併就會失效。

---

## 4. 核心機制

### 4.1 圖形快照與跨行程失效

整張圖載入成純記憶體結構留在**行程內**，共享快取只存一個**版本號**。

```text
讀取：比對共享快取的版本號
        ├─ 相同 → 直接用行程內快照（零序列化）
        └─ 不同 → 從資料庫重建
寫入節點或邊 → 版本號 +1 → 所有行程下次讀取時各自重建
```

把整份快照序列化後放進快取，每次請求都要搬運數 MB；只同步版本號則幾乎零成本。
Web 與 Worker 是不同行程時也能正確失效。共享快取不可用時，
降級為行程內版本號並記錄警告。

### 4.2 群組化查詢

同一容器內的多個槽位是不同節點，但使用者要看到的是「一組」。
分組鍵 = `(base_code, category, 父節點集合)`，與樹狀圖展開時的分組規則完全一致。
ORM 無法表達巢狀聚合，所以改用原生 SQL 兩層 `GROUP BY`；
篩選條件直接取自呼叫端 queryset 產生的 SQL，不重寫第二份。

### 4.3 匯入管線

```mermaid
sequenceDiagram
    participant U as 使用者
    participant V as Web
    participant J as Job (DB)
    participant W as Worker
    U->>V: 上傳試算表
    V->>J: INSERT status=PENDING
    loop HTMX 輪詢
        U->>V: GET progress
        V->>J: 讀取進度
    end
    W->>J: 認領任務（SELECT … FOR UPDATE SKIP LOCKED）
    W->>W: 清理：解合併儲存格、去除彙總列與空列、補衍生欄
    W->>W: 欄位驗證（對照唯一的 schema 定義）
    W->>W: 分 chunk 交易寫入，列內 savepoint 隔離
    W->>W: 匯入前後圖結構健康度比對
    W->>J: DONE / FAILED / CANCELLED
```

- **不用 Celery**：資料庫本身就是 job queue，搭配 HTMX 輪詢，少一套 broker
- Worker 三種跑法共用同一個入口：常駐服務、排程器定時單次、開發期 thread
- 心跳逾時自動回收；可中途取消
- 稽核模式 `full / summary / none`：大量匯入只寫一筆摘要，避免稽核表爆量
- 單列失敗只影響該列，錯誤以結構化清單回傳，可下載 CSV

### 4.4 Schema 單一來源

清理、匯入、匯出、檢查全部引用**同一份欄位定義**，欄位順序不會漂移。

### 4.5 逆向匯出

一列對應一個葉節點。先一次載入圖形快照與所有容器明細，再純記憶體由葉往根
組出整列（避免每個葉節點各發一次查詢）。匯出後可自動 dry-run 匯入一次，驗證 round-trip。

### 4.6 圖結構檢查

| 檢查 | 作法 | 原因 |
| --- | --- | --- |
| 寫入前環路 | 遞迴 CTE 查目標的祖先 | 單點查詢交給資料庫最便宜 |
| 全圖環路 | Kahn 拓樸剝離（無遞迴） | 遞迴 DFS 會撞 recursion limit；全圖 CTE 會產生遞移閉包撐爆臨時表 |
| 其他 | 孤兒節點、多根、容器超限、槽位序號跳號、未細分的泛用類別 | |

### 4.7 變更紀錄與還原

所有寫入都經過統一的稽核函式。「替換」與「移除」先做**影響分析**
（哪些下游會斷開、哪些關係要轉接），確認後才執行，
並以同一個 group key 寫入，整批可一次還原。

### 4.8 離線快照

把指定子樹的資料**內嵌**進單一 HTML（不是執行時抓取），產生後完全離線可用。

---

## 5. 查詢助理

### 5.1 兩條接法

| 軌 | 前端 | 意圖理解 | 驗證 |
| --- | --- | --- | --- |
| A（預設） | 自製 Widget | 規則式（關鍵字 + token 切分） | Web session |
| B（選配） | Bot Framework Web Chat | 外部對話平台 | API Key / 短效 token |

軌 A **不依賴任何 LLM 或外部服務**，可在封閉網路內運作。
軌 B 的長期 secret 只留在後端，前端只拿短效 token。

### 5.2 處理流程

```text
使用者輸入
  → 意圖解析
       · 寫入意圖（新增 / 修改 / 刪除…） → 直接拒答
       · 意圖分類 → search / path / impact / relationship / change_log
       · 節點代號擷取：先切 token 再篩選，涵蓋含連字號、數字開頭等各種形態
  → 唯讀查詢（在唯讀作用域內執行）
       · 解析節點：精確 → 原始代號 → 前綴，避免誤撈相鄰代號
       · 圖演算法：祖先、子孫、共用上游、重複路徑折疊
  → 統一回應 { status, query_type, speech, blocks[], data, source_tables }
  → 稽核寫入（在唯讀作用域之外）
```

### 5.3 三層唯讀防護

1. **資料庫帳號**：助理使用只有 `SELECT` 權限的獨立帳號
2. **ORM 路由**：thread-local context manager 標記「唯讀作用域」，Router 在作用域內
   把業務表的讀取導向唯讀連線，寫入直接拋錯。既有查詢程式碼不用改，
   在助理情境下就自動走唯讀連線
3. **API 層**：寫入意圖直接拒答；端點只呼叫查詢函式

助理自己的知識、快取、稽核表不受 Router 管理，永遠走主連線。

---

## 6. 權限與 Session

| 角色 | 能做的事 |
| --- | --- |
| viewer | 查詢與匯出、依賴樹、下載離線快照、查詢助理 |
| editor | + 資料維護、關係維護、匯入 / 逆向匯出、變更紀錄與還原 |
| admin | + 使用者管理、產生 / 刪除離線快照 |

- 權限不足時，對 HTMX 請求回 `403` 加 `HX-Trigger`（前端顯示 toast），不回 302，
  避免整頁錯誤被 swap 進局部容器
- 未登入的 HTMX 請求回 `401` 加 `HX-Redirect`，由瀏覽器整頁跳轉；
  API 路徑則回 401 JSON
- Session 滑動過期，關閉瀏覽器即登出（考量共用終端）

---

## 7. 設計原則

- **單一實作**：ID 組合、欄位定義、規格解析各只有一份，其他地方一律呼叫
- **新功能不改既有查詢**：查詢助理透過 Router 與獨立的圖演算法模組疊加上去
- **少一套基礎設施就少一個故障點**：資料庫兼任 job queue、共享快取可退回資料庫、
  前端不建置
- **預設往安全方向倒**：除錯模式預設關閉、secret 一律讀環境變數、
  助理預設在封閉網路內運作

## 8. 設計亮點

- **不需要重型基礎設施也能秒回**：整張圖常駐在行程記憶體，各實例只同步一個極小的版本號。每次請求零序列化，也不需要另外維護圖資料庫
- **不需要訊息佇列中介**：資料庫兼任任務佇列（`SELECT … FOR UPDATE SKIP LOCKED`），介面用 HTMX 輪詢顯示進度
- **從架構上就無法寫入的查詢助理**：三層唯讀防護，包括僅有 SELECT 權限的資料庫帳號、任何寫入都會拋錯的 ORM 路由，以及在 API 層拒絕寫入意圖
- **封閉網路也能用**：預設的查詢助理採規則式意圖解析，不需要 LLM、不需要對外連線；環境允許時可再接上外部對話平台
- **不被綁住**：無損匯出回原始試算表格式是一級功能，不是事後補上的
- **單一事實來源**：ID 組合、欄位 Schema、規格解析，全系統各只有一份實作
