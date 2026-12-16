"""人物模型落库：候选写 profile_items（status='candidate'），校准后转 active。

为什么不新建表：`profile_items` 已有 layer/dimension/status/confidence/extra_json/
valid_from/valid_until，够装五类条目与证据；新表会让「认知画像」与「人物模型」
两份关于人的事实长期分叉。

几条纪律：
- 只动 `layer='person_model'` 且 id 前缀 `pm_` 的行；不碰已有 225 条画像。
- 候选默认 `status='candidate'`——现有注入器只读 active，所以**未校准的不会被她当成已知**。
- 重跑幂等：已有 active / retired 的行保留人工裁定，只刷新事实与证据；
  新条目才以 candidate 写入。
- 现实人物写进 `known_persons.source='real'`；书稿扫出来的角色保持 source='seed'。
  问「我妹妹」时检索真实人物只看 source='real'，不会抓出一个小说角色。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .model import CATEGORY_ORDER, LAYER, Evidence, Entry, row_to_entry


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def stage_entries(db_path: str | Path, entries: list[Entry]) -> dict:
    """把候选写入 profile_items（幂等；不覆盖人工裁定）。返回计数。"""
    conn = sqlite3.connect(str(db_path))
    inserted = updated = kept_decision = 0
    now = _now()
    try:
        with conn:
            for e in entries:
                row = e.to_profile_row()
                cur = conn.execute(
                    "SELECT status, first_extracted FROM profile_items WHERE id = ?",
                    (row["id"],),
                ).fetchone()
                if cur is None:
                    conn.execute(
                        "INSERT INTO profile_items "
                        "(id, layer, dimension, topic, content, category, status, confidence, "
                        " extra_json, first_extracted, last_updated, valid_from, valid_until) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            row["id"],
                            row["layer"],
                            row["dimension"],
                            row["topic"],
                            row["content"],
                            row["category"],
                            "candidate",
                            row["confidence"],
                            row["extra_json"],
                            now,
                            now,
                            row["valid_from"],
                            row["valid_until"],
                        ),
                    )
                    inserted += 1
                else:
                    old_status, first_extracted = cur
                    new_status = old_status if old_status in ("active", "retired") else "candidate"
                    if old_status in ("active", "retired"):
                        kept_decision += 1
                    conn.execute(
                        "UPDATE profile_items SET layer=?, dimension=?, topic=?, content=?, "
                        "category=?, status=?, confidence=?, extra_json=?, last_updated=?, "
                        "valid_from=?, valid_until=? WHERE id=?",
                        (
                            row["layer"],
                            row["dimension"],
                            row["topic"],
                            row["content"],
                            row["category"],
                            new_status,
                            row["confidence"],
                            row["extra_json"],
                            now,
                            row["valid_from"],
                            row["valid_until"],
                            row["id"],
                        ),
                    )
                    updated += 1
    finally:
        conn.close()
    return {"inserted": inserted, "updated": updated, "kept_decision": kept_decision}


def set_status(db_path: str | Path, ids: list[str], status: str) -> int:
    """把指定条目的状态改掉（校准：active=对，retired=错/不要）。"""
    if status not in ("candidate", "active", "retired"):
        raise ValueError(f"非法状态：{status}")
    if not ids:
        return 0
    conn = sqlite3.connect(str(db_path))
    try:
        with conn:
            marks = ",".join("?" for _ in ids)
            cur = conn.execute(
                f"UPDATE profile_items SET status=?, last_updated=? "
                f"WHERE layer=? AND id IN ({marks})",
                [status, _now(), LAYER, *ids],
            )
            return cur.rowcount
    finally:
        conn.close()


def mark_real_persons(db_path: str | Path, names: list[str]) -> dict:
    """现实人物在 known_persons 里标 source='real'；书稿角色（seed）不动。"""
    conn = sqlite3.connect(str(db_path))
    inserted = updated = unchanged = 0
    now = _now()
    try:
        with conn:
            for name in sorted({n.strip() for n in names if n and n.strip()}):
                row = conn.execute(
                    "SELECT source, status FROM known_persons WHERE name = ?", (name,)
                ).fetchone()
                if row is None:
                    conn.execute(
                        "INSERT INTO known_persons (name, aliases, source, status, seen_count, created_at) "
                        "VALUES (?, '', 'real', 'active', 0, ?)",
                        (name, now),
                    )
                    inserted += 1
                elif row[0] != "real" or row[1] != "active":
                    conn.execute(
                        "UPDATE known_persons SET source='real', status='active' WHERE name = ?",
                        (name,),
                    )
                    updated += 1
                else:
                    unchanged += 1
    finally:
        conn.close()
    return {"inserted": inserted, "updated": updated, "unchanged": unchanged}


def list_entries(
    db_path: str | Path,
    *,
    status: str | None = None,
    category: str | None = None,
) -> list[Entry]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        sql = "SELECT * FROM profile_items WHERE layer = ?"
        params: list = [LAYER]
        if status:
            sql += " AND status = ?"
            params.append(status)
        if category:
            sql += " AND dimension = ?"
            params.append(category)
        sql += " ORDER BY dimension, id"
        rows = [dict(r) for r in conn.execute(sql, params)]
    finally:
        conn.close()
    out: list[Entry] = []
    for r in rows:
        try:
            out.append(row_to_entry(r))
        except Exception:
            continue
    order = {c: i for i, c in enumerate(CATEGORY_ORDER)}
    out.sort(key=lambda e: (order.get(e.category, 99), e.topic, e.id))
    return out


def known_person_sources(db_path: str | Path) -> dict[str, int]:
    conn = sqlite3.connect(str(db_path))
    try:
        return {
            str(src): int(n)
            for src, n in conn.execute(
                "SELECT COALESCE(source, ''), COUNT(*) FROM known_persons GROUP BY 1"
            )
        }
    finally:
        conn.close()


def real_person_names(db_path: str | Path) -> list[str]:
    conn = sqlite3.connect(str(db_path))
    try:
        return [
            r[0]
            for r in conn.execute(
                "SELECT name FROM known_persons WHERE source='real' ORDER BY name"
            )
        ]
    finally:
        conn.close()


def summary(db_path: str | Path) -> dict:
    """按类别 × 状态计数 + evidence 覆盖率。"""
    entries = list_entries(db_path)
    counts = {c: {"candidate": 0, "active": 0, "retired": 0, "total": 0} for c in CATEGORY_ORDER}
    with_evidence = 0
    for e in entries:
        bucket = counts.setdefault(e.category, {"candidate": 0, "active": 0, "retired": 0, "total": 0})
        bucket["total"] += 1
        bucket[e.status] = bucket.get(e.status, 0) + 1
        if e.evidence:
            with_evidence += 1
    return {
        "total": len(entries),
        "with_evidence": with_evidence,
        "counts": counts,
        "known_persons_sources": known_person_sources(db_path),
    }
