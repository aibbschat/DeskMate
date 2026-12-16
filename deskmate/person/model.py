"""人物模型五类条目（人 / 事 / 约 / 关 / 好）：数据结构与不变量。

为什么单独一个模块：抽取、入库、探针、插件读取都依赖同一份定义；
散落在脚本里会各写一遍「什么算有效条目」，后面对不上数。

五类对应 `dimension`：
    person      人 —— 现实里的人（家人、贵人、敬重的前辈）；**只收现实人物**
    event       事 —— 进行中的线（在写的书、在做的项目、家里的日常）
    promise     约 —— 承诺 / 约定 / 对自己的长期要求
    relation    关 —— 关系与情绪轨迹（跟谁近、跟谁远、为什么）
    preference  好 —— 偏好、风格、忌讳

存储沿用 `profile_items` 表（layer='person_model'），不新建表：
- status='candidate'：刚抽出来，**不进任何注入**；等人工校准后转 active
- status='active'：已校准，算「她知道的」
- status='retired'：人工判错，保留行但不读

每条必须有 ≥1 条 evidence（来源 + 精确可核对的位置 / 原文），否则不允许构造。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

SCHEMA_VERSION = 1
LAYER = "person_model"
ID_PREFIX = "pm_"

CATEGORIES: dict[str, str] = {
    "person": "人",
    "event": "事",
    "promise": "约",
    "relation": "关",
    "preference": "好",
}

CATEGORY_ORDER: tuple[str, ...] = ("person", "event", "promise", "relation", "preference")


@dataclass(frozen=True)
class Evidence:
    """一条出处的定位与原文。`ref` 要能让另一个人核对到同一句话。"""

    src: str  # vault_life | loved_entries | memory_chunks | commitments
    ref: str  # 文件:行号 / 表:id
    quote: str
    date: str = ""

    def to_dict(self) -> dict:
        d = {"src": self.src, "ref": self.ref, "quote": self.quote}
        if self.date:
            d["date"] = self.date
        return d


def _stable_id(category: str, topic: str, first: Evidence) -> str:
    """内容改了 ID 不变、来源变了才算新条目的折中：按「类 + 主体 + 首条出处原文」定。"""
    key = f"{category}\x1f{topic}\x1f{first.ref}\x1f{first.quote}"
    return f"{ID_PREFIX}{category}_{hashlib.sha1(key.encode('utf-8')).hexdigest()[:10]}"


@dataclass
class Entry:
    category: str
    topic: str
    content: str
    evidence: list[Evidence] = field(default_factory=list)
    subtype: str = ""
    confidence: float = 0.8
    status: str = "candidate"
    valid_from: str = ""
    valid_until: str = ""
    reality: str = ""  # person 条目必须为 "real"；其余类别留空
    id: str = ""

    def __post_init__(self) -> None:
        if self.category not in CATEGORIES:
            raise ValueError(f"未知类别：{self.category}")
        if not self.content.strip():
            raise ValueError("content 不能为空")
        if not self.evidence:
            raise ValueError(f"条目缺 evidence：{self.category}/{self.topic}")
        for ev in self.evidence:
            if not (ev.ref and ev.quote):
                raise ValueError(f"evidence 必须有 ref 与 quote：{ev}")
        if self.category == "person" and self.reality != "real":
            raise ValueError("person 类只收现实里的真实人物（reality 必须为 'real'）")
        if not self.id:
            self.id = _stable_id(self.category, self.topic, self.evidence[0])

    def to_profile_row(self) -> dict:
        """转成 profile_items 一行（列名与现有表一致）。"""
        extra = {
            "schema": SCHEMA_VERSION,
            "category": self.category,
            "category_label": CATEGORIES[self.category],
            "evidence": [e.to_dict() for e in self.evidence],
        }
        if self.reality:
            extra["reality"] = self.reality
        return {
            "id": self.id,
            "layer": LAYER,
            "dimension": self.category,
            "topic": self.topic,
            "content": self.content,
            "category": self.subtype or self.category,
            "status": self.status,
            "confidence": float(self.confidence),
            "extra_json": json.dumps(extra, ensure_ascii=False),
            "valid_from": self.valid_from or None,
            "valid_until": self.valid_until or None,
        }


def row_to_entry(row: dict) -> Entry:
    """把 profile_items 一行还原成 Entry（保留 DB 里的 status / id）。"""
    extra = json.loads(row.get("extra_json") or "{}")
    ev = [
        Evidence(
            src=str(e.get("src", "")),
            ref=str(e.get("ref", "")),
            quote=str(e.get("quote", "")),
            date=str(e.get("date", "")),
        )
        for e in extra.get("evidence", [])
    ]
    return Entry(
        id=str(row["id"]),
        category=str(row["dimension"]),
        topic=str(row.get("topic") or ""),
        content=str(row.get("content") or ""),
        evidence=ev,
        subtype=str(row.get("category") or ""),
        confidence=float(row.get("confidence") or 0.5),
        status=str(row.get("status") or "candidate"),
        valid_from=str(row.get("valid_from") or ""),
        valid_until=str(row.get("valid_until") or ""),
        reality=str(extra.get("reality") or ""),
    )
