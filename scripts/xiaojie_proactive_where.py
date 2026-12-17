#!/usr/bin/env python3
"""查「小桔主动说的话」落到了哪个工作区/哪个对话里（只读）。

    python scripts/xiaojie_proactive_where.py            # 最近 10 条
    python scripts/xiaojie_proactive_where.py -n 3
    python scripts/xiaojie_proactive_where.py --queue    # 只看当前队列里攒着的

为什么需要它：`xiaojie-proactive` 插件不是投到固定对话，而是投给 DSH 进程里
「最近注册的活会话」（ctx.agents.roots() 最后一个），可能是另一个工作区的会话。
投递日志只打 session id，这个脚本把它翻成工作区名/路径，并标出是否已归档。

数据来源（都只读）：
  - 投递记录：~/.cache/xiaojie-lab/logs/dsh-web.log 的 `[xiaojie-proactive] 已投递一轮`
  - 工作区归属：~/.dsh/storages/workspace.json（tables.workspaces / archivedSessionIds）
  - 待投队列：~/.cache/xiaojie-lab/proactive-queue.jsonl
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

LOG_DEFAULT = Path("~/.cache/xiaojie-lab/logs/dsh-web.log").expanduser()
WS_DEFAULT = Path("~/.dsh/storages/workspace.json").expanduser()
QUEUE_DEFAULT = Path("~/.cache/xiaojie-lab/proactive-queue.jsonl").expanduser()

DELIVERED_RE = re.compile(
    r"\[xiaojie-proactive\] 已投递一轮 -> (session-[0-9a-f-]+)\(([^)]*)\)(\S*?)（(.*?)）: (.*)$"
)


def _load_workspaces(path: Path) -> tuple[dict[str, dict], set[str]]:
    """session_id -> 工作区信息；以及已归档 session 集合。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}, set()
    archived = set((data.get("global") or {}).get("archivedSessionIds") or [])
    by_session: dict[str, dict] = {}
    for ws in ((data.get("tables") or {}).get("workspaces") or {}).values():
        if not isinstance(ws, dict):
            continue
        info = {
            "title": str(ws.get("title") or ""),
            "path": str(ws.get("path") or ""),
        }
        for sid in ws.get("sessionIds") or []:
            by_session[str(sid)] = info
    return by_session, archived


def _deliveries(log_path: Path) -> list[dict]:
    out = []
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return out
    for lineno, line in enumerate(lines, 1):
        m = DELIVERED_RE.search(line)
        if not m:
            continue
        sid, status, _merged_prefix, meta, summary = m.groups()
        kind = meta.split("，", 1)[0].strip() or "?"
        merged = re.search(r"合并\s*(\d+)\s*条", meta)
        out.append(
            {
                "lineno": lineno,
                "session": sid,
                "status": status,
                "kind": kind,
                "merged": int(merged.group(1)) if merged else 0,
                "summary": summary.strip(),
            }
        )
    return out


def _queue_items(queue_path: Path) -> list[dict]:
    try:
        raw = queue_path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []
    items = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            items.append(json.loads(line))
        except Exception:
            continue
    return items


def _short(text: str, n: int = 64) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-n", "--limit", type=int, default=10, help="显示最近几条投递（默认 10）")
    ap.add_argument("--log", default=str(LOG_DEFAULT))
    ap.add_argument("--workspaces", default=str(WS_DEFAULT))
    ap.add_argument("--queue", action="store_true", help="只看当前待投队列")
    ap.add_argument("--queue-file", default=str(QUEUE_DEFAULT))
    args = ap.parse_args()

    by_session, archived = _load_workspaces(Path(args.workspaces).expanduser())

    if args.queue:
        items = _queue_items(Path(args.queue_file).expanduser())
        if not items:
            print("队列为空（没有攒着待投的主动消息）。")
            return 0
        now = time.time()
        print(f"队列里待投 {len(items)} 条（下一条有活会话时投递）：")
        for i, it in enumerate(items, 1):
            expire = float(it.get("expire_at") or 0)
            left = f"还剩 {max(0, int(expire - now))}s 过期" if expire else "无 TTL"
            print(
                f"  {i}. [{it.get('kind') or '?'}] {left} · "
                f"{_short(it.get('summary') or it.get('text'), 80)}"
            )
        return 0

    rows = _deliveries(Path(args.log).expanduser())
    if not rows:
        print("日志里没有主动投递记录（可能还没投过，或日志被清过）。")
    else:
        shown = rows[-max(1, args.limit) :]
        print(f"最近 {len(shown)} 条主动投递（共 {len(rows)} 条记录）：")
        for r in shown:
            ws = by_session.get(r["session"])
            if ws:
                where = f"工作区 {ws['title'] or '?'}  ({ws['path'] or '?'})"
            else:
                where = "工作区归属未在 workspace.json 里找到（可能已被移出列表）"
            flags = "  [已归档，侧栏默认看不到]" if r["session"] in archived else ""
            merged = f"（合并 {r['merged']} 条）" if r["merged"] else ""
            print(f"\n  {r['session']}  {r['kind']}{merged}{flags}")
            print(f"    日志行 {r['lineno']} · 状态 {r['status']} · {where}")
            print(f"    摘要：{_short(r['summary'], 100)}")

    items = _queue_items(Path(args.queue_file).expanduser())
    if items:
        print(f"\n另有 {len(items)} 条还在队列里攒着（等有活会话才投）。用 --queue 看。")
    else:
        print("\n当前待投队列为空。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
