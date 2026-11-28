"""Keyword tables for the intent parser, English and Traditional Chinese.

Matching is leftmost-longest, so a longer read phrase such as "change log" or "變更紀錄" wins over the
write word it contains ("change", "變更"). A domain category word that equals a term here replaces it.
"""
from enum import Enum


class Intent(str, Enum):
    WRITE = "write"
    SEARCH = "search"
    PATH = "path"
    IMPACT = "impact"
    RELATIONSHIP = "relationship"
    CHANGE_LOG = "change_log"
    UNKNOWN = "unknown"


TERMS: dict[Intent, dict[str, tuple[str, ...]]] = {
    Intent.WRITE: {
        "en": ("create", "add", "insert", "update", "modify", "edit", "rename", "delete", "remove", "drop",
               "erase", "purge", "import", "upload", "unlink", "replace", "restore", "revert", "undo", "set",
               "change", "move", "merge", "truncate", "alter", "write", "save", "overwrite", "attach", "detach"),
        "zh-TW": ("新增", "增加", "加入", "添加", "插入", "建立", "創建", "新建", "修改", "更改", "更新", "編輯",
                  "變更", "改成", "改為", "改名", "重新命名", "刪除", "刪掉", "刪", "移除", "拿掉", "清除", "清空",
                  "匯入", "導入", "上傳", "取代", "替換", "置換", "還原", "復原", "撤銷", "設定", "設為",
                  "搬移", "移動", "合併", "寫入", "儲存", "覆蓋", "解除連結", "斷開",
                  "删除", "删", "导入", "编辑", "创建"),
    },
    Intent.CHANGE_LOG: {
        "en": ("change log", "changelog", "change history", "changes", "changed", "history", "audit",
               "audit log", "audit trail", "log", "logs", "modified", "edited", "deleted", "removed", "added",
               "created", "updated", "replaced", "restored", "imported", "who changed", "recent changes"),
        "zh-TW": ("變更紀錄", "變更記錄", "變更歷史", "修改紀錄", "修改記錄", "修改歷史", "更新紀錄", "更新記錄",
                  "異動", "異動紀錄", "異動記錄", "歷史", "歷程", "紀錄", "記錄", "稽核", "日誌", "誰改",
                  "改過", "修改過", "被修改", "被刪除", "被移除", "刪除了", "新增了", "最近修改", "最近變更"),
    },
    Intent.PATH: {
        "en": ("upstream", "up stream", "path", "paths", "ancestor", "ancestors", "parent", "parents", "source",
               "sources", "origin", "comes from", "come from", "fed by", "supplied by", "trace", "root cause"),
        "zh-TW": ("上游", "路徑", "來源", "源頭", "從哪", "來自", "追溯", "溯源", "父節點", "上層", "根源"),
    },
    Intent.IMPACT: {
        "en": ("downstream", "down stream", "impact", "impacts", "impacted", "affect", "affects", "affected",
               "blast radius", "descendant", "descendants", "child", "children", "dependents", "what breaks",
               "goes down", "outage", "fails", "failure"),
        "zh-TW": ("下游", "影響", "影響範圍", "受影響", "衝擊", "波及", "牽連", "子節點", "下層", "停機", "故障",
                  "當機", "斷線", "中斷", "掛掉"),
    },
    Intent.RELATIONSHIP: {
        "en": ("common", "shared", "share", "in common", "relationship", "relation", "related", "relate",
               "between", "both"),
        "zh-TW": ("共同", "共用", "共享", "關係", "關聯", "相關", "之間", "兩者"),
    },
    Intent.SEARCH: {
        "en": ("find", "search", "show", "lookup", "look up", "list", "where", "info", "information", "details",
               "detail", "describe", "what is", "about"),
        "zh-TW": ("查詢", "查", "搜尋", "搜索", "找", "尋找", "列出", "顯示", "資訊", "資料", "詳細", "是什麼",
                  "有哪些", "哪些", "在哪"),
    },
}

# When several read intents appear in one question, the more specific one wins.
PRIORITY = (Intent.RELATIONSHIP, Intent.CHANGE_LOG, Intent.IMPACT, Intent.PATH, Intent.SEARCH)

# Node count each intent answers about: (minimum, maximum).
ARITY = {
    Intent.SEARCH: (0, None),
    Intent.PATH: (1, 1),
    Intent.IMPACT: (1, 1),
    Intent.RELATIONSHIP: (2, 2),
    Intent.CHANGE_LOG: (0, 1),
}

STOPWORDS = frozenset("""
a an the of for to from in on at by with and or is are was were be been does do did there any all this that these
those it its me my i you we can could would will should if what which who whose whom how why when please node nodes
tell give get let us our your than then also only just
""".split())
